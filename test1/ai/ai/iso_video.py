"""아이소메트릭 교육 영상(기본 방식). 단계마다 한 장면, 1920x1080, 30fps, H.264 + AAC.

- 방식 고르기: .env의 WISYNC_VIDEO_STYLE=iso|comic|slide (기본 iso). iso인데 Chrome/Edge 헤드리스나
  IBM Plex Sans KR 글꼴 파일이 없으면 만화 방식(캐릭터 그림이 없으면 슬라이드)으로 대신 만들고 note에 까닭을 남긴다.
- 그림 고르기(choose): 승인한 단계 글(제목·설명·주의·부품·공구 칸)의 낱말로 로봇 팔·그리퍼·컨베이어·제어반·드라이버·부품·태블릿을 고른다.
  설비가 하나도 맞지 않으면 기본 작업대 + 글. 고른 근거(낱말)는 서버 기록(logging)에 남긴다. 지금 작업하는 부품(그리퍼·부품)만 주황.
- 움직임: 단계 글에 있는 것만. 로봇 팔 회전·컨베이어 이동은 글에 움직임 낱말이 있고 정지·차단 낱말이 없을 때만,
  부품 결합은 결합·조립·끼우는 낱말이 있을 때만, 작업자 점검(고개)은 확인·점검 낱말이 있을 때만.
  그리퍼가 작업 부품이면 손가락만 조금 열어 보인다(주인 승인 장면). 카메라는 처음 2초 천천히 확대, 주의 카드는 부드럽게 나타남.
  장면 사이는 장면 끝 무음 안에서 0.4초 겹쳐 바뀐다. 깜박임·빠른 전환은 없다.
- 글: 단계 번호 배지('N단계'), 제목, 자막(설명 원문, 제목과 같으면 뺀다, 길면 문장·쉼표 단위로 나눠 차례로), 주의 카드(주의 원문).
  화면 글은 check_shown으로 원문·고정 문구만인지 확인한 뒤에 그린다.
- 시간: 만화 방식과 같은 규칙(comic.fit: 음성 길이, 읽을 시간, 주의 읽을 시간, 최소 장면 4.5초, 끝 무음). Windows 음성(Heami).
- 빠르게: 그림(움직임 값별)과 글 층을 브라우저 한 번에 여러 장씩 찍어 두고, 프레임은 Pillow로 겹치기만 한다.
  앞 프레임과 같은 화면이면 다시 겹치지 않고 그대로 보낸다.
"""
import logging
import math
import os
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ai import comic
from ai import content as base
from ai import iso

# 고른 그림과 근거 낱말을 서버 창(기록)에 남긴다. 서버는 root 로거를 따로 설정하지 않아 INFO가 안 보이므로 이 로거만 따로 내보낸다.
record_log = logging.getLogger("wisync.video")
if not record_log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s 영상 그림: %(message)s"))
    record_log.addHandler(_handler)
    record_log.setLevel(logging.INFO)
    record_log.propagate = False
W, H = 1920, 1080
STYLES = ("iso", "comic", "slide")
ZOOM_MAX = 1.04  # 처음 2초 동안 1.00 → 1.04
ZOOM_TIME = 2.0
CAUTION_IN = (1.0, 3.0)  # 주의 카드가 나타나는 때(초)
FADE = 0.4  # 장면 사이 겹쳐 바뀌는 시간(comic.END 무음 안)
CAPTION_MAX = 60  # 자막 한 조각 글자 수(넘으면 쉼표에서 나눈다)
BELT_SPEED = 30  # 컨베이어가 1초에 가는 거리(그림 단위)
MOVE_FPS = 15  # 이어지는 움직임(컨베이어)을 그리는 1초당 장 수
BROWSER_JOBS = 4
SCALE_MAX = 1.7  # 그림을 키우는 가장 큰 배율(물건이 적은 매뉴얼도 작업자가 지나치게 커지지 않게). 배율은 영상 하나에 하나(video_scale)
ART_TOP, ART_BOTTOM = 165, 905  # 그림 자리: 제목 아래 ~ 자막 위
ART_WIDE = (96, 1824)  # 주의가 없을 때 그림 자리(가로). 그림은 화면 가운데
ART_LEFT = (96, 1336)  # 주의가 있을 때 그림 자리(가로). 오른쪽은 주의 카드

PANEL_WORDS = ("제어반", "조작반", "비상정지", "운전 선택 스위치")
# (그림, 낱말들). 단계 글에 낱말이 있으면 그 그림을 놓는다. 맞는 것이 없으면 기본 작업대.
PICTURES = (
    ("robot", ("로봇", "그리퍼")),
    ("conveyor", ("컨베이어",)),
    ("panel", PANEL_WORDS),
    ("screwdriver", ("드라이버",)),
    ("part", ("부품",)),
    ("screws", ("나사",)),
    ("tablet", ("태블릿", "점검표")),
)
# 송풍기 묶음: '송풍기' 낱말이 있거나, 송풍기 매뉴얼에서 아래 낱말(덮개·필터·전원 등)이 있으면 송풍기 본체를 놓는다.
BLOWER_WORDS = ("송풍기",)
BLOWER_MORE = ("팬", "덮개", "필터", "차단기", "전원", "잠금 표지", "폐기함")
BLOWER_PARTS = (("breaker", ("차단기", "잠금 표지", "전원")), ("filter", ("필터",)), ("bin", ("폐기함",)))
# 지금 작업하는 부품(주황, 하나만). 앞의 것이 먼저. 차단기는 '차단기·잠금 표지' 낱말일 때만('전원을 켜고'는 강조 없이 점검)
ACTIVE = (("gripper", ("그리퍼",)), ("part", ("부품",)), ("screws", ("나사",)), ("filter", ("필터",)),
          ("breaker", ("차단기", "잠금 표지")), ("panel", PANEL_WORDS))
FILTER_OUT_WORDS = ("꺼내", "꺼낸", "빼", "뺀")
FILTER_IN_WORDS = ("넣", "끼우", "끼운")
LEVER_DOWN = ("내리", "내린", "내려")
LEVER_UP = ("켜", "올리", "올려")
FAN_SPEED = 90  # 전원을 켠 뒤 팬이 도는 빠르기(도/초, 천천히)
STILL = ("정지", "차단", "멈추", "멈춘", "멈출", "잠금", "끄고", "끈 뒤", "끈다")
EMERGENCY = "비상정지"  # 버튼 이름이라 정지 상태로 보지 않는다. 지금 누르는 문장(STOP_NOW)만 정지
STOP_NOW = re.compile(r"비상정지\s*버튼을\s*(?:누르|누른|눌러)")
MOVES = ("회전", "움직", "이동", "작동")
JOIN = ("결합", "조립", "끼우", "끼운")
CHECK = ("확인", "점검", "살피", "살펴")
NAMES = {"robot": "로봇 셀(로봇 팔+컨베이어+설비 상자)", "conveyor": "컨베이어", "panel": "제어반", "screwdriver": "드라이버",
         "part": "부품", "screws": "나사 묶음", "tablet": "태블릿", "bench": "기본 작업대",
         "blower": "송풍기(팬 창·앞 덮개)", "breaker": "전원 차단기", "filter": "필터", "bin": "폐기함"}


# ---- 방식 고르기 ----
def font_ready():
    return all((iso.FONT_DIR / f"ibm-plex-sans-kr-{s}-{w}-normal.woff2").is_file() for s in ("korean", "latin") for w in (400, 600))


def video_style():
    """(쓸 방식, note에 남길 까닭 또는 ''). iso를 못 쓰면 만화(캐릭터 그림이 없으면 슬라이드)로 대신한다."""
    wanted = os.getenv("WISYNC_VIDEO_STYLE", "").strip().lower() or "iso"
    if wanted not in STYLES:
        logging.warning("WISYNC_VIDEO_STYLE=%s 는 모르는 값이라 iso로 만들어요.", wanted)
        wanted = "iso"
    if wanted != "iso":
        return wanted, ""
    other = "comic" if comic.available() else "slide"
    label = "만화" if other == "comic" else "슬라이드"
    try:
        iso.find_browser()
    except RuntimeError:
        return other, f"이 컴퓨터에서 Chrome/Edge를 찾지 못해 아이소메트릭 대신 {label} 방식으로 만들었어요."
    if not font_ready():
        return other, f"IBM Plex Sans KR 글꼴 파일이 없어 아이소메트릭 대신 {label} 방식으로 만들었어요."
    return "iso", ""


# ---- 그림 고르기 ----
def step_words(step):
    return " ".join(str(step.get(key) or "") for key in ("title", "detail", "caution", "part", "tool"))


def has(text, words):
    return next((w for w in words if w in text), None)


def still_word(text):
    """설비를 멈춘 채로 둘 까닭이 되는 낱말. '비상정지'(버튼 이름)는 빼고 보며, '비상정지 버튼을 누른다'처럼
    지금 멈추게 하는 문장만 정지로 본다('비상정지 버튼을 풀어'는 정지 아님)."""
    now = STOP_NOW.search(text)
    if now:
        return now.group(0)
    return has(text.replace(EMERGENCY, ""), STILL)


def manual_context(steps):
    """매뉴얼 전체에서 본 설비 묶음: 'robot'(로봇·그리퍼 낱말), 'blower'(송풍기 낱말). 한 단계 글에 설비 이름이 없어도
    (예: '전원을 켜고', '제어반의 스위치를') 그 매뉴얼의 설비 안에서 하는 일이므로 같은 묶음으로 그린다."""
    found = set()
    for step in steps:
        text = step_words(step)
        if has(text, ("로봇", "그리퍼")):
            found.add("robot")
        if has(text, BLOWER_WORDS):
            found.add("blower")
    return frozenset(found)


def blower_state(text, items):
    """송풍기 묶음의 상태와 움직임(글에 있는 것만): 덮개(닫힘·열림·닫기), 필터(빼기·넣기), 차단기 손잡이(내리기·올리기),
    잠금 표지, 팬 회전(전원을 켤 때만), 필터 화살표·낡은 얼룩."""
    state = {"cover": "closed", "filter": None, "lever": None, "tag": "잠금 표지" in text, "fan": False,
             "arrow": "화살표" in text, "dirty": "낡" in text}
    if "filter" in items:
        state["filter"] = "out" if has(text, FILTER_OUT_WORDS) else "in" if has(text, FILTER_IN_WORDS) else "slot"
        state["cover"] = "open"  # 필터를 꺼내거나 넣으려면 덮개가 열려 있어야 한다(여는 움직임은 글에 없어 그리지 않는다)
    if "덮개" in text and has(text, ("닫",)):
        state["cover"] = "close"
    if "breaker" in items:
        state["lever"] = "down" if has(text, LEVER_DOWN) else "up" if has(text, LEVER_UP) else None
    return state


def choose(step, context=()):
    """단계 글로 그림과 움직임을 고른다. context는 매뉴얼 전체의 설비 묶음(manual_context). 돌려주는 값:
    items(고른 그림), words(그림별 근거 낱말), active(주황), still(설비 정지), moving, join, check, tablet, picture(기록용 이름),
    state(송풍기 묶음 상태, 없으면 {})."""
    text = step_words(step)
    items, words = [], {}
    blower = has(text, BLOWER_WORDS) or ("blower" in context and has(text, BLOWER_MORE))
    if blower:
        items.append("blower")
        words["blower"] = blower if blower in BLOWER_WORDS else f"{blower}(송풍기 매뉴얼)"
        for name, keys in BLOWER_PARTS:
            found = has(text, keys)
            if found:
                items.append(name)
                words[name] = found
    for name, keys in PICTURES:
        found = has(text, keys)
        if found:
            items.append(name)
            words[name] = found
    if "panel" in items and "robot" in context and "robot" not in items:  # 로봇 셀 안의 제어반
        items.insert(items.index("panel"), "robot")
        words = {"robot": f"{words['panel']}(로봇 셀 매뉴얼)", **words}
    if "robot" in items and "screws" in items:  # 로봇 셀에서는 나사를 따로 그리지 않는다(그리퍼의 나사)
        items.remove("screws")
        words.pop("screws")
    active = next((name for name, keys in ACTIVE if has(text, keys) and (name in items or (name == "gripper" and "robot" in items))),
                  None)
    still = still_word(text)
    equipment = [name for name in items if name in ("robot", "conveyor", "panel", "blower")]
    names = {**NAMES, "screws": "덮개 나사"} if blower else NAMES  # 송풍기에서는 나사를 앞 덮개 모서리에 그린다
    picture = [names[name] for name in items] if equipment else [NAMES["bench"], *(names[n] for n in items)]
    state = blower_state(text, items) if blower else {}
    if state:
        state["fan"] = state["lever"] == "up" and not still
    return {"items": [n for n in items if n != "tablet"], "words": words, "active": active, "still": still,
            "moving": None if still else has(text, MOVES), "join": has(text, JOIN) if {"part", "screws"} & set(items) else None,
            "check": has(text, CHECK), "tablet": "tablet" in items, "picture": picture, "state": state}


def pose(choice, t, length):
    """장면 시각 t의 움직임 값. 단계 글에 맞는 움직임만 넣는다."""
    p = {"yaw": 126, "open": 10, "look": 6, "belt": 0.0, "drop": 0.0}
    if choice["active"] == "gripper":
        p["open"] = 10 + 4 * comic.ease((t - 0.3 * length) / (0.2 * length))
    if choice["check"]:
        down = -14 if choice["tablet"] else -6
        p["look"] = 6 + (down - 6) * comic.ease((t - 0.5 * length) / (0.2 * length))
    if choice["moving"] and "robot" in choice["items"]:
        p["yaw"] = 70 + 56 * comic.ease((t - 0.15 * length) / (0.45 * length))
    if choice["moving"] and "conveyor" in choice["items"]:
        p["belt"] = math.floor(t * MOVE_FPS) / MOVE_FPS * BELT_SPEED
    if choice["join"]:
        p["drop"] = 40 * (1 - comic.ease((t - 0.2 * length) / (0.4 * length)))
    out = {"yaw": round(p["yaw"]), "open": round(p["open"] * 4) / 4, "look": round(p["look"] * 2) / 2,
           "belt": round(p["belt"]), "drop": round(p["drop"])}
    state = choice.get("state")
    if state:
        out.update(blower_pose(state, t, length))
    return out


def blower_pose(state, t, length):
    """송풍기 묶음 움직임: 차단기 손잡이(처음 10~30%), 잠금 표지(손잡이를 내린 뒤 나타남), 팬(손잡이를 올린 뒤 천천히),
    덮개 닫기(10~40%), 필터 빼기·넣기(10~75%). 값은 그림 수가 너무 많아지지 않게 끊어 둔다."""
    lever = {"down": comic.ease((t - 0.1 * length) / (0.2 * length)),
             "up": 1 - comic.ease((t - 0.1 * length) / (0.2 * length))}.get(state["lever"], 0.0)
    tag = 0
    if state["tag"]:
        tag = int(state["lever"] != "down" or t >= 0.35 * length)
    fan = 0.0
    if state["fan"]:
        spin = max(0.0, t - 0.35 * length)
        fan = (math.floor(spin * MOVE_FPS) / MOVE_FPS * FAN_SPEED) % (360 / iso.FAN_BLADES)
    cover = {"open": iso.COVER_OPEN, "close": iso.COVER_OPEN * (1 - comic.ease((t - 0.1 * length) / (0.3 * length)))}.get(
        state["cover"], 0.0)
    move = 0.0
    if state["filter"] in ("out", "in"):
        move = min(max((t - 0.1 * length) / (0.65 * length), 0.0), 1.0)
        move = comic.ease(move) if state["filter"] == "in" else move
    return {"lever": round(lever * 20) / 20, "tag": tag, "fan": round(fan), "cover": round(cover / 5) * 5,
            "filter": round(move * 40) / 40}


# ---- 글 ----
def badge_text(steps, index):
    no = steps[index]["no"]
    if steps[index].get("part_number"):
        # 공정명: 편 나누기에 쓰는 process가 없으면 쪽 머리의 공정명(process_label, 보여 주기만)을 쓴다
        name = steps[index]["process"] or steps[index].get("process_label") or "공정명 확인 필요"
        return f'{steps[index]["part_number"]}편 · {name} · {no}단계'
    return f"{no}단계" if base.in_order(steps) else f"{no}단계 ({index + 1}/{len(steps)})"


def caption_pieces(step):
    """자막 조각: 제목·주의와 같은 줄을 뺀 설명 원문(body_lines). 줄바꿈으로 끊긴 문장은 잇고, 문장 단위로, 길면 쉼표 단위로 나눈다.
    제목과 같으면 []."""
    pieces, lines = [], []
    for line in base.body_lines(step, False):  # PDF 줄바꿈으로 끊긴 문장은 다음 줄과 잇는다
        if lines and not re.search(r"[.!?:]$", lines[-1]):
            lines[-1] = f"{lines[-1]} {line.strip()}"
        else:
            lines.append(line.strip())
    for line in lines:
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            if len(sentence) <= CAPTION_MAX:
                pieces.append(sentence)
                continue
            current = ""
            for part in re.split(r"(?<=,)\s+", sentence):
                if current and len(current) + 1 + len(part) > CAPTION_MAX:
                    pieces.append(current)
                    current = part
                else:
                    current = f"{current} {part}".strip()
            if current:
                pieces.append(current)
    if "operation" in step:
        # 공정 장면(PDF로 만든 영상)은 화면 폭을 재서 낱말 경계(쉼표, 띄어쓰기)에서만 나눈다. 예전의 40자 자르기는
        # 낱말 중간에서 끊겼다("…3EA를 L"). 글자는 바꾸지 않는다.
        return [q for p in pieces if p.strip() for q in split_line(p.strip())]
    return [p for p in pieces if p.strip()]


CAPTION_FONT = 34  # 공정 장면 자막 글자 크기(px). 글 층 style과 같다
CAPTION_WIDTH = 1500  # 자막 한 줄 폭 한도(px). 자막 칸 안쪽 폭 1656px보다 여유를 둔다


def text_width(text, size=CAPTION_FONT):
    """IBM Plex Sans KR 기준 대략 폭(px). 넉넉하게 잡는다(넘치면 칸 안에서 띄어쓰기로 줄이 바뀔 뿐 낱말은 안 끊긴다)."""
    em = 0.0
    for ch in text:
        if "\uac00" <= ch <= "\ud7a3" or "\u3131" <= ch <= "\u318e" or ord(ch) > 0x2e80:
            em += 1.0
        elif ch == " ":
            em += 0.26
        elif ch.isupper() or ch.isdigit():
            em += 0.64
        elif ch.isalpha():
            em += 0.55
        else:
            em += 0.38
    return em * size


def _tokens(text):
    """띄어쓰기 단위. 쉼표·마침표만 있는 조각(예: 'LF99 ,'의 ',')은 앞 낱말에 붙여 혼자 줄 첫머리에 오지 않게 한다."""
    out = []
    for word in text.split():
        if out and not any(ch.isalnum() for ch in word):
            out[-1] = f"{out[-1]} {word}"
        else:
            out.append(word)
    return out


def split_line(text, width=CAPTION_WIDTH):
    """한 줄에 들어가면 그대로. 아니면 쉼표 뒤, 그다음 띄어쓰기에서 가장 적은 줄 수로 고르게 나눈다(품번·낱말은 통째로)."""
    if text_width(text) <= width:
        return [text]
    parts = [p for p in re.split(r"(?<=,)\s+", text) if p]
    if len(parts) > 1 and all(text_width(p) <= width for p in parts):
        out, current = [], ""
        for part in parts:
            joined = f"{current} {part}".strip()
            if current and text_width(joined) > width:
                out.append(current)
                current = part
            else:
                current = joined
        return out + [current]
    words = _tokens(text)
    for n in range(2, len(words) + 1):
        target = text_width(text) / n
        out, current = [], ""
        for word in words:
            joined = f"{current} {word}".strip()
            if current and (text_width(joined) > width or (text_width(joined) > target * 1.15 and len(out) < n - 1)):
                out.append(current)
                current = word
            else:
                current = joined
        out.append(current)
        if len(out) <= n and all(text_width(p) <= width for p in out):
            return out
    return words


def segments(step):
    """말할 조각: 제목, 자막 조각들, 주의. 시간 규칙은 comic.fit."""
    found = [comic.Segment("host", str(step["title"]).strip(), "start")]
    found += [comic.Segment("explainer", piece, "plain") for piece in caption_pieces(step)]
    caution = str(step.get("caution") or "").strip()
    if caution:
        found.append(comic.Segment("safety", f"주의: {caution}", "caution"))
    return found


def allowed(text, steps):
    text = str(text).strip()
    if text in {badge_text(steps, n) for n in range(len(steps))}:
        return True
    return comic.allowed(text, steps)


def check_shown(shown, steps):
    """화면 글이 모두 배지('N단계')이거나 승인 단계 원문(comic.allowed)인지. 아니면 ValueError."""
    bad = [text for text in dict.fromkeys(shown) if not allowed(text, steps)]
    if bad:
        logging.error("영상 화면 글이 승인한 단계에 없어요: %s", bad[:5])
        raise ValueError(comic.UNKNOWN_TEXT)


# ---- 장면 ----
def fit_scale(box, caution):
    """물건 경계(box)가 그림 자리(확대 끝 크기 포함)에 꼭 들어가는 배율."""
    x0, x1 = ART_LEFT if caution else ART_WIDE
    return min((x1 - x0) / ZOOM_MAX / box[2], (ART_BOTTOM - ART_TOP) / ZOOM_MAX / box[3])


def video_scale(scenes):
    """한 영상의 모든 장면이 함께 쓰는 배율: 가장 큰 장면(주의 카드 자리 포함)이 들어가는 배율, SCALE_MAX까지.
    작업자·설비가 장면마다 같은 크기로 보인다. 작은 장면은 바닥판이 물건에 맞춰 줄어 있어 가운데에 놓이고 여백이 넓어진다."""
    return min([SCALE_MAX] + [fit_scale(scene.box, bool(scene.caution)) for scene in scenes])


def place(box, caution, scale=None):
    """그림 자리(왼쪽, 위, 너비, 높이). 물건 경계(box)를 scale배로 그려 가운데에 둔다(scale이 없으면 이 장면만 꽉 차게, SCALE_MAX까지).
    주의가 없으면 화면 가운데, 있으면 주의 카드 왼쪽 자리의 가운데."""
    x0, x1 = ART_LEFT if caution else ART_WIDE
    if scale is None:
        scale = min(fit_scale(box, caution), SCALE_MAX)
    w, h = box[2] * scale, box[3] * scale
    return ((x0 + x1) / 2 - w / 2, (ART_TOP + ART_BOTTOM) / 2 - h / 2, w, h)


def worker_pixels(scale):
    """작업자 키(화면 픽셀, 확대 전)."""
    return iso.WORKER_HEIGHT * scale


def blower_moves(state):
    """기록용 송풍기 움직임 이름."""
    if not state:
        return []
    return [("차단기 내리기", state["lever"] == "down"), ("차단기 올리기", state["lever"] == "up"),
            ("잠금 표지 달기", state["tag"] and state["lever"] == "down"), ("팬 천천히 돎", state["fan"]),
            ("덮개 닫기", state["cover"] == "close"), ("필터 빼기", state["filter"] == "out"),
            ("필터 넣기", state["filter"] == "in")]


class Scene:
    def __init__(self, number, step, badge, context=()):
        self.number, self.step, self.badge = number, step, badge
        self.choice = choose(step, context)
        self.segments = segments(step)
        self.pieces = caption_pieces(step)
        self.caution = str(step.get("caution") or "").strip()
        self.length = self.start = 0.0
        self.box = iso.stage_box(self.choice["items"], self.choice["active"], state=self.choice["state"])
        self.rect = None  # Plan이 영상 배율(video_scale)로 정한다

    def texts(self):
        out = [self.badge, str(self.step["title"]).strip(), *self.pieces]
        if self.caution:
            out.append(f"주의: {self.caution}")
        return out

    def caption_index(self, t):
        """지금 보일 자막 조각 번호(조각이 없으면 None). 제목을 말하는 동안은 첫 조각을 미리 보인다."""
        if not self.pieces:
            return None
        index = 0
        for one in self.segments:
            if one.kind == "plain" and t >= one.start:
                index = self.segments.index(one) - 1
        return min(max(index, 0), len(self.pieces) - 1)


class Plan:
    """장면 시간을 정하고(comic.fit) 그림·글 층을 미리 찍어 두었다가 frame(장면, 시각)으로 겹친다."""

    def __init__(self, steps, voices=None, shown=None):
        self.shown = shown if shown is not None else []
        self.context = manual_context(steps)
        self.scenes = [Scene(n, step, badge_text(steps, n), self.context) for n, step in enumerate(steps)]
        arrow = False  # 화살표가 있는 새 필터를 넣은 뒤의 장면에서는 끼워 둔 필터에도 화살표가 보인다
        for scene in self.scenes:
            state = scene.choice["state"]
            if state:
                state["slot_arrow"] = arrow
                arrow = arrow or (state["filter"] == "in" and state["arrow"])
        self.scale = video_scale(self.scenes)  # 모든 장면이 같은 배율(작업자 키가 같게)
        for scene in self.scenes:
            scene.rect = place(scene.box, bool(scene.caution), self.scale)
        at = 0.0
        for scene in self.scenes:
            said = [voices.pop(0) if voices else comic.silent_voice(one) for one in scene.segments]
            scene.length, scene.start = comic.fit(scene.segments, said), at
            at += scene.length
            self.shown.extend(scene.texts())
        self.total = round(at, 1)
        self.arts, self.layers, self.cautions = {}, {}, {}
        self.last_key = self.last_bytes = None
        self.firsts = {}
        self.cabinet = cabinet_runs(self.scenes)  # {장면 번호: (Renderer, 묶음 안 번호)}
        # 함체 장면이 하나라도 그려지는 편: 지금 방식 장면(9개 동작·로봇 셀·작업자만 그림)도 함체 배율로 줄여 한 편의 작업자 키를
        # 같게 한다(주인 결정 2026-12-31). 함체 장면이 없거나 모두 지금 방식으로 바뀐 편은 예전 배율 그대로(프레임이 같다)
        self.unified = bool(self.cabinet)
        factor = None
        if self.unified:
            from ai import cabinet_art
            from ai import process_preview
            factor = cabinet_art.CABINET_SCALE / process_preview.SCALE
        for scene in self.scenes:
            scene.art_factor = factor if "operation" in scene.step and not self.is_cabinet(scene) else None

    def is_cabinet(self, scene):
        return scene.number in self.cabinet

    def record(self):
        """고른 그림과 근거 낱말을 서버 기록에 남기고 표 줄로 돌려준다."""
        rows = []
        if self.unified:
            from ai import cabinet_art
            record_log.info("편 배율: 함체 장면이 그려져 모든 장면을 배율 %.2f(작업자 키 %.0fpx)로 맞춰요",
                            cabinet_art.CABINET_SCALE, iso.WORKER_HEIGHT * cabinet_art.CABINET_SCALE)
        for scene in self.scenes:
            if self.is_cabinet(scene):
                c = scene.step["cabinet"]
                row = {"no": scene.step["no"], "cabinet": c["view"], "stand": c["stand"], "moved": c["moved"],
                       "reach": c["reach"], "contact": c["contact"], "notes": c["notes"], "locator": scene.step.get("locator")}
                record_log.info("함체 장면 %s", row)
                rows.append(row)
                continue
            if "operation" in scene.step:
                row = {key: scene.step[key] for key in ("no", "process", "operation", "contact", "locator")}
                record_log.info("검토 장면 %s", row)
                rows.append(row)
                continue
            c = scene.choice
            moves = [name for name, on in (("그리퍼 손가락", c["active"] == "gripper"),
                                           ("작업자 점검", bool(c["check"])),
                                           ("로봇 팔 회전", bool(c["moving"]) and "robot" in c["items"]),
                                           ("컨베이어 이동", bool(c["moving"]) and "conveyor" in c["items"]),
                                           ("부품 결합", bool(c["join"])),
                                           *blower_moves(c["state"])) if on]
            row = {"no": scene.step["no"], "picture": c["picture"], "words": c["words"],
                   "active": c["active"], "still": c["still"], "moves": moves, "scale": round(self.scale, 3)}
            record_log.info("%s단계 배율 %.2f(작업자 키 %.0fpx), %s, 근거 낱말: %s, 주황: %s, 설비 정지 낱말: %s, 움직임: %s",
                            row["no"], self.scale, worker_pixels(self.scale),
                            "+".join(c["picture"]), c["words"] or "없음(기본 작업대)", c["active"], c["still"], moves or "확대만")
            rows.append(row)
        return rows

    def frame_keys(self, scene):
        return [(scene.number, tuple(sorted(pose(scene.choice, k / base.FPS, scene.length).items())))
                for k in range(round(scene.length * base.FPS))]

    def prepare(self, progress, steps_total):
        """장면마다 필요한 그림(움직임 값별)과 글 층을 찍는다. 같은 값은 한 번만."""
        for scene in self.scenes:
            progress(f"영상 그림을 그리고 있어요 ({scene.number + 1}/{steps_total})")
            if self.is_cabinet(scene):
                continue  # 함체 장면은 아래에서 묶음마다 한꺼번에 그린다
            if "operation" in scene.step:
                from ai.process_preview import render
                render(scene, self.arts)
                self.prepare_text(scene)
                continue
            keys = list(dict.fromkeys(self.frame_keys(scene)))
            w, h = round(scene.rect[2] * ZOOM_MAX), round(scene.rect[3] * ZOOM_MAX)
            cells = [iso.stage_svg(iso.stage(scene.choice["items"], dict(key[1]), scene.choice["active"], scene.choice["tablet"],
                                             scene.choice["state"]),
                                   scene.box, w, h) for key in keys]
            per = max(1, (3840 // w) * (3840 // h))
            chunks = [list(range(i, min(i + per, len(cells)))) for i in range(0, len(cells), per)]
            with ThreadPoolExecutor(BROWSER_JOBS) as pool:
                done = list(pool.map(lambda idx: iso.render_batch([cells[i] for i in idx], w, h), chunks))
            for idx, images in zip(chunks, done):
                for i, image in zip(idx, images):
                    self.arts[keys[i]] = image
            self.prepare_text(scene)
        for renderer in dict.fromkeys(r for r, _ in self.cabinet.values()):
            renderer.prepare(lambda text: progress(f"함체 장면: {text}"))

    def prepare_text(self, scene):
        title = str(scene.step["title"]).strip()
        texts = [iso.text_layer(scene.badge, title, piece) for piece in (scene.pieces or [None])]
        if "operation" in scene.step:
            texts = [text + "<style>.h{height:120px;top:32px}.t,.n{overflow-wrap:anywhere;word-break:break-all}.t{font-size:"
                     + ("20" if len(title) > 145 else "24" if len(title) > 60 else "36" if len(title) > 30 else "46")
                     + "px}.n{max-width:620px;font-size:32px}.p{word-break:keep-all;font-size:34px}</style>"
                     for text in texts]
        for n in range(0, len(texts), 4):
            for i, image in enumerate(iso.render_batch(texts[n:n+4], W, H, cols=2)):
                self.layers[(scene.number, n+i if scene.pieces else None)] = image
        if scene.caution:
            cards = self.cautions[scene.number] = []
            size = 30 if "operation" in scene.step else len(scene.caution)
            for i in range(0, len(scene.caution), size):
                card = iso.text_layer("", "", None, scene.caution[i:i+size])
                if "operation" in scene.step:
                    card += "<style>.w{background:#FFF2BD;top:192px;width:540px}.wt{word-break:break-all;line-height:1.25}</style>"
                image = iso.render_batch([card], W, H)[0]
                box = image.getbbox()
                if box:
                    cards.append((image.crop(box), box[:2]))

    def compose(self, scene, t):
        from PIL import Image
        if self.is_cabinet(scene):
            renderer, index = self.cabinet[scene.number]
            self.last_key = None
            return renderer.compose(renderer.m.scenes[index], t)
        p = pose(scene.choice, t, scene.length)
        art_key = (scene.number, tuple(sorted(p.items())))
        zoom = 1 + (ZOOM_MAX - 1) * comic.ease(t / ZOOM_TIME)
        zoom = round(zoom, 4)
        caption = scene.caption_index(t)
        show = round(comic.ease((t - CAUTION_IN[0]) / (CAUTION_IN[1] - CAUTION_IN[0])), 3) if scene.caution else 0
        key = (art_key, zoom, caption, show, t if "operation" in scene.step else None)
        if key == self.last_key:
            return self.last_bytes
        image = Image.new("RGBA", (W, H), iso.BACKGROUND)
        if "operation" in scene.step:
            from ai.process_preview import composite
            composite(image, scene, t, self.arts)
        else:
            self.draw_stage(image, scene, art_key, zoom)
        image.alpha_composite(self.layers[(scene.number, caption)])
        card = self.cautions.get(scene.number)
        if card and show > 0:
            start = scene.segments[-1].start
            elapsed = max(0, t-start)/max(.01, scene.length-start)
            piece, (px, py) = card[min(len(card)-1, int(elapsed*len(card)))]
            if show < 1:
                piece = piece.copy()
                piece.putalpha(piece.getchannel("A").point(lambda v: round(v * show)))
            image.alpha_composite(piece, (px, round(py + (1 - show) * 16)))
        data = image.convert("RGB").tobytes()
        self.last_key, self.last_bytes = key, data
        return data

    def draw_stage(self, image, scene, art_key, zoom):
        from PIL import Image
        art = self.arts[art_key]
        if zoom < ZOOM_MAX - 1e-6:
            factor = zoom / ZOOM_MAX
            art = art.resize((round(art.width * factor), round(art.height * factor)), Image.BILINEAR)
        left, top, w, h = scene.rect
        cx, cy = left + w / 2, top + h / 2  # 확대 중심: 그림 가운데
        x = round(cx - w * zoom / 2)
        y = round(cy - h * zoom / 2)
        image.alpha_composite(art, (max(x, 0), max(y, 0)), (max(-x, 0), max(-y, 0)))

    def frames(self):
        from PIL import Image
        for number, scene in enumerate(self.scenes):
            if self.is_cabinet(scene):
                # 함체 장면: 같은 묶음의 다음 장면과는 Renderer가 겹쳐 바꾼다(공구 바꾸기 포함). 묶음 끝에서 다음이
                # 기존 방식 장면이면 그 첫 화면과 같은 FADE초로 겹쳐 바뀐다.
                renderer, index = self.cabinet[scene.number]
                following = self.scenes[number + 1] if number + 1 < len(self.scenes) else None
                outside = following is not None and index + 1 == len(renderer.m.scenes)
                first = (lambda f=following: Image.frombytes("RGB", (W, H), self.compose(f, 0.0))) if outside else None
                for _, k, data in renderer.scene_frames(index, first):
                    yield number, k, data
                self.last_key = None
                continue
            count = round(scene.length * base.FPS)
            fade_from = count - round(FADE * base.FPS)
            for k in range(count):
                data = self.compose(scene, k / base.FPS)
                if number + 1 < len(self.scenes) and k >= fade_from:
                    following = self.scenes[number + 1]
                    if number + 1 not in self.firsts:
                        first = self.compose(following, 0.0)
                        self.firsts = {number + 1: Image.frombytes("RGB", (W, H), first)}
                        self.last_key = None
                    now = Image.frombytes("RGB", (W, H), data)
                    p = comic.ease((k - fade_from + 1) / (count - fade_from))
                    data = Image.blend(now, self.firsts[number + 1], p).tobytes()
                    self.last_key = None
                yield number, k, data


def cabinet_runs(scenes):
    """설비 설정의 함체 장면(step['cabinet'])을 이어지는 묶음으로 나눠 묶음마다 cabinet_video.Motion·Renderer를 만든다.
    배율과 화면 칸은 이 편의 함체 장면 모두로 정한다(같은 함체는 같은 화면). 장면 시간·자막·배지는 기존 장면과 같다.
    함체 장면이 없으면 빈 dict(기존 영상 흐름 그대로).
    함체 그림으로 바르게 그릴 수 없는 장면(설비가 작업자 앞을 가려야 하는 프레임, 걸어갈 길 없음)은 영상을 멈추지 않고
    그 장면만 지금 방식 그림으로 바꾸고 step['cabinet_off']에 까닭을 적는다(관리자 메모로 알린다). 남은 장면으로 묶음을 다시 짠다."""
    if not any(scene.step.get("cabinet") for scene in scenes):
        return {}
    from ai import cabinet_art, cabinet_video, scene_plan
    off = {}
    while True:
        marked = [scene for scene in scenes if scene.step.get("cabinet") and scene.number not in off]
        out = {}
        if not marked:
            break
        scale, boxes = cabinet_art.views([scene.step["cabinet"] for scene in marked])
        runs, current = [], []
        for scene in marked:
            if current and current[-1].number + 1 != scene.number:
                runs.append(current)
                current = []
            current.append(scene)
        runs.append(current)
        again = False
        for run in runs:
            config = scene_plan.load_config(run[0].step["cabinet"]["config"])
            try:
                motion = cabinet_video.Motion([s.step for s in run], [s.step["cabinet"] for s in run], config,
                                              [s.length for s in run], boxes, scale, badges=[s.badge for s in run])
            except ValueError as err:
                off.update({s.number: f"함체 그림의 움직임을 정하지 못했어요({err})" for s in run})
                again = True
                break
            for one, scene in zip(motion.scenes, run):
                if one.pieces != scene.pieces:
                    raise ValueError(f"{scene.step['no']}단계 함체 장면의 자막 조각이 기존 장면과 달라요.")
                one.segments = scene.segments  # 말 시각(comic.fit 결과)을 그대로 쓴다
            renderer = cabinet_video.Renderer(motion)
            hit = renderer.occlusion()
            if hit:
                index, t, name = hit
                off[run[index].number] = f"{t:.1f}초에 {name}이 작업자 앞을 가려야 해요"
                again = True
                break
            # 함체 사이 걷기까지 모든 프레임: 작업자가 그림 칸 밖으로 나가거나 제목·자막·카드 칸과 겹치면 그 장면을 바꾼다
            hit = cabinet_video.screen_problem(motion)
            if hit:
                index, t, why = hit
                off[run[index].number] = f"{t:.1f}초에 작업자가 " + ("그림 칸 밖으로 나가요" if why == cabinet_video.OFF_CLIP
                                                                    else "제목·자막·카드 자리와 겹쳐요")
                again = True
                break
            for index, scene in enumerate(run):
                out[scene.number] = (renderer, index)
        if not again:
            break
    for scene in scenes:
        if scene.number in off:
            scene.step["cabinet_off"] = off[scene.number]
            logging.warning("영상 그림: %s단계는 함체 그림 대신 지금 방식 그림으로 만들어요: %s", scene.step["no"], off[scene.number])
    return out


def make_video(manual, steps, video_path, progress, shown=None):
    ffmpeg = base.ffmpeg_path()
    video_path = Path(video_path)
    with tempfile.TemporaryDirectory(prefix="wisync-iso-", dir=video_path.parent, ignore_cleanup_errors=True) as name:
        folder = Path(name)
        progress("영상 화면을 만들고 있어요.")
        said = [one.say for step in steps for one in segments(step)]
        progress("음성을 만들고 있어요.")
        wavs = base.speak_texts(said, folder, comic.SPEED)
        voices = [comic.voice_seconds(w) for w in wavs] if wavs else None
        plan = Plan(steps, voices, shown)
        check_shown(plan.shown, steps)  # 그리기 전에
        plan.record()
        plan.prepare(progress, len(steps))
        comic.write_audio(plan, wavs, folder / "voice.wav")
        total = plan.total
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                   "-r", str(base.FPS), "-i", "-", "-i", str(folder / "voice.wav"), "-map", "0:v", "-map", "1:a",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", str(base.FPS),
                   "-c:a", "aac", "-b:a", "96k", "-t", f"{total:.1f}", "-movflags", "+faststart", "-f", "mp4", str(video_path)]
        errors = open(folder / "ffmpeg.log", "wb")
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors)
        late = threading.Event()

        def too_late():
            late.set()
            process.kill()

        killer = threading.Timer(base.ffmpeg_limit(300 + 20 * total), too_late)
        killer.start()
        try:
            shown_scene = -1
            for number, _, data in plan.frames():
                if number != shown_scene:
                    shown_scene = number
                    progress(f"영상 장면을 만들고 있어요 ({number + 1}/{len(steps)})")
                process.stdin.write(data)
            process.stdin.close()
            process.wait()
        except OSError:
            comic.stop(process)
        except BaseException:
            comic.stop(process)
            raise
        finally:
            killer.cancel()
            errors.close()
        if late.is_set():
            raise ValueError(base.TOO_LONG)
        if process.returncode:
            logging.error("ffmpeg 오류(아이소메트릭 영상): %s", (folder / "ffmpeg.log").read_bytes().decode("utf-8", "replace")[-1000:])
            raise ValueError("영상을 합치지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.")
        if not video_path.is_file() or not video_path.stat().st_size:
            raise ValueError("영상을 합치지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.")
    scenes = [{"no": scene.step["no"], "start": round(scene.start, 1), "end": round(scene.start + scene.length, 1)}
              for scene in plan.scenes]
    return scenes, total, bool(wavs)
