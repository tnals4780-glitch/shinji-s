"""Source-grounded planning shared by approval, generation and publication."""
import io
import logging
import math
import re

from ai import iso
from ai.comic import ease


def groups(steps, limit=60):
    parts = []
    for step in steps:
        if step.get("holds"):
            continue
        if not parts or len(parts[-1]) == limit or parts[-1][0]["process"] != step["process"]:
            parts.append([])
        parts[-1].append(step)
    return parts


LABEL = re.compile(r"(?:^|[|;])\s*공정(?:명)?\s*[:：]\s*([^|;\n]+)", re.M)
MARKER = "[공정별 영상]"


def flat(text):
    return "".join(text.split())


def evidence(page, quote):
    """Only associate a heading with a unique quote on its own page."""
    q = flat(quote)
    text = flat(page)
    if not q or text.count(q) != 1:
        return "", False
    start = text.index(q)
    end = start + len(q)
    headings = [(len(flat(page[:m.start()])), m[1].strip()) for m in LABEL.finditer(page)]
    names = [name for pos, name in headings if pos <= start]
    if any(start < pos < end for pos, _ in headings):
        return "", False
    name = names[-1] if names else ""
    if len(name) > 30 or re.fullmatch(r"[-?？…_. ]+|미정|미확인|없음|해당 없음|확인 필요", name):
        name = ""
    return name, True


def operation(text):
    if re.search(r"금지|말고|제외|않|또는|경우|하지|아니|대신|확인|점검|검사|여부|주의|필요|[?]", text):
        return None
    actions = []
    if ("반시계방향" in text and "시계방향" in text.replace("반시계방향", "")) or (
            "아래로" in text and "위로" in text) or ("안쪽" in text and "바깥" in text):
        return None
    if "레버" in text and "스위치" in text:
        if "아래" in text and "내린" in text:
            actions.append(("down", "스위치", "위", "아래"))
        if "위로" in text and "올린" in text:
            actions.append(("up", "스위치", "아래", "위"))
    if all(k in text for k in ("육각", "볼트", "렌치")):
        if "시계방향" in text and "반시계" not in text and "조인" in text:
            actions.append(("tighten", "볼트", "풀림", "조임"))
        if "반시계방향" in text and "푼다" in text:
            actions.append(("unbolt", "볼트", "조임", "풀림"))
    if all(k in text for k in ("사각", "커넥터", "소켓")):
        if "안쪽" in text and re.search("결합|끼운|삽입", text):
            actions.append(("connect", "커넥터", "분리", "결합"))
        if "바깥" in text and re.search("분리|빼낸", text):
            actions.append(("disconnect", "커넥터", "결합", "분리"))
    if all(k in text for k in ("앞덮개", "나사", "드라이버", "왼쪽위", "반시계방향")) and "푼다" in text:
        actions.append(("loosen", "왼쪽 위 나사", "체결", "풀림"))
    if "열린" in text and "필터" in text:
        if "앞으로" in text and re.search("빼낸|당긴", text):
            actions.append(("extract", "필터", "장착", "분리"))
        if "안쪽으로" in text and re.search("넣는|끼운", text):
            actions.append(("insert", "필터", "분리", "장착"))
    return actions[0] if len(actions) == 1 else None


def plan(step, page, state):
    q = step.get("quote", "")
    name, verified = evidence(page, q)
    detail = flat(step.get("detail") or step["title"])
    source = flat(q) if verified else ""
    match = operation(detail) if detail and detail in source else None
    if match and match[0] in ("loosen", "extract", "insert"):
        if not all(k in source for k in ("송풍기", "위쪽경첩", "네모서리", "십자나사")):
            match = None
    if match and any(flat(step.get(k, "")) not in source for k in ("tool", "direction", "part", "spec")):
        match = None
    if match and (re.search(r"여러|모두|각각|[두세네]개|\d+개", detail) or
                  any(word in detail for word in ("토크렌치", "전동", "자동으로"))):
        match = None
    if match and ("로봇셀" in source and match[0] in ("up", "down")):
        match = ("robot_"+match[0], *match[1:])
    target = match[1] if match else None
    state_key = "로봇 셀 스위치" if match and match[0].startswith("robot_") else target
    if match and state.get(state_key, match[2]) != match[2]:
        match = target = None
    before = state.copy()
    if match:
        if "송풍기" in source:
            before["덮개"] = "닫힘" if match[0] == "loosen" else "열림"
        before[state_key] = match[2]
        state.update(before)
        state[state_key] = match[3]
    def found(words):
        return [x for x in words if flat(x) in source]
    return dict(step, process=name, operation=match[0] if match else None,
                equipment=found(("로봇 셀", "송풍기", "컨베이어", "제어반", "스위치")),
                tools=found(("드라이버", "렌치", "펜치", "스패너")),
                components=found(("앞 덮개", "나사", "필터", "볼트", "소켓", "커넥터", "레버")),
                ppe=found(("안전모", "보안경", "장갑", "안전화", "마스크")),
                contact=target, zoom=bool(match), zoom_target=target,
                before=before, after=state.copy(), review=not name or not match)


def cabinets(steps, pages, stands=None):
    """설비 설정(scene_plan)이 있는 매뉴얼: 단계마다 장면 계획을 보고 메모를 남긴다.
    - process_label: 쪽 머리의 공정명(배지에 보여 주기만. process와 편 나누기는 바꾸지 않는다)
    - cabinet: 정해진 동작(9개 동작·로봇 셀)이 아니고 작업 위치가 설정에 있는 단계만 새 함체 그림 계획.
      위치를 모르는 단계는 지금 방식 그림 그대로다(주인 결정 2026-12-31).
    - scene_notes: 장면 계획의 확인 메모(못 알아본 물건, 그림이 없는 물건 등)
    stands: {단계 번호: (x, y)} 관리자가 저장한 작업자 자리. 설정이 없는 매뉴얼은 아무것도 바꾸지 않는다."""
    from ai import scene_plan
    from ai.content import page_number
    stands = stands or {}
    configs = {}
    for step in steps:
        page = pages.get(page_number(step.get("locator")), "")
        number = scene_plan.manual_number(page)
        if number not in configs:
            configs[number] = scene_plan.load_config(number)
        config = configs[number]
        label = scene_plan.process_name(page)
        if label and not step["process"] and len(label) <= 40:
            step["process_label"] = label
        if not config:
            continue
        found = scene_plan.plan(step, page, config, stands.get(step["no"]))
        step["scene_notes"] = found["notes"]
        if step["operation"] is None and found["location"]:
            step["cabinet"] = found
    return steps


def prepare(pdf, steps, stands=None):
    import pdfplumber
    from ai.content import page_number
    pages = {}
    if pdf:
        try:
            with pdfplumber.open(io.BytesIO(pdf)) as doc:
                for step in steps:
                    n = page_number(step.get("locator"))
                    if n and 0 < n <= len(doc.pages) and n not in pages:
                        pages[n] = doc.pages[n-1].extract_text() or ""
        except Exception:
            logging.warning("공정 원문 페이지 대조 불가. 관리자 확인 필요")
    state = {}
    result = [plan(s, pages.get(page_number(s.get("locator")), ""), state)
              for s in steps if not s.get("holds")]
    cabinets(result, pages, stands)
    parts = groups(result)
    for i, part in enumerate(parts, 1):
        for step in part:
            step["part_number"] = i
    return parts


def review_note(parts):
    missing = [str(s["no"]) for group in parts for s in group if not s["process"]]
    still = [str(s["no"]) for group in parts for s in group if not s["operation"]]
    def numbers(ids):
        return ", ".join(ids[:12]) + (" 등" if len(ids) > 12 else "")
    # 설비 설정이 있는 매뉴얼: 그림이 없는 물건·못 알아본 물건을 이름별로 모아 알린다(조용히 빠지지 않게)
    marks = {}
    for group in parts:
        for s in group:
            for note in s.get("scene_notes", ()):
                found = re.match(r"(그림이 없는 물건|못 알아본 물건): (.+?)(?:\(그리지 않음\))?$", note)
                if found:
                    marks.setdefault(f"{found[1]} {found[2]}", []).append(str(s["no"]))
    drawn = [str(s["no"]) for group in parts for s in group if s.get("cabinet") and not s.get("cabinet_off")]
    off = [str(s["no"]) for group in parts for s in group if s.get("cabinet") and s.get("cabinet_off")]
    # 함체 그림으로 그렸지만 손이 작업 위치에 닿지 않는 단계: 영상에서 작업하는 모습 없이 서 있다(팔을 늘이지 않는다)
    far = [s for group in parts for s in group if s.get("cabinet") and not s.get("cabinet_off")
           and s["cabinet"].get("work_point") and not s["cabinet"].get("reach")]
    moved_far = [str(s["no"]) for s in far if s["cabinet"].get("moved")]
    auto_far = [str(s["no"]) for s in far if not s["cabinet"].get("moved")]
    return " ".join(filter(None, [
        f"{numbers(missing)}단계 공정명 관리자 확인 필요." if missing else "",
        f"{numbers(still)}단계 물품·동작 관리자 확인 필요. 원문 중심으로 표시합니다." if still else "",
        f"{numbers(drawn)}단계는 설비 설정의 작업 위치로 함체 장면을 그렸어요(미확인 값은 확인 필요)." if drawn else "",
        f"{numbers(off)}단계는 함체 그림에서 설비가 작업자를 가리는 프레임이 있어 지금 방식 그림으로 만들었어요. "
        "미리보기에서 작업자 위치를 옮기고 영상을 다시 만들면 함체 그림으로 만들 수 있어요." if off else "",
        f"{numbers(moved_far)}단계는 저장한 작업자 자리에서 손이 작업 위치에 닿지 않아, 영상에서 작업하는 모습과 작업 부품 강조 없이 "
        "서 있어요. 미리보기에서 작업자 위치를 옮기고 영상을 다시 만들어 주세요." if moved_far else "",
        f"{numbers(auto_far)}단계는 손이 작업 위치에 닿는 자동 자리를 찾지 못해, 영상에서 작업하는 모습과 작업 부품 강조 없이 "
        "서 있어요. 미리보기에서 작업자 위치를 옮기고 영상을 다시 만들어 주세요." if auto_far else "",
        " ".join(f"{name}({numbers(ids)}단계)." for name, ids in marks.items())]))



FRAMES = 84
VIEW = (-240, -120, 420, 268.8)
SCALE = 2.5
SIZE = (1050, 672)


def switch(action, work, gap):
    robot = action.startswith("robot_")
    level = work if action.endswith("down") else 1-work
    # Existing control housing. The moving lever and grip share face coordinates.
    bx, by = 20, 92
    body = iso.breaker(bx, by, level)
    if robot:
        body = ('<g transform="translate(53 69) scale(.55)">' +
                iso.robot_arm(0, 0, yaw=150) + '</g>' + body)
    x, y = iso.iso(bx+17, by+18, 118-13.5-19*level)
    return body, "", x, y, x-4-gap, y+gap*.4


def mounting_face(x, y):
    """Neutral cutaway in screen coordinates, fixed at the mounting point.

    Short section marks identify a partial surface with no implied fastenings
    or machine features. The lower edge rests on the worker's ground plane.
    """
    top, face, edge = iso.TONES["light"]
    base = 125 - y
    return (f'<g transform="translate({x},{y})" class="mounting-face">'
            f'<path d="M-53 {base-44}l18 -9 111 64 -18 9Z" fill="{edge}" opacity=".52"/>'
            f'<path d="M-48 -81L58 -20V{base+12}L-48 {base-49}Z" fill="{face}"/>'
            f'<path d="M-48 -81l8 -4 106 61 -8 4Z" fill="{top}"/>'
            f'<path d="M58 -20l8 -4V{base+8}l-8 4Z" fill="{edge}"/>'
            f'<path d="M-48 {base-49}l106 61 8 -4" fill="none" stroke="{edge}" stroke-width="1.5"/>'
            '<path d="M-45 -73l97 56M-45 -69l97 56" fill="none" stroke="#E2E5E9" '
            'stroke-width="1" stroke-dasharray="4 3"/></g>')


def wrench_angle(action, work):
    return (work-.5)*56*(1 if action == "tighten" else -1)


def fastener(action, work, gap):
    x, y = -45, -10
    angle = wrench_angle(action, work)
    # Keep the head fixed in its seat while the jaws and grip turn together.
    body = (mounting_face(x, y) +
            f'<g transform="translate({x},{y}) rotate({angle})">'
            '<path d="M-9 0L-4.5 -8H4.5L9 0L4.5 8H-4.5Z" fill="#687889" stroke="#26375F"/>'
            '<path d="M-7 0L-3.5 -6H3.5L7 0L3.5 6H-3.5Z" fill="#AABAC6"/></g>')
    travel = 1.6*gap
    tool = (f'<g transform="translate({x},{y}) rotate({angle}) translate({-travel},0)">'
            '<path d="M-63 -4H-14Q-11 -15 6 -13L10 -8H-5L-10 0L-5 8H10L6 13Q-11 15 -14 4H-63Q-70 0 -63 -4Z" '
            'fill="#91A6B8" stroke="#415769" stroke-width="1.3"/>'
            '<path d="M-60 -2H-17" stroke="#E4ECF2" stroke-width="2"/></g>')
    length = 45+travel
    return body, tool, x, y, x-length*math.cos(math.radians(angle)), y-length*math.sin(math.radians(angle))


def connector(action, work):
    # The rear of the socket sits flush against the section. The orange
    # contact stays at the opening. Fingers stay on the moving plug face.
    distance = 38*(1-work if action == "connect" else work)
    body = (mounting_face(*iso.iso(44, 26, 49)) +
            iso.box(22, 26, 30, 44, 34, 38, "light") +
            iso.on_face("left", 28, 60, 62, '<rect width="32" height="26" fill="#26375F"/>'))
    plug_y = 60+distance
    plug = iso.box(29, plug_y, 37, 30, 26, 24, "metal")
    x, y = iso.iso(44, 60, 49)
    hx, hy = iso.iso(34, plug_y+26, 49)
    return body, plug, x, y, hx, hy


def drawing(action, t, *, focus=False):
    screw = action == "loosen"
    reach = ease((t-.12)/.21)
    work = ease((t-.36)/.41)
    release = ease((t-.8)/.15)
    gap = (20 if screw else 12)*(1-reach+release)
    grip_angle = -30 if screw else 0
    if action in ("down", "up", "robot_down", "robot_up"):
        body, tool, x, y, hx, hy = switch(action, work, gap)
    elif action in ("tighten", "unbolt"):
        grip_angle = wrench_angle(action, work)
        body, tool, x, y, hx, hy = fastener(action, work, gap)
    elif action in ("connect", "disconnect"):
        grip_angle = 30
        body, tool, x, y, hx, hy = connector(action, work)
    elif action in ("source", "stationary_robot"):
        backdrop = ('<g transform="translate(53 69) scale(.55)">' +
                    iso.robot_arm(0, 0, yaw=150) + '</g>') if action == "stationary_robot" else ""
        return iso.stage_svg(backdrop + '<g transform="translate(-90,129)">'+iso.worker(0, 0, "right", None)+'</g>', VIEW, *SIZE), (0, 0)
    elif screw:
        body = iso.blower_body(0, 0, moving=(8, 8))

        x, y = iso.iso(20, 83+6*work, 84)
        tx, ty = x-gap*iso.COS, y+gap*.5
        hx, hy = tx-39*iso.COS, ty+19.5
        body += (f'<g transform="translate({x},{y}) rotate({-270*work})">'
                 '<circle r="5" fill="#687483"/><path d="M-4 0H4M0 -4V4" stroke="#fff" stroke-width="1.3"/></g>')
        tool = (f'<g transform="translate({tx},{ty}) rotate(-30) scale(.65) translate(-78,-6)">'
                + iso.screwdriver_2d() +
                f'<path d="M3 {6+4*math.sin(1.5*math.pi*work)}h28" stroke="#805A14" stroke-width="2"/></g>')
    else:
        body = iso.blower_body(0, 0, cover=1)
        tool = ""
        depth = iso.FILTER_OUT*(work if action == "extract" else 1-work)
        body += iso.filter_unit(22, 70+depth, 28) + iso.blower_cover(0, 0)
        x, y = iso.iso(26, 80+depth, 54)
        hx, hy = x-gap-4, y+gap*.35
    # Two equal links with the elbow below the shoulder-to-grip line.
    sx, sy = -137, -4
    dx, dy = hx-sx, hy-sy
    d = math.hypot(dx, dy)
    h = math.sqrt(max(0, 48**2-d*d/4))
    ex, ey = sx+dx/2-dy*h/d, sy+dy/2+dx*h/d
    # Foreshorten the upper arm as the grip approaches the chest.
    ex = max(sx, ex)
    angle = min(42, math.degrees(math.atan2(y+30, x+153)))
    worker = (f'<g transform="translate(-153,129)">' +
              iso.worker(0, 0, "right", None, -angle, articulated=True) + '</g>')
    arm = (f'<path d="M{sx} {sy}L{ex} {ey}L{hx} {hy}" fill="none" stroke="#26375F" '
           'stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>'
           f'<circle cx="{ex}" cy="{ey}" r="5" fill="#364C74"/>')
    fingers = ''.join(f'<rect x="{i}" y="-6" width="2.9" height="10" rx="1.45" fill="#F1C7A3"/>'
                      for i in (-5, -1.8, 1.4))
    hand = (f'<g transform="translate({hx},{hy}) rotate({grip_angle})">'
            '<ellipse rx="7" ry="6" fill="#DDA985"/>' + fingers +
            '<rect x="-6" y="2" width="11" height="4" rx="2" fill="#F1C7A3"/></g>')
    ring = f'<circle cx="{x}" cy="{y}" r="13" fill="none" stroke="#F58026" stroke-width="2"/>'
    center = ((x+hx)/2, (y+hy)/2) if focus else (x, y)
    return iso.stage_svg(body+worker+arm+tool+ring+hand, VIEW, *SIZE), center


def asset(step):
    if step["operation"]:
        return step["operation"]
    return "stationary_robot" if "로봇 셀" in step["equipment"] else "source"


def render(scene, arts):
    action = asset(scene.step)
    if (action, 0) in arts:
        return
    frames = [drawing(action, i/FRAMES, focus=True) for i in range(FRAMES+1 if scene.step["operation"] else 1)]
    for start in range(0, len(frames), 15):
        batch = frames[start:start+15]
        images = iso.render_batch([svg for svg, _ in batch], *SIZE)
        for i, image in enumerate(images):
            arts[action, start+i] = image, batch[i][1]


def placed(arts, key, factor):
    """본 그림과 놓을 자리. factor가 있으면(함체 장면이 그려지는 편, iso_video.Plan.unified) 배율 SCALE로 그린 그림을
    factor배로 줄여 같은 가운데에 놓는다(작업자 키·주황 고리·설비가 함께 줄고, 움직임·시각은 그대로). 줄인 그림은 저장해 다시 쓴다."""
    art = arts[key][0]
    if not factor:
        return art, (120, 180)
    small = arts.get(("scaled", factor) + key)
    if small is None:
        from PIL import Image
        small = arts[("scaled", factor) + key] = art.resize((round(art.width*factor), round(art.height*factor)), Image.Resampling.LANCZOS)
    return small, (round(120 + SIZE[0]/2 - small.width/2), round(180 + SIZE[1]/2 - small.height/2))


def composite(image, scene, t, arts):
    from PIL import Image, ImageDraw
    p = t/scene.length
    factor = getattr(scene, "art_factor", None)
    if not scene.step["operation"]:
        image.alpha_composite(*placed(arts, (asset(scene.step), 0), factor))
        return
    key = (scene.step["operation"], round(p*FRAMES))
    art, (x, y) = arts[key]
    image.alpha_composite(*placed(arts, key, factor))
    alpha = ease((p-.1)/.12)*ease((.98-p)/.12)
    if alpha:
        cx = round((x-VIEW[0])*SCALE)
        cy = round((y-VIEW[1])*SCALE)
        focus = art.crop((cx-135, cy-84, cx+135, cy+84)).resize((540,336), Image.Resampling.LANCZOS)
        card = Image.new("RGBA", (552,348), "white")
        card.alpha_composite(focus, (6,6))
        ImageDraw.Draw(card).rectangle((0,0,551,347), outline="#F58026", width=5)
        card.putalpha(round(255*alpha))
        image.alpha_composite(card, (1260,520))
