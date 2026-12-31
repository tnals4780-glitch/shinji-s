"""매뉴얼 단계 → 장면 계획(설비, 작업 위치, 대상 부품, 공구, 작업자 자리와 자세, 근거).

- 그리는 코드(cabinet_art)와 나눠 계획만 따로 시험한다. 규칙(낱말 표와 설비 설정)으로만 정하므로
  같은 입력이면 늘 같은 결과다. 외부 AI·인터넷을 쓰지 않는다.
- 단계의 제목·설명·부품·공구 칸과 원문 인용(quote)에 있는 물건만 놓는다. 못 알아본 물건은 다른 그림으로
  바꾸지 않고 notes(관리자 확인 메모)에 이름을 남긴다.
- 본문에 없는 함체는 매뉴얼별 설비 설정(equipment/<관리번호>.json)에서 온다. 설정이 없으면 plan()은 None을
  돌려주고, 부르는 쪽은 지금처럼 동작한다(함체를 추측해 넣지 않는다).
- 좌표(세계, iso.iso와 같음): 함체 앞면이 y=0, 함체는 y<0 쪽, 작업자는 y>0 바닥에 선다. x는 함체 왼쪽 끝이 0.
  단위는 그림 단위(작업자 키 iso.WORKER_HEIGHT=177). 실제 치수가 아니라 화면용 비율이다.
"""
import json
import math
import re
from pathlib import Path

from ai import iso

CONFIG_DIR = Path(__file__).resolve().parent / "equipment"
SOURCE_FIELDS = ("title", "detail", "part", "tool", "quote")
CABINET_HEIGHT = round(iso.WORKER_HEIGHT * 1.25)  # 화면용 비율(작업자 키의 약 1.25배). 실제 치수가 아니다

# 낱말 표: (종류, 이름을 정하는 방법, 찾는 식, 그림이 있는지). 표기가 다른 같은 물건은 한 종류로 묶는다.
CODE = r"(?<![A-Za-z0-9_])({})(?![0-9])"
PARTS = (
    ("busbar", "code", re.compile(CODE.format(r"D[CFDG]\d{1,3}"))),
    ("reactor", "code", re.compile(CODE.format(r"LF\d"))),
    ("reactor", "REACTOR", re.compile(r"REACTOR|리액터", re.I)),
    ("busbar", "부스바", re.compile(r"부스바")),
    ("insulator", "애자", re.compile(r"애자|insulator|인슐레이터", re.I)),
    ("rubber", "방진 고무", re.compile(r"방진\s*고무")),
    ("bolts", "볼트·너트·와셔", re.compile(r"볼트|너트|와셔")),
    ("fuse", "FUSE", re.compile(r"FUSE|퓨즈", re.I)),
    ("pebb", "PEBB", re.compile(r"PEBB", re.I)),
    ("ats", "ATS", re.compile(CODE.format("ATS"))),
    ("cb", "CB", re.compile(r"(?<![A-Za-z0-9_])CB\d*(?![A-Za-z])")),
    ("diode", "DIODE", re.compile(r"DIODE|다이오드", re.I)),
    ("rf", "RF", re.compile(CODE.format("RF"))),
    ("label", "심볼 라벨", re.compile(r"심볼\s*라벨")),
    # 그림은 없지만 이어 붙이는 상대로 원문에 나오는 것(조용히 빠지지 않게 '그림이 없는 물건' 메모로 남긴다).
    # BUS_EMC2처럼 품명 안에 붙은 말은 부품 이름이 아니므로 CODE의 앞뒤 검사로 뺀다.
    ("emc", "code", re.compile(CODE.format(r"EMC\d*"))),
    ("fsw", "FSW", re.compile(CODE.format("FSW"))),
    ("phase", "code", re.compile(r"(?<![A-Za-z0-9_])([ABC](?:\s*,\s*[ABC])*\s*상)(?![가-힣])")),
)
TOOLS = (
    ("drill", "전동 드릴", re.compile(r"전동\s*드릴")),
    ("torque_wrench", "토크렌치", re.compile(r"토크\s*렌치|torque\s*wrench", re.I)),
    ("e_driver", "전동 드라이버", re.compile(r"전동\s*드라이버")),
)
DRAWN = {"busbar", "reactor", "insulator", "rubber", "bolts", "fuse", "pebb", "ats", "cb", "drill", "torque_wrench"}
# 이름 조각에서 물건이 아닌 말(규격·수량·자재번호). 이것만 있는 조각은 못 알아본 물건으로 치지 않는다.
NOT_THING = re.compile(r"^(?:[A-Z0-9]+-[A-Z0-9-]+|V\d+|\d+(?:EA)?|M\d+(?:\s*X\s*\d+)?|연결:?|[\d./]+\s*N/M|N/A|"
                       r"\d+uH|\d+A|\d+P|\d+/\d+Hz|H|Class|Temp\.F|OUTPUT-ABC|INDUCTOR|BUS_[A-Z0-9]+|일반|육각|머리|"
                       r"샘스|나일론|스프링|大|[+,|]|조립\.?|토크)$", re.I)  # '|'는 표 칸 경계(공구 칸의 '1 | 2'는 칸 번호)

# 작업자(그림 단위). 어깨 높이는 iso.worker 그림의 앞 어깨, 무릎 자세는 cabinet_art.kneeling_worker.
SHOULDER = {"reach": 133, "reach_up": 133, "kneel": 88}
SHOULDER_SCREEN = 16  # 어깨가 발 자리보다 화면 오른쪽으로 떨어진 거리(오른쪽을 볼 때)
LINK = 40  # 위팔·아래팔 길이(화면). 팔은 이보다 늘이지 않는다
ARM = 78  # 어깨에서 손까지 닿는 거리(세계)
FOOT = {"reach": 22, "reach_up": 22, "kneel": 30}  # 바닥에서 차지하는 반지름
CLEAR = 34  # 작업 부위가 몸에 가리지 않게 떨어질 화면 거리
TOOL = {"drill": (30, -10), "torque_wrench": (44, 0)}  # 쥔 손에서 공구 끝까지(화면, 공구 방향 기준)
DOOR_OPEN = 150  # 열린 문 각도(도). 경첩이 왼쪽이면 문이 함체 왼쪽 바깥으로 젖혀진다
BENCH = (40, -55, 100, 60, 85)  # 함체 오른쪽 끝에서 띄운 거리, y, 너비, 깊이, 높이(설비 설정 아님, 고정 배치)
PLATE_MARGIN = (130, 160, 20, 110)  # 바닥판: 왼쪽, 오른쪽, 뒤, 앞 여백


def flat(text):
    return "".join(str(text or "").split())


def manual_number(text):
    found = re.search(r"관리\s*번호\s*([A-Z]{2,}-\d+-\d+)", str(text or ""))
    return found[1] if found else None


def load_config(number, folder=CONFIG_DIR):
    if not number:
        return None
    path = Path(folder) / f"{number}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def process_name(page):
    """그림 고르기용 공정명. '공 정 명  예시 조립.'처럼 콜론이 없고 글자 사이가 떨어진 표기도 읽는다.
    step['process']에는 넣지 않는다(편 나누기 groups()가 바뀌지 않게)."""
    found = re.search(r"공\s*정\s*명\s*[:：]?\s*([^\n|]+)", str(page or ""))
    return found[1].strip() if found else ""


def page_number(locator):
    found = re.search(r"(\d+)\s*쪽", str(locator or ""))
    return int(found[1]) if found else None


def _snippet(text, start, end):
    return " ".join(text[max(0, start - 14):end + 14].split())


def things(step, page=""):
    """단계 칸에서 찾은 물건과 공구(같은 물건은 하나로), 못 알아본 이름."""
    found, order = {}, []
    page_flat = flat(page)

    def add(kind, name, field, text, m):
        key = (kind, name)
        if key not in found:
            found[key] = {"kind": kind, "name": name, "drawn": kind in DRAWN, "evidence": []}
            order.append(key)
        ev = found[key]["evidence"]
        if len(ev) < 3 and field not in {e["field"] for e in ev}:
            ev.append({"field": field, "text": _snippet(text, m.start(), m.end()),
                       "in_page": bool(page_flat) and flat(m[0]) in page_flat})

    for field in SOURCE_FIELDS:
        text = str(step.get(field) or "")
        codes = {m[1] for m in PARTS[1][2].finditer(text)}
        for kind, how, pattern in PARTS:
            for m in pattern.finditer(text):
                name = re.sub(r"\s+", "", m[1]) if how == "code" else how
                if kind == "reactor" and how != "code":
                    # 'REACTOR(LF99)'과 'LF99'은 같은 리액터. 이름(LF99)이 있으면 그 이름으로 묶는다
                    near = PARTS[1][2].search(text, m.end(), m.end() + 6)
                    name = near[1] if near else (sorted(codes)[0] if len(codes) == 1 else "REACTOR")
                if kind == "busbar" and how != "code" and any(k == "busbar" and n != "부스바" for k, n in found):
                    continue
                add(kind, name, field, text, m)
        for kind, name, pattern in TOOLS:
            for m in pattern.finditer(text):
                add(kind, name, field, text, m)
    # 이름 없는 리액터('REACTOR')가 이름 있는 리액터와 함께 나오면 같은 것으로 본다
    named = [k for k in order if k[0] == "reactor" and k[1] != "REACTOR"]
    if named and ("reactor", "REACTOR") in found:
        found[named[0]]["evidence"] += found.pop(("reactor", "REACTOR"))["evidence"]
        order.remove(("reactor", "REACTOR"))
    parts = [found[k] for k in order if k[0] not in {t[0] for t in TOOLS}]
    tools = [found[k] for k in order if k[0] in {t[0] for t in TOOLS}]
    size = re.search(r"(M\d+)\s*토크\s*렌치", str(step.get("tool") or ""))
    for tool in tools:
        if tool["kind"] == "torque_wrench" and size:
            tool["size"] = size[1]
    unknown = []
    for field in ("part", "tool"):
        for chunk in re.split(r"[\n;·]|(?<=\s),", str(step.get(field) or "")):
            words = [w for w in re.split(r"[\s(),]+", chunk) if w]
            if not words:
                continue
            hit = any(p.search(chunk) for _, _, p in PARTS) or any(p.search(chunk) for _, _, p in TOOLS)
            if not hit and not all(NOT_THING.match(w) for w in words):
                unknown.append(chunk.strip())
    return parts, tools, unknown


def count_of(step, name):
    found = re.search(re.escape(name) + r"[^\n;]*?(\d+)\s*EA", str(step.get("part") or ""))
    return int(found[1]) if found else None


def target_of(step, parts):
    """지금 작업하는 부품 하나: 제목의 부스바 번호 → 제목의 리액터 → 제목의 애자 → 제목의 다른 물건(그림이 없어도.
    예: '심볼 라벨 부착'은 라벨이 대상이고, 그림이 없으면 다른 부품을 대신 가리키지 않는다) → 그림이 있는 첫 부품."""
    title = str(step.get("title") or "")
    in_title = [p for p in parts if any(e["field"] == "title" for e in p["evidence"])]
    for kind in ("busbar", "reactor", "insulator"):
        for p in in_title:
            if p["kind"] == kind:
                return p
    named = next((p for p in in_title if p["kind"] != "bolts"), None)
    if named:
        return named
    return next((p for p in parts if p["drawn"] and p["kind"] != "bolts"), None) if title else None


# ---------------------------------------------------------------- 함체 모양(설정 → 세계 좌표)

def cabinet_shape(view):
    h = CABINET_HEIGHT
    w = round(h * view["ratio"])
    bays, x = [], 0.0
    for bay in view["bays"]:
        bw = w * bay["width"]
        bays.append(dict(bay, x0=x, x1=x + bw, shelves=[round(s * h) for s in bay.get("shelves", [])]))
        x += bw
    return {"w": w, "h": h, "d": view.get("depth", 80), "bays": bays}


def door_of(bay):
    """열린 문의 바닥 선분(경첩, 끝). 경첩 쪽(door)과 여는 각도(door_angle, 없으면 DOOR_OPEN)는 설비 설정에서 온다.
    왼쪽 경첩은 문이 함체 왼쪽 바깥으로, 오른쪽 경첩은 오른쪽 바깥으로 젖혀진다."""
    if not bay.get("open") or not bay.get("door"):
        return None
    width = bay["x1"] - bay["x0"]
    a = math.radians(bay.get("door_angle", DOOR_OPEN))
    if bay["door"] == "left":
        return (bay["x0"], 0.0), (bay["x0"] + width * math.cos(a), width * math.sin(a))
    return (bay["x1"], 0.0), (bay["x1"] - width * math.cos(a), width * math.sin(a))


def bench_of(shape):
    gap, y, w, d, h = BENCH
    return {"x": shape["w"] + gap, "y": y, "w": w, "d": d, "h": h}


def plate_of(shape):
    left, right, back, front = PLATE_MARGIN
    return (-left, -shape["d"] - back, shape["w"] + right, front)


def layout(step, parts, target, location, shape):
    """함체 안 물건 자리(세계 좌표 상자)와 작업 부위(contact). 위치를 모르면 contact는 None."""
    placed = []
    if not location:
        return placed, None
    bay = next(b for b in shape["bays"] if b["id"] == location["bay"])
    bw = bay["x1"] - bay["x0"]
    base = location["slot"] * shape["h"]
    cx = bay["x0"] + bw * location["u"]
    d = shape["d"]
    kinds = {p["kind"] for p in parts}
    contact = None
    reactor = next((p for p in parts if p["kind"] == "reactor"), None)
    busbars = [p for p in parts if p["kind"] == "busbar"]
    bolts = "bolts" in kinds
    if reactor:
        rw, rd, rh = bw * 0.66, 40, 52
        lift = 9 if "rubber" in kinds else 0
        rx, ry = cx - rw / 2, -d / 2 - rd / 2 + 6
        if lift:
            for fx in (rx + 4, rx + rw - 4):
                for fy in (ry + 4, ry + rd - 4):
                    placed.append({"kind": "rubber", "name": "방진 고무", "x": fx, "y": fy, "z": base, "r": 4, "h": lift})
        placed.append({"kind": "reactor", "name": reactor["name"], "x": rx, "y": ry, "z": base + lift,
                       "w": rw, "d": rd, "h": rh, "active": reactor is target})
        if reactor is target:
            # 앞 왼쪽 다리 위의 너트(와셔·스프링 와셔·너트 조립 자리)
            nut = (rx + 4, ry + rd - 2, base + lift + 6)
            if bolts:
                placed.append({"kind": "nut", "name": "볼트·너트·와셔", "x": nut[0], "y": nut[1], "z": nut[2], "r": 2.5, "h": 3})
            contact = (nut[0], nut[1], nut[2] + (3 if bolts else 0))
        top = base + lift + rh
        main = [b for b in busbars if b is target] or busbars[:1]
        others = [b for b in busbars if b not in main]
        front = ry + rd - 4  # 리액터 단자 앞에 세운 부스바의 앞면
        for b in main:
            n = count_of(step, b["name"]) or 1
            for i in range(n):
                bx = rx + rw * (i + .5) / n - 5
                placed.append({"kind": "busbar", "name": b["name"], "x": bx, "y": front - 4, "z": top,
                               "w": 10, "d": 4, "h": 20, "active": b is target})
                if b is target and i == 0:
                    contact = (bx + 5, front, top + 5)  # 아래 볼트 자리(앞면)
                    if bolts:
                        placed.append({"kind": "bolt_face", "name": "볼트·너트·와셔", "x": bx + 5, "y": front, "z": top + 5, "r": 2.5})
        for b in others:  # 이어지는 부스바: 세운 부스바 위쪽 앞을 가로지른다
            placed.append({"kind": "busbar", "name": b["name"], "x": rx + 2, "y": front, "z": top + 15,
                           "w": rw - 4, "d": 6, "h": 5, "active": False})
    elif busbars:
        b = target if target in busbars else busbars[0]
        insulators = [p for p in parts if p["kind"] == "insulator"]
        ix, iy = cx, -d / 2
        lift = 0
        if insulators:
            placed.append({"kind": "insulator", "name": insulators[0]["name"], "x": ix, "y": iy, "z": base + 4,
                           "r": 7, "h": 20, "active": insulators[0] is target})
            lift = 24
        z = base + 9 + lift
        placed.append({"kind": "busbar", "name": b["name"], "x": ix - 6, "y": iy - 7, "z": z - 5,
                       "w": 48, "d": 14, "h": 5, "active": b is target})
        if bolts:
            placed.append({"kind": "nut", "name": "볼트·너트·와셔", "x": ix, "y": iy, "z": z, "r": 3, "h": 3})
        contact = (ix, iy, z + (3 if bolts else 0))  # 애자 위 볼트 자리
    boxes = [p for p in parts if p["kind"] in ("fuse", "pebb", "ats", "cb")]
    for i, p in enumerate(boxes):
        placed.append({"kind": "box", "name": p["name"], "x": bay["x0"] + 6 + i * 24, "y": -d + 10, "z": base,
                       "w": 20, "d": 22, "h": 30, "active": p is target})
        if p is target:
            contact = (bay["x0"] + 16 + i * 24, -d + 32, base + 20)
    return placed, contact


# ---------------------------------------------------------------- 작업자 자리와 자세

def pose_for(z):
    return "reach_up" if z >= 150 else "kneel" if z < 70 else "reach"


def shoulder_screen(stand, pose):
    fx, fy = iso.iso(stand[0], stand[1], 0)
    return fx + SHOULDER_SCREEN, fy - SHOULDER[pose]


def arm_of(stand, pose, contact, tool):
    """어깨, 손(쥔 자리), 공구 각도(도). 공구 끝(또는 손)이 작업 부위에 닿게 손 자리를 정한다."""
    sx, sy = shoulder_screen(stand, pose)
    tx, ty = iso.iso(*contact)
    angle = math.atan2(ty - sy, tx - sx)
    length, offset = TOOL.get(tool, (0, 0))
    hx = tx - length * math.cos(angle) + offset * math.sin(angle)
    hy = ty - length * math.sin(angle) - offset * math.cos(angle)
    return (sx, sy), (hx, hy), math.degrees(angle)


def reaches(stand, pose, contact, tool):
    (sx, sy), (hx, hy), _ = arm_of(stand, pose, contact, tool)
    screen = math.hypot(hx - sx, hy - sy)
    world = math.dist((stand[0], stand[1], SHOULDER[pose]), contact)
    return 24 <= screen <= 2 * LINK and world <= ARM + TOOL.get(tool, (0, 0))[0]


def _segment_distance(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _rect_distance(p, x0, y0, x1, y1):
    dx = max(x0 - p[0], 0, p[0] - x1)
    dy = max(y0 - p[1], 0, p[1] - y1)
    return math.hypot(dx, dy)


def blocked(stand, pose, shape, doors, bench):
    """설 수 없는 까닭(없으면 빈 글)."""
    r = FOOT[pose]
    if _rect_distance(stand, 0, -shape["d"], shape["w"], 0) < r:
        return "함체와 겹쳐요"
    for a, b in doors:
        if _segment_distance(stand, a, b) < r + 3:
            return "열린 문과 겹쳐요"
    if _rect_distance(stand, bench["x"], bench["y"], bench["x"] + bench["w"], bench["y"] + bench["d"]) < r:
        return "작업대와 겹쳐요"
    x0, y0, x1, y1 = plate_of(shape)
    if not (x0 + r <= stand[0] <= x1 - r and y0 + r <= stand[1] <= y1 - r):
        return "바닥 밖이에요"
    return ""


def visible(stand, contact):
    """작업 부위가 몸 오른쪽으로 CLEAR 이상 떨어져 보이는지(작업자는 화면 오른쪽 위를 본다)."""
    return iso.iso(*contact)[0] - iso.iso(stand[0], stand[1], 0)[0] >= CLEAR


def choose_stand(shape, contact, tool, doors, bench):
    """작업 위치에서 설 자리를 계산한다. 자세는 높이로 고르고, 팔이 닿지 않으면 팔을 늘이지 않고
    자세나 자리를 바꾼다. 그래도 안 되면 None."""
    first = pose_for(contact[2])
    poses = [first] + [p for p in ("reach", "reach_up", "kneel") if p != first]
    for pose in poses:
        for gap in (30, 36, 42, 50, 58, 66):
            for side in (0, 10, 20, 30, 40, -10, -20):
                stand = (round(contact[0] - side, 1), gap)
                if not blocked(stand, pose, shape, doors, bench) and visible(stand, contact) \
                        and reaches(stand, pose, contact, tool):
                    return stand, pose
    return None


# ---------------------------------------------------------------- 계획

LOCATION_FIELDS = (("view", "함체"), ("bay", "칸"), ("slot", "높이"), ("u", "가로 자리"))
BAY_FIELDS = (("door", "문 경첩 쪽"), ("door_angle", "문 여는 각도"), ("shelves", "선반 높이"))


def value_checks(view_id, view, location):
    """설정 값마다 확인됐는지. 값이 confirmed_fields(주인이 확인한 값)에 있으면 확인됨, 아니면 미확인.
    (이름, 값, 확인됨) 목록. 위치가 없으면 빈 목록."""
    if not location:
        return []
    done = set(location.get("confirmed_fields", ())) | ({k for k, _ in LOCATION_FIELDS} if location.get("confirmed") else set())
    out = [(label, location[key], key in done) for key, label in LOCATION_FIELDS if key in location]
    bay = next((b for b in view["bays"] if b["id"] == location["bay"]), {})
    bay_done = set(bay.get("confirmed_fields", ())) | ({k for k, _ in BAY_FIELDS} if view.get("confirmed") else set())
    out += [(label, bay[key], key in bay_done) for key, label in BAY_FIELDS if key in bay]
    return out


def location_key(plan):
    """'같은 작업 위치' 비교 키: 함체·칸·높이(slot)·가로 자리(u). 위치를 모르면 None."""
    loc = plan and plan.get("location")
    return (plan["view"], loc["bay"], loc["slot"], loc["u"]) if loc else None


def stand_reason(plan, stand):
    """그 자리에 설 수 없는 까닭(설 수 있으면 빈 글). 바닥판·함체·열린 문·작업대만 본다."""
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in stand):
        return "바닥 밖이에요"
    return blocked(stand, plan["pose"], plan["shape"], plan["doors"], plan["bench"])


def with_stand(plan, stand):
    """작업자 자리를 바꾼 계획(자세는 작업 부위 높이로, 닿는지는 다시 계산). 닿지 않으면 팔을 늘이지 않고 접촉도 없다."""
    q = dict(plan, stand=(round(float(stand[0]), 1), round(float(stand[1]), 1)), notes=list(plan["notes"]),
             reasons=list(plan["reasons"]), moved=True)
    point = plan["work_point"]
    tool = plan["held"]["kind"] if plan["held"] else None
    if point:
        q["pose"] = pose_for(point[2])
        q["reach"] = reaches(q["stand"], q["pose"], point, tool)
    q["contact"] = point if point and q["reach"] else None
    q["reasons"].append(f"작업자 자리: 관리자가 직접 조정({q['stand'][0]}, {q['stand'][1]})")
    if point and not q["reach"]:
        q["notes"].append("손이 닿지 않아요(직접 조정한 자리). 팔을 늘이거나 닿는 모습은 그리지 않았어요.")
    return q


def plan(step, page="", config=None, stand_override=None):
    """장면 계획. 설비 설정이 없으면 None(부르는 쪽은 지금처럼 동작).
    stand_override: 관리자가 저장한 바닥 자리 (x, y). 설 수 없는 자리면 쓰지 않고 자동 자리로 만들며 메모를 남긴다."""
    config = config if config is not None else load_config(manual_number(page))
    if not config:
        return None
    notes, reasons = [], []
    parts, tools, unknown = things(step, page)
    for name in unknown:
        notes.append(f"못 알아본 물건: {name}")
    for thing in parts + tools:
        if not thing["drawn"]:
            notes.append(f"그림이 없는 물건: {thing['name']}(그리지 않음)")
    target = target_of(step, parts)
    n = page_number(step.get("locator"))
    location = None
    if target and target["kind"] == "busbar":
        location = config["locations"].get(f"busbar:{target['name']}")
    location = location or config["locations"].get(f"page:{n}")
    view_id = location["view"] if location else next(iter(config["views"]))
    view = config["views"][view_id]
    shape = cabinet_shape(view)
    reasons.append(f"함체: 설비 설정({config['manual']} {view_id}, {view['source']})"
                   + ("" if view.get("confirmed") else " [미확인]"))
    checks = value_checks(view_id, view, location)
    if location:
        reasons.append(f"작업 위치: 설비 설정({location['source']})" + ("" if location.get("confirmed") else " [미확인]"))
        reasons.append("설정 값: " + ", ".join(f"{label} {value} {'확인됨' if done else '미확인'}" for label, value, done in checks))
        for value in location.get("checked", {}).values():
            reasons.append(f"작업 위치: {value}")
        bay = next((b for b in view["bays"] if b["id"] == location["bay"]), {})
        for value in bay.get("checked", {}).values():
            reasons.append(f"함체: {value}")
        for value in (bay.get("screen_adjust"), location.get("screen_adjust")):
            if value:
                reasons.append(f"설비 설정의 화면용 조정: {value}")
    else:
        notes.append(f"{n}쪽 작업 위치가 설비 설정에 없어요. 함체 앞 가운데에 세우고 작업 부위는 표시하지 않았어요.")
    if not target:
        notes.append("작업하는 부품을 정하지 못했어요.")
    elif not target["drawn"]:
        notes.append(f"작업 대상 {target['name']}은 그림이 없어 작업 부위를 표시하지 않았어요(다른 부품을 대신 가리키지 않음).")
    placed, contact = layout(step, parts, target, location, shape)
    if location and target and target["drawn"] and contact is None:
        notes.append(f"{target['name']}의 작업 부위 자리를 정하지 못했어요.")
    held = next((t for t in tools if t["drawn"]), None)
    doors = [d for d in (door_of(b) for b in shape["bays"]) if d]
    bench = bench_of(shape)
    stand, pose, reach = (shape["w"] / 2, 60), "reach", False
    if contact:
        found = choose_stand(shape, contact, held["kind"] if held else None, doors, bench)
        if found:
            (stand, pose), reach = found, True
        else:
            notes.append("손이 작업 부위에 닿는 자리를 찾지 못했어요. 접촉은 표시하지 않았어요.")
    if contact and reach:
        reasons.append(f"자세: 작업 부위 높이 {contact[2]:.0f} → {pose}")
    result = {
        "no": step.get("no"), "page": n, "process_name": process_name(page),
        "view": view_id, "shape": shape, "doors": doors, "bench": bench, "plate": plate_of(shape),
        "location": location, "target": target, "parts": parts, "tools": tools, "placed": placed,
        "held": held, "on_bench": [t for t in tools if t["drawn"] and t is not held],
        "bolts": next((p for p in parts if p["kind"] == "bolts"), None),
        "contact": contact if reach else None, "work_point": contact,
        "stand": stand, "pose": pose, "reach": reach, "notes": notes, "reasons": reasons,
        "auto_stand": stand, "moved": False, "checks": checks, "config": config["manual"],
    }
    if stand_override is not None:
        why = stand_reason(result, stand_override)
        if why:
            notes.append(f"저장한 자리({stand_override[0]}, {stand_override[1]})는 지금 설정에서 설 수 없어요({why}). 자동 자리로 만들었어요.")
        else:
            result = with_stand(result, stand_override)
    return result
