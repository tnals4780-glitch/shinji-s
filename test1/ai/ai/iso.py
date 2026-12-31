"""아이소메트릭 교육 장면 (시험 단계: 정지 장면).

- 좌표: 세계 좌표 (x, y, z)를 iso()로 화면 좌표로 바꾼다. 모든 부품이 이 함수 하나만 쓰므로 각도가 같다.
  x는 화면 오른쪽 아래, y는 왼쪽 아래, z는 위로 간다. 단위는 대략 cm.
- 부품: 함수마다 SVG 조각(문자열)을 돌려준다. 바닥판·작업대·작업자·로봇 팔·컨베이어·제어반·설비 상자·공구·부품·경고 표시,
  송풍기 묶음(본체·앞 덮개·필터·전원 차단기와 잠금 표지·폐기함).
  write_parts()가 부품마다 따로 쓴 .svg 파일을 assets/iso/ 에 만든다.
- 글자: 그림에는 글자를 넣지 않는다. 단계 번호·제목·자막·주의는 HTML 글로 얹고 IBM Plex Sans KR(front-end/styles/fonts, OFL)을 쓴다.
- 렌더: 이미 깔린 Chrome/Edge 헤드리스로 HTML을 PNG로 찍는다. 인터넷을 쓰지 않는다(파일 URL만, 외부 주소 없음).
- 색: 밝은 회색 배경, 진회색 바닥판, 흰색·연회색 설비, 노랑 강조, 남색 작업복. 주황은 '지금 작업하는 부품'에만 쓴다.
"""

import html
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

COS = math.cos(math.radians(30))
SIN = 0.5

ROOT = Path(__file__).resolve().parents[2]
FONT_DIR = ROOT / "front-end" / "styles" / "fonts"
ASSET_DIR = Path(__file__).resolve().parent / "assets" / "iso"

BACKGROUND = "#ECEEF1"
INK = "#1F2430"

# 면 밝기: (윗면, 왼쪽 면, 오른쪽 면). 빛은 왼쪽 위에서 온다.
TONES = {
    "plate": ("#5E6167", "#4B4E54", "#3D4045"),
    "white": ("#FFFFFF", "#ECEEF1", "#D5D9DE"),
    "light": ("#E2E5E9", "#CDD1D6", "#B7BCC3"),
    "metal": ("#9AA0A8", "#80868F", "#6A7079"),
    "dark": ("#4A4F57", "#3A3F46", "#2E3238"),
    "yellow": ("#F8CD3A", "#E8B619", "#CC9C0C"),
    "orange": ("#FB9B3C", "#EE8020", "#CF6912"),
    "navy": ("#33497E", "#26375F", "#1C2948"),
    "screen": ("#3C4A5E", "#2F3B4D", "#26303F"),
}


def iso(x, y, z=0.0):
    return ((x - y) * COS, (x + y) * SIN - z)


def pts(*points):
    return " ".join(f"{px:.1f},{py:.1f}" for px, py in (iso(*p) for p in points))


def poly(points, fill):
    return f'<polygon points="{pts(*points)}" fill="{fill}"/>'


def box(x, y, z, w, d, h, tone="white"):
    """직육면체. 보이는 세 면(윗면, y+d 쪽 왼쪽 면, x+w 쪽 오른쪽 면)만 그린다."""
    top, left, right = TONES[tone] if isinstance(tone, str) else tone
    x1, y1, z1 = x + w, y + d, z + h
    return "".join([
        poly([(x, y1, z), (x1, y1, z), (x1, y1, z1), (x, y1, z1)], left),
        poly([(x1, y, z), (x1, y1, z), (x1, y1, z1), (x1, y, z1)], right),
        poly([(x, y, z1), (x1, y, z1), (x1, y1, z1), (x, y1, z1)], top),
    ])


def cylinder(cx, cy, z, r, h, tone="white"):
    """세운 원기둥. 옆면은 왼쪽 반을 밝게, 오른쪽 반을 어둡게 나눠 칠한다."""
    top, left, right = TONES[tone] if isinstance(tone, str) else tone
    rx, ry = r * math.sqrt(2) * COS, r * math.sqrt(2) * SIN
    bx, by = iso(cx, cy, z)
    tx, ty = iso(cx, cy, z + h)
    side = (f'<path d="M{bx - rx:.1f},{ty:.1f} L{bx - rx:.1f},{by:.1f} A{rx:.1f},{ry:.1f} 0 0 0 {bx + rx:.1f},{by:.1f} '
            f'L{bx + rx:.1f},{ty:.1f} Z" fill="{left}"/>')
    shade = (f'<path d="M{bx:.1f},{ty + ry:.1f} L{bx:.1f},{by + ry:.1f} A{rx:.1f},{ry:.1f} 0 0 0 {bx + rx:.1f},{by:.1f} '
             f'L{bx + rx:.1f},{ty:.1f} Z" fill="{right}"/>')
    cap = f'<ellipse cx="{tx:.1f}" cy="{ty:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="{top}"/>'
    return side + shade + cap


def ground_ellipse(cx, cy, r, fill="rgba(0,0,0,0.16)"):
    x, y = iso(cx, cy, 0)
    return f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="{r * math.sqrt(2) * COS:.1f}" ry="{r * math.sqrt(2) * SIN:.1f}" fill="{fill}"/>'


def on_face(face, x, y, z, inner):
    """2D SVG 조각(inner, 왼쪽 위가 0,0이고 아래로 y가 커짐)을 상자 면 위에 붙인다.
    face='right'면 x=상수인 면(왼쪽 끝이 큰 y), 'left'면 y=상수인 면(왼쪽 끝이 작은 x), 'top'이면 z=상수인 윗면.
    (x, y, z)는 그 면에서 조각의 왼쪽 위가 놓일 세계 좌표."""
    ex, ey = iso(x, y, z)
    matrix = {"right": (COS, -SIN, 0, 1), "left": (COS, SIN, 0, 1), "top": (COS, SIN, -COS, SIN)}[face]
    a, b, c, d = matrix
    return f'<g transform="matrix({a:.4f},{b:.4f},{c:.4f},{d:.4f},{ex:.1f},{ey:.1f})">{inner}</g>'


# ---------------------------------------------------------------- 부품

def plate(w, d, h=14):
    """진회색 바닥판. 원점이 바닥판 윗면 뒤쪽 모서리."""
    return box(0, 0, -h, w, d, h, "plate")


def warning_sign(size=60):
    """노란 경고 표시(삼각형 + 느낌표 도형). 글자가 아니라 도형이다. 2D, 왼쪽 위 0,0."""
    s = size
    return (f'<polygon points="{s / 2:.1f},0 {s:.1f},{s * 0.88:.1f} 0,{s * 0.88:.1f}" fill="#F6C21C"/>'
            f'<polygon points="{s / 2:.1f},{s * 0.14:.1f} {s * 0.88:.1f},{s * 0.8:.1f} {s * 0.12:.1f},{s * 0.8:.1f}" '
            f'fill="none" stroke="#1F2430" stroke-width="{s * 0.05:.1f}" stroke-linejoin="round"/>'
            f'<rect x="{s * 0.46:.1f}" y="{s * 0.33:.1f}" width="{s * 0.08:.1f}" height="{s * 0.26:.1f}" rx="{s * 0.03:.1f}" fill="#1F2430"/>'
            f'<circle cx="{s / 2:.1f}" cy="{s * 0.68:.1f}" r="{s * 0.045:.1f}" fill="#1F2430"/>')


def workbench(x, y, w=150, d=80, h=85, tone="light"):
    """기본 작업대: 상판 + 다리 넷 + 아래 선반. 맞는 그림이 없을 때 쓴다."""
    leg = 7
    out = []
    for lx, ly in ((x, y), (x + w - leg, y), (x, y + d - leg), (x + w - leg, y + d - leg)):
        out.append(box(lx, ly, 0, leg, leg, h - 6, "metal"))
    out.insert(2, box(x + 4, y + 4, 18, w - 8, d - 8, 5, "light"))  # 아래 선반(뒤 다리 다음, 앞 다리 앞)
    out.append(box(x - 4, y - 4, h - 6, w + 8, d + 8, 6, tone))
    return "".join(out)


def cabinet(x, y, w=150, d=120, h=210, sign_face="right"):
    """흰 설비 상자: 몸통, 노란 아래띠, 앞면 창, 옆면 경고 표시."""
    out = [box(x, y, 0, w, d, 14, "yellow"), box(x, y, 14, w, d, h - 14, "white"),
           box(x + 10, y + 10, h, w - 20, d - 20, 10, "light")]
    window = (f'<rect x="0" y="0" width="{w * 0.62:.1f}" height="{h * 0.3:.1f}" rx="4" fill="#C9D3DE"/>'
              f'<rect x="6" y="6" width="{w * 0.62 - 12:.1f}" height="{h * 0.3 - 12:.1f}" rx="2" fill="#AEBCCB"/>')
    out.append(on_face("left", x + w * 0.19, y + d, h * 0.82, window))
    vent = "".join(f'<rect x="0" y="{i * 9}" width="{d * 0.45:.1f}" height="4" rx="2" fill="#C3C8CF"/>' for i in range(4))
    out.append(on_face("left", x + w * 0.19, y + d, h * 0.36, vent))
    sign = warning_sign(46)
    if sign_face == "right":
        out.append(on_face("right", x + w, y + d * 0.5 + 23, h * 0.72, sign))
    else:
        out.append(on_face("left", x + w * 0.7, y + d, h * 0.42, sign))
    return "".join(out)


def control_panel(x, y, w=40, d=50, h=125, tone="white"):
    """제어반 기둥: 노란 받침, 흰 몸통, 왼쪽 면에 화면·버튼·비상정지 버튼. 지금 작업하는 곳이면 몸통을 주황(tone)으로."""
    out = [box(x - 4, y - 4, 0, w + 8, d + 8, 8, "dark"), box(x, y, 8, w, d, h - 8, tone)]
    face = (f'<rect x="0" y="0" width="{w * 0.8:.1f}" height="28" rx="3" fill="{TONES["screen"][0]}"/>'
            f'<rect x="4" y="4" width="{w * 0.8 - 8:.1f}" height="8" rx="2" fill="#6F8FB8"/>'
            f'<circle cx="7" cy="40" r="4" fill="#9AA0A8"/><circle cx="19" cy="40" r="4" fill="#9AA0A8"/>'
            f'<circle cx="{w * 0.4:.1f}" cy="62" r="11" fill="#F6C21C"/>'
            f'<circle cx="{w * 0.4:.1f}" cy="62" r="7" fill="#D93B30"/>')
    out.append(on_face("left", x + w * 0.1, y + d, h - 12, face))
    return "".join(out)


def conveyor(x, y, length=300, width=70, h=78, offset=0.0, items=()):
    """컨베이어: 다리, 옆 레일, 벨트, 끝 롤러. offset은 벨트 무늬를 x 방향으로 민 양(움직임용).
    items는 벨트 위 부품 [(벨트 시작에서 거리, tone)]."""
    out = []
    for lx in (x + 12, x + length - 22):
        for ly in (y + 4, y + width - 14):
            out.append(box(lx, ly, 0, 10, 10, h - 14, "metal"))
    out.append(box(x, y, h - 16, length, width, 12, "light"))       # 몸통
    out.append(box(x, y + 6, h - 4, length, width - 12, 2, "dark"))  # 벨트
    gap = 26
    for i in range(int(length / gap) + 2):
        sx = x + (i * gap + offset) % (length + gap) - gap / 2
        if x + 4 < sx < x + length - 4:
            out.append(poly([(sx, y + 8, h - 2), (sx + 3, y + 8, h - 2), (sx + 3, y + width - 8, h - 2), (sx, y + width - 8, h - 2)],
                            "#575C64"))
    out.append(box(x, y, h - 4, length, 6, 6, "light"))             # 뒤 레일
    for dist, tone in items:
        out.append(part_block(x + dist, y + width / 2 - 14, h - 2, tone))
    out.append(box(x, y + width - 6, h - 4, length, 6, 6, "light"))  # 앞 레일
    return "".join(out)


def part_block(x, y, z, tone="yellow", size=28):
    """부품 하나(작은 상자 + 윗면 구멍)."""
    hx, hy = iso(x + size / 2, y + size / 2, z + size * 0.6)
    return (box(x, y, z, size, size, size * 0.6, tone)
            + f'<ellipse cx="{hx:.1f}" cy="{hy:.1f}" rx="{size * 0.22:.1f}" ry="{size * 0.13:.1f}" fill="rgba(0,0,0,0.22)"/>')


def _capsule(p, q, width, tone):
    top, mid, dark = TONES[tone]
    (ax, ay), (bx, by) = iso(*p), iso(*q)
    nx, ny = by - ay, -(bx - ax)
    n = math.hypot(nx, ny) or 1
    ox, oy = -abs(nx / n) * width * 0.18, -abs(ny / n) * width * 0.18
    return (f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="{dark}" stroke-width="{width:.1f}" stroke-linecap="round"/>'
            f'<line x1="{ax + ox:.1f}" y1="{ay + oy:.1f}" x2="{bx + ox:.1f}" y2="{by + oy:.1f}" stroke="{mid}" stroke-width="{width * 0.62:.1f}" stroke-linecap="round"/>'
            f'<line x1="{ax + ox * 1.9:.1f}" y1="{ay + oy * 1.9:.1f}" x2="{bx + ox * 1.9:.1f}" y2="{by + oy * 1.9:.1f}" stroke="{top}" stroke-width="{width * 0.18:.1f}" stroke-linecap="round"/>')


def _joint(p, r, tone="yellow"):
    x, y = iso(*p)
    top, mid, dark = TONES[tone]
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{dark}"/>'
            f'<circle cx="{x - r * 0.15:.1f}" cy="{y - r * 0.15:.1f}" r="{r * 0.78:.1f}" fill="{mid}"/>')


def robot_arm_points(x, y, yaw=200, shoulder=55, elbow=-95, wrist=0, upper=95, fore=85, base_h=46):
    """관절 각(도)으로 관절 위치를 구한다. yaw는 받침 회전(0=+x), shoulder는 위팔 들림, elbow는 아래팔 꺾임.
    돌려주는 값: 어깨, 팔꿈치, 손목, 그리퍼 끝 (세계 좌표)."""
    t, a, b = math.radians(yaw), math.radians(shoulder), math.radians(shoulder + elbow)
    dx, dy = math.cos(t), math.sin(t)
    s = (x, y, base_h + 22)
    e = (s[0] + upper * math.cos(a) * dx, s[1] + upper * math.cos(a) * dy, s[2] + upper * math.sin(a))
    w = (e[0] + fore * math.cos(b) * dx, e[1] + fore * math.cos(b) * dy, e[2] + fore * math.sin(b))
    g = (w[0], w[1], w[2] - 22)
    return s, e, w, g


def gripper(g, tone="metal", open_=10):
    """그리퍼: 손목판 + 손가락 둘. g는 손목 아래 끝."""
    gx, gy, gz = g
    out = [box(gx - 13, gy - 13, gz, 26, 26, 12, tone)]
    for side in (-1, 1):
        fx = gx - 3 + side * open_
        out.append(box(fx, gy - 6, gz - 22, 6, 12, 22, tone))
    return "".join(out)


def robot_arm(x, y, yaw=200, shoulder=55, elbow=-95, highlight_gripper=False, gripper_open=10):
    """로봇 팔: 받침, 회전대, 위팔, 아래팔, 손목, 그리퍼. 지금 작업하는 곳이면 그리퍼를 주황으로."""
    s, e, w, g = robot_arm_points(x, y, yaw, shoulder, elbow)
    out = [box(x - 34, y - 34, 0, 68, 68, 12, "dark"), cylinder(x, y, 12, 26, 34, "light"),
           cylinder(x, y, 46, 18, 14, "yellow")]
    out.append(_capsule(s, e, 30, "light"))
    out.append(_joint(s, 17))
    out.append(_capsule(e, w, 24, "light"))
    out.append(_joint(e, 14))
    out.append(_capsule(w, (w[0], w[1], w[2] - 14), 14, "metal"))
    out.append(_joint(w, 9, "dark"))
    out.append(gripper((g[0], g[1], g[2] + 8), "orange" if highlight_gripper else "metal", gripper_open))
    return "".join(out)


def tablet_2d(w=26, h=34):
    return (f'<rect x="0" y="0" width="{w}" height="{h}" rx="3" fill="#2E3238"/>'
            f'<rect x="3" y="3" width="{w - 6}" height="{h - 6}" rx="1.5" fill="#DCE6F2"/>'
            f'<rect x="6" y="8" width="{w - 12}" height="3" fill="#9FB3CC"/>'
            f'<rect x="6" y="15" width="{w - 14}" height="3" fill="#9FB3CC"/>'
            f'<rect x="6" y="22" width="{w - 16}" height="3" fill="#9FB3CC"/>')


WORKER_HEIGHT = 177  # 작업자 키(신발 아래 ~ 안전모 위, 그림 단위)


def worker(x, y, facing="left", holding="tablet", look=0.0, articulated=False):
    """작업자(안전모 + 남색 작업복). 키는 약 175. facing은 'left'(화면 왼쪽 위를 봄) 또는 'right'.
    holding: 'tablet' 또는 None. look은 머리 기울기(도, 점검 동작용).
    얼굴은 눈코입 없이 단순한 살색 면으로, 모든 장면에서 같은 모습."""
    fx, fy = iso(x, y, 0)
    flip = -1 if facing == "right" else 1
    navy, navy_mid, navy_dark = TONES["navy"]
    skin, skin_dark = "#F1C7A3", "#DDA985"
    body = [
        f'<ellipse cx="0" cy="0" rx="26" ry="11" fill="rgba(0,0,0,0.18)"/>',
        # 다리와 신발
        f'<rect x="1" y="-82" width="12" height="78" rx="3" fill="{navy_dark}"/>',
        f'<rect x="-13" y="-82" width="12" height="80" rx="3" fill="{navy_mid}"/>',
        f'<rect x="-17" y="-7" width="17" height="8" rx="3" fill="#2B2E33"/>',
        f'<rect x="-3" y="-9" width="17" height="8" rx="3" fill="#24272C"/>',
        # 뒤쪽 팔
        f'<rect x="10" y="-138" width="10" height="46" rx="5" fill="{navy_dark}"/>',
        # 몸통
        f'<rect x="-17" y="-142" width="34" height="66" rx="7" fill="{navy_mid}"/>',
        f'<rect x="3" y="-142" width="14" height="66" rx="6" fill="{navy_dark}"/>',
        f'<rect x="-17" y="-92" width="34" height="5" fill="{navy_dark}"/>',
        f'<rect x="-11" y="-132" width="10" height="9" rx="2" fill="{navy}"/>',
        # 목, 머리
        f'<rect x="-5" y="-150" width="9" height="10" fill="{skin_dark}"/>',
        f'<g transform="rotate({look:.1f} 0 -158)">',
        f'<circle cx="-1" cy="-160" r="12" fill="{skin}"/>',
        f'<path d="M9,-164 A12,12 0 0 1 4,-150 L2,-160 Z" fill="{skin_dark}"/>',
        # 안전모: 노랑(주황은 작업 부품 강조에만 쓴다)
        f'<path d="M-14,-163 A14,13 0 0 1 13,-163 Z" fill="#F8CD3A"/>',
        f'<path d="M3,-175 A14,13 0 0 1 13,-163 L3,-163 Z" fill="#E3B414"/>',
        f'<rect x="-19" y="-165" width="34" height="4.5" rx="2" fill="#E3B414"/>',
        f'</g>',
    ]
    if holding == "tablet":
        body += [
            f'<g transform="translate(-36,-128) rotate(-8)">{tablet_2d()}</g>',
            f'<rect x="-22" y="-136" width="11" height="26" rx="5" fill="{navy}" transform="rotate(38 -16 -136)"/>',
            f'<circle cx="-26" cy="-112" r="5" fill="{skin}"/>',
        ]
    elif not articulated:
        body += [f'<rect x="-21" y="-138" width="10" height="48" rx="5" fill="{navy}"/>',
                 f'<circle cx="-16" cy="-90" r="5" fill="{skin}"/>']
    return f'<g transform="translate({fx:.1f},{fy:.1f}) scale({flip},1)">{"".join(body)}</g>'


def screwdriver_2d(tone="yellow"):
    top, mid, dark = TONES[tone]
    return (f'<rect x="0" y="0" width="34" height="12" rx="5" fill="{mid}"/>'
            f'<rect x="0" y="0" width="34" height="5" rx="2.5" fill="{top}"/>'
            f'<rect x="34" y="4" width="36" height="4" fill="#9AA0A8"/>'
            f'<polygon points="70,3 78,6 70,9" fill="#80868F"/>')


def screwdriver(x, y, z, tone="yellow"):
    """십자 드라이버를 바닥/작업대 윗면에 눕힌 모습."""
    return on_face("top", x, y, z, f'<g transform="scale(0.9)">{screwdriver_2d(tone)}</g>')


# ---------------------------------------------------------------- 송풍기 묶음
# 송풍기 본체(오른쪽 면에 팬이 보이는 둥근 창), 앞 덮개(위쪽 경첩, 열림 각도), 필터(화살표 표시 가능), 전원 차단기(손잡이 올림·내림)와
# 잠금 표지, 폐기함. 자리는 송풍기 왼쪽 뒤 모서리 기준. 글자는 그리지 않는다.

BLOWER = (120, 80, 105)  # 본체 너비(x), 깊이(y), 높이(z). 아래 10은 노란 받침
COVER = (12, 108, 22, 92)  # 앞 덮개 자리: x0, x1, z0, z1 (앞면 y = 깊이)
FILTER = (72, 10, 52)  # 필터 너비, 두께, 높이
FILTER_SLOT = (22, 70, 28)  # 끼운 필터의 왼쪽 뒤 아래(본체 기준). 앞면이 본체 앞면과 같다
COVER_OPEN = 150  # 열린 덮개 각도(도, 0 = 닫힘). 위로 거의 세워 열린 자리(필터 자리)를 가리지 않는다
FAN_BLADES = 5


def _cover_2d(screws=None, moving=None):
    """앞 덮개 겉면(2D, 96 x 70): 통풍 홈과 모서리 나사(screws=None이면 빈 나사 구멍만)."""
    w, h = COVER[1] - COVER[0], COVER[3] - COVER[2]
    out = [f'<rect x="0" y="0" width="{w}" height="{h}" rx="3" fill="{TONES["light"][1]}"/>',
           f'<rect x="0" y="0" width="{w}" height="4" rx="2" fill="{TONES["light"][0]}"/>']
    for i in range(5):
        out.append(f'<rect x="20" y="{17 + i * 9}" width="{w - 40}" height="4" rx="2" fill="{TONES["light"][2]}"/>')
    for sx, sy in ((8, 8), (w - 8, 8), (8, h - 8), (w - 8, h - 8)):
        if screws and (sx, sy) != moving:
            top, mid, dark = TONES[screws]
            out.append(f'<circle cx="{sx}" cy="{sy}" r="5.5" fill="{dark}"/><circle cx="{sx - 0.6}" cy="{sy - 0.6}" r="4.4" fill="{top}"/>'
                       f'<rect x="{sx - 2.6}" y="{sy - 0.7}" width="5.2" height="1.4" fill="{dark}"/>'
                       f'<rect x="{sx - 0.7}" y="{sy - 2.6}" width="1.4" height="5.2" fill="{dark}"/>')
        else:
            out.append(f'<circle cx="{sx}" cy="{sy}" r="2.2" fill="{TONES["dark"][1]}"/>')
    return "".join(out)


def _fan_2d(angle=0.0, r=30):
    """팬 창(2D, 가운데 0,0): 둥근 테, 어두운 안쪽, 날개(angle만큼 돌림), 노란 축, 가는 보호망."""
    out = [f'<circle cx="0" cy="0" r="{r + 5}" fill="{TONES["light"][2]}"/>',
           f'<circle cx="0" cy="0" r="{r}" fill="{TONES["dark"][1]}"/>']
    for k in range(FAN_BLADES):
        a = angle + k * 360 / FAN_BLADES
        out.append(f'<ellipse cx="0" cy="{-r * 0.5:.1f}" rx="{r * 0.2:.1f}" ry="{r * 0.44:.1f}" fill="{TONES["metal"][0]}" '
                   f'transform="rotate({a:.1f}) rotate(18 0 {-r * 0.5:.1f})"/>')
    out.append(f'<circle cx="0" cy="0" r="{r * 0.24:.1f}" fill="{TONES["yellow"][1]}"/>')
    for ring in (0.45, 0.75, 0.98):
        out.append(f'<circle cx="0" cy="0" r="{r * ring:.1f}" fill="none" stroke="#C3C8CF" stroke-width="1.4" opacity="0.8"/>')
    out.append(f'<rect x="{-r}" y="-0.8" width="{2 * r}" height="1.6" fill="#C3C8CF" opacity="0.8"/>')
    return "".join(out)


def blower_body(x, y, cover=0.0, fan=0.0, screws="metal", moving=None):
    """송풍기 본체: 노란 받침, 흰 함, 오른쪽 면에 팬 창, 앞면에 앞 덮개.
    cover가 0이면 덮개를 닫아 그린다(screws: 나사 색, None이면 나사 없음). 0보다 크면 앞면에 어두운 필터 자리만 그리고,
    열린 덮개는 blower_cover()로 필터 다음에 그린다. fan은 팬 날개 각도(도)."""
    w, d, h = BLOWER
    x0, x1, z0, z1 = COVER
    out = [box(x, y, 0, w, d, 10, "yellow"), box(x, y, 10, w, d, h - 10, "white"),
           box(x + 14, y + 12, h, w - 28, d - 24, 4, "light")]
    out.append(on_face("right", x + w, y + d - 4, h - 12, f'<g transform="translate(36,38)">{_fan_2d(fan)}</g>'))
    if cover <= 0:
        out.append(box(x + x0, y + d, z0, x1 - x0, 3, z1 - z0, "light"))
        out.append(on_face("left", x + x0, y + d + 3, z1, _cover_2d(screws, moving)))
    else:
        out.append(on_face("left", x + x0, y + d, z1,
                           f'<rect x="0" y="0" width="{x1 - x0}" height="{z1 - z0}" rx="2" fill="{TONES["dark"][1]}"/>'
                           f'<rect x="0" y="0" width="{x1 - x0}" height="8" fill="{TONES["dark"][2]}"/>'))
    return "".join(out)


def blower_cover(x, y, angle=COVER_OPEN):
    """열린 앞 덮개(위쪽 경첩). angle은 닫힌 자리에서 앞으로 들어 올린 각도(도).
    보는 쪽을 향한 면을 그린다: 겉면(통풍 홈·빈 나사 구멍)이 보이면 겉면, 아니면 안쪽 면(연회색, 아래 테 그림자)."""
    _, d, _ = BLOWER
    x0, x1, z0, z1 = COVER
    a = math.radians(angle)
    sa, ca = math.sin(a), math.cos(a)
    ex, ey = iso(x + x0, y + d + 3, z1)
    matrix = f'matrix({COS:.4f},{SIN:.4f},{-sa * COS:.4f},{sa * SIN + ca:.4f},{ex:.1f},{ey:.1f})'
    w, h = x1 - x0, z1 - z0
    edge = poly([(x + x0, y + d, z1), (x + x1, y + d, z1), (x + x1, y + d + 3, z1), (x + x0, y + d + 3, z1)], TONES["light"][2])
    if ca + sa > 0:  # 겉면 법선 (0, cos, sin)이 보는 쪽(+y, +z)을 향한다
        face = _cover_2d(None)
    else:
        face = (f'<rect x="0" y="0" width="{w}" height="{h}" rx="3" fill="{TONES["light"][2]}"/>'
                f'<rect x="4" y="4" width="{w - 8}" height="{h - 8}" rx="2" fill="{TONES["light"][1]}"/>')
    return edge + f'<g transform="{matrix}">{face}</g>'


def filter_unit(x, y, z, tone="light", arrow=False, dirty=False):
    """필터: 얇은 틀 + 앞면 주름. arrow면 앞면에 흰 화살표(오른쪽 = 팬 쪽), dirty면 낡은 얼룩."""
    w, d, h = FILTER
    top, mid, dark = TONES[tone]
    face = [f'<rect x="4" y="4" width="{w - 8}" height="{h - 8}" fill="{mid}"/>']
    face += [f'<rect x="{6 + i * 6}" y="5" width="2.4" height="{h - 10}" fill="{dark}" opacity="0.55"/>' for i in range(11)]
    if dirty:
        face += [f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="#4A4F57" opacity="0.28"/>'
                 for cx, cy, rx, ry in ((22, 30, 14, 9), (50, 20, 11, 7), (48, 40, 16, 6))]
    if arrow:
        face.append(f'<polygon points="14,22 44,22 44,14 60,26 44,38 44,30 14,30" fill="#FFFFFF"/>')
    return box(x, y, z, w, d, h, tone) + on_face("left", x, y + d, z + h, "".join(face))


def breaker(x, y, lever=0.0, tag=False, tone="white"):
    """전원 차단기: 금속 기둥 위 상자, 앞면에 손잡이(lever 0 = 올림, 1 = 내림). tag면 손잡이에 자물쇠와 잠금 표지(도형만).
    지금 작업하는 곳이면 상자와 잠금 표지를 주황(tone)으로."""
    accent = "orange" if tone == "orange" else "yellow"
    out = [box(x + 8, y + 2, 0, 18, 14, 4, "dark"), box(x + 13, y + 5, 4, 8, 8, 68, "metal"), box(x, y, 72, 34, 18, 46, tone)]
    hy = 9 + 19 * lever
    face = [f'<rect x="6" y="5" width="22" height="36" rx="3" fill="{TONES["light"][2]}"/>',
            f'<rect x="14" y="8" width="6" height="30" rx="2" fill="{TONES["dark"][2]}"/>',
            f'<rect x="9" y="{hy:.1f}" width="16" height="9" rx="2.5" fill="{TONES["dark"][0]}"/>',
            f'<rect x="9" y="{hy:.1f}" width="16" height="3" rx="1.5" fill="#6A7079"/>']
    if tag:
        t, m, k = TONES[accent]
        ly = hy + 9
        face += [f'<path d="M14,{ly:.1f} a3,3 0 0 1 6,0 v4" fill="none" stroke="{TONES["metal"][1]}" stroke-width="2"/>',
                 f'<rect x="12" y="{ly + 3:.1f}" width="10" height="9" rx="2" fill="{m}"/>',
                 f'<rect x="16" y="{ly + 6:.1f}" width="2" height="3" fill="{k}"/>',
                 f'<rect x="16.5" y="{ly + 12:.1f}" width="1" height="5" fill="{TONES["dark"][0]}"/>',
                 f'<rect x="9" y="{ly + 17:.1f}" width="16" height="22" rx="2" fill="{t}"/>',
                 f'<rect x="9" y="{ly + 23:.1f}" width="16" height="5" fill="{TONES["dark"][0]}"/>',
                 f'<circle cx="17" cy="{ly + 20:.1f}" r="1.6" fill="{TONES["light"][2]}"/>']
    out.append(on_face("left", x, y + 18, 118, "".join(face)))
    return "".join(out)


BIN = (90, 50, 55)  # 폐기함 너비, 깊이, 높이


def bin_back(x, y):
    """폐기함 안쪽(들어가는 물건보다 먼저 그린다): 어두운 바닥과 안쪽 뒤 벽."""
    w, d, h = BIN
    t = 4
    return (poly([(x + t, y + t, h), (x + w - t, y + t, h), (x + w - t, y + d - t, h), (x + t, y + d - t, h)], TONES["dark"][2])
            + poly([(x + t, y + t, 6), (x + w - t, y + t, 6), (x + w - t, y + t, h), (x + t, y + t, h)], TONES["dark"][1])
            + poly([(x + t, y + t, 6), (x + t, y + d - t, 6), (x + t, y + d - t, h), (x + t, y + t, h)], TONES["dark"][0]))


def bin_front(x, y):
    """폐기함 바깥 벽(물건 다음에 그린다): 연회색 몸통, 노란 테, 위 테두리."""
    w, d, h = BIN
    t = 4
    top, left, right = TONES["light"]
    yt, yl, yr = TONES["yellow"]
    x1, y1 = x + w, y + d
    return "".join([
        poly([(x, y1, 0), (x1, y1, 0), (x1, y1, h), (x, y1, h)], left),
        poly([(x1, y, 0), (x1, y1, 0), (x1, y1, h), (x1, y, h)], right),
        poly([(x, y1, h - 12), (x1, y1, h - 12), (x1, y1, h - 4), (x, y1, h - 4)], yl),
        poly([(x1, y, h - 12), (x1, y1, h - 12), (x1, y1, h - 4), (x1, y, h - 4)], yr),
        poly([(x, y, h), (x1, y, h), (x1, y + t, h), (x, y + t, h)], top),
        poly([(x, y, h), (x + t, y, h), (x + t, y1, h), (x, y1, h)], top),
        poly([(x, y1 - t, h), (x1, y1 - t, h), (x1, y1, h), (x, y1, h)], top),
        poly([(x1 - t, y, h), (x1, y, h), (x1, y1, h), (x1 - t, y1, h)], top),
    ])


def waste_bin(x, y):
    return bin_back(x, y) + bin_front(x, y)


# ---------------------------------------------------------------- 장면

def svg_doc(inner, width, height, view=None):
    view = view or f"0 0 {width} {height}"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="{view}">'
            f'{inner}</svg>')


def robot_cell(highlight="gripper", arm=None, belt_offset=0.0):
    """로봇 셀 그림(바닥판 위 컨베이어, 로봇 팔, 설비 상자, 제어반, 점검하는 작업자). 세계 원점은 바닥판 뒤 모서리.
    지금 작업하는 곳(highlight)만 주황. arm은 관절 각(yaw, shoulder, elbow)과 작업자 머리 기울기(look)."""
    arm = arm or {}
    parts = [
        plate(600, 460),
        conveyor(40, 90, 300, 72, 78, belt_offset, items=[(50, "yellow"), (170, "yellow")]),
        cabinet(380, 40, 150, 130, 205),
        robot_arm(240, 250, yaw=arm.get("yaw", 126), shoulder=arm.get("shoulder", 70),
                  elbow=arm.get("elbow", -95), highlight_gripper=(highlight == "gripper"),
                  gripper_open=arm.get("open", 10)),
        control_panel(480, 290),
        worker(150, 390, facing="right", holding="tablet", look=arm.get("look", 6)),
    ]
    return "".join(parts)


ROBOT_CELL_BOX = (-420, -40, 960, 600)


def bench_scene():
    """맞는 그림이 없을 때: 바닥판 + 기본 작업대 + 작업자. 엉뚱한 설비를 넣지 않는다."""
    return "".join([plate(400, 320), workbench(120, 80, 160, 80, 85), worker(110, 250, facing="right", holding=None)])


BENCH_BOX = (-300, -30, 670, 420)
SCALE = 1.15  # 모든 장면에서 같은 배율(작업자 크기가 장면마다 바뀌지 않게)


def _font_faces():
    faces = []
    for weight in (400, 600):
        for subset in ("korean", "latin"):
            path = (FONT_DIR / f"ibm-plex-sans-kr-{subset}-{weight}-normal.woff2").as_uri()
            faces.append(f"@font-face{{font-family:'IBM Plex Sans KR';font-weight:{weight};"
                         f"src:url('{path}') format('woff2');}}")
    return "".join(faces)


def scene_html(art, step_no, title, caption, caution=None, manual_name="", art_box=ROBOT_CELL_BOX,
               art_center=(700, 545), zoom=1.0, zoom_at=(560, 440), caution_show=1.0):
    """1920x1080 한 장면. 위: 단계 번호·제목, 가운데: 그림(SVG), 아래: 자막, 오른쪽: 주의(노란 경고 표시).
    art_box는 그림 SVG의 viewBox(세계→화면 좌표 기준), art_center는 그림을 놓을 화면 가운데.
    영상용: zoom은 그림만 확대하는 배율(글은 그대로), zoom_at은 확대 중심(화면 좌표),
    caution_show는 주의 카드가 나타난 정도(0~1, 투명도와 살짝 올라오는 위치)."""
    vx, vy, vw, vh = art_box
    art_w, art_h = vw * SCALE, vh * SCALE
    left, top = art_center[0] - art_w / 2, art_center[1] - art_h / 2
    svg = svg_doc(art, f"{art_w:.0f}", f"{art_h:.0f}", f"{vx} {vy} {vw} {vh}")
    esc = html.escape
    caution_html = ""
    if caution:
        caution_html = (f'<div class="caution"><svg width="72" height="64" viewBox="0 0 72 64">'
                        f'<g transform="translate(4,0)">{warning_sign(64)}</g></svg>'
                        f'<div><div class="clabel">주의</div><div class="ctext">{esc(caution)}</div></div></div>')
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>
{_font_faces()}
html,body{{margin:0;width:1920px;height:1080px;overflow:hidden;background:{BACKGROUND};}}
body{{font-family:'IBM Plex Sans KR',sans-serif;color:{INK};position:relative;word-break:keep-all;}}
.art{{position:absolute;left:{left:.0f}px;top:{top:.0f}px;transform-origin:{zoom_at[0] - left:.1f}px {zoom_at[1] - top:.1f}px;
transform:scale({zoom:.5f});}}
.head{{position:absolute;left:96px;top:60px;right:96px;display:flex;align-items:center;gap:28px;}}
.no{{flex:none;background:#26375F;color:#fff;font-weight:600;font-size:40px;line-height:1;padding:18px 30px;border-radius:14px;}}
.title{{font-weight:600;font-size:48px;line-height:1.3;}}
.doc{{position:absolute;left:96px;top:26px;font-size:22px;color:#6A7079;}}
.cap{{position:absolute;left:96px;right:96px;bottom:56px;background:#fff;border-radius:18px;
padding:24px 36px;font-size:36px;line-height:1.45;font-weight:400;text-align:center;}}
.caution svg{{flex:none;}}
.caution{{position:absolute;right:96px;top:230px;width:440px;display:flex;gap:20px;align-items:flex-start;
background:#fff;border-left:12px solid #F6C21C;border-radius:16px;padding:26px 28px;box-sizing:border-box;
opacity:{caution_show:.4f};transform:translateY({(1 - caution_show) * 16:.2f}px);}}
.clabel{{font-weight:600;font-size:32px;margin-bottom:8px;}}
.ctext{{font-size:30px;line-height:1.45;}}
</style></head><body>
<div class="doc">{esc(manual_name)}</div>
<div class="head"><div class="no">{step_no}단계</div><div class="title">{esc(title)}</div></div>
<div class="art">{svg}</div>
{caution_html}
<div class="cap">{esc(caption)}</div>
</body></html>"""


def find_browser():
    names = [os.environ.get("WISYNC_BROWSER", ""),
             str(Path(os.getenv("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe"),
             str(Path(os.getenv("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe"),
             str(Path(os.getenv("ProgramFiles", "")) / "Microsoft/Edge/Application/msedge.exe"),
             shutil.which("chrome") or "", shutil.which("msedge") or ""]
    for name in names:
        if name and Path(name).is_file():
            return name
    raise RuntimeError("Chrome/Edge를 찾지 못했다. WISYNC_BROWSER에 경로를 넣는다.")


def render_html(page, out_png, width=1920, height=1080):
    """헤드리스 브라우저로 HTML을 PNG로 찍는다. 외부 주소를 쓰지 않으므로 인터넷 없이 돈다."""
    out_png = Path(out_png).resolve()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        page_path = Path(tmp) / "page.html"
        page_path.write_text(page, encoding="utf-8")
        subprocess.run([find_browser(), "--headless=new", "--disable-gpu", "--run-all-compositor-stages-before-draw", "--hide-scrollbars", "--no-first-run",
                        "--disable-extensions", "--disable-background-networking", "--proxy-server=127.0.0.1:9",
                        "--force-device-scale-factor=1", f"--user-data-dir={Path(tmp) / 'profile'}",
                        f"--window-size={width},{height}", "--virtual-time-budget=2000",
                        f"--screenshot={out_png}", page_path.as_uri()],
                       check=True, capture_output=True, timeout=120)
    return out_png


# ---------------------------------------------------------------- 부품 파일

PARTS = {
    "plate": (lambda: plate(300, 220), (-210, -20, 420, 300)),
    "workbench": (lambda: workbench(0, 0), (-110, -110, 260, 230)),
    "worker": (lambda: worker(0, 0), (-60, -190, 120, 210)),
    "worker-hands": (lambda: worker(0, 0, holding=None), (-60, -190, 120, 210)),
    "robot-arm": (lambda: robot_arm(0, 0), (-150, -240, 300, 300)),
    "robot-arm-gripper-active": (lambda: robot_arm(0, 0, highlight_gripper=True), (-150, -240, 300, 300)),
    "conveyor": (lambda: conveyor(0, 0, 240, 70, 78, items=[(40, "yellow"), (140, "orange")]), (-80, -90, 300, 270)),
    "control-panel": (lambda: control_panel(0, 0), (-70, -150, 130, 220)),
    "cabinet": (lambda: cabinet(0, 0), (-130, -230, 300, 400)),
    "part": (lambda: part_block(0, 0, 0), (-40, -30, 80, 70)),
    "part-active": (lambda: part_block(0, 0, 0, "orange"), (-40, -30, 80, 70)),
    "screwdriver": (lambda: screwdriver(0, 0, 0), (-20, -20, 100, 90)),
    "tablet": (lambda: tablet_2d(), (-4, -4, 34, 42)),
    "warning-sign": (lambda: warning_sign(60), (-2, -2, 64, 58)),
    "control-panel-active": (lambda: control_panel(0, 0, tone="orange"), (-70, -150, 130, 220)),
    "blower": (lambda: blower_body(0, 0), (-85, -150, 200, 260)),
    "blower-screws-active": (lambda: blower_body(0, 0, screws="orange"), (-85, -150, 200, 260)),
    "blower-cover-open": (lambda: blower_body(0, 0, COVER_OPEN) + blower_cover(0, 0), (-85, -150, 200, 260)),
    "filter": (lambda: filter_unit(0, 0, 0), (-20, -62, 95, 112)),
    "filter-old-active": (lambda: filter_unit(0, 0, 0, "orange", dirty=True), (-20, -62, 95, 112)),
    "filter-new-active-arrow": (lambda: filter_unit(0, 0, 0, "orange", arrow=True), (-20, -62, 95, 112)),
    "breaker-up": (lambda: breaker(0, 0), (-30, -125, 70, 155)),
    "breaker-down-locked-active": (lambda: breaker(0, 0, 1.0, True, "orange"), (-30, -125, 70, 155)),
    "waste-bin": (lambda: waste_bin(0, 0), (-60, -65, 150, 145)),
}


def write_parts(folder=ASSET_DIR):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, (make, (vx, vy, vw, vh)) in PARTS.items():
        (folder / f"{name}.svg").write_text(svg_doc(make(), vw, vh, f"{vx} {vy} {vw} {vh}") + "\n", encoding="utf-8")
    return sorted(folder.glob("*.svg"))


def parts_sheet_html():
    cells = []
    for name, (make, (vx, vy, vw, vh)) in PARTS.items():
        scale = min(290 / vw, 215 / vh)
        svg = svg_doc(make(), f"{vw * scale:.0f}", f"{vh * scale:.0f}", f"{vx} {vy} {vw} {vh}")
        cells.append(f'<div class="cell"><div class="pic">{svg}</div><div class="name">{html.escape(name)}</div></div>')
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{_font_faces()}
html,body{{margin:0;width:1920px;height:1080px;overflow:hidden;background:{BACKGROUND};font-family:'IBM Plex Sans KR';}}
.grid{{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;padding:16px;}}
.cell{{background:#F7F8FA;border-radius:12px;height:250px;display:flex;flex-direction:column;align-items:center;justify-content:center;}}
.pic{{height:220px;display:flex;align-items:center;}}
.name{{font-size:20px;color:#4A4F57;}}</style></head><body><div class="grid">{"".join(cells)}</div></body></html>"""


# ---------------------------------------------------------------- 영상용(여러 장을 한 번에)

def render_batch(cells, width, height, cols=None, transparent=True):
    """같은 크기(width x height)의 HTML 조각 여러 개를 브라우저 한 번 띄워 한 장으로 찍고 잘라 PIL RGBA 그림 목록으로 돌려준다.
    브라우저를 장마다 띄우지 않아 빠르다. 글꼴은 IBM Plex Sans KR."""
    from PIL import Image
    if not cells:
        return []
    cols = cols or max(1, min(len(cells), 3840 // width))
    rows = math.ceil(len(cells) / cols)
    body = "".join(f'<div class="c" style="left:{(n % cols) * width}px;top:{(n // cols) * height}px">{cell}</div>'
                   for n, cell in enumerate(cells))
    page = (f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><style>{_font_faces()}"
            f"html,body{{margin:0;background:{'transparent' if transparent else BACKGROUND};overflow:hidden;}}"
            f".c{{position:absolute;width:{width}px;height:{height}px;overflow:hidden;}}</style></head>"
            f"<body>{body}</body></html>")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "shot.png"
        page_path = Path(tmp) / "page.html"
        page_path.write_text(page, encoding="utf-8")
        subprocess.run([find_browser(), "--headless=new", "--disable-gpu", "--run-all-compositor-stages-before-draw",
                        "--hide-scrollbars", "--no-first-run", "--disable-extensions", "--disable-background-networking",
                        "--proxy-server=127.0.0.1:9", "--force-device-scale-factor=1", f"--user-data-dir={Path(tmp) / 'profile'}",
                        f"--window-size={cols * width},{rows * height}", "--virtual-time-budget=2000",
                        "--default-background-color=00000000", f"--screenshot={out}", page_path.as_uri()],
                       check=True, capture_output=True, timeout=180)
        sheet = Image.open(out).convert("RGBA")
        sheet.load()
    return [sheet.crop(((n % cols) * width, (n // cols) * height, (n % cols + 1) * width, (n // cols + 1) * height))
            for n in range(len(cells))]


STAGE_PLATE = (600, 460)  # 로봇 셀 묶음의 바닥판(승인한 정지 장면과 같은 배치)
GAP = 50  # 설비 사이 간격
MARGIN = 60  # 바닥판 가장자리 여백
FRONT = 75  # 설비 앞쪽 끝에서 작업자까지


def screws(x, y, z, tone="yellow", count=4):
    """작은 나사 묶음(머리 + 몸통). x, y는 묶음 왼쪽 뒤."""
    out = []
    for n in range(count):
        cx, cy = x + 10 + (n % 2) * 24, y + 10 + (n // 2) * 24
        out.append(cylinder(cx, cy, z, 3, 12, "metal"))
        out.append(cylinder(cx, cy, z + 12, 7.5, 4, tone))
    return "".join(out)


def stage_layout(items, active=None, state=None):
    """고른 것(items)의 자리. 돌려주는 값: 바닥판 (너비, 깊이), [(종류, 자리 dict)], 작업자 자리, 물건 경계 [(x0,y0,z0,x1,y1,z1)].
    - 로봇 팔이 있으면 로봇 셀 묶음(컨베이어·설비 상자·로봇 팔, 제어반은 고른 때만)을 승인한 정지 장면 배치로 놓는다.
    - 아니면 고른 설비(컨베이어·제어반)를 한 줄로 놓고, 설비가 없으면 기본 작업대. 작은 것(공구·나사·부품)은 작업대 위나 작업자 앞.
    - 송풍기가 있으면 송풍기 묶음(blower_layout: 본체, 고른 때 차단기·폐기함·드라이버). state는 덮개·필터 상태(경계용).
    - 작업자는 늘 작업 대상의 앞 왼쪽에 서서 대상(화면 오른쪽 위)을 본다. 바닥판은 물건 경계 + 여백 크기로 줄인다."""
    items = set(items)
    placed, boxes = [], []
    if "blower" in items:
        return _normalize(*blower_layout(items, state or {}))
    if "robot" in items:
        placed += [("conveyor", {"x": 40, "y": 90, "length": 300, "width": 72, "h": 78, "cell": True}),
                   ("cabinet", {"x": 380, "y": 40}), ("robot", {"x": 240, "y": 250})]
        if "panel" in items:
            placed.append(("panel", {"x": 480, "y": 290}))
        if "screwdriver" in items:
            placed.append(("screwdriver", {"x": 250, "y": 400, "z": 0}))
        boxes = [(380, 40, 0, 530, 170, 215), (40, 90, 0, 340, 162, 90), (160, 200, 0, 300, 340, 170),
                 (125, 365, 0, 175, 415, 180)]
        if "panel" in items:
            boxes.append((480, 290, 0, 520, 340, 125))
        return STAGE_PLATE, placed, (150, 390), boxes
    units = []
    if "conveyor" in items:
        units.append(("conveyor", 300, 72, 78))
    if "panel" in items:
        units.append(("panel", 40, 50, 125))
    if not units:
        units.append(("bench", 170, 90, 85))
    x = 0
    for name, w, d, h in units:
        placed.append((name, {"x": x, "y": 0, "w": w, "d": d}))
        boxes.append((x, 0, 0, x + w, d, h + (30 if name == "bench" else 0)))
        x += w + GAP
    depth = max(d for _, _, d, _ in units)
    target = placed[0][1]
    wx, wy = target["x"] - 15, depth + FRONT
    boxes.append((wx - 25, wy - 25, 0, wx + 25, wy + 25, 180))
    small = [n for n in ("screwdriver", "screws", "part") if n in items and not (n == "part" and "conveyor" in items)]
    if units[0][0] == "bench":
        spots = {"screwdriver": (15, 15), "screws": (95, 40), "part": (110, 20)}
        for n in small:
            placed.append((n, {"x": spots[n][0], "y": spots[n][1], "z": 85}))
    else:
        for k, n in enumerate(small):
            sx, sy = wx + 60 + 50 * k, wy - 10
            placed.append((n, {"x": sx, "y": sy, "z": 0}))
            boxes.append((sx, sy, 0, sx + 40, sy + 40, 30))
    return _normalize(placed, (wx, wy), boxes)


BLOWER_AT = (0, 0)  # 송풍기 묶음 안 자리(본체 왼쪽 뒤 기준): 본체, 차단기, 폐기함, 작업자, 드라이버
BREAKER_AT = (-75, 15)
BIN_AT = (150, 105)
BLOWER_WORKER = (-20, 160)
FILTER_OUT = 70  # 필터를 앞으로 빼낸 거리
FILTER_LIFT = 60  # 폐기함으로 옮길 때 필터 아래 높이


def blower_layout(items, state):
    """송풍기 묶음 자리: 본체(늘), 차단기(고른 때), 폐기함(고른 때), 드라이버(고른 때, 작업자 앞 바닥).
    물건 경계에는 열린 덮개와 필터가 움직이는 자리도 넣는다(장면 안에서 경계가 바뀌지 않게)."""
    w, d, h = BLOWER
    placed = [("blower", {"x": 0, "y": 0})]
    boxes = [(0, 0, 0, w, d + 3, h)]
    if "breaker" in items:
        placed.insert(0, ("breaker", {"x": BREAKER_AT[0], "y": BREAKER_AT[1]}))
        boxes.append((BREAKER_AT[0], BREAKER_AT[1], 0, BREAKER_AT[0] + 34, BREAKER_AT[1] + 18, 118))
    if "bin" in items:
        placed.append(("bin", {"x": BIN_AT[0], "y": BIN_AT[1]}))
        boxes.append((BIN_AT[0], BIN_AT[1], 0, BIN_AT[0] + BIN[0], BIN_AT[1] + BIN[1], BIN[2]))
    if state.get("cover") in ("open", "close"):
        a = math.radians(COVER_OPEN)
        boxes.append((COVER[0], d, COVER[3], COVER[1], d + 3 + 70 * math.sin(a), COVER[3] - 70 * math.cos(a)))
    fx, fy, fz = FILTER_SLOT
    fw, fd, fh = FILTER
    if state.get("filter"):
        boxes.append((fx, fy, 0, fx + fw, fy + FILTER_OUT + fd, fz + fh))
        if state["filter"] == "out" and "bin" in items:
            bx, by = BIN_AT[0] + (BIN[0] - fw) / 2, BIN_AT[1] + (BIN[1] - fd) / 2
            boxes.append((fx, by, FILTER_LIFT, bx + fw, fy + FILTER_OUT + fd, FILTER_LIFT + fh))
    wx, wy = BLOWER_WORKER
    boxes.append((wx - 25, wy - 25, 0, wx + 25, wy + 25, 180))
    if "screwdriver" in items:
        placed.append(("screwdriver", {"x": wx + 45, "y": wy - 20, "z": 0}))
        boxes.append((wx + 45, wy - 20, 0, wx + 115, wy + 10, 10))
    return placed, (wx, wy), boxes


def filter_spot(state, p, items):
    """필터 자리(본체 기준 왼쪽 뒤 아래). state['filter']: 'out'(빼서 폐기함이 있으면 그 안으로), 'in'(앞 바닥에서 들어 끼움),
    'slot'(끼운 채). p는 움직임 진행(0~1). 돌려주는 값: (x, y, z, 폐기함 안인지)."""
    fx, fy, fz = FILTER_SLOT
    fw, fd, _ = FILTER
    kind = state.get("filter")
    out_y = fy + FILTER_OUT

    def mix(a, b, s):
        s = min(max(s, 0.0), 1.0)
        return tuple(a[i] + (b[i] - a[i]) * s for i in range(3))

    if kind == "out":
        slot, front = (fx, fy, fz), (fx, out_y, fz)
        if "bin" not in items:
            return (*mix(slot, front, p), False)
        bx, by = BIN_AT[0] + (BIN[0] - fw) / 2, BIN_AT[1] + (BIN[1] - fd) / 2
        lift, over, down = (fx, out_y, FILTER_LIFT), (bx, by, FILTER_LIFT), (bx, by, 8)
        for start, end, a, b, inside in ((0, .3, slot, front, False), (.3, .45, front, lift, False),
                                         (.45, .75, lift, over, False), (.75, 1.01, over, down, True)):
            if p < end:
                return (*mix(a, b, (p - start) / (end - start)), inside)
        return (*down, True)
    if kind == "in":
        floor, front, slot = (fx, out_y, 0), (fx, out_y, fz), (fx, fy, fz)
        if p < 0.35:
            return (*mix(floor, front, p / 0.35), False)
        return (*mix(front, slot, (p - 0.35) / 0.65), False)
    return (fx, fy, fz, False)


def _normalize(placed, worker_at, boxes):
    """물건 경계 + 여백이 0에서 시작하게 옮긴다. 돌려주는 값: 바닥판 (너비, 깊이), 자리, 작업자 자리, 경계."""
    wx, wy = worker_at
    x0, y0 = min(b[0] for b in boxes) - MARGIN, min(b[1] for b in boxes) - MARGIN
    x1, y1 = max(b[3] for b in boxes) + MARGIN, max(b[4] for b in boxes) + MARGIN
    for _, spot in placed:
        spot["x"] -= x0
        spot["y"] -= y0
    boxes = [(a - x0, b - y0, c, d - x0, e - y0, f) for a, b, c, d, e, f in boxes]
    return (x1 - x0, y1 - y0), placed, (wx - x0, wy - y0), boxes


def stage(items, pose=None, active=None, tablet=False, state=None):
    """단계 그림: 고른 것(items)만 바닥판 위에 놓는다(stage_layout). active: 지금 작업하는 부품
    ('gripper'·'part'·'screws'·'panel'·'filter'·'breaker')만 주황. pose: 움직임 값(yaw, open, look, belt, drop,
    cover, lever, tag, fan, filter). state: 송풍기 묶음의 상태(filter 종류, arrow, dirty, slot_arrow)."""
    pose = pose or {}
    state = state or {}
    items = set(items)
    (pw, pd), placed, (wx, wy), _ = stage_layout(items, active, state)
    tone = {n: ("orange" if active == n else "yellow") for n in ("part", "screws")}
    drop = pose.get("drop", 0.0)
    out = [plate(pw, pd)]
    spots = dict(placed)
    if "blower" in items:
        bx, by = spots["blower"]["x"], spots["blower"]["y"]
        cover = pose.get("cover", 0.0)
        out.append(blower_body(bx, by, cover, pose.get("fan", 0.0), tone["screws"] if active == "screws" else "metal"))
        filt = state.get("filter")
        fx, fy, fz, inside = filter_spot(state, pose.get("filter", 0.0), items)
        if filt:
            look = {"tone": "orange" if active == "filter" else "light", "arrow": bool(state.get("arrow")), "dirty": bool(state.get("dirty"))}
        elif cover > 0:  # 덮개가 열려 있으면 끼워 둔 필터가 보인다(지금 작업하는 것이 아니라 회색)
            look = {"tone": "light", "arrow": bool(state.get("slot_arrow")), "dirty": False}
        else:
            look = None
        if look and not inside:  # 덮개는 필터보다 위에 있어 화면에서 겹치지 않는다(본체 → 필터 → 열린 덮개)
            out.append(filter_unit(bx + fx, by + fy, fz, look["tone"], look["arrow"], look["dirty"]))
        if cover > 0:
            out.append(blower_cover(bx, by, cover))
        if "breaker" in spots:
            s = spots["breaker"]
            out.insert(1, breaker(s["x"], s["y"], pose.get("lever", 0.0), bool(pose.get("tag")),
                                  "orange" if active == "breaker" else "white"))
        if "bin" in spots:
            s = spots["bin"]
            out.append(bin_back(s["x"], s["y"]))
            if look and inside:
                out.append(filter_unit(bx + fx, by + fy, fz, look["tone"], look["arrow"], look["dirty"]))
            out.append(bin_front(s["x"], s["y"]))
        if "screwdriver" in spots:
            s = spots["screwdriver"]
            out.append(screwdriver(s["x"], s["y"], s["z"]))
        out.append(worker(wx, wy, facing="right", holding="tablet" if tablet else None, look=pose.get("look", 6)))
        return "".join(out)
    for name, s in placed:
        if name == "conveyor":
            belt = pose.get("belt", 0.0)
            if s.get("cell"):
                things = [(50, tone["part"] if "part" in items else "yellow"), (170, "yellow")]
            else:
                things = [(min(50 + belt, 250), tone["part"])] if "part" in items else []
            out.append(conveyor(s["x"], s["y"], s.get("length", s.get("w", 300)), s.get("width", s.get("d", 72)), 78,
                                belt, items=things))
        elif name == "cabinet":
            out.append(cabinet(s["x"], s["y"], 150, 130, 205))
        elif name == "robot":
            out.append(robot_arm(s["x"], s["y"], yaw=pose.get("yaw", 126), shoulder=70, elbow=-95,
                                 highlight_gripper=(active == "gripper"), gripper_open=pose.get("open", 10)))
        elif name == "panel":
            out.append(control_panel(s["x"], s["y"], tone="orange" if active == "panel" else "white"))
        elif name == "bench":
            out.append(workbench(s["x"], s["y"], s["w"], s["d"], 85))
        elif name == "screwdriver":
            out.append(screwdriver(s["x"], s["y"], s["z"]))
        elif name == "screws":
            out.append(screws(s["x"], s["y"], s["z"] + drop, tone["screws"]))
        elif name == "part":
            out.append(part_block(s["x"], s["y"], s["z"] + drop, tone["part"]))
    out.append(worker(wx, wy, facing="right", holding="tablet" if tablet else None, look=pose.get("look", 6)))
    return "".join(out)


def stage_box(items, active=None, pad=30, state=None):
    """stage 그림의 화면 경계(viewBox: x, y, 너비, 높이). 바닥판 네 모서리와 물건 경계 상자를 iso로 투영해 구한다."""
    (pw, pd), _, _, boxes = stage_layout(items, active, state)
    corners = [iso(x, y, z) for x, y, z in ((0, 0, 0), (pw, 0, -14), (0, pd, -14), (pw, pd, -14))]
    for x0, y0, z0, x1, y1, z1 in boxes:
        corners += [iso(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    return (min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad)


def stage_svg(art, box, width, height):
    """stage 그림을 width x height 픽셀, viewBox=box로 그린 SVG."""
    return svg_doc(art, f"{width:.0f}", f"{height:.0f}", " ".join(f"{v:.1f}" for v in box))


def text_layer(badge, title, caption=None, caution=None):
    """글 층(1920x1080, 바탕 투명): 위에 단계 번호·제목, 아래 자막, 오른쪽 주의 카드(caution이 있을 때만).
    자막(caption)이 None이거나 빈 글이면 자막 칸을 그리지 않는다."""
    esc = html.escape
    parts = [f"<style>.h{{position:absolute;left:96px;top:60px;right:96px;display:flex;align-items:center;gap:28px;"
             f"font-family:'IBM Plex Sans KR';color:{INK};word-break:keep-all;}}"
             f".n{{flex:none;background:#26375F;color:#fff;font-weight:600;font-size:40px;line-height:1;padding:18px 30px;border-radius:14px;}}"
             f".t{{font-weight:600;font-size:48px;line-height:1.3;}}"
             f".p{{position:absolute;left:96px;right:96px;bottom:56px;background:#fff;border-radius:18px;padding:24px 36px;"
             f"font-family:'IBM Plex Sans KR';font-size:36px;line-height:1.45;text-align:center;color:{INK};word-break:keep-all;}}"
             f".w{{position:absolute;right:96px;top:230px;width:440px;display:flex;gap:20px;align-items:flex-start;background:#fff;"
             f"border-left:12px solid #F6C21C;border-radius:16px;padding:26px 28px;box-sizing:border-box;"
             f"font-family:'IBM Plex Sans KR';color:{INK};word-break:keep-all;}}.w svg{{flex:none;}}"
             f".wl{{font-weight:600;font-size:32px;margin-bottom:8px;}}.wt{{font-size:30px;line-height:1.45;}}</style>"]
    if badge or title:
        parts.append(f'<div class="h"><div class="n">{esc(badge)}</div><div class="t">{esc(title)}</div></div>')
    if caption:
        parts.append(f'<div class="p">{esc(caption)}</div>')
    if caution:
        parts.append(f'<div class="w"><svg width="72" height="64" viewBox="0 0 72 64"><g transform="translate(4,0)">'
                     f'{warning_sign(64)}</g></svg><div><div class="wl">주의</div><div class="wt">{esc(caution)}</div></div></div>')
    return "".join(parts)
