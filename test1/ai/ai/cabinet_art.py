"""열린 함체 장면 그림(scene_plan의 계획을 그린다). iso.py의 기존 함수 방식(세계 좌표 → iso, SVG 조각)을 따른다.

- 함체: 받침, 틀, 뒤판, 칸막이, 선반, 닫힌 칸 앞판, 바깥으로 열린 문. 크기는 화면용 비율이다(scene_plan.CABINET_HEIGHT).
- 부품: 부스바, 애자, 리액터, 방진 고무, 볼트 묶음. FUSE·PEBB·ATS·CB는 단순한 상자.
- 공구: 전동 드릴, 토크렌치(손에 든 그림, 작업대 위 그림).
- 주황은 지금 작업하는 부품 하나에만 쓴다. 그림 안에 글자를 넣지 않는다.
- 배경(설비)과 작업자를 따로 만든다(equipment_svg, worker_svg). 작업자는 함체 앞(y>0)에 서므로 설비 위에 겹친다.
"""
import math

from ai import iso
from ai import scene_plan as sp

ART_SIZE = (1050, 672)  # 그림 자리(픽셀). process_preview와 같은 자리
ART_AT = (120, 180)
CARD_AT = (1260, 520)
CARD_SIZE = (540, 336)  # 확대 카드 안 그림(픽셀)
ZOOM = 2.5  # 확대 카드 배율(본 그림 배율의 배수). 늘리지 않고 이 배율로 다시 그린다
# 함체 그림 배율(주인 결정 2026-12-31 '다'): 함체 장면이 그려지는 편은 모든 장면의 작업자 키를 177 x 1.7 = 약 301px로 맞춘다
# (지금 방식 장면은 iso_video.Plan이 같은 키로 줄인다). PDF 없는 예전 흐름의 배율 상한(iso_video.SCALE_MAX)과 같은 값이다.
CABINET_SCALE = 1.7
CLIP = (40, 160, 1240, 915)  # 영상에서 함체 그림을 그리는 화면 칸(cabinet_video.ART_CLIP과 같다)
TOP_GAP = 34  # 함체 꼭대기를 그림 칸 위 끝에서 이만큼 아래에 둔다(px, 가장자리 흐림 20px 안쪽)
FRAME = 4  # 틀 두께


def _tone(active, normal):
    return "orange" if active else normal


def _quad(points, fill, stroke=None):
    s = f' stroke="{stroke}" stroke-width="1"' if stroke else ""
    return f'<polygon points="{iso.pts(*points)}" fill="{fill}"{s}/>'


# ---------------------------------------------------------------- 함체

def cabinet_back(shape):
    """함체 중 부품보다 먼저 그리는 것: 받침, 뒤판, 왼쪽 옆판, 칸막이, 선반."""
    w, h, d = shape["w"], shape["h"], shape["d"]
    t = FRAME
    out = [iso.box(0, -d, 0, w, d, 10, "dark"),            # 받침
           iso.box(0, -d, 10, w, t, h - 10, "light"),         # 뒤판(안쪽 면이 보인다)
           iso.box(0, -d, 10, t, d, h - 10, "light")]         # 왼쪽 옆판
    for bay in shape["bays"]:
        if bay["x0"] > 0:
            out.append(iso.box(bay["x0"] - t / 2, -d, 10, t, d, h - 10, "light"))
        if bay.get("open"):
            out.append(iso.box(bay["x0"] + t / 2, -d + t, 10, bay["x1"] - bay["x0"] - t, d - t, 3, "metal"))  # 바닥
    return "".join(out)


def shelves(shape, bay, below=None, above=None):
    out = []
    for z in bay["shelves"]:
        if z <= 12 or (below is not None and z >= below) or (above is not None and z < above):
            continue
        out.append(iso.box(bay["x0"] + FRAME / 2, -shape["d"] + FRAME, z - 4, bay["x1"] - bay["x0"] - FRAME, shape["d"] - FRAME, 4, "metal"))
    return "".join(out)


def cabinet_front(shape):
    """부품 뒤에 그리는 것: 지붕, 오른쪽 옆판, 닫힌 칸 앞판, 열린 칸 앞 틀, 열린 문."""
    w, h, d = shape["w"], shape["h"], shape["d"]
    t = FRAME
    out = [iso.box(0, -d, h - 6, w, d, 6, "light"), iso.box(w - t, -d, 10, t, d, h - 16, "light")]
    for bay in shape["bays"]:
        x0, x1 = bay["x0"], bay["x1"]
        if not bay.get("open"):
            out.append(iso.box(x0, -3, 10, x1 - x0, 3, h - 16, "white"))
            # 닫힌 칸 앞판: 칸마다 따로 보이게 안쪽 테두리와 칸 사이 홈
            bw, ph = x1 - x0, h - 16 - 10
            panel = (f'<rect x="6" y="8" width="{bw - 12:.1f}" height="{ph - 16:.1f}" rx="2" fill="none" '
                     f'stroke="{iso.TONES["light"][2]}" stroke-width="1.6"/>'
                     f'<rect x="0" y="0" width="1.6" height="{ph:.1f}" fill="{iso.TONES["metal"][1]}"/>'
                     f'<rect x="{bw - 1.6:.1f}" y="0" width="1.6" height="{ph:.1f}" fill="{iso.TONES["metal"][1]}"/>')
            out.append(iso.on_face("left", x0, 0, h - 16, panel))
            handle = '<rect x="0" y="0" width="4" height="26" rx="2" fill="#80868F"/>'
            out.append(iso.on_face("left", x1 - 12, 0, h * 0.58, handle))
            continue
        out.append(iso.box(x0, -t, h - 16, x1 - x0, t, 10, "light"))   # 위 틀
        out.append(iso.box(x0, -t, 10, t, t, h - 16, "light"))          # 왼쪽 기둥
        out.append(iso.box(x1 - t, -t, 10, t, t, h - 16, "light"))      # 오른쪽 기둥
    return "".join(out)


def doors(shape, plan_doors):
    """바깥으로 열린 문(바닥 선분 a→b, 높이는 함체 몸통). 안쪽 면과 손잡이."""
    out = []
    h = shape["h"]
    for (ax, ay), (bx, by) in plan_doors:
        lo, hi = 12, h - 8
        top, face, edge = iso.TONES["white"]
        out.append(_quad([(ax, ay, lo), (bx, by, lo), (bx, by, hi), (ax, ay, hi)], face))
        # 바깥 가장자리: 배경과 구별되게 진한 선과 문 두께
        ex, ey = iso.iso(bx, by, lo)
        tx, ty = iso.iso(bx, by, hi)
        out.append(f'<path d="M{ex:.1f} {ey:.1f}L{tx:.1f} {ty:.1f}" stroke="{iso.TONES["metal"][2]}" stroke-width="4"/>')
        out.append(f'<polygon points="{iso.pts((ax, ay, lo), (bx, by, lo), (bx, by, hi), (ax, ay, hi))}" fill="none" '
                   f'stroke="{iso.TONES["metal"][1]}" stroke-width="1.6" stroke-linejoin="round"/>')
        # 안쪽 보강 틀(문 안쪽 면)
        k = .12
        px, py = ax + (bx - ax) * k, ay + (by - ay) * k
        qx, qy = ax + (bx - ax) * (1 - k), ay + (by - ay) * (1 - k)
        out.append(_quad([(px, py, lo + 14), (qx, qy, lo + 14), (qx, qy, hi - 14), (px, py, hi - 14)], iso.TONES["light"][1]))
        mx, my = ax + (bx - ax) * .88, ay + (by - ay) * .88
        hx, hy = iso.iso(mx, my, h * 0.55)
        out.append(f'<rect x="{hx - 2:.1f}" y="{hy - 13:.1f}" width="4" height="26" rx="2" fill="#80868F"/>')
    return "".join(out)


# ---------------------------------------------------------------- 부품

def reactor(p):
    """리액터: 받침틀, 코일 셋(세로 기둥), 위 멍에. 지금 작업하는 부품이면 코일을 주황으로."""
    x, y, z, w, d, h = p["x"], p["y"], p["z"], p["w"], p["d"], p["h"]
    coil = _tone(p.get("active"), "metal")
    out = [iso.box(x, y, z, w, d, 6, "dark")]
    cw = w / 3 - 3
    for i in range(3):
        out.append(iso.box(x + 1.5 + i * (cw + 3), y + 4, z + 6, cw, d - 8, h - 14, coil))
    out.append(iso.box(x, y + 6, z + h - 8, w, d - 12, 8, "dark"))
    for i in range(3):  # 단자
        cx = x + 1.5 + i * (cw + 3) + cw / 2 - 3
        out.append(iso.box(cx, y + d - 16, z + h, 6, 4, 4, "metal"))
    return "".join(out)


def rubber(p):
    return iso.cylinder(p["x"], p["y"], p["z"], p["r"], p["h"], "dark")


def busbar(p):
    return iso.box(p["x"], p["y"], p["z"], p["w"], p["d"], p["h"], _tone(p.get("active"), "metal"))


def insulator(p):
    """애자: 갓이 셋 있는 원기둥."""
    x, y, z, r, h = p["x"], p["y"], p["z"], p["r"], p["h"]
    tone = _tone(p.get("active"), "light")
    out = [iso.cylinder(x, y, z, r * .7, h, tone)]
    for k in (.2, .5, .8):
        out.append(iso.cylinder(x, y, z + h * k, r, 2.5, tone))
    out.append(iso.cylinder(x, y, z + h - 3, r * .8, 3, "metal"))
    return "".join(out)


def component(p):
    """FUSE·PEBB·ATS·CB: 단순한 상자."""
    return iso.box(p["x"], p["y"], p["z"], p["w"], p["d"], p["h"], _tone(p.get("active"), "white"))


def nut(p):
    """위를 향한 너트(작은 육각 머리)."""
    return iso.cylinder(p["x"], p["y"], p["z"], p["r"], p["h"], "metal")


def bolt_face(p):
    """앞면(y=상수)에 박힌 볼트 머리."""
    r = p["r"]
    inner = (f'<circle cx="{r}" cy="{r}" r="{r}" fill="{iso.TONES["metal"][2]}"/>'
             f'<circle cx="{r * .8}" cy="{r * .8}" r="{r * .55}" fill="{iso.TONES["metal"][0]}"/>')
    return iso.on_face("left", p["x"] - r, p["y"], p["z"] + r, inner)


DRAW = {"nut": nut, "bolt_face": bolt_face, "reactor": reactor, "rubber": rubber, "busbar": busbar, "insulator": insulator, "box": component}


def parts_svg(placed):
    # 아래(낮은 z) → 위, 뒤(작은 x+y) → 앞 순서로 그린다
    # 볼트 머리와 너트는 붙은 부품 위에 그린다
    order = sorted(placed, key=lambda p: (p["kind"] in ("nut", "bolt_face"), p["z"], p["x"] + p["y"]))
    return "".join(DRAW[p["kind"]](p) for p in order)


# ---------------------------------------------------------------- 공구

def torque_wrench_2d(length=44):
    """옆에서 본 토크렌치: 손잡이(0 근처)에서 머리(length)까지. 끝(length, 0)이 소켓."""
    return (f'<rect x="-16" y="-3.5" width="{length + 8}" height="7" rx="3.5" fill="#91A6B8" stroke="#415769" stroke-width="1"/>'
            '<rect x="-16" y="-4.5" width="18" height="9" rx="4" fill="#2E3238"/>'
            f'<circle cx="{length - 8}" cy="0" r="6" fill="#80868F" stroke="#415769" stroke-width="1"/>'
            f'<rect x="{length - 6}" y="-3" width="6" height="6" fill="#6A7079"/>')


def drill_2d():
    """옆에서 본 전동 드릴: 쥔 손이 (0,0)인 손잡이, 몸통 축은 y=-10, 비트 끝이 (30,-10)."""
    return ('<rect x="-5" y="-6" width="10" height="20" rx="3" fill="#2E3238"/>'
            '<rect x="-9" y="13" width="18" height="7" rx="2" fill="#4A4F57"/>'
            '<rect x="-14" y="-17" width="30" height="14" rx="5" fill="#F8CD3A"/>'
            '<rect x="-14" y="-17" width="30" height="5" rx="2.5" fill="#FFE07A"/>'
            '<rect x="16" y="-14" width="6" height="8" rx="1.5" fill="#4A4F57"/>'
            '<rect x="22" y="-11" width="8" height="2" fill="#9AA0A8"/>')


HELD = {"torque_wrench": torque_wrench_2d, "drill": drill_2d}


def bench_tool(kind, x, y, z):
    """작업대 위에 눕힌 공구(윗면에 붙인 2D)."""
    if kind == "torque_wrench":
        inner = ('<rect x="0" y="0" width="50" height="6" rx="3" fill="#91A6B8" stroke="#415769" stroke-width="1"/>'
                 '<rect x="0" y="-1" width="16" height="8" rx="3" fill="#2E3238"/>'
                 '<circle cx="50" cy="3" r="6" fill="#80868F"/>')
    else:
        inner = ('<rect x="0" y="0" width="30" height="12" rx="4" fill="#F8CD3A"/>'
                 '<rect x="30" y="3" width="6" height="6" fill="#4A4F57"/><rect x="36" y="5" width="8" height="2" fill="#9AA0A8"/>'
                 '<rect x="8" y="12" width="9" height="16" rx="2" fill="#2E3238"/>')
    return iso.on_face("top", x, y, z, inner)


def bench_spots(b):
    """작업대 윗면의 자리(x0, y0, x1, y1): 볼트 상자는 뒤쪽 오른쪽, 토크렌치는 앞쪽 줄, 드릴은 왼쪽 뒤. 서로 겹치지 않는다."""
    x, y = b["x"], b["y"]
    # 볼트 상자 40x40(y 6~46)과 그 위 나사 머리(반지름 7.5)까지 포함
    return {"bolts": (x + b["w"] - 46, y + 2.5, x + b["w"] - 4.5, y + 47.5),
            "torque_wrench": (x + 6, y + 49, x + 62, y + 61),
            "drill": (x + 6, y + 6, x + 50, y + 34)}


def bench_svg(plan):
    b = plan["bench"]
    out = [iso.workbench(b["x"], b["y"], b["w"], b["d"], b["h"])]
    z = b["h"]
    spots = bench_spots(b)
    if plan["bolts"]:
        tx, ty = spots["bolts"][0], spots["bolts"][1] + 3.5
        out.append(iso.box(tx, ty, z, 40, 40, 5, "light"))
        out.append(iso.screws(tx, ty, z + 3, "metal", 4))
    for tool in plan["on_bench"]:
        x, y, _, _ = spots[tool["kind"]]
        out.append(bench_tool(tool["kind"], x, y + (3 if tool["kind"] == "torque_wrench" else 0), z))
    return "".join(out)


# ---------------------------------------------------------------- 작업자

def kneeling_worker(x, y):
    """무릎 굽힌 작업자(iso.worker와 같은 색·모양, 오른쪽을 본다). 앞 팔은 따로 그린다."""
    fx, fy = iso.iso(x, y, 0)
    navy, mid, dark = iso.TONES["navy"]
    skin, skin_dark = "#F1C7A3", "#DDA985"
    drop = sp.SHOULDER["reach"] - sp.SHOULDER["kneel"]
    body = [
        '<ellipse cx="0" cy="0" rx="32" ry="12" fill="rgba(0,0,0,0.18)"/>',
        # 뒤쪽 다리: 무릎을 바닥에 대고 정강이를 뒤로 눕힌다
        f'<path d="M4 -40L10 -6L34 -4" fill="none" stroke="{dark}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>',
        '<rect x="30" y="-10" width="14" height="8" rx="3" fill="#24272C"/>',
        # 앞쪽 다리: 허벅지를 앞으로, 정강이를 세운다
        f'<path d="M-6 -40L-30 -44L-30 -6" fill="none" stroke="{mid}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>',
        '<rect x="-40" y="-8" width="17" height="8" rx="3" fill="#2B2E33"/>',
        f'<g transform="translate(0,{drop})">',
        f'<rect x="10" y="-138" width="10" height="44" rx="5" fill="{dark}"/>',
        f'<rect x="-17" y="-142" width="34" height="62" rx="7" fill="{mid}"/>',
        f'<rect x="3" y="-142" width="14" height="62" rx="6" fill="{dark}"/>',
        f'<rect x="-17" y="-92" width="34" height="5" fill="{dark}"/>',
        f'<rect x="-11" y="-132" width="10" height="9" rx="2" fill="{navy}"/>',
        f'<rect x="-5" y="-150" width="9" height="10" fill="{skin_dark}"/>',
        '<g transform="rotate(-14 0 -158)">',
        f'<circle cx="-1" cy="-160" r="12" fill="{skin}"/>',
        f'<path d="M9,-164 A12,12 0 0 1 4,-150 L2,-160 Z" fill="{skin_dark}"/>',
        '<path d="M-14,-163 A14,13 0 0 1 13,-163 Z" fill="#F8CD3A"/>',
        '<path d="M3,-175 A14,13 0 0 1 13,-163 L3,-163 Z" fill="#E3B414"/>',
        '<rect x="-19" y="-165" width="34" height="4.5" rx="2" fill="#E3B414"/>',
        '</g></g>',
    ]
    return f'<g transform="translate({fx:.1f},{fy:.1f}) scale(-1,1)">{"".join(body)}</g>'


def arm_svg(shoulder, hand, angle, tool):
    """두 마디 팔(늘이지 않는다), 쥔 공구, 손. 팔꿈치는 어깨-손 선 아래로 굽힌다."""
    sx, sy = shoulder
    hx, hy = hand
    dx, dy = hx - sx, hy - sy
    d = math.hypot(dx, dy) or 1
    h = math.sqrt(max(0, sp.LINK ** 2 - d * d / 4))
    ex, ey = sx + dx / 2 - dy * h / d, sy + dy / 2 + dx * h / d
    if ey < min(sy, hy):  # 팔꿈치가 위로 꺾이지 않게 반대쪽으로
        ex, ey = sx + dx / 2 + dy * h / d, sy + dy / 2 - dx * h / d
    navy = iso.TONES["navy"][1]
    out = [f'<path d="M{sx:.1f} {sy:.1f}L{ex:.1f} {ey:.1f}L{hx:.1f} {hy:.1f}" fill="none" stroke="{navy}" '
           'stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>',
           f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4.5" fill="#364C74"/>']
    if tool in HELD:
        out.append(f'<g transform="translate({hx:.1f},{hy:.1f}) rotate({angle:.1f})">{HELD[tool]()}</g>')
    out.append(f'<g transform="translate({hx:.1f},{hy:.1f}) rotate({angle:.1f})">'
               '<ellipse rx="6.5" ry="5.5" fill="#DDA985"/>'
               '<rect x="-5" y="-5" width="10" height="9" rx="3" fill="#F1C7A3"/></g>')
    return "".join(out)


def worker_svg(plan):
    x, y = plan["stand"]
    pose = plan["pose"]
    tool = plan["held"]["kind"] if plan["held"] else None
    if pose == "kneel":
        body = kneeling_worker(x, y)
    else:
        body = iso.worker(x, y, "right", None, -14 if pose == "reach_up" else 4, articulated=True)
    contact = plan["contact"]
    if not contact:  # 닿지 않거나 위치를 모르면 팔을 내린 채 선다
        sx, sy = sp.shoulder_screen((x, y), pose)
        return body + arm_svg((sx, sy), (sx + 4, sy + 2 * sp.LINK - 4), 90, None)
    shoulder, hand, angle = sp.arm_of((x, y), pose, contact, tool)
    return body + arm_svg(shoulder, hand, angle, tool)


def equipment_svg(plan):
    shape = plan["shape"]
    x0, y0, x1, y1 = plan["plate"]
    out = [iso.box(x0, y0, -14, x1 - x0, y1 - y0, 14, "plate"), cabinet_back(shape)]
    open_bays = [b for b in shape["bays"] if b.get("open")]
    for bay in open_bays:
        inside = [p for p in plan["placed"] if bay["x0"] <= p["x"] < bay["x1"]]
        # 선반과 부품을 높이 차례로 쌓는다(위 선반이 아래 부품 위를 덮는다)
        levels = sorted(set(bay["shelves"]) | {p["z"] for p in inside})
        drawn = set()
        for z in levels:
            out.append(shelves(shape, bay, below=z + .5, above=z - .5))
            now = [p for p in inside if p["z"] == z]
            out.append(parts_svg(now))
            drawn |= {id(p) for p in now}
        out.append(parts_svg([p for p in inside if id(p) not in drawn]))
    out.append(cabinet_front(shape))
    out.append(doors(shape, plan["doors"]))
    out.append(bench_svg(plan))
    return "".join(out)


# ---------------------------------------------------------------- 화면 자리

def bounds(plan):
    shape, (x0, y0, x1, y1) = plan["shape"], plan["plate"]
    pts = [iso.iso(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (0, -14)]
    pts += [iso.iso(x, y, shape["h"]) for x in (0, shape["w"]) for y in (-shape["d"], 0)]
    for (ax, ay), (bx, by) in plan["doors"]:
        pts += [iso.iso(bx, by, shape["h"]), iso.iso(ax, ay, shape["h"])]
    fx, fy = iso.iso(*plan["stand"], 0)
    pts += [(fx - 45, fy - 185), (fx + 45, fy + 15)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def stage_bounds(plan):
    """작업자와 열린 문을 뺀 함체 자리(바닥판·함체·작업대)의 화면 경계. 카메라 칸은 이것으로만 정한다
    (작업자 자리나 여는 칸이 바뀌어도 같은 함체는 같은 화면이고, 위치 조정 그림과 영상이 같은 칸을 쓴다)."""
    shape, (x0, y0, x1, y1) = plan["shape"], plan["plate"]
    pts = [iso.iso(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (0, -14)]
    pts += [iso.iso(x, y, shape["h"]) for x in (0, shape["w"]) for y in (-shape["d"], 0)]
    b = plan["bench"]
    pts += [iso.iso(x, y, b["h"] + 30) for x in (b["x"], b["x"] + b["w"]) for y in (b["y"], b["y"] + b["d"])]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def camera_box(plan, scale=CABINET_SCALE):
    """함체 하나의 카메라 칸(viewBox, ART_SIZE 비율, 왼쪽 위가 ART_AT에 온다). 가로는 함체 자리 가운데가 그림 칸(CLIP)
    가운데에, 세로는 함체 꼭대기가 그림 칸 위 끝에서 TOP_GAP 아래에 온다. 바닥판 앞 끝은 그림 칸 아래로 잘릴 수 있다."""
    x0, y0, x1, _ = stage_bounds(plan)
    w, h = ART_SIZE
    left = (x0 + x1) / 2 - ((CLIP[0] + CLIP[2]) / 2 - ART_AT[0]) / scale
    top = y0 - (CLIP[1] + TOP_GAP - ART_AT[1]) / scale
    return (left, top, w / scale, h / scale)


def views(plans, pad=16):
    """한 편 안에서 같은 배율(CABINET_SCALE). 같은 함체(view)의 장면은 같은 viewBox(화면이 튀지 않게)."""
    boxes = {}
    for plan in plans:
        boxes.setdefault(plan["view"], camera_box(plan))
    return CABINET_SCALE, boxes


def focus_point(plan):
    """확대 카드 가운데: 작업 부위(공구 끝)와 쥔 손 사이, 작업 부위 쪽으로."""
    tx, ty = iso.iso(*plan["contact"])
    _, (hx, hy), _ = sp.arm_of(plan["stand"], plan["pose"], plan["contact"], plan["held"] and plan["held"]["kind"])
    return .75 * tx + .25 * hx, .75 * ty + .25 * hy


def zoom_box(plan, scale, factor=ZOOM):
    """확대 카드의 viewBox(본 그림 배율 x factor로 다시 그린다)."""
    cw, ch = CARD_SIZE
    fx, fy = focus_point(plan)
    w, h = cw / (scale * factor), ch / (scale * factor)
    return (fx - w / 2, fy - h / 2, w, h)


def still_frame(plan, step, box, scale, badge, caption, caution="", out_png=None):
    """1920x1080 정지 그림: 그림 자리(설비 + 작업자), 위 제목, 아래 자막, 오른쪽 주의·확대 카드."""
    from PIL import Image, ImageDraw
    w, h = ART_SIZE
    art = iso.stage_svg(equipment_svg(plan) + worker_svg(plan), box, w, h)
    title = str(step.get("title") or "").strip()
    text = iso.text_layer(badge, title, caption)
    text += ("<style>.h{height:120px;top:32px}.t,.n{overflow-wrap:anywhere;word-break:break-all}.t{font-size:"
             + ("20" if len(title) > 145 else "24" if len(title) > 60 else "36" if len(title) > 30 else "46")
             + "px}.n{max-width:620px;font-size:32px}.p{word-break:break-all;font-size:34px}</style>")
    cells = [art, text]
    if caution:
        cells.append(iso.text_layer("", "", None, caution) +
                     "<style>.w{background:#FFF2BD;top:192px;width:540px}.wt{word-break:break-all;line-height:1.25}</style>")
    zoom = zoom_box(plan, scale) if plan["contact"] else None
    images = iso.render_batch(cells[:1], w, h) + iso.render_batch(cells[1:], 1920, 1080, cols=1)
    image = Image.new("RGBA", (1920, 1080), iso.BACKGROUND)
    image.alpha_composite(images[0], ART_AT)
    if zoom:
        cw, ch = CARD_SIZE
        focus = iso.render_batch([iso.stage_svg(equipment_svg(plan) + worker_svg(plan), zoom, cw, ch)], cw, ch)[0]
        card = Image.new("RGBA", (cw + 12, ch + 12), "white")
        inner = Image.new("RGBA", (cw, ch), iso.BACKGROUND)
        inner.alpha_composite(focus)
        card.alpha_composite(inner, (6, 6))
        ImageDraw.Draw(card).rectangle((0, 0, cw + 11, ch + 11), outline="#F58026", width=5)
        image.alpha_composite(card, CARD_AT)
    for layer in images[1:]:
        image.alpha_composite(layer)
    if out_png:
        image.convert("RGB").save(out_png)
    return image
