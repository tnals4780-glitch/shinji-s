"""열린 함체 장면(설비 설정에 작업 위치가 있는 단계). 기존 영상 흐름(iso_video.Plan)이 이어지는 함체 장면 묶음마다
Motion·Renderer를 만들어 그 장면 프레임만 여기서 받는다(make()는 함체 장면만으로 된 시험용 영상).

- 장면 계획은 scene_plan, 그림 조각은 cabinet_art를 쓴다. 이 파일은 움직임(걷기·자세)과 그리기·합성을 맡는다.
- 한 편의 함체들은 설비 설정의 world(화면용 배치)대로 한 바닥에 놓는다. 함체가 바뀌는 장면에서는 작업자가
  앞 장면 끝 자리에서 새 함체 앞까지 걸어가고, 그동안 화면(카메라)이 같은 배율로 옆으로 옮겨 간다.
  순간 이동이 없고 새 함체·문·작업대와 겹치지 않는다(경로를 검사한다).
- 움직임은 시간 t의 순수 함수(state)다. 같은 입력이면 같은 프레임이 나온다.
- 걷기: 발을 디딘 자리(경로 위 거리)를 정해 두고 디딘 발은 움직이지 않는다(미끄러지지 않음). 몸은 부드럽게
  출발하고 멈추며(ease), 걷기는 장면 길이의 WALK_SHARE 안에 끝난다. 다리와 팔을 번갈아 움직인다.
- 순서: 도착 → 발 모으기 → 자세 잡기 → 작업 부위 강조(주황)와 확대 카드 → (끝 무렵) 카드가 사라지고 팔을 내린다.
  조이는 방향이 원문에 없으므로 공구는 대는 데까지만 보이고 돌리지 않는다.
- 그리기: 배경(설비)은 장면마다 두 장(강조 전·후)만 그리고, 작업자는 상태가 바뀐 프레임만 작은 칸으로 그려
  Pillow로 겹친다. 작업자는 함체 앞(y>0)에 서므로 설비 위에 겹친다. 설비가 작업자보다 앞에 와야 하는 프레임이
  있으면 만들지 않고 오류를 낸다(가림 순서 검사). 배경은 바탕색 위에 불투명하게 얹어 화면 전체에 깐다
  (가장자리를 흐리게 하지 않는다. 옆 함체는 화면 끝에서 잘린다).
- 자막은 낱말 경계에서만 나눈다(caption_pieces). 화면 폭에 들어가면 한 줄.
- 작업대에는 같은 함체에서 쓰는 공구를 모두 두고 손에 든 것만 뺀다. 다른 함체는 마지막 앞 장면 모습을 그대로 보인다.
"""
import logging
import math
import re
import subprocess
import tempfile
import time
from pathlib import Path

from ai import cabinet_art as art
from ai import comic
from ai import content as base
from ai import iso
from ai import iso_video
from ai import scene_plan as sp

W, H = 1920, 1080
FPS = base.FPS
WALK_SPEED = 110  # 평소 걷는 빠르기(그림 단위/초). 작업자 키 177 = 약 1.77 m → 약 1.1 m/s
WALK_SHARE = 0.3  # 걷기는 장면 길이의 이 비율 안에 끝낸다
WALK_MIN = 0.8
STEP = 26  # 한 걸음에 몸이 나아가는 거리(그림 단위). 짧은 거리는 이 보폭으로 여러 번 걷는다
STEP_MAX = 40  # 30% 한도 때문에 빨리 걸어야 할 때 늘릴 수 있는 가장 큰 보폭
CADENCE = 2.2  # 평소 걸음 수(초당). 걷기 시간은 이 빠르기보다 급하지 않게(30% 한도 안에서) 잡는다
CADENCE_MAX = 3.0  # 한도 안에서 이보다 빨리 걷지 않도록 보폭을 늘린다
LIFT = 3.5  # 흔드는 발을 드는 높이
BOB_MAX = 2.0  # 걷는 동안 몸(엉덩이)이 내려가는 높이 한도(화면 단위). 다리는 조금 늘여 발에 닿게 한다
CLOSE = 0.25  # 도착한 뒤 뒤에 남은 발을 모으는 시간
POSE = 0.7  # 자세 잡는 시간
CARD_IN = 0.4  # 강조와 확대 카드가 나타나는 시간
CARD_OUT = 0.3
RELEASE = 0.6  # 팔을 내리고 일어서는 시간(장면 끝, 겹쳐 바뀌기 전에 끝난다)
FADE = iso_video.FADE
FLOOR_MARGIN = 20  # 작업자 자리가 바닥판 안쪽으로 이만큼 들어와야 그 바닥판 위로 본다
FADE_MIN = 0.15  # 함체가 나타나거나 사라지는 데 쓰는 걷기 비율의 최소(빠른 전환 금지)
TURN = 0.1  # 걷기 시작 뒤 이만큼은 앞 장면에서 보던 쪽을 유지한다(장면이 겹쳐 바뀌는 동안 몸이 뒤집혀 겹쳐 보이지 않게)
DROP = sp.SHOULDER["reach"] - sp.SHOULDER["kneel"]  # 무릎 자세에서 몸이 내려가는 높이
CELL = (-150, -238, 330, 268)  # 작업자 칸(발 자리 기준 화면 단위): 왼쪽, 위, 너비, 높이
REST = {"drill": 70, "torque_wrench": 70, None: 0}


def lerp(a, b, e):
    return a + (b - a) * e


def ease(p):
    return comic.ease(p)


# ---------------------------------------------------------------- 바닥(여러 함체)

def offsets(config):
    """함체별 세계 x 이동. 첫 함체는 0, 다음 함체는 앞 함체의 왼쪽(작업대 오른쪽 끝이 앞 함체 왼쪽에서 gap 떨어짐)."""
    world = config["world"]
    out, x0 = {}, 0.0
    for n, view in enumerate(world["order"]):
        shape = sp.cabinet_shape(config["views"][view])
        if n:
            gap, _, bw, _, _ = sp.BENCH
            x0 = x0 - (shape["w"] + gap + bw + world["gap"])
        out[view] = x0
    return out


def moved(plan, ox):
    """장면 계획을 세계 좌표(x+ox)로 옮긴 복사본."""
    p = dict(plan)
    p["ox"] = ox
    p["stand"] = (plan["stand"][0] + ox, plan["stand"][1])
    p["contact"] = plan["contact"] and (plan["contact"][0] + ox, *plan["contact"][1:])
    p["doors"] = [((a[0] + ox, a[1]), (b[0] + ox, b[1])) for a, b in plan["doors"]]
    p["bench"] = dict(plan["bench"], x=plan["bench"]["x"] + ox)
    x0, y0, x1, y1 = plan["plate"]
    p["plate"] = (x0 + ox, y0, x1 + ox, y1)
    p["cabinet"] = (ox, -plan["shape"]["d"], ox + plan["shape"]["w"], 0)
    return p


def obstacles(plans):
    """바닥에서 겹치면 안 되는 것(함체·작업대는 상자, 열린 문은 선분)과 바닥판."""
    rects, doors, seen = [], [], set()
    for p in plans:
        if p["view"] in seen:
            continue
        seen.add(p["view"])
        b = p["bench"]
        rects += [("함체", p["cabinet"]), ("작업대", (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["d"]))]
        doors += [("열린 문", d) for d in p["doors"]]
    plate = (min(p["plate"][0] for p in plans), min(p["plate"][1] for p in plans),
             max(p["plate"][2] for p in plans), max(p["plate"][3] for p in plans))
    return {"rects": rects, "doors": doors, "plate": plate}


def blocked(point, r, world):
    for name, (x0, y0, x1, y1) in world["rects"]:
        if sp._rect_distance(point, x0, y0, x1, y1) < r:
            return f"{name}와 겹쳐요"
    for name, (a, b) in world["doors"]:
        if sp._segment_distance(point, a, b) < r + 3:
            return f"{name}과 겹쳐요"
    x0, y0, x1, y1 = world["plate"]
    if not (x0 + r <= point[0] <= x1 - r and y0 + r <= point[1] <= y1 - r):
        return "바닥 밖이에요"
    return ""


def clear_line(a, b, r, world, step=2.0):
    n = max(1, math.ceil(math.dist(a, b) / step))
    return all(not blocked((lerp(a[0], b[0], i / n), lerp(a[1], b[1], i / n)), r, world) for i in range(n + 1))


def route(a, b, world, r=sp.FOOT["reach"]):
    """a에서 b까지 걷는 길(꺾은선). 곧게 가지 못하면 앞쪽(y가 큰 쪽)으로 돌아간다. 못 찾으면 None."""
    if clear_line(a, b, r, world):
        return [a, b]
    top = world["plate"][3] - r
    for y in sorted({min(max(a[1], b[1]) + d, top) for d in (20, 35, 50, 65, 80)}):
        path = [a, (a[0], y), (b[0], y), b]
        if all(clear_line(p, q, r, world) for p, q in zip(path, path[1:])):
            return path
    return None


def along(path, s):
    """꺾은선 path 위 거리 s의 점과 그 구간의 방향(단위 벡터)."""
    for p, q in zip(path, path[1:]):
        d = math.dist(p, q)
        if s <= d or q is path[-1]:
            e = min(max(s / d, 0), 1) if d else 0
            unit = ((q[0] - p[0]) / (d or 1), (q[1] - p[1]) / (d or 1))
            if e >= 1:
                return q, unit  # 끝 자리는 정확히(다음 장면의 시작 자리와 같게)
            return (lerp(p[0], q[0], e), lerp(p[1], q[1], e)), unit
        s -= d
    return path[-1], (1.0, 0.0)


def length_of(path):
    return sum(math.dist(p, q) for p, q in zip(path, path[1:]))


# ---------------------------------------------------------------- 걸음(디딘 발은 움직이지 않는다)

def step_count(total, walk=None):
    """걸음 수: 보폭 STEP 기준, 걷기 시간(walk)이 정해져 있으면 CADENCE_MAX보다 빨라지지 않게 줄인다(보폭 STEP_MAX까지)."""
    if total < 1:
        return 0
    n = max(2, round(total / STEP))
    if walk:
        n = min(n, max(2, math.floor(walk * CADENCE_MAX)))
        n = max(n, math.ceil(total / STEP_MAX))
    return n


def footsteps(total, n=None):
    """발 두 개의 흔드는 구간(몸이 지나는 거리)과 디딜 자리(경로 위 거리).
    발 A는 [0,h],[2h,3h]…, 발 B는 [h,2h],[3h,4h]… 동안 흔들어 구간 끝 + h/2에 딛는다(마지막은 total)."""
    if total < 1:
        return {0: [], 1: []}, 0
    n = n or step_count(total)
    h = total / n
    swings = {0: [], 1: []}
    plant = {0: 0.0, 1: 0.0}
    for k in range(n):
        foot = k % 2
        a, b = k * h, (k + 1) * h
        to = min(b + h / 2, total)
        swings[foot].append((a, b, plant[foot], to))
        plant[foot] = to
    return swings, h


def foot_at(swings, foot, s, close=0.0):
    """발의 경로 위 거리와 드는 높이. close(0~1)는 도착한 뒤 뒤에 남은 발을 모으는 정도."""
    spots = swings[foot]
    if not spots:
        return 0.0, 0.0
    where = spots[0][2]
    for a, b, start, to in spots:
        if s >= b:
            where = to
        elif s > a:
            e = (s - a) / (b - a)
            return lerp(start, to, ease(e)), LIFT * math.sin(math.pi * e)
        else:
            break
    last = max(x[3] for k in swings for x in swings[k][-1:]) if any(swings.values()) else 0
    if where < last and close > 0:
        return lerp(where, last, ease(close)), LIFT * math.sin(math.pi * min(close, 1))
    return where, 0.0


# ---------------------------------------------------------------- 자막(낱말 중간에서 끊지 않는다)

# 자막 폭 재기와 나누기는 기존 영상 흐름과 같은 함수(iso_video)를 쓴다
CAPTION_FONT = iso_video.CAPTION_FONT
CAPTION_WIDTH = iso_video.CAPTION_WIDTH
text_width = iso_video.text_width
_tokens = iso_video._tokens
split_line = iso_video.split_line


def caption_pieces(step):
    """자막 조각: 기존 규칙(iso_video.caption_pieces, 문장 단위·긴 문장은 쉼표)으로 나눈 뒤, 화면 폭에 안 들어가는 조각만
    낱말 경계에서 나눈다. 기존 공정 장면의 40자 자르기(낱말 중간에서 끊김)는 쓰지 않는다. 원문 글자는 바꾸지 않는다."""
    rule = {k: v for k, v in step.items() if k != "operation"}
    return [piece for one in iso_video.caption_pieces(rule) for piece in split_line(one)]


def segments(step, pieces):
    """말할 조각: 제목, 자막 조각들, 주의(iso_video.segments와 같은 모양, 자막 조각만 다르다)."""
    found = [comic.Segment("host", str(step["title"]).strip(), "start")]
    found += [comic.Segment("explainer", piece, "plain") for piece in pieces]
    caution = str(step.get("caution") or "").strip()
    if caution:
        found.append(comic.Segment("safety", f"주의: {caution}", "caution"))
    return found


# ---------------------------------------------------------------- 장면과 시간

class Scene:
    def __init__(self, number, step, plan, badge):
        self.number, self.step, self.plan, self.badge = number, step, plan, badge
        self.pieces = caption_pieces(step)
        self.segments = segments(step, self.pieces)
        self.caution = str(step.get("caution") or "").strip()
        self.length = self.start = 0.0
        self.tool = plan["held"]["kind"] if plan["held"] else None

    def texts(self):
        out = [self.badge, str(self.step["title"]).strip(), *self.pieces]
        return out + ([f"주의: {self.caution}"] if self.caution else [])

    def caption_index(self, t):
        if not self.pieces:
            return None
        index = 0
        for one in self.segments:
            if one.kind == "plain" and t >= one.start:
                index = self.segments.index(one) - 1
        return min(max(index, 0), len(self.pieces) - 1)


class Motion:
    """장면 길이와 계획으로 걷기·자세·카메라 시간을 정한다(그리지 않는다)."""

    def __init__(self, steps, plans, config, lengths, boxes, scale, badges=None):
        self.config, self.scale = config, scale
        off = offsets(config)
        self.plans = [moved(p, off[p["view"]]) for p in plans]
        self.world = obstacles(self.plans)
        self.plates = {}
        for plan in self.plans:
            self.plates.setdefault(plan["view"], plan["plate"])
        self.views = sorted(self.plates, key=lambda v: next(q["ox"] for q in self.plans if q["view"] == v))
        if badges is None:
            marked = [dict(s, process="", part_number=1) for s in steps]
            badges = [iso_video.badge_text(marked, n) for n in range(len(steps))]
        self.scenes = [Scene(n, s, p, badges[n]) for n, (s, p) in enumerate(zip(steps, self.plans))]
        at = 0.0
        first = self.plans[0]
        home = (first["ox"] + first["shape"]["w"] / 2, 60)  # 편의 기본 자리(함체 앞 가운데)
        here, facing = home, 1
        for scene, length in zip(self.scenes, lengths):
            scene.length, scene.start = length, at
            at += length
            p = scene.plan
            sx, sy = iso.iso(p["ox"], 0)
            bx, by, bw, bh = boxes[p["view"]]
            scene.box = (bx + sx, by + sy, bw, bh)
            scene.from_box = self.scenes[scene.number - 1].box if scene.number else scene.box
            scene.begin = here
            scene.path = route(here, p["stand"], self.world) if math.dist(here, p["stand"]) > 0.5 else [here, here]
            if scene.path is None:
                raise ValueError(f"{scene.step['no']}단계 자리까지 걸어갈 길을 찾지 못했어요.")
            scene.distance = length_of(scene.path)
            moving = scene.distance > 0.5
            if moving:
                n = step_count(scene.distance)
                scene.walk = min(max(scene.distance / WALK_SPEED, n / CADENCE, WALK_MIN), WALK_SHARE * length)
                scene.steps = step_count(scene.distance, scene.walk)
            else:
                scene.walk, scene.steps = 0.0, 0
            scene.swings, _ = footsteps(scene.distance if moving else 0, scene.steps)
            scene.close = CLOSE if moving else 0.0
            scene.pose_at = scene.walk + scene.close
            scene.card_at = scene.pose_at + POSE
            scene.release_at = length - FADE - RELEASE
            scene.card_out = scene.release_at - CARD_OUT
            if scene.card_at + CARD_IN > scene.card_out:
                raise ValueError(f"{scene.step['no']}단계 장면이 짧아 걷기·자세·확대 카드를 다 보일 수 없어요.")
            scene.facing_in = facing
            # 걷는 동안 보는 쪽: 화면에서 오른쪽으로 가면 오른쪽, 왼쪽으로 가면 왼쪽
            dx = iso.iso(*p["stand"])[0] - iso.iso(*here)[0]
            scene.facing_walk = facing if abs(dx) < 1 else (1 if dx > 0 else -1)
            scene.work = self.work_pose(scene)
            scene.fade = self.fade_of(scene)
            here, facing = p["stand"], 1
        self.total = round(at, 1)

    def fade_of(self, scene):
        """함체가 바뀌는 장면: 새 함체(바닥판·물건)는 작업자가 그 바닥판에 오르기 전에 다 나타나고, 떠난 함체는 작업자가
        그 바닥판을 벗어난 뒤에 사라진다(걷는 거리 비율 e로 정한다). 작업자 발밑에는 늘 다 보이는 바닥판이 있다."""
        if not scene.number or not scene.walk:
            return None
        old, new = self.scenes[scene.number - 1].plan["view"], scene.plan["view"]
        if old == new:
            return None
        def inside(point, rect, margin=FLOOR_MARGIN):
            return rect[0] + margin <= point[0] <= rect[2] - margin and rect[1] + margin <= point[1] <= rect[3] - margin
        samples = [k / 400 for k in range(401)]
        on_new = [e for e in samples if inside(along(scene.path, scene.distance * e)[0], self.plates[new])]
        on_old = [e for e in samples if inside(along(scene.path, scene.distance * e)[0], self.plates[old])]
        enter, leave = (on_new[0] if on_new else 1.0), (on_old[-1] if on_old else 0.0)
        a = max(min(.8 * enter, 1.0), FADE_MIN)
        b = min(leave + .1 * (1 - leave), 1 - FADE_MIN)
        if not a < b:
            raise ValueError(f"{scene.step['no']}단계: 두 함체 바닥판이 이어지지 않아 옮겨 가는 동안 바닥이 비어요(설비 설정 world 확인).")
        return {"old": old, "new": new, "in": a, "out": b}

    def alphas(self, scene, e):
        """장면에서 함체마다 보이는 정도(0~1). 작업하는 동안은 그 장면 함체만 1."""
        out = {v: 0.0 for v in self.views}
        out[scene.plan["view"]] = 1.0
        f = scene.fade
        if f:
            out[f["new"]] = round(ease(min(1.0, e / f["in"])), 4)
            out[f["old"]] = round(1 - ease(max(0.0, (e - f["out"]) / (1 - f["out"]))), 4)
        return out

    def work_pose(self, scene):
        p = scene.plan
        if not p["contact"]:
            return None
        shoulder, hand, angle = sp.arm_of(p["stand"], p["pose"], p["contact"], scene.tool)
        return {"hand": hand, "angle": angle, "kneel": 1.0 if p["pose"] == "kneel" else 0.0,
                "look": -14 if p["pose"] in ("reach_up", "kneel") else 4}

    def state(self, scene, t):
        """시각 t의 작업자·카메라·강조 상태(순수 함수)."""
        p = scene.plan
        if scene.walk and t < scene.walk:
            e = ease(t / scene.walk)
        else:
            e = 1.0
        s = scene.distance * e if scene.walk else scene.distance
        (x, y), _ = along(scene.path, s)
        close = min(max((t - scene.walk) / CLOSE, 0), 1) if scene.close and t >= scene.walk else 0.0
        walking = scene.walk and t < scene.walk + (scene.close if close < 1 else 0)
        feet = []
        for foot in (0, 1):
            at, lift = foot_at(scene.swings, foot, s, close)
            feet.append((along(scene.path, at)[0], lift))
        facing = scene.facing_walk if (scene.walk and t < scene.pose_at) else 1
        if scene.walk and t < TURN:
            facing = scene.facing_in  # 겹쳐 바뀌는 화면(다음 장면 0초)은 앞 장면 끝과 같은 쪽
        # 자세: 잡기(pose_at~card_at) → 유지 → 풀기(release_at~release_at+RELEASE)
        hold = ease((t - scene.pose_at) / POSE) if t >= scene.pose_at else 0.0
        hold *= 1 - ease((t - scene.release_at) / RELEASE)
        show = ease((t - scene.card_at) / CARD_IN) * (1 - ease((t - scene.card_out) / CARD_OUT))
        work = scene.work
        if not work:
            hold = show = 0.0
        swing = 0.0
        if walking and scene.distance:
            # 팔 흔들기: 발 A가 몸보다 앞이면 뒤 팔이 앞으로(반대 쪽 팔다리가 함께 나간다)
            ax = foot_at(scene.swings, 0, s, close)[0] - s
            swing = max(-1.0, min(1.0, ax / (scene.distance / scene.steps)))
        cam = scene.box
        if scene.from_box != scene.box and scene.walk:
            cam = tuple(lerp(a, b, e) for a, b in zip(scene.from_box, scene.box))
        return {"pos": (x, y), "feet": feet, "facing": facing, "hold": round(hold, 4), "show": round(show, 4),
                "kneel": round((work["kneel"] if work else 0) * hold, 4), "swing": round(swing, 4),
                "look": round((work["look"] if work else 0) * hold, 3), "cam": cam, "walking": bool(walking),
                "alpha": self.alphas(scene, e)}

    def scene_at(self, t):
        for scene in self.scenes:
            if t < scene.start + scene.length:
                return scene
        return self.scenes[-1]


# ---------------------------------------------------------------- 작업자 그림

LEG = 38  # 허벅지·정강이 길이. 서 있을 때(엉덩이-발 76) 곧게 펴진다


def _leg(hip, foot, bend=1):
    """엉덩이-발 두 마디 다리. 무릎은 앞(local -x)으로 굽는다. 발이 닿지 않으면 두 마디를 같이 조금 늘인다
    (몸을 크게 내려앉히지 않으려고. 늘이는 양은 BOB_MAX를 넘는 만큼뿐이라 눈에 띄지 않는다)."""
    dx, dy = foot[0] - hip[0], foot[1] - hip[1]
    d = math.hypot(dx, dy) or 1
    l = max(LEG, d / 2)
    h = math.sqrt(max(0, l * l - d * d / 4))
    mx, my = hip[0] + dx / 2, hip[1] + dy / 2
    nx, ny = -dy / d, dx / d
    if nx > 0:
        nx, ny = -nx, -ny
    return hip, (mx + nx * h * bend, my + ny * h * bend), foot


def body_bob(spots):
    """두 발에 닿도록 엉덩이를 내리는 높이. BOB_MAX까지만 내리고 나머지는 다리를 조금 늘인다(런지처럼 앉지 않는다)."""
    bob = 0.0
    for _, _, x0, (lx, ly) in spots:
        dx = lx - x0
        bob = max(bob, ly - math.sqrt(max(0.0, (2 * LEG) ** 2 - dx * dx)) + 80)
    return min(bob, BOB_MAX)


def hip_drop(state):
    """시각 state의 몸 내려감(화면 단위, 무릎 자세 빼고). 시험용."""
    fx, fy = iso.iso(*state["pos"])
    flip = -state["facing"]
    spots = []
    for (foot_world, lift), x0 in ((state["feet"][0], -7), (state["feet"][1], 7)):
        ux, uy = iso.iso(*foot_world)
        spots.append(("", "", x0, ((ux - fx) * flip + x0, (uy - fy) - 4 - lift)))
    return body_bob(spots)


KNEEL_LEGS = {"front": ((-6, -40), (-30, -44), (-30, -6)), "back": ((4, -40), (10, -6), (34, -4))}


def figure(state, scene, shoulder_hand=None):
    """작업자 몸(앞 팔 빼고) SVG와 화면의 어깨 자리. iso.worker와 같은 색·모양."""
    navy, mid, dark = iso.TONES["navy"]
    skin, skin_dark = "#F1C7A3", "#DDA985"
    fx, fy = iso.iso(*state["pos"])
    flip = -state["facing"]
    k = state["kneel"]
    spots = []
    for name, (foot_world, lift), x0, tone in (("front", state["feet"][0], -7, mid), ("back", state["feet"][1], 7, dark)):
        ux, uy = iso.iso(*foot_world)
        spots.append((name, tone, x0, ((ux - fx) * flip + x0, (uy - fy) - 4 - lift)))
    drop = DROP * k + body_bob(spots)
    legs = []
    for name, tone, x0, local in spots:
        hip, knee, foot = _leg((x0, -80 + drop), local)
        kh, kk, kf = KNEEL_LEGS[name]
        if k:
            hip = (lerp(hip[0], kh[0], k), lerp(hip[1], kh[1], k))
            knee = (lerp(knee[0], kk[0], k), lerp(knee[1], kk[1], k))
            foot = (lerp(foot[0], kf[0], k), lerp(foot[1], kf[1], k))
        legs.append((name, tone, hip, knee, foot))
    body = ['<ellipse cx="0" cy="0" rx="26" ry="11" fill="rgba(0,0,0,0.18)"/>']
    for name, tone, hip, knee, foot in sorted(legs, key=lambda x: x[0] != "back"):  # 뒤 다리 먼저
        body.append(f'<path d="M{hip[0]:.1f} {hip[1]:.1f}L{knee[0]:.1f} {knee[1]:.1f}L{foot[0]:.1f} {foot[1]:.1f}" fill="none" '
                    f'stroke="{tone}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>')
        shoe = "#24272C" if name == "back" else "#2B2E33"
        body.append(f'<rect x="{foot[0] - 10:.1f}" y="{foot[1] - 4:.1f}" width="17" height="8" rx="3" fill="{shoe}"/>')
    arm = 26 * state["swing"]
    body += [
        f'<g transform="translate(0,{drop:.2f})">',
        f'<rect x="10" y="-138" width="10" height="46" rx="5" fill="{dark}" transform="rotate({arm:.1f} 15 -134)"/>',
        f'<rect x="-17" y="-142" width="34" height="66" rx="7" fill="{mid}"/>',
        f'<rect x="3" y="-142" width="14" height="66" rx="6" fill="{dark}"/>',
        f'<rect x="-17" y="-92" width="34" height="5" fill="{dark}"/>',
        f'<rect x="-11" y="-132" width="10" height="9" rx="2" fill="{navy}"/>',
        f'<rect x="-5" y="-150" width="9" height="10" fill="{skin_dark}"/>',
        f'<g transform="rotate({state["look"]:.2f} 0 -158)">',
        f'<circle cx="-1" cy="-160" r="12" fill="{skin}"/>',
        f'<path d="M9,-164 A12,12 0 0 1 4,-150 L2,-160 Z" fill="{skin_dark}"/>',
        '<path d="M-14,-163 A14,13 0 0 1 13,-163 Z" fill="#F8CD3A"/>',
        '<path d="M3,-175 A14,13 0 0 1 13,-163 L3,-163 Z" fill="#E3B414"/>',
        '<rect x="-19" y="-165" width="34" height="4.5" rx="2" fill="#E3B414"/>',
        '</g></g>',
    ]
    svg = f'<g transform="translate({fx:.2f},{fy:.2f}) scale({flip},1)">{"".join(body)}</g>'
    shoulder = (fx + 16 * state["facing"], fy - 133 + drop)
    return svg, shoulder


def arm_pose(state, scene, shoulder):
    """앞 팔 손 자리와 공구 각도. 내린 팔(걷기·쉬기)과 작업 자세 사이를 hold로 잇는다."""
    f = state["facing"]
    rest = (shoulder[0] + f * (6 - 12 * state["swing"]), shoulder[1] + 68)
    rest_angle = 90 - 20 * f
    work = scene.work
    if not work or not state["hold"]:
        return rest, rest_angle
    e = state["hold"]
    hand = (lerp(rest[0], work["hand"][0], e), lerp(rest[1], work["hand"][1], e))
    turn = (work["angle"] - rest_angle + 180) % 360 - 180
    return hand, rest_angle + turn * e


def worker_svg(state, scene):
    body, shoulder = figure(state, scene)
    hand, angle = arm_pose(state, scene, shoulder)
    return body + art.arm_svg(shoulder, hand, angle, scene.tool), shoulder, hand, angle


def tool_tip(hand, angle, tool):
    length, offset = sp.TOOL.get(tool, (0, 0))
    a = math.radians(angle)
    return (hand[0] + length * math.cos(a) - offset * math.sin(a), hand[1] + length * math.sin(a) + offset * math.cos(a))


def worker_box(state, scene):
    """작업자(몸·팔·공구)의 화면 경계."""
    _, shoulder, hand, angle = worker_svg(state, scene)
    fx, fy = iso.iso(*state["pos"])
    tip = tool_tip(hand, angle, scene.tool)
    xs = [fx - 40, fx + 40, hand[0], tip[0]]
    ys = [fy - 180, fy + 14, hand[1], tip[1]]
    return min(xs) - 8, min(ys) - 8, max(xs) + 8, max(ys) + 8


def occluders(state, scene, motion):
    """작업자보다 앞(보는 쪽)에 있고 화면에서 겹치는 설비. 있으면 가림 순서를 지키려고 따로 그려야 한다."""
    x, y = state["pos"]
    r = sp.FOOT["kneel"] if state["kneel"] > .5 else sp.FOOT["reach"]
    box = worker_box(state, scene)
    found = []
    # 상자는 네 모서리, 열린 문은 선분의 두 끝(문은 얇은 판이라 경계 상자로 보면 없는 곳까지 잡힌다)
    items = [(n, [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]) for n, (x0, y0, x1, y1) in motion.world["rects"]]
    items += [(n, [a, b]) for n, (a, b) in motion.world["doors"]]
    for name, points in items:
        if all(px <= x - r or py <= y - r for px, py in points):
            continue  # 작업자 뒤
        corners = [iso.iso(px, py, pz) for px, py in points for pz in (0, sp.CABINET_HEIGHT)]
        sx0, sy0 = min(c[0] for c in corners), min(c[1] for c in corners)
        sx1, sy1 = max(c[0] for c in corners), max(c[1] for c in corners)
        if sx0 < box[2] and box[0] < sx1 and sy0 < box[3] and box[1] < sy1:
            found.append(name)
    return found


# ---------------------------------------------------------------- 그리기와 합성

def bench_tools(motion, scene):
    """장면의 작업대 공구: 같은 함체에서 쓰는 공구를 모두 놓고, 그 장면에서 손에 든 것만 뺀다.
    장면이 바뀔 때 공구가 허공에서 생기거나 사라지지 않고 작업대와 손 사이에서 바뀐 것으로 보이게 한다(움직임은 지어내지 않는다)."""
    kinds = []
    for other in motion.scenes:
        if other.plan["view"] == scene.plan["view"]:
            for tool in ([other.plan["held"]] if other.plan["held"] else []) + other.plan["on_bench"]:
                if tool["kind"] not in [t["kind"] for t in kinds]:
                    kinds.append(tool)
    return [t for t in kinds if t["kind"] != scene.tool]


def shown_plan(motion, scene, view):
    """장면에서 함체(view)에 보일 모습. 그 장면 함체는 단계 계획 그대로, 다른 함체는 그 함체에서 한 마지막 앞 장면 모습
    (부품은 강조 없이, 작업대에는 두고 간 공구). 앞 장면이 없으면 빈 함체."""
    if scene.plan["view"] == view:
        return dict(scene.plan, on_bench=bench_tools(motion, scene))
    before = [o for o in motion.scenes[:scene.number] if o.plan["view"] == view]
    plan = next(p for p in motion.plans if p["view"] == view)
    if not before:
        return dict(plan, placed=[], on_bench=[], bolts=None)
    last = before[-1]
    return dict(last.plan, placed=[dict(q, active=False) for q in last.plan["placed"]], on_bench=bench_tools(motion, last))


def local_of(p):
    """세계 좌표 계획을 그 함체의 제자리(ox=0) 좌표로(그림은 iso(ox,0)만큼 옮겨 붙인다)."""
    local = dict(p, plate=(0, 0, 0, 0))
    local["doors"] = [((a[0] - p["ox"], a[1]), (b[0] - p["ox"], b[1])) for a, b in p["doors"]]
    local["bench"] = dict(p["bench"], x=p["bench"]["x"] - p["ox"])
    return local


def plate_svg(motion, view):
    """함체 하나의 바닥판(세계 좌표)."""
    x0, y0, x1, y1 = motion.plates[view]
    return iso.box(x0, y0, -14, x1 - x0, y1 - y0, 14, "plate")


def objects_svg(motion, scene, view, highlight, drop=()):
    """함체 하나의 함체·부품·문·작업대(shown_plan). drop의 공구는 작업대에서 뺀다(장면 사이 공구 바꾸기용)."""
    p = shown_plan(motion, scene, view)
    local = local_of(p)
    local["on_bench"] = [t for t in local["on_bench"] if t["kind"] not in drop]
    if not highlight:
        local["placed"] = [dict(q, active=False) for q in local["placed"]]
    sx, sy = iso.iso(p["ox"], 0)
    return f'<g transform="translate({sx:.2f},{sy:.2f})">{art.equipment_svg(local)}</g>'


def background_svg(motion, scene, highlight, views=None):
    """바닥판들 → 함체들(왼쪽부터, 오른쪽 함체가 더 앞). views를 주면 그 함체만."""
    views = [v for v in motion.views if views is None or v in views]
    return "".join(plate_svg(motion, v) for v in views) + "".join(objects_svg(motion, scene, v, highlight) for v in views)


# ---------------------------------------------------------------- 화면 자리(글·카드와 겹치지 않는다)

ART_CLIP = (40, 160, 1240, 915)  # 그림을 그리는 화면 칸: 제목·배지(아래 끝 152) 아래, 자막 칸(위 끝 927) 위, 카드(왼쪽 끝 1260) 왼쪽
CLIP_EDGE = 20  # 그림 칸 가장자리에서 바탕색으로 부드럽게 넘어가는 폭(불투명끼리 섞으므로 회색이 생기지 않는다)
UI_BOXES = {  # 글·카드 자리(화면 픽셀)
    "배지·제목": (96, 32, 1824, 152),
    "자막": (96, 927, 1824, 1024),
    "주의 카드": (1824 - 540, 192, 1824, 360),
    "확대 카드": (art.CARD_AT[0], art.CARD_AT[1], art.CARD_AT[0] + art.CARD_SIZE[0] + 12, art.CARD_AT[1] + art.CARD_SIZE[1] + 12),
}


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def inner_clip():
    x0, y0, x1, y1 = ART_CLIP
    return (x0 + CLIP_EDGE, y0 + CLIP_EDGE, x1 - CLIP_EDGE, y1 - CLIP_EDGE)


def to_screen(motion, cam, point):
    """그림 좌표(iso) → 화면 픽셀. 카메라 칸 왼쪽 위가 art.ART_AT에 온다."""
    s = motion.scale
    return (art.ART_AT[0] + (point[0] - cam[0]) * s, art.ART_AT[1] + (point[1] - cam[1]) * s)


def view_extent(motion, view, cam):
    """함체 하나(바닥판·함체·열린 문·작업대)의 화면 경계(자르기 전)."""
    plan = next(p for p in motion.plans if p["view"] == view)
    x0, y0, x1, y1 = motion.plates[view]
    pts = [iso.iso(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (0, -14)]
    cx0, cy0, cx1, cy1 = plan["cabinet"]
    pts += [iso.iso(x, y, plan["shape"]["h"]) for x in (cx0, cx1) for y in (cy0, cy1)]
    for a, b in plan["doors"]:
        pts += [iso.iso(*a, plan["shape"]["h"]), iso.iso(*b, plan["shape"]["h"])]
    b = plan["bench"]
    pts += [iso.iso(x, y, b["h"] + 30) for x in (b["x"], b["x"] + b["w"]) for y in (b["y"], b["y"] + b["d"])]
    pts = [to_screen(motion, cam, q) for q in pts]
    return min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts)


def drawn_boxes(motion, scene, state):
    """그 프레임에 그려지는 것의 화면 경계: 보이는 함체마다(그림 칸으로 자른 뒤)와 작업자."""
    x0, y0, x1, y1 = ART_CLIP
    out = []
    for view, a in state["alpha"].items():
        if a > 0:
            e = view_extent(motion, view, state["cam"])
            out.append((view, (max(e[0], x0), max(e[1], y0), min(e[2], x1), min(e[3], y1))))
    wx0, wy0, wx1, wy1 = worker_box(state, scene)
    a, b = to_screen(motion, state["cam"], (wx0, wy0)), to_screen(motion, state["cam"], (wx1, wy1))
    out.append(("작업자", (a[0], a[1], b[0], b[1])))
    return out


def opaque(image):
    """투명한 그림을 화면 바탕색 위에 얹어 불투명하게(빈 곳은 바탕색과 똑같다). 투명한 검정을 섞지 않는다."""
    from PIL import Image
    back = Image.new("RGBA", image.size, iso.BACKGROUND)
    back.alpha_composite(image.convert("RGBA"))
    return back


def clip_mask(size=None, edge=CLIP_EDGE):
    """그림 칸 가림판(L): 가장자리 0에서 안쪽 edge 픽셀까지 255로."""
    from PIL import Image
    w, h = size or (ART_CLIP[2] - ART_CLIP[0], ART_CLIP[3] - ART_CLIP[1])
    def ramp(n):
        return [min(255, round(255 * comic.ease(min(i + .5, n - .5 - i) / edge))) for i in range(n)]
    cols, rows = ramp(w), ramp(h)
    mask = Image.new("L", (w, h))
    mask.putdata([min(c, r) for r in rows for c in cols])
    return mask


OFF_CLIP = "화면 밖이에요"
ON_TEXT = "글·카드 자리와 겹쳐요"


def screen_problem(motion, numbers=None):
    """작업자가 그림 칸(가장자리 흐림 안쪽) 밖으로 나가거나 제목·자막·주의 카드·확대 카드 칸과 겹치는 첫 프레임
    (장면 번호, 시각, 까닭 OFF_CLIP|ON_TEXT). 없으면 None. 모든 프레임을 본다(함체 사이 걷기 포함). numbers를 주면 그 장면만."""
    clip = inner_clip()
    for scene in motion.scenes:
        if numbers is not None and scene.number not in numbers:
            continue
        for k in range(round(scene.length * FPS)):
            t = k / FPS
            st = motion.state(scene, t)
            for name, b in drawn_boxes(motion, scene, st):
                if name != "작업자":
                    continue
                if not (clip[0] <= b[0] and clip[1] <= b[1] and b[2] <= clip[2] and b[3] <= clip[3]):
                    return scene.number, t, OFF_CLIP
                if any(overlaps(b, ui) for ui in UI_BOXES.values()):
                    return scene.number, t, ON_TEXT
    return None


def soft_clip(art_image, mask):
    """불투명한 그림을 같은 크기 바탕색과 가림판으로 섞는다(둘 다 불투명이라 바탕색 밖의 색이 생기지 않는다)."""
    from PIL import Image
    return Image.composite(opaque(art_image), Image.new("RGBA", art_image.size, iso.BACKGROUND), mask)


def faded(image, a):
    if a >= 1:
        return image
    out = image.copy()
    out.putalpha(out.getchannel("A").point(lambda v: round(v * a)))
    return out


def tool_places(motion, scene, start):
    """장면 처음(start=True) 또는 끝에서 공구마다 있는 곳(손 / 함체 작업대)."""
    places = {}
    for view, a in motion.state(scene, 0.0 if start else scene.length - 1 / FPS)["alpha"].items():
        if a > 0:
            for t in shown_plan(motion, scene, view)["on_bench"]:
                places[(t["kind"], view)] = "작업대"
    if scene.tool:
        places[(scene.tool, "손")] = "손"
    return places


def swapped(motion, a, b):
    """두 장면 사이에 자리가 바뀌는 공구 종류(겹쳐 바뀔 때 반투명 공구 두 개가 함께 보이지 않게 따로 다룬다)."""
    pa, pb = tool_places(motion, a, False), tool_places(motion, b, True)
    return frozenset(kind for kind, _ in set(pa) ^ set(pb))


class Bare:
    """공구를 뺀 장면(장면 사이 가운데 화면용). 손에 공구가 없고 작업대에서 drop 공구를 뺀다."""

    def __init__(self, scene, drop):
        self.__dict__.update(scene.__dict__)
        self.drop = drop
        if scene.tool in drop:
            self.tool = None


class Renderer:
    """바닥판·함체 층(함체별, 장면 x 강조 전후), 작업자 칸(상태별), 확대 카드, 글 층을 미리 그려 두고 프레임을 겹친다.
    그림은 ART_CLIP 안에만 그린다(제목·배지·자막·주의 카드·확대 카드와 겹치지 않는다)."""

    def __init__(self, motion):
        self.m = motion
        s = motion.scale
        boxes = [sc.box for sc in motion.scenes] + [sc.from_box for sc in motion.scenes]
        ax, ay = art.ART_AT
        self.x0 = min(b[0] for b in boxes) - ax / s
        self.y0 = min(b[1] for b in boxes) - ay / s
        self.cw = math.ceil((max(b[0] for b in boxes) - self.x0) * s + W)
        self.ch = math.ceil((max(b[1] for b in boxes) - self.y0) * s + H)
        self.plates, self.objects, self.workers, self.cards, self.layers, self.cautions = {}, {}, {}, {}, {}, {}
        self.cuts = {n: swapped(motion, a, b) for n, (a, b) in enumerate(zip(motion.scenes, motion.scenes[1:]))}
        self.last_key = self.last = None
        self.mask = None
        self.timing = {}

    def canvas_box(self):
        s = self.m.scale
        return (self.x0, self.y0, self.cw / s, self.ch / s)

    def crop_of(self, cam):
        """카메라 자리(그림 단위)의 화면 전체 잘라 낼 칸(캔버스 픽셀)."""
        s = self.m.scale
        ax, ay = art.ART_AT
        x, y = round((cam[0] - self.x0) * s) - ax, round((cam[1] - self.y0) * s) - ay
        return (x, y, x + W, y + H)

    def cell_of(self, state):
        """작업자 칸의 캔버스 픽셀 자리(정수)와 viewBox. 같은 상태·자리면 같은 키."""
        s = self.m.scale
        fx, fy = iso.iso(*state["pos"])
        px, py = round((fx + CELL[0] - self.x0) * s), round((fy + CELL[1] - self.y0) * s)
        return (px, py), (self.x0 + px / s, self.y0 + py / s, CELL[2], CELL[3])

    @staticmethod
    def worker_key(scene, state, cell):
        feet = tuple((round(f[0][0], 2), round(f[0][1], 2), round(f[1], 2)) for f in state["feet"])
        # 그림 저장 키: 장면(부품·공구), 자리, 발, 자세(무릎·팔·고개), 보는 쪽, 칸 자리
        return (scene.number, scene.tool, round(state["pos"][0], 2), round(state["pos"][1], 2), feet,
                state["facing"], state["hold"], state["kneel"], state["swing"], state["look"], cell)

    def times(self):
        m = self.m
        for scene in m.scenes:
            for k in range(round(scene.length * FPS)):
                yield scene, k / FPS

    def jobs(self):
        """작업자를 그릴 (장면, 시각): 모든 프레임과 공구를 뺀 가운데 화면."""
        return [(scene, t) for scene, t in self.times()] + [(Bare(sc, drop), t) for sc, t, drop in self.bare_pairs()]

    def occlusion(self, numbers=None):
        """설비가 작업자 앞을 가려야 하는 첫 프레임 (장면 번호, 시각, 설비 이름). 없으면 None. 모든 프레임을 본다
        (자세를 바꾸는 0.1초도 놓치지 않게). numbers를 주면 그 장면만 본다. 이 그리기는 작업자를 늘 설비 위에 겹치므로
        이런 프레임이 있으면 그리지 않는다(prepare가 멈추고, iso_video는 그 장면을 지금 방식 그림으로 바꾼다)."""
        for scene, t in self.jobs():
            if numbers is not None and scene.number not in numbers:
                continue
            found = occluders(self.m.state(scene, t), scene, self.m)
            if found:
                return scene.number, t, found[0]
        return None

    def visible(self, scene):
        """장면에서 한 번이라도 보이는 함체."""
        seen = set()
        for k in range(round(scene.length * FPS)):
            seen |= {v for v, a in self.m.state(scene, k / FPS)["alpha"].items() if a > 0}
        return [v for v in self.m.views if v in seen]

    def bare_pairs(self):
        """공구를 뺀 가운데 화면이 필요한 (장면, 시각, 뺄 공구)."""
        out = []
        for n, drop in self.cuts.items():
            if drop:
                a, b = self.m.scenes[n], self.m.scenes[n + 1]
                out += [(a, a.length - FADE, drop), (b, 0.0, drop)]
        return out

    def prepare(self, progress=print):
        m, s = self.m, self.m.scale
        started = time.perf_counter()
        # 1) 바닥판(함체별 한 장)과 함체 층(장면 x 보이는 함체 x 강조 전·후, 공구 뺀 것)
        cells, keys = [], []
        for view in m.views:
            cells.append(iso.stage_svg(plate_svg(m, view), self.canvas_box(), self.cw, self.ch))
            keys.append(("plate", view))
        for scene in m.scenes:
            for view in self.visible(scene):
                for highlight in ((False, True) if view == scene.plan["view"] else (False,)):
                    cells.append(iso.stage_svg(objects_svg(m, scene, view, highlight), self.canvas_box(), self.cw, self.ch))
                    keys.append(("objects", scene.number, view, highlight, frozenset()))
        for scene, t, drop in self.bare_pairs():
            for view, a in m.state(scene, t)["alpha"].items():
                if a > 0:
                    cells.append(iso.stage_svg(objects_svg(m, scene, view, False, drop), self.canvas_box(), self.cw, self.ch))
                    keys.append(("objects", scene.number, view, False, drop))
        progress(f"배경 층 {len(cells)}장을 그려요")
        for key, image in zip(keys, iso.render_batch(cells, self.cw, self.ch, cols=1)):
            (self.plates if key[0] == "plate" else self.objects)[key[1:] if key[0] == "objects" else key[1]] = image
        self.mask = clip_mask()
        self.timing["배경"] = time.perf_counter() - started
        # 2) 작업자 칸: 상태가 다른 것만
        started = time.perf_counter()
        todo = {}
        for scene, t in self.jobs():
            st = m.state(scene, t)
            if occluders(st, scene, m):
                raise ValueError(f"{scene.step['no']}단계 {t:.2f}초: 설비가 작업자 앞을 가려야 하는 프레임이 있어요(가림 순서 확인 필요).")
            cell, view = self.cell_of(st)
            key = self.worker_key(scene, st, cell)
            if key not in todo:
                todo[key] = (view, worker_svg(st, scene)[0])
        w, h = round(CELL[2] * s), round(CELL[3] * s)
        items = list(todo.items())
        progress(f"작업자 그림 {len(items)}장을 그려요")
        per = (3840 // w) * (3840 // h)
        for i in range(0, len(items), per):
            chunk = items[i:i + per]
            images = iso.render_batch([iso.stage_svg(svg, view, w, h) for _, (view, svg) in chunk], w, h)
            for (key, _), image in zip(chunk, images):
                self.workers[key] = image
        self.timing["작업자"] = time.perf_counter() - started
        # 3) 확대 카드: 장면마다 한 장(작업 자세, 강조 후, 그 장면 함체만). 늘리지 않고 확대 배율로 다시 그린다
        started = time.perf_counter()
        cw, ch = art.CARD_SIZE
        cards = []
        for scene in m.scenes:
            if not scene.work:
                continue
            st = m.state(scene, scene.card_at + CARD_IN)
            zoom = art.zoom_box(dict(scene.plan), s)
            svg = background_svg(m, scene, True, [scene.plan["view"]]) + worker_svg(st, scene)[0]
            cards.append((scene.number, iso.stage_svg(svg, zoom, cw, ch)))
        from PIL import Image, ImageDraw
        for (number, _), image in zip(cards, iso.render_batch([c for _, c in cards], cw, ch)):
            card = Image.new("RGBA", (cw + 12, ch + 12), "white")
            inner = Image.new("RGBA", (cw, ch), iso.BACKGROUND)
            inner.alpha_composite(image)
            card.alpha_composite(inner, (6, 6))
            ImageDraw.Draw(card).rectangle((0, 0, cw + 11, ch + 11), outline="#F58026", width=5)
            self.cards[number] = card
        # 4) 글 층(제목·자막)과 주의 카드: 기존 규칙(iso_video의 공정 장면과 같은 글 모양)
        for scene in m.scenes:
            title = str(scene.step["title"]).strip()
            style = ("<style>.h{height:120px;top:32px}.t,.n{overflow-wrap:anywhere;word-break:break-all}.t{font-size:"
                     + ("20" if len(title) > 145 else "24" if len(title) > 60 else "36" if len(title) > 30 else "46")
                     + "px}.n{max-width:620px;font-size:32px}.p{word-break:keep-all;font-size:" + str(CAPTION_FONT) + "px}</style>")
            texts = [iso.text_layer(scene.badge, title, piece) + style for piece in (scene.pieces or [None])]
            for i, image in enumerate(iso.render_batch(texts, W, H, cols=2)):
                self.layers[(scene.number, i if scene.pieces else None)] = image
            if scene.caution:
                cards = []
                for i in range(0, len(scene.caution), 30):
                    card = iso.text_layer("", "", None, scene.caution[i:i + 30]) + \
                        "<style>.w{background:#FFF2BD;top:192px;width:540px}.wt{word-break:break-all;line-height:1.25}</style>"
                    image = iso.render_batch([card], W, H)[0]
                    box = image.getbbox()
                    if box:
                        cards.append((image.crop(box), box[:2]))
                self.cautions[scene.number] = cards
        self.timing["카드·글"] = time.perf_counter() - started

    def art_of(self, scene, st, drop=frozenset()):
        """그림 칸(ART_CLIP) 한 장: 바닥판들 → 함체들 → 작업자, 가장자리를 바탕색으로 부드럽게."""
        from PIL import Image
        cx, cy = self.crop_of(st["cam"])[:2]
        x0, y0, x1, y1 = ART_CLIP
        box = (cx + x0, cy + y0, cx + x1, cy + y1)
        canvas = Image.new("RGBA", (x1 - x0, y1 - y0), iso.BACKGROUND)
        shown = [(v, st["alpha"][v]) for v in self.m.views if st["alpha"][v] > 0]
        for view, a in shown:
            canvas.alpha_composite(faded(self.plates[view].crop(box), a))
        for view, a in shown:
            layer = self.objects[(scene.number, view, False, drop)].crop(box)
            if view == scene.plan["view"] and st["show"] > 0:
                lit = self.objects[(scene.number, view, True, drop)].crop(box)
                layer = Image.blend(layer, lit, st["show"])
            canvas.alpha_composite(faded(layer, a))
        cell, _ = self.cell_of(st)
        worker = self.workers[self.worker_key(scene, st, cell)]
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        layer.paste(worker, (cell[0] - box[0], cell[1] - box[1]), worker)
        canvas.alpha_composite(layer)
        return soft_clip(canvas, self.mask)

    def compose(self, scene, t, drop=frozenset()):
        from PIL import Image
        m = self.m
        st = m.state(scene, t)
        caption = scene.caption_index(t)
        cin = iso_video.CAUTION_IN
        show_caution = round(ease((t - cin[0]) / (cin[1] - cin[0])), 3) if scene.caution else 0
        cell, _ = self.cell_of(st)
        if drop:
            scene = Bare(scene, drop)
        wkey = self.worker_key(scene, st, cell)
        crop = self.crop_of(st["cam"])
        key = (scene.number, wkey, st["show"], crop[:2], caption, show_caution, tuple(sorted(st["alpha"].items())), drop)
        if key == self.last_key:
            return self.last
        image = Image.new("RGBA", (W, H), iso.BACKGROUND)
        image.paste(self.art_of(scene, st, drop), ART_CLIP[:2])
        if st["show"] > 0 and scene.number in self.cards:
            image.alpha_composite(faded(self.cards[scene.number], st["show"]), art.CARD_AT)
        image.alpha_composite(self.layers[(scene.number, caption)])
        cards = self.cautions.get(scene.number)
        if cards and show_caution > 0:
            start = scene.segments[-1].start
            elapsed = max(0, t - start) / max(.01, scene.length - start)
            piece, (px, py) = cards[min(len(cards) - 1, int(elapsed * len(cards)))]
            image.alpha_composite(faded(piece, show_caution), (px, round(py + (1 - show_caution) * 16)))
        data = image.convert("RGB").tobytes()
        self.last_key, self.last = key, data
        return data

    def frames(self):
        """장면 사이는 기존처럼 FADE초 겹쳐 바뀐다(깜박임 없음). 자리가 바뀌는 공구가 있으면 가운데에 공구 없는 화면을 두어
        앞 공구가 먼저 사라지고 뒤 공구가 나중에 나타나게 한다(반투명 공구 두 개가 함께 보이지 않는다). 나머지는 그대로 고르게 바뀐다."""
        for number in range(len(self.m.scenes)):
            yield from self.scene_frames(number)

    def scene_frames(self, number, next_first=None):
        """장면 하나의 프레임(끝 FADE초는 다음 장면 첫 화면과 겹쳐 바뀐다). 다음 장면이 이 묶음 밖(기존 방식 그림)이면
        next_first()가 그 첫 화면(RGB 그림)을 준다. 둘 다 없으면 겹치지 않고 끝난다."""
        from PIL import Image
        scenes = self.m.scenes
        scene = scenes[number]
        inside = number + 1 < len(scenes)
        count = round(scene.length * FPS)
        fade_from = count - round(FADE * FPS)
        first = middle = None
        drop = self.cuts.get(number, frozenset()) if inside else frozenset()
        for k in range(count):
            data = self.compose(scene, k / FPS)
            if (inside or next_first) and k >= fade_from:
                if first is None:
                    if inside:
                        nxt = scenes[number + 1]
                        first = Image.frombytes("RGB", (W, H), self.compose(nxt, 0.0))
                    else:
                        first = next_first()
                    if drop:
                        a = Image.frombytes("RGB", (W, H), self.compose(scene, scene.length - FADE, drop))
                        b = Image.frombytes("RGB", (W, H), self.compose(nxt, 0.0, drop))
                        middle = Image.blend(a, b, 0.5)
                    self.last_key = None
                now = Image.frombytes("RGB", (W, H), data)
                p = ease((k - fade_from + 1) / (count - fade_from))
                if middle is None:
                    data = Image.blend(now, first, p).tobytes()
                elif p <= 0.5:
                    data = Image.blend(now, middle, p * 2).tobytes()
                else:
                    data = Image.blend(middle, first, p * 2 - 1).tobytes()
                self.last_key = None
            yield number, k, data


def make(steps, plans, config, video_path, boxes, scale, progress=print, voice=True):
    """영상 한 편. 돌려주는 값: 장면 시각, 전체 길이, 음성 여부, 단계별 시간."""
    ffmpeg = base.ffmpeg_path()
    video_path = Path(video_path)
    took = {}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="wisync-cabinet-", dir=video_path.parent, ignore_cleanup_errors=True) as name:
        folder = Path(name)
        probe = [Scene(n, s, p, "") for n, (s, p) in enumerate(zip(steps, plans))]
        said = [one.say for scene in probe for one in scene.segments]
        progress("음성을 만들고 있어요.")
        t0 = time.perf_counter()
        wavs = base.speak_texts(said, folder, comic.SPEED) if voice else None
        took["음성"] = time.perf_counter() - t0
        voices = [comic.voice_seconds(w) for w in wavs] if wavs else None
        lengths = []
        for scene in probe:
            said_here = [voices.pop(0) if voices else comic.silent_voice(one) for one in scene.segments]
            lengths.append(comic.fit(scene.segments, said_here))
        motion = Motion(steps, plans, config, lengths, boxes, scale)
        for scene, one in zip(motion.scenes, probe):  # 말풍선 시각(fit 결과)을 그대로 쓴다
            scene.segments = one.segments
        shown = [text for scene in motion.scenes for text in scene.texts()]
        badges = [dict(s, process="", part_number=1) for s in steps]
        iso_video.check_shown(shown, badges)
        renderer = Renderer(motion)
        t0 = time.perf_counter()
        renderer.prepare(progress)
        took["그리기"] = time.perf_counter() - t0
        took.update({f"그리기·{k}": v for k, v in renderer.timing.items()})
        comic.write_audio(motion, wavs, folder / "voice.wav")
        total = motion.total
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                   "-r", str(FPS), "-i", "-", "-i", str(folder / "voice.wav"), "-map", "0:v", "-map", "1:a",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", str(FPS),
                   "-c:a", "aac", "-b:a", "96k", "-t", f"{total:.1f}", "-movflags", "+faststart", "-f", "mp4", str(video_path)]
        t0 = time.perf_counter()
        with open(folder / "ffmpeg.log", "wb") as errors:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors)
            try:
                for _, _, data in renderer.frames():
                    process.stdin.write(data)
                process.stdin.close()
                process.wait()
            except BaseException:
                comic.stop(process)
                raise
        took["합성·인코딩"] = time.perf_counter() - t0
        if process.returncode or not video_path.is_file():
            logging.error("ffmpeg 오류: %s", (folder / "ffmpeg.log").read_bytes().decode("utf-8", "replace")[-800:])
            raise ValueError("영상을 합치지 못했어요.")
    took["전체"] = time.perf_counter() - started
    scenes = [{"no": sc.step["no"], "start": round(sc.start, 2), "end": round(sc.start + sc.length, 2),
               "walk": round(sc.walk, 2), "pose_at": round(sc.pose_at, 2), "card_at": round(sc.card_at, 2),
               "distance": round(sc.distance, 1), "path": [tuple(round(v, 1) for v in p) for p in sc.path]}
              for sc in motion.scenes]
    return {"scenes": scenes, "total": total, "voiced": bool(wavs), "took": took, "motion": motion}
