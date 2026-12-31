"""작업자 위치 조정(관리자 미리보기)용 계산과 정지 그림. 영상과 같은 계획(scene_plan)·그리기(cabinet_art, cabinet_video) 코드를 쓴다.

- 바닥 좌표(그림 단위, scene_plan의 세계 좌표)만 주고받는다. 화면 픽셀은 저장하지 않는다.
- 정지 그림(editor_view)은 영상의 그림 칸(ART_CLIP)과 같은 자리·배율(cabinet_art.CABINET_SCALE)이다. 작업자를 어디에
  세워도 바뀌지 않는다(끄는 동안 좌표 바꾸기가 그대로 맞게). 저장하는 것은 바닥 좌표뿐이라 배율이 바뀌어도 뜻은 같다.
- check(): 서버가 저장 전에 보는 것. 함체·열린 문·작업대·바닥판(scene_plan.blocked)에 더해, 영상에서 걸어갈 길이 있는지,
  설비가 작업자 앞을 가리는 프레임이 없는지, 작업자가 제목·자막·카드 칸과 겹치지 않는지(cabinet_video와 같은 검사).
"""
import base64
import io
import math

from ai import cabinet_art as art
from ai import comic
from ai import iso
from ai import scene_plan as sp

FLOOR = "#42BE65"  # 설 수 있는 바닥(옅게)
FLOOR_STEP = 6  # 바닥 표시 칸 크기(그림 단위). 화살표 키 한 번에 옮기는 거리와 같다
RING = {"ok": "#0F62FE", "far": "#F1C21B"}


def editor_box(plan, pad=16):
    """정지 그림의 viewBox: 바닥판 네 귀퉁이 어디에 서도 작업자가 들어가는 칸(그림 크기 ART_SIZE 비율)."""
    x0, y0, x1, y1 = plan["plate"]
    corners = [(x, y) for x in (x0, x1) for y in (max(y0, 0), y1)]
    boxes = [art.bounds(dict(plan, stand=c)) for c in corners]
    b = (min(v[0] for v in boxes), min(v[1] for v in boxes), max(v[2] for v in boxes), max(v[3] for v in boxes))
    w, h = art.ART_SIZE
    scale = min(w / (b[2] - b[0] + 2 * pad), h / (b[3] - b[1] + 2 * pad))
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return (cx - w / scale / 2, cy - h / scale / 2, w / scale, h / scale)


def editor_view(plan):
    """정지 그림의 viewBox와 크기(픽셀): 영상에서 이 함체를 그리는 그림 칸(cabinet_video.ART_CLIP)과 같은 칸·배율."""
    s = art.CABINET_SCALE
    bx, by, _, _ = art.camera_box(plan)
    x0, y0, x1, y1 = art.CLIP
    return (bx + (x0 - art.ART_AT[0]) / s, by + (y0 - art.ART_AT[1]) / s, (x1 - x0) / s, (y1 - y0) / s), (x1 - x0, y1 - y0)


def to_floor(box, px, py, size=art.ART_SIZE):
    """정지 그림의 픽셀 (px, py) → 바닥 좌표 (x, y). 화면(브라우저)의 계산과 같다."""
    sx = box[0] + px * box[2] / size[0]
    sy = box[1] + py * box[3] / size[1]
    u = sx / iso.COS
    return round((u + 2 * sy) / 2, 1), round((2 * sy - u) / 2, 1)


def standable(plan, step=FLOOR_STEP):
    """설 수 있는 바닥 칸의 가운데(scene_plan.blocked 기준)."""
    x0, y0, x1, y1 = plan["plate"]
    r = sp.FOOT[plan["pose"]]
    out = []
    y = y0 + r
    while y <= y1 - r:
        x = x0 + r
        while x <= x1 - r:
            if not sp.blocked((x, y), plan["pose"], plan["shape"], plan["doors"], plan["bench"]):
                out.append((x, y))
            x += step
        y += step
    return out


def floor_svg(plan, step=FLOOR_STEP):
    h = step / 2
    paths = []
    for x, y in standable(plan, step):
        pts = [iso.iso(x - h, y - h, 0.5), iso.iso(x + h, y - h, 0.5), iso.iso(x + h, y + h, 0.5), iso.iso(x - h, y + h, 0.5)]
        paths.append("M" + "L".join(f"{a:.1f} {b:.1f}" for a, b in pts) + "Z")
    return f'<path d="{" ".join(paths)}" fill="{FLOOR}" fill-opacity="0.28"/>'


def ring_svg(stand, color):
    pts = [iso.iso(stand[0] + 22 * math.cos(a), stand[1] + 22 * math.sin(a), 0.6)
           for a in [k * math.pi / 18 for k in range(36)]]
    return f'<path d="M{"L".join(f"{a:.1f} {b:.1f}" for a, b in pts)}Z" fill="none" stroke="{color}" stroke-width="2.5"/>'


def still_png(plan):
    """도착해 멈춘 모습(설비 + 설 수 있는 바닥 + 발밑 원 + 작업자) PNG 바이트, viewBox, 크기(픽셀).
    작업 부품 주황 강조는 영상과 같게 손이 닿을 때만 그린다(닿지 않으면 영상에서도 강조가 없다)."""
    from PIL import Image
    box, (w, h) = editor_view(plan)
    shown = plan if plan["reach"] else dict(plan, placed=[dict(q, active=False) for q in plan["placed"]])
    svg = art.equipment_svg(shown) + floor_svg(plan) + ring_svg(plan["stand"], RING["ok" if plan["reach"] or not plan["work_point"] else "far"]) \
        + art.worker_svg(plan)
    image = iso.render_batch([iso.stage_svg(svg, box, w, h)], w, h)[0]
    back = Image.new("RGBA", image.size, iso.BACKGROUND)
    back.alpha_composite(image)
    data = io.BytesIO()
    back.convert("RGB").save(data, "PNG", optimize=True)
    return data.getvalue(), box, (w, h)


def data_url(png):
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


# ---------------------------------------------------------------- 서버 검사(영상과 같은 규칙)

def runs(steps):
    """이어지는 함체 장면 묶음(iso_video.cabinet_runs와 같은 나누기): [[단계, ...], ...]."""
    out, current = [], []
    last = None
    for index, step in enumerate(steps):
        if step.get("cabinet"):
            if current and last + 1 != index:
                out.append(current)
                current = []
            current.append(step)
            last = index
    if current:
        out.append(current)
    return out


def silent_lengths(steps):
    from ai import iso_video
    return [comic.fit(iso_video.segments(s), [comic.silent_voice(one) for one in iso_video.segments(s)]) for s in steps]


# 영상을 그릴 때 이 까닭이면 그 장면을 지금 방식 그림으로 바꾼다(iso_video.cabinet_runs). 나머지 까닭은 저장만 막는다
DRAW_OFF = ("설비에 가려져요", "걸어갈 길이 없어요", "화면 밖이에요", "글·카드 자리와 겹쳐요")


def check(part, number, stand):
    """편(part: prepare가 돌려준 한 편의 단계들)에서 number단계를 stand에 세울 때 설 수 없는 까닭(없으면 빈 글)."""
    from ai import cabinet_video as cv
    step = next(s for s in part if s["no"] == number)
    plan = step["cabinet"]
    why = sp.stand_reason(plan, stand)
    if why:
        return why
    moved = sp.with_stand(plan, stand)
    plans = [moved if s["no"] == number else s["cabinet"] for s in part if s.get("cabinet")]
    scale, boxes = art.views(plans)
    run = next(r for r in runs(part) if any(s["no"] == number for s in r))
    run_plans = [moved if s["no"] == number else s["cabinet"] for s in run]
    config = sp.load_config(plan["config"])
    try:
        motion = cv.Motion(run, run_plans, config, silent_lengths(run), boxes, scale)
    except ValueError:
        return "걸어갈 길이 없어요"
    index = next(i for i, s in enumerate(run) if s["no"] == number)
    # 이 장면(걸어 들어와 멈춤)과 다음 장면(여기서 걸어 나감)의 모든 프레임을 본다. 영상을 그릴 때(iso_video.cabinet_runs)와
    # 같은 검사라서, 여기서 통과한 자리는 함체 그림으로 그려진다(자세를 바꾸는 0.1초의 가림도 놓치지 않는다)
    if cv.Renderer(motion).occlusion({index, index + 1}):
        return "설비에 가려져요"
    # 걸어 들어와 멈춤·다음 장면으로 걸어 나감의 모든 프레임: 그림 칸 밖, 글·카드 칸과 겹침(영상을 그릴 때와 같은 검사)
    hit = cv.screen_problem(motion, {index, index + 1})
    if hit:
        return hit[2]
    return ""
