"""캐릭터 4명이 나오는 만화풍 교육 영상. 캐릭터 그림(assets/characters)이 있을 때만 쓰고, 없으면 content.py의 기존 방식이다.

- 글: 말풍선 글은 승인한 단계의 title/detail/spec/tool/part/caution/condition/direction/locator 원문만 쓴다.
  새로 쓰는 글은 FIXED(효과 글자, "!!", 마지막 문구)와 "STEP n/N" 배지, 칸 이름(규격·공구·주의·원문 등)뿐이다.
- 역할: 진행자(host)=단계 제목, 설명 담당(explainer)=작업 설명·규격·공구·부품, 안전 담당(safety)=주의(있을 때만),
  점검 담당(checker)=조건·방향(있을 때만). 원문 위치(locator)는 읽지 않고 캐릭터 왼쪽 아래 꼬리표로 장면 내내 보인다.
  마지막 단계 장면 끝에 4명이 함께 나와 고정 문구를 말한다.
- 화면 1280x720: 왼쪽 칸(55%)에 원문 쪽과 강조 상자(확대 이동, 집중선·반짝이·"!!"), 오른쪽에 캐릭터와 말풍선,
  아래에 STEP 배지와 진행 막대. 장면 사이는 0.3초 옆으로 밀기(장면 끝 무음 END 안).
  집중선·반짝이·"!!"는 쪽의 글·선과 강조 상자(+여백)를 덮지 않는다(빈 자리에만).
- 동작 그림: assets/characters/<역할>/<동작>/00.png… (투명 512x512, 8장, 발밑 y=460)이 있으면 한 장 그림 대신 돌려 쓴다.
  idle(가만히)이 있어야 쓰고, 말하는 동안은 MOTIONS의 장면별 동작(없으면 idle), 마지막 장면은 success. 없으면 한 장 그림 그대로.
- 그림은 Pillow로 한 장씩 그려 ffmpeg에 넘기고(rawvideo), 음성(Windows Heami, 빠르기 SPEED)은 말풍선마다 따로 만들고
  끝 무음을 잘라 이어 읽듯 붙인다(말풍선 사이 PAUSE). 주의 말풍선은 READ로 끝까지 읽을 시간만큼 남긴다.
"""
import logging
import math
import random
import re
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

from ai import content as base

ASSETS = Path(__file__).resolve().parent / "assets" / "characters"
ROLES = ("host", "explainer", "safety", "checker")
HEIGHT = {"host": 300, "explainer": 345, "safety": 320, "checker": 250}  # 오른쪽에 설 때 키(픽셀)
GROUP = 0.42  # 마지막 장면에서 4명을 시트 크기의 이 배율로 세운다(키 차이 그대로)
EFFECTS = {"start": "좋아!", "spec": "딱!", "caution": "잠깐!!", "check": "체크!"}
MARK = "!!"
OUTRO = "이제 퀴즈로 확인해 봐요!"
FIXED = (*EFFECTS.values(), MARK, OUTRO)
LABELS = tuple(label for _, label in base.FIELDS) + ("주의", "원문")
SKY, DOT, INK, BLUE = (210, 236, 253), (192, 224, 248), (16, 16, 38), (44, 66, 196)
ORANGE, YELLOW, RED, PAPER, CREAM = (246, 134, 32), (255, 208, 30), (214, 36, 36), (255, 255, 255), (255, 248, 214)
W, H = base.WIDTH, base.HEIGHT
PANEL = (34, 34, 660, 576)  # 원문 칸: x, y, 너비, 높이. 테두리까지 화면 왼쪽 55%(704px) 안
BORDER = 8
STAND = (1112, 626)  # 오른쪽 캐릭터 발 가운데
BUBBLE = (726, 28, 526)  # 말풍선 왼쪽, 위, 너비
PAUSE = 0.25  # 말풍선 사이 쉬는 시간(초)
LEAD = 0.35  # 마지막 장면 앞 무음(이 안에서 옆으로 밀기)
SLIDE = 0.3  # 옆으로 밀기 시간
END = 0.45  # 장면 끝 무음(이 안에서 옆으로 밀기)
SPEED = 1  # Heami 말 빠르기(0이 보통). 알아듣기 쉬운 범위에서 조금만 빠르게
TAIL = 0.08  # 음성 끝의 무음은 이만큼만 남기고 다음 말풍선으로 넘어간다
LOUD = 500  # 이보다 작은 소리는 무음으로 본다(16비트)
INK_LEVEL = 200  # 쪽 그림에서 이보다 어두운 점은 글·선으로 본다(0~255)
INK_PAD = 13  # 글 자리를 이만큼(픽셀, 홀수) 넓혀 효과가 글에 붙지 않게 한다
BOX_PAD = 10  # 강조 상자 둘레의 이 여백 안에는 효과를 그리지 않는다
READ = 5  # 주의 글은 1초에 이 글자 수보다 빨리 넘기지 않는다
READ_ALL = 7  # 다른 말풍선도 1초에 이 글자 수(띄어쓰기 빼고) + READ_PLUS초보다 빨리 넘기지 않는다
READ_PLUS = 1.0
SCENE_MIN = 4.5  # 장면 최소 길이(초). 제목만 있는 단계도 원문 쪽 확대·이동이 보이게 한다
MOTION_FPS = 8  # 동작 그림 1초에 넘기는 장 수
IDLE = "idle"
# 말풍선 종류별로 쓸 동작(앞에서부터 있는 것). 지금 동작 그림은 host·explainer·safety만 있다.
MOTIONS = {"start": ("encourage",), "spec": ("check", "manual"), "plain": ("manual",), "caution": ("stop", "point", "isolate"),
           "check": ("report",), "outro": ("success", "approve")}


class Motion:
    """한 캐릭터의 동작 그림 묶음. frames[동작] = 줄인 그림 목록, anchor = 그림 안의 발밑 가운데(x, y)."""

    def __init__(self, frames, anchor):
        self.frames, self.anchor = frames, anchor

    def pick(self, kind, ts, talking=True):
        names = MOTIONS.get(kind, ()) if talking else ()
        name = next((n for n in names if n in self.frames), IDLE)
        found = self.frames[name]
        return found[int(max(ts, 0.0) * MOTION_FPS) % len(found)]


def load_motion(Image, folder, height):
    """folder/<동작>/*.png를 읽어 사람 키(idle 첫 장의 보이는 높이)가 height가 되게 줄인다. idle이 없으면 None."""
    folder = Path(folder)
    if not sorted((folder / IDLE).glob("*.png")):
        return None
    raw = {}
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
        files = sorted(sub.glob("*.png"))
        if files:
            raw[sub.name] = [Image.open(f).convert("RGBA") for f in files]
    if IDLE not in raw:
        return None
    seen = raw[IDLE][0].getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox()
    if not seen:
        return None
    box = None  # 모든 장을 같은 상자로 잘라 발 자리가 흔들리지 않게 한다
    for images in raw.values():
        for image in images:
            b = image.getchannel("A").getbbox()
            if b:
                box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    factor = height / (seen[3] - seen[1])
    size = (max(1, round((box[2] - box[0]) * factor)), max(1, round((box[3] - box[1]) * factor)))
    frames = {name: [image.crop(box).resize(size, Image.LANCZOS) for image in images] for name, images in raw.items()}
    anchor = (((seen[0] + seen[2]) / 2 - box[0]) * factor, (seen[3] - box[1]) * factor)
    return Motion(frames, anchor)


def available(folder=None):
    folder = Path(folder or ASSETS)
    return all((folder / f"{role}.png").is_file() for role in ROLES)


class Segment:
    """말풍선 하나: 누가(role) 무엇을(text, 원문) 말하는지와 시간."""

    def __init__(self, role, text, kind):
        self.role, self.text, self.kind = role, text, kind
        self.say = spoken(text, kind)
        self.lead = LEAD if kind == "outro" else 0.0
        self.voice = self.length = self.start = self.rest = 0.0  # rest: 장면 끝에 붙은 쉼(마지막 말풍선만)


def spoken(text, kind):
    """읽을 글: 화면 글 그대로, 줄은 문장으로 잇고 '규격: 값'은 '규격 값'으로(마침표 쉼이 길다). 주의는 '주의.'로 끊는다."""
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    if kind == "caution":
        lines = [re.sub(r"^주의:\s*", "주의. ", line) for line in lines]
    else:
        lines = [re.sub(rf"^({'|'.join(LABELS)}):\s*", r"\1 ", line) for line in lines]
    return " ".join(line if line.endswith((".", "!", "?")) else line + "." for line in lines)


def row(label, value):
    value = str(value).strip()
    return value if re.match(r"^[^\s:]{1,6}\s*:", value) else f"{label}: {value}"  # '주기: 3개월'처럼 이름이 있는 값은 그대로


def segments(step, last=False):
    labels = dict(base.FIELDS)
    found = [Segment("host", str(step["title"]).strip(), "start")]
    rows = [row(labels[key], step[key]) for key in ("spec", "tool", "part") if str(step.get(key) or "").strip()]
    explain = [*base.body_lines(step, False), *rows]
    if explain:
        found.append(Segment("explainer", "\n".join(explain), "spec" if rows else "plain"))
    caution = str(step.get("caution") or "").strip()
    if caution:
        found.append(Segment("safety", f"주의: {caution}", "caution"))
    said = base.flat("\n".join(explain))
    checks = [row(labels[key], step[key]) for key in ("condition", "direction")
              if str(step.get(key) or "").strip() and base.flat(step[key]) not in said]
    if checks:  # 원문 위치는 읽지 않고 화면 아래에 늘 보인다(Comic.prepare)
        found.append(Segment("checker", "\n".join(checks), "check"))
    if last:
        found.append(Segment("all", OUTRO, "outro"))
    return found


def reading(text):
    """말풍선 글을 읽을 최소 시간(초): 띄어쓰기를 뺀 글자 수 / READ_ALL + READ_PLUS."""
    return len(re.sub(r"\s+", "", str(text))) / READ_ALL + READ_PLUS


def fit(scene_segments, voices):
    """말풍선 시간을 정하고 장면 길이(0.1초 단위, 끝에 END 무음, 최소 SCENE_MIN)를 돌려준다.
    말풍선마다 읽을 시간(reading)을 남기고, 주의는 READ로 더 길게 남긴다. 남는 시간은 마지막 말풍선 뒤 쉼(rest)이 된다."""
    at = 0.0
    for one, voice in zip(scene_segments, voices):
        one.voice, one.start = voice, at
        one.length = one.lead + max(voice + PAUSE, reading(one.text))
        if one.kind == "caution":
            one.length = max(one.length, len(one.text) / READ + 1.5)
        if one.kind == "outro":
            one.length = max(one.length, 2.5)
        at += one.length
    length = math.ceil(round(max(at + END, SCENE_MIN) * 10, 6)) / 10
    scene_segments[-1].rest = length - at
    scene_segments[-1].length += length - at
    return length


def silent_voice(one):
    return max(len(one.say) / 7, 1.5)


def voice_seconds(path):
    """wav에서 마지막 소리까지의 길이(+TAIL). 끝의 긴 무음은 세지 않는다(write_audio가 잘라 낸다)."""
    import array
    with wave.open(str(path), "rb") as one:
        rate, data = one.getframerate(), array.array("h", one.readframes(one.getnframes()))
    last = next((n for n in range(len(data) - 1, -1, -1) if abs(data[n]) > LOUD), None)
    if last is None:
        return len(data) / rate
    return min(len(data), last + 1 + round(TAIL * rate)) / rate


def ease(p):
    p = min(max(p, 0.0), 1.0)
    return p * p * (3 - 2 * p)


def back(p):
    p = min(max(p, 0.0), 1.0) - 1
    return 1 + 2.70158 * p ** 3 + 1.70158 * p ** 2


def badge_text(steps, index):
    """STEP 배지: 단계 번호(퀴즈·학습 화면과 같다). 보류한 단계가 있어 번호가 건너뛰면 (몇 번째/전체)를 붙인다(검토 11번)."""
    no = steps[index]["no"]
    return f"STEP {no}/{len(steps)}" if base.in_order(steps) else f"STEP {no} ({index + 1}/{len(steps)})"


def allowed(text, steps):
    """화면 글 하나가 고정 문구이거나 승인 단계 원문(칸 이름 붙임 허용)에 있는지."""
    text = str(text).strip()
    if text in FIXED:
        return True
    if text.startswith("STEP "):
        return text in {badge_text(steps, n) for n in range(len(steps))}
    body = re.sub(rf"^({'|'.join(LABELS)}):\s*", "", text)
    squeezed = re.sub(r"\s+", "", body)
    sources = [re.sub(r"\s+", "", str(s.get(key) or "")) for s in steps
               for key in ("title", "detail", "caution", "locator", *(k for k, _ in base.FIELDS))]
    return bool(squeezed) and any(squeezed in source for source in sources)


class Scene:
    def __init__(self, number, step, view, scene_segments):
        self.number, self.step, self.view, self.segments = number, step, view, scene_segments
        self.length = self.start = 0.0


class Comic:
    """장면 그림을 미리 준비하고 frame(장면, 시각)으로 한 장씩 그린다. shown에는 화면에 쓴 글이 모두 들어간다."""

    def __init__(self, steps, views, voices=None, shown=None, assets=None):
        from PIL import Image, ImageFont
        self.Image = Image
        name = base.font_path()
        bold = Path(name).with_name("malgunbd.ttf")
        self.bold = str(bold) if bold.is_file() else name
        self.regular = name
        self.font = lambda size, heavy=False: ImageFont.truetype(self.bold if heavy else self.regular, size)
        self.shown = shown if shown is not None else []
        folder = Path(assets or ASSETS)
        sheet = {role: Image.open(folder / f"{role}.png").convert("RGBA") for role in ROLES}
        self.sprites = {role: self.scaled(sheet[role], HEIGHT[role] / sheet[role].height) for role in ROLES}
        self.group = {role: self.scaled(sheet[role], GROUP) for role in ROLES}
        self.motions, self.group_motions = {}, {}
        for role in ROLES:
            if (folder / role).is_dir():
                one = load_motion(Image, folder / role, HEIGHT[role])
                if one:
                    self.motions[role] = one
                    self.group_motions[role] = load_motion(Image, folder / role, self.group[role].height)
        self.scenes = [Scene(n, step, view, segments(step, n == len(steps) - 1)) for n, (step, view) in enumerate(zip(steps, views))]
        at = 0.0
        for scene in self.scenes:
            said = [voices.pop(0) if voices else silent_voice(one) for one in scene.segments]
            scene.length, scene.start = fit(scene.segments, said), at
            at += scene.length
        self.total = round(at, 1)
        self.texts = {}
        self.page_cache = {}
        self.pages = {}
        self.mark = self.word(MARK, 46, RED, PAPER, 5)
        self.effects = {kind: self.word(text, 76, RED if kind == "caution" else YELLOW, INK, 6, -9)
                        for kind, text in EFFECTS.items()}
        for scene in self.scenes:
            self.prepare(scene)
        self.outro_base = self.backdrop(panel=False)
        self.outro_bubble = self.bubble(OUTRO, "outro")[0][0]
        self.firsts = {}

    # ---- 준비 ----
    def note(self, text):
        self.shown.append(text)

    def scaled(self, image, factor):
        return image.resize((max(1, round(image.width * factor)), max(1, round(image.height * factor))), self.Image.LANCZOS)

    def word(self, text, size, fill, stroke, width, angle=0):
        from PIL import ImageDraw
        self.note(text)
        font = self.font(size, True)
        probe = ImageDraw.Draw(self.Image.new("RGBA", (1, 1)))
        box = probe.textbbox((0, 0), text, font=font, stroke_width=width)
        image = self.Image.new("RGBA", (box[2] - box[0] + 20, box[3] - box[1] + 20), (0, 0, 0, 0))
        ImageDraw.Draw(image).text((10 - box[0], 10 - box[1]), text, font=font, fill=fill, stroke_width=width, stroke_fill=stroke)
        return image.rotate(angle, expand=True, resample=self.Image.BICUBIC) if angle else image

    def backdrop(self, panel=True):
        from PIL import ImageDraw
        image = self.Image.new("RGB", (W, H), SKY)
        draw = ImageDraw.Draw(image)
        for y in range(14, 630, 22):  # 만화 망점
            for x in range(716 if panel else 10, W, 22):
                draw.ellipse((x + (y // 22 % 2) * 11 - 2, y - 2, x + (y // 22 % 2) * 11 + 2, y + 2), fill=DOT)
        if panel:
            x, y, w, h = PANEL
            draw.rectangle((x - BORDER + 9, y - BORDER + 9, x + w + BORDER + 8, y + h + BORDER + 8), fill=BLUE)
            draw.rectangle((x - BORDER, y - BORDER, x + w + BORDER - 1, y + h + BORDER - 1), fill=INK)
        return image

    def badge(self, image, scene):
        from PIL import ImageDraw
        draw = ImageDraw.Draw(image)
        text = badge_text([one.step for one in self.scenes], scene.number)
        if text not in self.texts:
            self.note(text)
            self.texts[text] = True
        draw.rounded_rectangle((26, 640, 226, 702), radius=16, fill=ORANGE, outline=INK, width=5)
        size = 32
        while size > 18 and draw.textlength(text, font=self.font(size, True)) > 176:  # 'STEP 12 (11/40)'도 배지 안에
            size -= 2
        font = self.font(size, True)
        width = draw.textlength(text, font=font)
        draw.text((126 - width / 2, 671 - size / 2 - 5), text, font=font, fill=PAPER, stroke_width=3, stroke_fill=INK)
        draw.rounded_rectangle((246, 654, 1252, 688), radius=14, fill=PAPER, outline=INK, width=5)

    def source_tag(self, image, scene):
        """원문 위치(locator 원문)를 캐릭터 왼쪽 아래에 작은 꼬리표로. 읽지 않고 장면 내내 보인다."""
        from PIL import ImageDraw
        locator = str(scene.step.get("locator") or "").strip()
        if not locator:
            return
        text = f"원문: {locator}"
        self.note(text)
        draw = ImageDraw.Draw(image)
        font = self.font(22, True)
        width = min(draw.textlength(text, font=font), 300)
        draw.rounded_rectangle((726, 588, 726 + width + 28, 626), radius=12, fill=CREAM, outline=INK, width=4)
        draw.text((740, 592), text, font=font, fill=INK)

    def prepare(self, scene):
        scene.base = self.backdrop(panel=True)
        self.badge(scene.base, scene)
        self.source_tag(scene.base, scene)
        x, y, w, h = PANEL
        if scene.view:  # 쪽 그림(약 10MB)은 그 장면을 그릴 때 읽고 끝나면 놓는다(opened, 검토 10번)
            box = scene.view[1]
            if box:
                cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                zoom = min(max(min(0.75 / max(box[2] - box[0], 0.01), 0.75 / max(box[3] - box[1], 0.01)), 1.15), 2.2)
            else:
                cx, cy, zoom = 0.5, 0.5, 1.08
            scene.zoom = (cx, cy, zoom, min(scene.length * 0.6, 4.0))
        else:
            from PIL import ImageDraw
            paper = self.Image.new("RGB", (w, h), PAPER)
            draw = ImageDraw.Draw(paper)
            font = self.font(40, True)
            lines = base.wrap(draw, scene.step["title"], font, w - 80)[:6]
            self.note("\n".join(lines))
            top = (h - 56 * len(lines)) // 2
            for n, line in enumerate(lines):
                draw.text((40, top + 56 * n), line, font=font, fill=INK)
            scene.paper = paper
        for one in scene.segments:
            one.chunks = self.bubble(one.text, one.kind)

    def bubble(self, text, kind):
        """말풍선 그림 목록 [(그림, 글자 수)]. 길면 줄 수로 나눠 차례로 보인다."""
        from PIL import ImageDraw
        size, line_height, most, heavy = {"caution": (36, 48, 4, True), "outro": (46, 60, 2, True)}.get(kind, (30, 40, 5, False))
        font = self.font(size, heavy)
        x, top, width = BUBBLE
        if kind == "outro":
            width = 760
        pad = 26
        probe = ImageDraw.Draw(self.Image.new("RGB", (1, 1)))
        lines = [(n, line) for n, paragraph in enumerate(str(text).splitlines())
                 for line in base.wrap(probe, paragraph, font, width - 2 * pad - 12)]
        chunks = []
        for start in range(0, len(lines), most):
            part = lines[start:start + most]
            for n in dict.fromkeys(n for n, _ in part):  # 원문 대조용으로 문단 조각마다 적는다
                self.note("\n".join(line for m, line in part if m == n))
            height = max(2 * pad + line_height * len(part), 104)
            left_tail = kind == "check"
            image = self.Image.new("RGBA", (width + 60, height + 70), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            ox = 44 if left_tail else 14
            body = (ox, 6, ox + width - 1, 6 + height)
            fill, line = {"caution": ((255, 236, 232), RED), "check": (CREAM, INK), "outro": (PAPER, INK)}.get(kind, (PAPER, INK))
            if kind == "caution":  # 뾰족뾰족한 주의 말풍선
                points, step = [], 26
                corners = [(body[0], body[1]), (body[2], body[1]), (body[2], body[3]), (body[0], body[3]), (body[0], body[1])]
                for (ax, ay), (bx, by) in zip(corners, corners[1:]):
                    length = math.hypot(bx - ax, by - ay)
                    count = max(int(length // step), 1)
                    nx, ny = (by - ay) / length, -(bx - ax) / length
                    for k in range(count):
                        t = k / count
                        bump = 0 if k % 2 == 0 else 9
                        points.append((ax + (bx - ax) * t - nx * bump, ay + (by - ay) * t - ny * bump))
                tail = [(body[0] + width * 0.68, body[3] - 2), (body[0] + width * 0.86, body[3] + 58), (body[0] + width * 0.80, body[3] - 2)]
                draw.polygon(points, fill=fill, outline=line, width=7)
                draw.polygon(tail, fill=fill, outline=line, width=7)
                draw.line(tail[0:1] + tail[2:3], fill=fill, width=9)
            else:
                if left_tail:  # 왼쪽 원문 칸을 가리킨다
                    tail = [(ox + 2, body[1] + 40), (0, body[1] + 70), (ox + 2, body[1] + 82)]
                else:
                    tip = 0.5 if kind == "outro" else 0.74
                    tail = [(body[0] + width * (tip - 0.06), body[3] - 2), (body[0] + width * (tip + 0.08), body[3] + 58),
                            (body[0] + width * (tip + 0.04), body[3] - 2)]
                draw.rounded_rectangle(body, radius=34, fill=fill, outline=line, width=6)
                draw.polygon(tail, fill=fill, outline=line, width=6)
                draw.line(tail[0:1] + tail[2:3], fill=fill, width=8)
            color = (150, 20, 20) if kind == "caution" else INK
            for k, (_, text_line) in enumerate(part):
                if kind == "outro":
                    shift = (width - 2 * pad - draw.textlength(text_line, font=font)) / 2
                else:
                    shift = 6
                draw.text((ox + pad + shift, 6 + pad + line_height * k - 4), text_line, font=font, fill=color)
            chunks.append((image, sum(len(t) for _, t in part)))
        return chunks

    # ---- 그리기 ----
    def opened(self, scene):
        """(쪽 그림, 글·선 자리 지도). 지금 장면과 바로 앞뒤 장면 것만 들고 있고 나머지는 놓는다."""
        if scene.number not in self.pages:
            from PIL import ImageFilter
            for number in [n for n in self.pages if abs(n - scene.number) > 1]:
                del self.pages[number]
            picture = self.Image.open(scene.view[0]).convert("RGB")
            # 글·선 자리(어두운 점)를 조금 넓힌 지도. 집중선·반짝이·"!!"는 이 자리를 피한다
            small = picture.reduce(max(1, round(picture.width / PANEL[2]))).convert("L")
            ink = small.point(lambda v: 255 if v < INK_LEVEL else 0).filter(ImageFilter.MaxFilter(INK_PAD))
            self.pages[scene.number] = (picture, ink)
        return self.pages[scene.number]

    def panel(self, scene, t):
        """(칸 그림, 칸 안 강조 상자 자리 또는 None, 글 자리 지도 또는 None)."""
        x, y, w, h = PANEL
        if not scene.view:
            return scene.paper, None, None
        page, scene_ink = self.opened(scene)
        cx, cy, zoom, span = scene.zoom
        e = ease(t / max(span, 0.01))
        key = (scene.number, "end" if e >= 1 else round(t * base.FPS))
        if key not in self.page_cache:
            pw, ph = page.size
            z = 1 + (zoom - 1) * e
            cw, ch = pw / z, ph / z
            x0 = min(max((0.5 + (cx - 0.5) * e) * pw - cw / 2, 0), pw - cw)
            y0 = min(max((0.5 + (cy - 0.5) * e) * ph - ch / 2, 0), ph - ch)
            image = page.resize((w, h), self.Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
            sx, sy = scene_ink.width / pw, scene_ink.height / ph
            ink = scene_ink.resize((w, h), self.Image.BILINEAR, box=(x0 * sx, y0 * sy, (x0 + cw) * sx, (y0 + ch) * sy))
            box = scene.view[1]
            spot = None
            if box:
                spot = ((box[0] * pw - x0) / cw * w, (box[1] * ph - y0) / ch * h, (box[2] * pw - x0) / cw * w, (box[3] * ph - y0) / ch * h)
            if e >= 1 or len(self.page_cache) > 400:  # 지난 장면의 마지막 그림도 놓는다
                self.page_cache = {k: v for k, v in self.page_cache.items() if k[1] == "end" and k[0] >= scene.number}
            self.page_cache[key] = (image, spot, ink)
        return self.page_cache[key]

    def focus(self, image, spot, ink, scene, t):
        """강조 상자 둘레의 집중선, 반짝이, '!!'. t는 장면 안 시각.
        쪽의 글·선(ink)과 강조 상자(+여백)는 덮지 않는다: 선은 빈 자리에만 남기고, 반짝이·'!!'는 빈 자리를 찾아 놓는다."""
        from PIL import ImageDraw
        if not spot or t < 0.3:
            return
        w, h = image.size
        x0, y0, x1, y1 = spot
        keep = ink.point(lambda v: 255 if v > 0 else 0) if ink else self.Image.new("L", (w, h), 0)
        ImageDraw.Draw(keep).rectangle((x0 - BOX_PAD, y0 - BOX_PAD, x1 + BOX_PAD, y1 + BOX_PAD), fill=255)

        def free(box):
            box = tuple(int(round(v)) for v in box)
            return box[0] >= 0 and box[1] >= 0 and box[2] <= w and box[3] <= h and keep.crop(box).getbbox() is None

        lines = image.copy()
        draw = ImageDraw.Draw(lines)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (x1 - x0) / 2 + 36, (y1 - y0) / 2 + 36
        shake = random.Random(scene.number * 1000 + int(t * 8))
        for k in range(32):
            angle = 2 * math.pi * k / 32 + shake.uniform(-0.06, 0.06)
            dx, dy = math.cos(angle), math.sin(angle)
            reach = min((w - cx) / dx if dx > 0 else (-cx / dx if dx < 0 else 1e9),
                        (h - cy) / dy if dy > 0 else (-cy / dy if dy < 0 else 1e9))
            inner = 1 / math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
            start = max(inner, reach - shake.uniform(45, 110))
            if start >= reach:
                continue
            wide = shake.uniform(2.0, 4.5)
            ox, oy = cx + dx * reach, cy + dy * reach
            draw.polygon([(ox - dy * wide, oy + dx * wide), (ox + dy * wide, oy - dx * wide), (cx + dx * start, cy + dy * start)], fill=INK)
        lines.paste(image, (0, 0), keep)  # 글·상자 자리는 원래 그림 그대로
        image.paste(lines)
        draw = ImageDraw.Draw(image)
        gap = BOX_PAD + 20
        for k, (sx, sy) in enumerate(((x0 - gap, y0 - gap), (x1 + gap, y0 - gap), (x1 + gap, y1 + gap), (x0 - gap, y1 + gap))):
            if not free((sx - 17, sy - 17, sx + 17, sy + 17)):
                continue
            size = 9 + 7 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * 1.4 + k / 4)))
            star = [(sx, sy - size), (sx + size * 0.3, sy - size * 0.3), (sx + size, sy), (sx + size * 0.3, sy + size * 0.3),
                    (sx, sy + size), (sx - size * 0.3, sy + size * 0.3), (sx - size, sy), (sx - size * 0.3, sy - size * 0.3)]
            draw.polygon(star, fill=YELLOW, outline=INK, width=2)
        mw, mh = self.mark.size
        bob = 4 * math.sin(t * 6)
        for mx, my in ((x1 + gap - 8, y0 - mh / 2), (x1 - mw, y0 - gap - mh), (x1 + gap - 8, y1 - mh),
                       (x1 - mw, y1 + gap), (x0 - gap - mw + 8, y0 - mh / 2), (x0, y0 - gap - mh)):
            if free((mx, my - 5, mx + mw, my + mh + 5)):
                image.paste(self.mark, (int(mx), int(my + bob)), self.mark)
                break

    def progress(self, image, scene, t):
        from PIL import ImageDraw
        draw = ImageDraw.Draw(image)
        left, right = 252, 1246
        done = min(max((scene.start + t) / max(self.total, 0.1), 0), 1)
        if done > 0:
            draw.rounded_rectangle((left, 659, left + max(int((right - left) * done), 12), 683), radius=10, fill=BLUE)
        for other in self.scenes[1:]:
            mark = left + (right - left) * other.start / max(self.total, 0.1)
            draw.line((mark, 658, mark, 684), fill=YELLOW if other.start <= scene.start + t else INK, width=3)

    def current(self, scene, t):
        for n, one in enumerate(scene.segments):
            if t < one.start + one.length or n == len(scene.segments) - 1:
                return n, one
        return 0, scene.segments[0]

    def step_frame(self, scene, t, number=None):
        image = scene.base.copy()
        page, spot, ink = self.panel(scene, t)
        page = page.copy()
        self.focus(page, spot, ink, scene, t)
        image.paste(page, PANEL[:2])
        n, one = (number, scene.segments[number]) if number is not None else self.current(scene, t)
        if one.kind == "outro":
            n, one = n - 1, scene.segments[n - 1]
        ts = t - one.start
        sprite = self.sprites[one.role]
        dx = dy = 0.0
        if n == 0 or scene.segments[n - 1].role != one.role:
            dx = (1 - back(ts / 0.4)) * 440  # 옆에서 튀어 들어온다
        talking = one.lead <= ts < one.lead + one.voice
        if talking:
            dy = -abs(math.sin(math.pi * (ts - one.lead) * 3.0)) * 12
        else:
            dy = -2 * math.sin(ts * 3)
        wobble = 0.0
        if one.kind == "caution":
            wobble = 10 * math.sin(ts * 48) * max(0.0, 1 - ts / 0.8) + (3 * math.sin(ts * 40) if ts % 2.5 < 0.25 else 0)
        moving = self.motions.get(one.role)
        if moving:
            sprite = moving.pick(one.kind, ts - one.lead, talking or ts < one.lead)
            ax, ay = moving.anchor
        else:
            ax, ay = sprite.width / 2, sprite.height
        image.paste(sprite, (int(STAND[0] - ax + dx + wobble), int(STAND[1] - ay + dy)), sprite)
        effect = self.effects.get(one.kind)
        if effect and ts >= 0.1:
            grow = 1 + 0.7 * (1 - ease((ts - 0.1) / 0.22))
            shown = self.scaled(effect, grow) if grow > 1.001 else effect
            image.paste(shown, (int(868 - shown.width / 2 + wobble * 1.5), int(470 - shown.height / 2)), shown)
        if ts >= 0.15:
            chunk = self.chunk(one, ts)
            pop = 0.86 + 0.14 * ease((ts - 0.15) / 0.12)
            shown = self.scaled(chunk, pop) if pop < 0.999 else chunk
            ox = (44 if one.kind == "check" else 14)
            px = BUBBLE[0] - ox + (chunk.width - shown.width) / 2 + wobble
            image.paste(shown, (int(px), int(BUBBLE[1] + (chunk.height - shown.height) / 2)), shown)
        self.progress(image, scene, t)
        return image

    def chunk(self, one, ts):
        if len(one.chunks) == 1:
            return one.chunks[0][0]
        span = max(one.length - one.lead - PAUSE - one.rest, 0.1)
        total = sum(count for _, count in one.chunks)
        at = one.lead
        for image, count in one.chunks:
            at += span * count / total
            if ts < at:
                return image
        return one.chunks[-1][0]

    def outro_frame(self, scene, t, ts):
        image = self.outro_base.copy()
        self.badge(image, scene)
        widths = [self.group[role].width for role in ROLES]
        gap = (W - 80 - sum(widths)) / (len(ROLES) - 1)
        x = 40
        for k, role in enumerate(ROLES):
            sprite = self.group[role]
            rise = (1 - back((ts - 0.15 * k) / 0.45)) * 420  # 아래에서 차례로 튀어 오른다
            hop = -abs(math.sin(math.pi * (ts * 2.0 + k * 0.25))) * 16
            moving = self.group_motions.get(role)
            if moving:  # 한 장 그림과 같은 자리·키로 success 동작
                shown = moving.pick("outro", ts)
                ax, ay = moving.anchor
                image.paste(shown, (int(x + sprite.width / 2 - ax), int(630 - ay + rise + hop)), shown)
            else:
                image.paste(sprite, (int(x), int(630 - sprite.height + rise + hop)), sprite)
            x += sprite.width + gap
        bubble = self.outro_bubble
        if ts >= 0.2:
            pop = 0.8 + 0.2 * ease((ts - 0.2) / 0.15)
            shown = self.scaled(bubble, pop) if pop < 0.999 else bubble
            image.paste(shown, (int((W - shown.width) / 2 + 20), int(22 + (bubble.height - shown.height) / 2)), shown)
            from PIL import ImageDraw
            draw = ImageDraw.Draw(image)
            for k, (sx, sy) in enumerate(((210, 60), (1080, 52), (180, 170), (1110, 175))):
                size = 10 + 8 * (0.5 + 0.5 * math.sin(2 * math.pi * (ts * 1.3 + k / 4)))
                draw.polygon([(sx, sy - size), (sx + size * 0.3, sy - size * 0.3), (sx + size, sy), (sx + size * 0.3, sy + size * 0.3),
                              (sx, sy + size), (sx - size * 0.3, sy + size * 0.3), (sx - size, sy), (sx - size * 0.3, sy - size * 0.3)],
                             fill=YELLOW, outline=INK, width=2)
        self.progress(image, scene, t)
        return image

    def push(self, old, new, p):
        """만화 칸 넘김: 앞 칸이 왼쪽으로 밀려 나가고 새 칸이 오른쪽에서 들어온다."""
        from PIL import ImageDraw
        shift = round(ease(p) * W)
        image = self.Image.new("RGB", (W, H), INK)
        image.paste(old, (-shift, 0))
        image.paste(new, (W - shift + 14, 0))
        ImageDraw.Draw(image).rectangle((W - shift, 0, W - shift + 13, H), fill=INK)
        return image

    def frame(self, number, t):
        scene = self.scenes[number]
        for old in [key for key in self.firsts if (key[1] if isinstance(key, tuple) else key) < number]:
            del self.firsts[old]  # 지난 장면의 첫 화면(약 2.7MB)은 놓는다
        last = scene.segments[-1]
        if last.kind == "outro" and t >= last.start:
            ts = t - last.start
            outro = self.outro_frame(scene, t, ts)
            if ts < SLIDE:
                key = ("frozen", number)
                if key not in self.firsts:
                    self.firsts[key] = self.step_frame(scene, last.start, len(scene.segments) - 2)
                return self.push(self.firsts[key], outro, ts / SLIDE)
            return outro
        image = self.step_frame(scene, t)
        if number + 1 < len(self.scenes) and t > scene.length - SLIDE - 1e-6:
            if number + 1 not in self.firsts:
                self.firsts[number + 1] = self.step_frame(self.scenes[number + 1], 0.0)
            return self.push(image, self.firsts[number + 1], (t - (scene.length - SLIDE)) / SLIDE)
        return image

    def frames(self):
        for number, scene in enumerate(self.scenes):
            for k in range(round(scene.length * base.FPS)):
                yield number, k, self.frame(number, k / base.FPS)


def write_audio(comic, wavs, path):
    """장면·말풍선 시간대로 음성(없으면 무음)을 놓아 하나의 wav로 만든다."""
    paths = list(wavs or [])
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(base.RATE)
        for scene in comic.scenes:
            written = 0
            goal = round(scene.length * base.RATE)
            for k, one in enumerate(scene.segments):
                until = goal if k == len(scene.segments) - 1 else round((one.start + one.length) * base.RATE)
                lead = round(one.lead * base.RATE)
                data = b""
                if paths:
                    with wave.open(str(paths.pop(0)), "rb") as said:
                        if (said.getnchannels(), said.getsampwidth(), said.getframerate()) != (1, 2, base.RATE):
                            raise ValueError("음성 형식이 예상과 달라요.")
                        data = said.readframes(said.getnframes())
                room = max(until - written - lead, 0)
                data = b"\0" * (lead * 2) + data[:room * 2]
                data += b"\0" * ((until - written) * 2 - len(data))
                out.writeframes(data)
                written = until


UNKNOWN_TEXT = "영상 화면에 승인한 단계에 없는 글이 들어갈 뻔해서 만들지 않았어요. 서버 담당자에게 알려 주세요."


def check_shown(shown, steps):
    """화면에 쓴 글이 모두 고정 문구이거나 승인 단계 원문인지(allowed). 아니면 ValueError(검토 14번)."""
    bad = [text for text in dict.fromkeys(shown) if not allowed(text, steps)]
    if bad:
        logging.error("영상 화면 글이 승인한 단계에 없어요: %s", bad[:5])
        raise ValueError(UNKNOWN_TEXT)


def stop(process):
    process.kill()
    try:
        process.stdin.close()
    except OSError:
        pass
    process.wait()


def plan(steps, views, wavs=None, shown=None):
    voices = [voice_seconds(w) for w in wavs] if wavs else None
    return Comic(steps, views, voices, shown)


def make_video(manual, steps, video_path, progress, shown=None):
    ffmpeg = base.ffmpeg_path()
    video_path = Path(video_path)
    # Windows에서 무언가 파일을 잡고 있어 못 지워도 원래 오류를 가리지 않는다. 남은 폴더는 서버를 켤 때 치운다(back-end/store.py)
    with tempfile.TemporaryDirectory(prefix="wisync-comic-", dir=video_path.parent, ignore_cleanup_errors=True) as name:
        folder = Path(name)
        progress("영상 화면을 만들고 있어요.")
        views = base.page_views(manual.get("pdf"), steps, folder, PANEL[2:])
        said = [one.say for n, step in enumerate(steps) for one in segments(step, n == len(steps) - 1)]
        progress("음성을 만들고 있어요.")
        wavs = base.speak_texts(said, folder, SPEED)
        comic = plan(steps, views, wavs, shown)
        check_shown(comic.shown, steps)  # 그리기 전에: 화면 글은 거의 모두 준비할 때 정해진다
        write_audio(comic, wavs, folder / "voice.wav")
        total = comic.total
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
            for number, _, image in comic.frames():
                if number != shown_scene:
                    shown_scene = number
                    progress(f"영상 장면을 만들고 있어요 ({number + 1}/{len(steps)})")
                process.stdin.write(image.tobytes())
            process.stdin.close()
            process.wait()
        except OSError:  # ffmpeg가 먼저 끝났다(오류나 시간 초과). 아래에서 까닭을 알린다
            stop(process)
        except BaseException:  # 그리다 난 다른 오류: ffmpeg를 끄고(voice.wav를 놓게) 원래 오류를 그대로 낸다(검토 13번)
            stop(process)
            raise
        finally:
            killer.cancel()
            errors.close()
        if late.is_set():
            raise ValueError(base.TOO_LONG)
        if process.returncode:
            logging.error("ffmpeg 오류(만화 영상): %s", (folder / "ffmpeg.log").read_bytes().decode("utf-8", "replace")[-1000:])
            raise ValueError("영상을 합치지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.")
        if not video_path.is_file() or not video_path.stat().st_size:
            raise ValueError("영상을 합치지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.")
    scenes = [{"no": scene.step["no"], "start": round(scene.start, 1), "end": round(scene.start + scene.length, 1)}
              for scene in comic.scenes]
    return scenes, total, bool(wavs)
