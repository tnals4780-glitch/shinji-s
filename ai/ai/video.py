"""승인한 단계의 글과 원문의 그림을 한 장씩 넘겨 보여 주는 영상(mp4)을 만든다. 소리는 없다."""
import os
import re
from bisect import bisect
from collections import namedtuple
from functools import lru_cache, partial
from pathlib import Path
from unicodedata import normalize

from PIL import Image, ImageDraw, ImageFont

from ai import pictures
from ai.quiz import pair, tidy

WIDTH, HEIGHT, FPS = 1280, 720, 5
INTRO, TURN, SPEED, LOOK = 4, 2, 12, 2  # 첫 장을 보여 주는 초, 장이 바뀌어 눈을 옮기는 초, 1초에 읽는 글자 수(띄어쓰기 빼고), 그림 하나를 살펴보는 초
SHORTEST, LONGEST = 4, 20  # 한 장을 보여 주는 초

EDGE, BAR, TOP, FLOOR = 64, 56, 84, HEIGHT - 44  # 좌우 여백, 위쪽 띠의 높이, 제목이 시작하는 곳, 글을 적을 수 있는 가장 아래
INSIDE = WIDTH - 2 * EDGE
COLUMNS, GAP = 4, 24  # 이름표가 있는 값은 4칸으로 나누어 놓는다
HALF = (INSIDE - GAP) // 2  # 그림이 있으면 왼쪽 반에 글을, 오른쪽 반에 그림을 놓는다
SCALES = 1.35, 1.2, 1  # 글이 적은 장은 휴대폰에서도 잘 보이게 글자를 키운다
WHITE, INK, MUTED, LINE, BLUE = "#ffffff", "#161616", "#525252", "#e0e0e0", "#0f62fe"  # 화면(prototype-theme-ibm.css)과 같은 색
CAUTION, CAUTION_EDGE, CAUTION_TEXT = "#fff8e1", "#f1c21b", "#8e3a00"

FONTS = [  # (보통, 굵게). 앞에서부터 있는 것을 쓴다
    tuple(Path(os.environ.get("SystemRoot", "C:/Windows"), "Fonts", name) for name in ("malgun.ttf", "malgunbd.ttf")),
    (Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),) * 2,
    tuple(Path("/usr/share/fonts/truetype/nanum", name) for name in ("NanumGothic.ttf", "NanumGothicBold.ttf")),
    tuple(Path("/usr/share/fonts/opentype/noto", name) for name in ("NotoSansCJK-Regular.ttc", "NotoSansCJK-Bold.ttc")),
]
# 글꼴에 없으면 네모로 그려지는 글자. 뜻이 같은 글자로 바꾼다
ALIKE = {**dict(zip("−⋅・⌀∅≈〜►▪⚠✓✔✕✖✗✘", "-··ØØ≒~▶■※√√××××")),
         **{chr(first + at): chr(0x2460 + at) for first in (0x2776, 0x24F5) for at in range(10)}}  # ❶, ⓵ → ①
FIELDS = (("condition", "적용 조건"), ("part", "부품"), ("tool", "공구"), ("spec", "규격"), ("direction", "방향"))

Row = namedtuple("Row", "height paint count")  # 한 줄: 높이, 그리는 함수(draw, y), 읽을 글자 수
Slide = namedtuple("Slide", "paint seconds pictures", defaults=[()])  # pictures는 [(그림, (x, y, 너비, 높이))]


# ---- 글자 ----
@lru_cache(64)
def font(size, bold=False):
    paths = next((paths for paths in FONTS if all(path.is_file() for path in paths)), None)
    if not paths:
        raise ValueError("영상에 쓸 한글 글꼴을 찾지 못했습니다. 이 PC에 맑은 고딕을 설치하고 다시 만들어 주세요.")
    return ImageFont.truetype(str(paths[bold]), round(size))


@lru_cache(10000)
def drawable(char):
    """글꼴에 없는 글자는 비슷한 글자로 바꾼다. 바꿀 것이 없으면 그대로 둔다."""
    def shape(one):
        mask = font(40).getmask(one)
        return mask.size, bytes(mask)

    empty = shape("\uffff")
    return next((other for other in (char, ALIKE.get(char, char), normalize("NFKC", char)) if all(shape(one) != empty for one in other)), char)


def clean(text):
    return "".join(map(drawable, normalize("NFC", text)))


def flat(text):
    return re.sub(r"[\s|,]+", "", normalize("NFKC", text)).casefold()


def count(text):
    return len(re.sub(r"\s", "", text))


def wrap(text, face, width):
    """낱말 단위로 줄을 바꾼다. 한 줄보다 긴 낱말만 글자 단위로 자른다."""
    lines = []
    for paragraph in clean(text).splitlines():
        line = ""
        for word in paragraph.split():
            if line and face.getlength(f"{line} {word}") > width:
                lines.append(line)
                line = ""
            line = f"{line} {word}".strip()
            while len(line) > 1 and face.getlength(line) > width:
                cut = bisect(range(1, len(line)), width, key=lambda at: face.getlength(line[:at])) or 1
                lines.append(line[:cut])
                line = line[cut:]
        if line:
            lines.append(line)
    return lines


def one_line(text, face, width):
    """한 줄에 들어가지 않으면 뒤를 …로 줄인다."""
    text = tidy(clean(text))
    if face.getlength(text) <= width:
        return text
    return next((text[:at].rstrip() + "…" for at in range(len(text), 0, -1) if face.getlength(text[:at].rstrip() + "…") <= width), "")


# ---- 한 단계에 적을 것 ----
def contents(step):
    """단계의 글을 적을 차례대로: [("cells", [(이름, 값), ...]) 또는 ("text", 글)]. 제목이나 주의사항과 같은 줄은 두 번 적지 않는다."""
    shown = {flat(step["title"]), *map(flat, step["caution"].splitlines())}
    detail, found = flat(step["detail"]), []

    def cell(name, value):
        if not found or found[-1][0] != "cells":
            found.append(("cells", []))
        found[-1][1].append((name, value))

    for key, name in FIELDS:  # 내용에 없는 것만. 조건과 준비물을 먼저 보여 준다
        if values := [tidy(line) for line in step[key].splitlines() if flat(line) not in detail]:
            cell(name, " | ".join(values))
    for line in step["detail"].splitlines():
        parts = [tidy(part) for part in line.split("|") if part.strip()]
        if not parts or flat(re.sub(r"^\s*\d{1,3}[.)]\s+", "", line)) in shown:
            continue
        if not pair(parts[0]):
            found.append(("text", " | ".join(parts)))
            continue
        named = []
        for part in parts:
            if pair(part):
                named.append(pair(part))
            else:  # "공구: 토크 렌치 | 니퍼"의 니퍼도 공구다
                named[-1] = named[-1][0], f"{named[-1][1]} | {part}"
        for name, value in named:
            cell(name, value)
    return found


def cell_rows(cells, scale, width=INSIDE):
    """이름표가 있는 값들을 표처럼 칸을 맞추어 놓는다. 긴 값은 여러 칸을 쓴다."""
    face, small, high = font(40 * scale), font(26 * scale), round(50 * scale)
    unit, head = (INSIDE + GAP) / COLUMNS, round(38 * scale)
    columns = round((width + GAP) / unit)
    lanes, used = [], columns
    for name, value in cells:
        need = max(face.getlength(clean(value)), small.getlength(clean(name)))
        span = next((span for span in range(1, columns) if span * unit - GAP >= need), columns)
        if used + span > columns:
            lanes.append([])
            used = 0
        wide = span * unit - GAP
        lanes[-1].append((EDGE + used * unit, wide, one_line(name, small, wide), wrap(value, face, wide)))
        used += span

    def paint(lane, at, draw, y):
        for x, wide, name, lines in lane:
            if not at:
                draw.line((x, y + 2, x + wide, y + 2), LINE, 2)
                draw.text((x, y + 8), name, MUTED, small)
            if at < len(lines):
                draw.text((x, y + (0 if at else head)), lines[at], INK, face)

    for lane in lanes:
        most = max(len(lines) for *_, lines in lane)
        yield [Row(high + (0 if at else head) + (round(12 * scale) if at == most - 1 else 0), partial(paint, lane, at),
                   sum(count(lines[at]) for *_, lines in lane if at < len(lines))) for at in range(most)]


def text_rows(text, scale, width=INSIDE):
    face, high = font(40 * scale), round(54 * scale)

    def paint(line, draw, y):
        draw.text((EDGE, y + 4), line, INK, face)

    lines = wrap(text, face, width)
    return [Row(high + (round(14 * scale) if at == len(lines) else 0), partial(paint, line), count(line)) for at, line in enumerate(lines, 1)]


def caution_rows(text, scale, width=INSIDE):
    face, small, high, head = font(40 * scale), font(26 * scale, True), round(52 * scale), round(44 * scale)

    def paint(line, first, tall, draw, y):
        draw.rectangle((EDGE, y, EDGE + width - 1, y + tall - 1), CAUTION)
        draw.rectangle((EDGE, y, EDGE + 7, y + tall - 1), CAUTION_EDGE)
        if first:
            draw.text((EDGE + 28, y + 10), "주의사항", CAUTION_TEXT, small)
        draw.text((EDGE + 28, y + (head if first else 0)), line, INK, face)

    lines, rows = wrap(text, face, width - 56), []
    for at, line in enumerate(lines, 1):
        tall = high + (head if at == 1 else 0) + (10 if at == len(lines) else 0)
        rows.append(Row(tall + (18 if at == len(lines) else 0), partial(paint, line, at == 1, tall), count(line)))
    return rows


# ---- 장 나누기와 그리기 ----
def paginate(groups, first, later):
    """줄 묶음들을 장으로 나눈다. 한 장에 들어가는 묶음은 나누지 않는다. first와 later는 첫 장과 그다음 장에 적을 수 있는 높이다."""
    pages, left = [[]], first
    for group in groups:
        whole = sum(row.height for row in group)
        for at, row in enumerate(group):
            need = whole if not at and whole <= later else row.height
            if need > left and (pages[-1] or left < later):
                pages.append([])
                left = later
            pages[-1].append(row)
            left -= row.height
    return pages


def placed(found, x, width, y):
    """그림들을 주어진 자리에 같은 높이로 나란히, 되도록 크게 놓는다: [(그림, (x, y, 너비, 높이))]"""
    shapes, head = [(one.box[2] - one.box[0]) / (one.box[3] - one.box[1]) for one in found], 40 * any(one.label for one in found)
    tall = min(FLOOR - y - head, (width - GAP * (len(found) - 1)) / sum(shapes))
    x += (width - tall * sum(shapes) - GAP * (len(found) - 1)) / 2
    result = []
    for one, shape in zip(found, shapes):
        result.append((one, (round(x), y + head, max(1, round(tall * shape)), max(1, round(tall)))))
        x += tall * shape + GAP
    return result


def slides_of(step, found=()):
    """한 단계를 보여 줄 장들. found는 그 단계의 그림들이다."""
    title, small = step["title"], font(30, True)
    tags = f"{step['no']}단계", f"{step['no']}단계 이어서"
    aside = [EDGE + small.getlength(tag) + 60 for tag in tags]  # 단계 번호 옆에서 제목이 시작하는 곳
    # 짧은 제목은 단계 번호 옆에 적고, 길면 그 아래에 줄을 나누어 적는다
    beside = next((face for face in (font(size, True) for size in (56, 50, 44)) if len(wrap(title, face, WIDTH - EDGE - aside[0])) <= 1), None)
    face = beside or next((face for face in (font(48, True), font(42, True)) if len(wrap(title, face, INSIDE)) <= 2), font(38, True))
    lines, high = wrap(title, face, WIDTH - EDGE - aside[0] if beside else INSIDE), round(face.size * 1.28)
    below, later = TOP + 74 + (0 if beside else high * len(lines) + 14), TOP + 74

    def heading(draw, at):
        draw.rectangle((EDGE, TOP, aside[at] - 25, TOP + 51), BLUE)
        draw.text((EDGE + 18, TOP + 25), tags[at], WHITE, small, anchor="lm")
        if at:
            draw.text((aside[at], TOP + 25), one_line(title, small, WIDTH - EDGE - aside[at]), MUTED, small, anchor="lm")
        elif beside:
            draw.text((aside[at], TOP + 25), " ".join(lines), INK, face, anchor="lm")
        else:
            for number, line in enumerate(lines):
                draw.text((EDGE, TOP + 66 + high * number), line, INK, face)

    width, room = HALF if found else INSIDE, FLOOR - below if FLOOR - below > 240 else 0  # 제목이 아주 길면 첫 장에는 제목만 적는다
    for scale in SCALES:  # 그림이 여러 장이면 글도 그만큼 나누어 크게 적는다
        groups = [caution_rows(step["caution"], scale, width)]
        for kind, value in contents(step):
            groups += cell_rows(value, scale, width) if kind == "cells" else [text_rows(value, scale, width)]
        pages = paginate(filter(None, groups), room, FLOOR - later)
        if len(pages) <= max(1, len(found)):
            break
    if found:
        pages = [page for page in pages if page]
        shown = [[found[at * len(found) // max(len(pages), len(found))]] for at in range(len(pages))]
        rest = found[len(pages):]  # 글 옆에 놓고 남은 그림은 두 장씩 크게 보여 준다
        shown += [rest[at:at + 2] for at in range(0, len(rest), 2)]
        places = [placed(some, *((EDGE + HALF + GAP, HALF) if at < len(pages) else (EDGE, INSIDE)), below if room and not at else later) for at, some in enumerate(shown)]
        pages += [[]] * (len(shown) - len(pages))
        pages, shown, places = ([[]] * (not room) + some for some in (pages, shown, places))
    else:
        shown = places = [()] * len(pages)

    def paint(at, draw):
        heading(draw, min(at, 1))
        y = later if at else below
        for row in pages[at]:
            row.paint(draw, y)
            y += row.height
        for one, (x, y, wide, tall) in places[at]:
            draw.rectangle((x - 1, y - 1, x + wide, y + tall), None, LINE)
            draw.text((x, y - 36), one_line(one.label, font(26), wide), MUTED, font(26))
        if at < len(pages) - 1:
            draw.text((WIDTH - EDGE, HEIGHT - 26), "다음 장에 이어서 ▶", MUTED, font(24), anchor="rm")

    def seconds(at):
        new = [one for one in shown[at] if not at or one not in shown[at - 1]]
        letters = sum(row.count for row in pages[at]) + (0 if at else count(title))
        return min(LONGEST, max(SHORTEST, TURN + letters / SPEED + LOOK * len(new)))

    return [Slide(partial(paint, at), seconds(at), places[at]) for at in range(len(pages))]


def cover(manual, steps):
    """첫 장: 매뉴얼 이름과 판, 단계 수."""
    def paint(draw):
        face = next((face for face in (font(size, True) for size in (76, 60, 48)) if len(wrap(manual["name"], face, INSIDE - 44)) <= 3), font(48, True))
        lines, high = wrap(manual["name"], face, INSIDE - 44)[:7], round(face.size * 1.28)
        y = (HEIGHT - high * len(lines) - 130) // 2
        draw.rectangle((EDGE, y + 10, EDGE + 11, y + high * len(lines) + 118), BLUE)
        for line in lines:
            draw.text((EDGE + 44, y), line, INK, face)
            y += high
        about = " · ".join(filter(None, (tidy(manual["version"]), f"모두 {len(steps)}단계")))
        draw.text((EDGE + 44, y + 14), one_line(about, font(40), INSIDE - 44), MUTED, font(40))
        draw.text((EDGE + 44, y + 76), "소리가 없는 영상이에요.", MUTED, font(30))

    return Slide(paint, INTRO)


def draw_slide(slide, done, manual=None):
    """done은 영상이 얼마나 나아갔는지(0~1). manual이 있으면 위쪽 띠에 이름과 판을 적는다."""
    image = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(image)
    if manual:
        small = font(26)
        version = one_line(manual["version"], small, 300)
        draw.rectangle((0, 0, WIDTH, BAR - 1), INK)
        draw.text((WIDTH - EDGE, BAR // 2), version, "#c6c6c6", small, anchor="rm")
        draw.text((EDGE, BAR // 2), one_line(manual["name"], small, INSIDE - small.getlength(version) - 40), WHITE, small, anchor="lm")
    draw.rectangle((0, HEIGHT - 8, WIDTH, HEIGHT), LINE)
    draw.rectangle((0, HEIGHT - 8, round(WIDTH * done), HEIGHT), BLUE)
    slide.paint(draw)
    for one, (x, y, wide, tall) in slide.pictures:
        image.paste(pictures.draw(manual["pdf"], one, wide, tall), (x, y))
    return image


# ---- 영상 파일 ----
def encode(path, images):
    """images는 (그림, 몇 프레임 동안 보일지)를 차례로 준다. 그림이 바뀌는 곳마다 열쇠 프레임을 두어 그 시각으로 바로 옮겨 갈 수 있게 한다."""
    try:
        import av
        from av.video.frame import PictureType
    except ImportError as exc:
        raise ValueError("영상을 만드는 프로그램(av)이 설치되지 않았습니다. 인터넷에 연결하고 서버를 다시 켜 주세요.") from exc
    options = {"crf": "23", "preset": "veryfast", "tune": "stillimage", "g": "100000", "sc_threshold": "0"}
    with av.open(path, "w", options={"movflags": "+faststart"}) as out:
        stream = out.add_stream("libx264", rate=FPS, options=options)
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = WIDTH, HEIGHT, "yuv420p"
        codec.colorspace = codec.color_primaries = codec.color_trc = codec.color_range = 1  # BT.709. 적지 않으면 브라우저마다 색이 조금씩 다르다
        at = 0
        for image, frames in images:
            frame = av.VideoFrame.from_image(image).reformat(format="yuv420p", dst_colorspace=1)
            for number in range(frames):
                frame.pts, frame.pict_type = at, PictureType.NONE if number else PictureType.I
                out.mux(stream.encode(frame))
                at += 1
        out.mux(stream.encode())


def make(manual, steps, path, progress=lambda text: None):
    """path에 mp4를 만들고 (장면 시각 [{no, start, end}], 영상 길이(초))를 돌려준다."""
    progress("원문에서 그림을 찾는 중")
    picked = {step["no"]: pictures.chosen(manual["pdf"], step["picture_places"]) for step in steps if step.get("picture_places") is not None}  # 관리자가 고른 그림. 빈 목록이면 모두 뺀 것이다
    found = {} if len(picked) == len(steps) else pictures.find(manual["pdf"], steps, manual.get("left_out", ()))  # 하나라도 찾아야 하면 모든 단계의 글 자리를 본다
    found |= picked
    slides = [(None, cover(manual, steps)), *((step["no"], slide) for step in steps for slide in slides_of(step, found[step["no"]]))]
    frames = [round(slide.seconds * FPS) for _, slide in slides]
    ends = [sum(frames[:at + 1]) for at in range(len(frames))]
    scenes = []
    for (no, _), length, end in zip(slides, frames, ends):
        if no is None:
            continue
        if not scenes or scenes[-1]["no"] != no:
            scenes.append({"no": no, "start": (end - length) / FPS})
        scenes[-1]["end"] = end / FPS

    def images():
        for number, ((no, slide), length, end) in enumerate(zip(slides, frames, ends), 1):
            progress(f"영상을 그리는 중 · {len(slides)}장 가운데 {number}번째")
            yield draw_slide(slide, end / ends[-1], manual if no is not None else None), length

    encode(path, images())
    return scenes, ends[-1] / FPS
