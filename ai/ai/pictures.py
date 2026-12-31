"""작업지침서 PDF에서 단계마다 보여 줄 그림을 찾아 그린다.

작업할 곳을 알리는 화살표와 동그라미는 그림 위에 따로 그려져 있을 때가 많다. 그래서 그림만 꺼내지 않고, 표시까지 들어가는 자리를 쪽에서 잘라 보이는 대로 그린다.
자리는 모두 보이는 쪽의 왼쪽 위에서 잰 (x0, 위, x1, 아래)이고 단위는 pt다.
"""
import ctypes
import logging
import re
from collections import defaultdict, namedtuple
from functools import lru_cache, reduce
from unicodedata import normalize

import pypdfium2
import pypdfium2.raw as pdfium
from PIL import Image, ImageChops, ImageFilter

from ai.llm.pdf_vision import IMAGE_LOCATOR_SUFFIX, PDFIUM_LOCK
from ai.quiz import bare, tidy

MOST = 6  # 한 단계에 보여 줄 그림 수
SMALL, TINY = 0.015, 0.005  # 쪽 넓이의 1.5%가 안 되는 로고와 도장은 그림으로 세지 않는다. 단계가 여럿인 표의 칸에 있거나 스캔한 사진이면 0.5%까지 센다
WHOLE, PASTED = 0.8, 0.4  # 쪽을 80% 넘게 덮는 그림은 스캔한 쪽이거나 바탕이다. 글까지 그림에서 읽은 쪽이면 40%만 덮어도 스캔이다
THIN = SLIP = 5  # pt. 이보다 얇은 도형은 선이고, 그림은 칸의 선을 이만큼 넘을 수 있다
PHOTO, DIM = 0.5, 170  # 사진인 곳이 그림의 절반이거나, 종이의 색이 절반이 안 되거나, 그 밝기가 170보다 어두우면 사진이고, 아니면 글이나 표를 붙인 그림이다(제안). 그림에서 읽은 단계가 있는 쪽에서만 본다
# 그림 위나 아래에 적힌 그림의 이름. 번호가 있거나("그림 3 …"), 짧은 글에 이런 말이 있다. 나쁜 예를 따라 하지 않게 함께 보여 준다
LABEL = re.compile(r"위치|방향|전경|상세|확대|단면|조립도|배선도|[전후좌우상하정측배]면도?$|작업[전후]$|양호|양품|정상|불량|잘못|올바른|좋은|나쁜|틀린|맞는|^(?:ok|ng|o|x|good|bad|before|after)$", re.I)

Picture = namedtuple("Picture", "page box label")  # 쪽 번호, 그 쪽에서의 자리, 그림의 이름(없으면 빈 글)
Page = namedtuple("Page", "size images shapes texts sheets", defaults=[()])  # images [(그린 차례, 자리)], shapes [(그린 차례, 자리, 네모인가)], texts [(글, 자리)], sheets는 글이나 표를 붙인 그림의 자리들
Given = namedtuple("Given", "picture steps firm place")  # 그림, 자리로 본 그 단계들, 표에서 한 단계의 칸이나 줄에 있는가, 그림의 이름이 있는 자리
Flow = namedtuple("Flow", "picture page near lines zones")  # 같은 줄에 글이 없는 그림. near는 그 위아래의 글줄, lines와 zones는 그 쪽의 모든 글줄과 그림


# ---- 자리 ----
def area(box):
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def common(a, b):
    """겹치는 자리. 겹치지 않으면 넓이가 0이다."""
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def joined(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def grown(box, by):
    return box[0] - by, box[1] - by, box[2] + by, box[3] + by


def middle(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def holds(box, point):
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def in_order(boxes):
    """읽는 차례: 위에서 아래로, 같은 줄에서는 왼쪽부터."""
    rows = []
    for box in sorted(boxes, key=lambda one: one[1]):
        if rows and box[1] < middle(rows[-1][0])[1]:
            rows[-1].append(box)
        else:
            rows.append([box])
    return [box for row in rows for box in sorted(row)]


# ---- 그림의 번호 ----
DIGITS = r"\d+(?:[-.]\d+)*(?:[a-z](?![a-z\d]))?(?!\d|[-.]\d|\s?(?:장|개|매|컷)(?:[을를이씩]|[^가-힣]|$))"  # 1, 2-1, 3a. "사진 2장"은 번호가 아니다
KIND = r"(?:그림|사진|(?<![가-힣\d°%])도|(?<![a-z])(?:fig(?:ure)?s?|photos?)(?![a-z]))[ .#(<-]*(?:no\.? ?)?"
MORE = rf"\s*(?:[,·/&]|및|[와과]|and)\s*{DIGITS}(?=\s*(?:$|[])>,./·&~]|참[고조]|보[고기며]|같이|처럼|대로|및|and|[와과을를의에은는이가로도](?![가-힣])))"
SPAN = rf"\s*(?:~|\s-\s)\s*(?:{KIND})?{DIGITS}"
MENTION = re.compile(rf"({KIND})({DIGITS}(?:{SPAN}|{MORE})*)")
# "그림 1 참고", "그림 1과 같이", "[그림 1]의"는 그림을 가리키는 말이고, "그림 1. 커버"는 그림의 이름이다
POINTS = re.compile(r"[])>]*(?:(?:에서[는와]?|에[는도]?|으?로|부터|까지|처럼|대로|[을를의은는이가과와])(?![가-힣])|\s*(?:참[고조]|같이|처럼|대로|보[고며]|보세요|보십|[와과] ?같))")


def plain(text):
    """번호를 읽을 글. 전각과 ①, 여러 가지 물결표와 줄표를 한 가지로 바꾼다."""
    return re.sub("[∼〜]", "~", re.sub("[‐-―−]", "-", normalize("NFKC", text))).casefold()


def mentions(text):
    """plain을 거친 글에 적힌 그림 번호: [(시작, 끝, [(종류, 번호), ...])]. "그림 1~3"은 1, 2, 3이고, 번호는 (2, 1)처럼 나눈다."""
    found = []
    for match in MENTION.finditer(text):
        kind = "사진" if match[1].startswith(("사진", "photo")) else "그림"
        numbers, last = [], 0
        for one in re.finditer(DIGITS, match[2]):
            number = tuple(int(part) if part.isdigit() else part for part in re.findall(r"\d+|[a-z]", one[0]))
            if numbers and re.search(r"~|\s-\s", match[2][last:one.start()]):
                head, first = numbers[-1][:-1], numbers[-1][-1]
                if number[:-1] in (head, ()) and isinstance(first, int) and isinstance(number[-1], int):
                    numbers += [(*head, at) for at in range(first + 1, min(number[-1], first + 100))]
                    number = *head, number[-1]
            numbers.append(number)
            last = one.end()
        found.append((*match.span(), [(kind, number) for number in numbers]))
    return found


@lru_cache(20000)
def named(text):
    """그림의 이름을 적은 글이면 (번호들, 확실한가). 아니면 None. 번호만 있거나("그림 1") 문장이면("그림 1 위치의 볼트를 푼다.") 그림을 가리키는 말일 수도 있다."""
    text = plain(text)
    [(start, end, keys), *_] = mentions(text) or [(len(text), 0, [])]
    if not keys or re.search(r"\w", text[:start]) or POINTS.match(text, end):
        return None
    return keys, bool(re.search(r"\w", text[end:])) and not (re.match(r"\)*\s*\w", text[end:]) and re.search(r"(?:다|오|요)\W*$", text))


# ---- 쪽 읽기 ----
def read(page):
    """쪽에 그린 그림, 도형, 글의 자리."""
    width, height = page.get_size()

    def place(x, y):  # 돌리거나 잘라 낸 쪽도 보이는 대로 잰다
        out = ctypes.c_int(), ctypes.c_int()
        pdfium.FPDF_PageToDevice(page, 0, 0, round(width * 10), round(height * 10), 0, x, y, *out)
        return out[0].value / 10, out[1].value / 10

    def seen(left, bottom, right, top):
        (a, b), (c, d) = place(left, bottom), place(right, top)
        return min(a, c), min(b, d), max(a, c), max(b, d)

    images, shapes = [], []
    for at, one in enumerate(page.get_objects(filter=[pdfium.FPDF_PAGEOBJ_IMAGE, pdfium.FPDF_PAGEOBJ_PATH])):
        box, group, picture = one.get_bounds(), one.container, one.type == pdfium.FPDF_PAGEOBJ_IMAGE
        if picture:
            box = common(box, clip(one) or box)
        while group:  # 묶음 안의 자리는 묶음에서 잰 것이다
            box, group = group.get_matrix().on_rect(*box), group.container
        box = common(seen(*box), (0, 0, width, height))
        if picture:
            images.append((at, box))
        elif box[0] <= box[2] and box[1] <= box[3]:
            shapes.append((at, box, pdfium.FPDFPath_CountSegments(one) <= 5))
    return Page((width, height), [one for one in images if area(one[1])], shapes, texts(page.get_textpage(), seen))


def clip(one):
    """그림에서 보이는 곳. 문서에서 자른 그림은 온 그림이 들어 있고 일부만 보인다. 자르지 않았으면 None."""
    path, box = pdfium.FPDFPageObj_GetClipPath(one), None
    for number in range(pdfium.FPDFClipPath_CountPaths(path)):
        points = []
        for at in range(pdfium.FPDFClipPath_CountPathSegments(path, number)):
            x, y = ctypes.c_float(), ctypes.c_float()
            pdfium.FPDFPathSegment_GetPoint(pdfium.FPDFClipPath_GetPathSegment(path, number, at), x, y)
            points.append((x.value, y.value))
        if points:
            xs, ys = zip(*points)
            part = min(xs), min(ys), max(xs), max(ys)
            box = common(box, part) if box else part
    return box


def texts(page, seen):
    """글자를 한 줄씩 잇는다. 사이가 넓으면 다른 칸의 글이다."""
    found = []
    for at in range(page.count_chars()):
        letter = chr(pdfium.FPDFText_GetUnicode(page, at))
        if letter.isspace() or not letter.isprintable():
            continue
        box = seen(*page.get_charbox(at, loose=True))
        high = max(box[3] - box[1], 1)
        if found:
            text, last = found[-1]
            gap = box[0] - last[2]
            if abs(box[3] - last[3]) < high / 2 and -high < gap < high * 1.2:
                found[-1] = text + (" " if gap > high / 5 else "") + letter, joined(last, box)
                continue
        found.append((letter, box))
    return found


def cropped(page, box, scale):
    width, height = page.get_size()
    return page.render(scale=scale, crop=(box[0], height - box[3], width - box[2], box[1])).to_pil().convert("RGB")


# ---- 그림과 표시 ----
def one_picture(a, b):
    """겹쳐 놓은 그림이나, 그림 하나를 띠로 나눈 조각인가."""
    both = common(a, b)
    wide, tall = both[2] - both[0], both[3] - both[1]
    if wide > 0 and tall > 0:
        return wide * tall > min(area(a), area(b)) / 10
    return any(-1 < gap <= 0 and abs(a[side] - b[side]) < 1 and abs(a[side + 2] - b[side + 2]) < 1 for gap, side in ((tall, 0), (wide, 1)))


def merged(spots):
    """한 그림인 것끼리 합친다. spots는 [(그린 차례, 자리)]."""
    found = []
    for at, box in spots:
        while same := [one for one in found if one_picture(one[1], box)]:
            found = [one for one in found if one not in same]
            at = min(at, *(one[0] for one in same))
            for one in same:
                box = joined(box, one[1])
        found.append((at, box))
    return found


def is_mark(shape, square, picture):
    """그림 위에 그린 표시(화살표, 동그라미, 이름을 적은 상자)인가. 그림을 둘러싼 칸과 이웃한 칸은 아니다."""
    inner = grown(picture, -SLIP)
    if min(shape[2] - shape[0], shape[3] - shape[1]) <= THIN:  # 칸의 선은 그림의 가장자리를 지나고, 표시하는 선은 그림 안에서 끝난다
        return holds(inner, shape[:2]) or holds(inner, shape[2:])
    return area(common(shape, inner)) > (area(shape) / 5 if square else 0) and area(common(shape, picture)) < area(picture) * 0.9


def told(page, steps):
    """단계의 글이 적힌 줄의 자리들. 원문 근거에 함께 들어 있어도 "CN1", "손잡이"처럼 이름만 적은 줄은 뺀다."""
    lines, found = {bare(text) for text, _ in page.texts}, []
    for step in steps:
        cells, title = [part for one in re.split(r"[|\n]", step["quote"]) if (part := bare(one))], bare(step["title"])
        whole = title and any(title in one for one in cells)  # 제목이 한 줄에 다 들어 있다
        for text, place in page.texts:
            line = bare(text)
            if line in cells:  # 제목이 있는 줄, 문장, "공구: 니퍼"
                mine = title and (title in line if whole else line in title) or len(text) > 20 or re.search(r"[:：]|(?:다|오|요)\W*$", text)
            else:  # 여러 줄로 나뉜 글의 한 줄. 그 글이 한 줄로 따로 있으면 낱말만 같은 이름이다
                mine = len(line) > 4 and any(line in one and one not in lines for one in cells)
            if mine:
                found.append(place)
    return found


def without(whole, box, places):
    """places(단계의 글)가 들어가지 않게 줄인 자리. 그림(box)은 자르지 않는다."""
    for place in places:
        if area(common(whole, place)) and not area(common(box, place)):
            cuts = [(whole[0], place[3], *whole[2:])] * (place[3] <= box[1]) + [(*whole[:3], place[1])] * (place[1] >= box[3])
            cuts += [(place[2], *whole[1:])] * (place[2] <= box[0]) + [(*whole[:2], place[0], whole[3])] * (place[0] >= box[2])
            whole = max(cuts, key=area)
    return whole


def spots_of(page, steps=()):
    """그림마다 표시까지 들어가는 자리. steps는 그 쪽의 단계들이고, 그 글은 그림에 넣지 않는다."""
    found, own = [], told(page, steps)
    for at, box in merged([one for one in page.images if area(one[1]) < WHOLE * page.size[0] * page.size[1]]):
        marks = [shape for after, shape, square in page.shapes if after > at and is_mark(shape, square, box)]
        whole, room = box, cell(box, page) or (0, 0, *page.size)
        for shape in marks:
            whole = joined(whole, shape)
        for text, place in page.texts:  # 그림 밖으로 나온 선 끝에 적힌 이름
            if len(text) <= 20 and place not in own and holds(room, middle(place)) and any(area(common(grown(shape, 6), place)) and not holds(box, middle(place)) for shape in marks):
                whole = joined(whole, place)
        found.append((at, without(whole, box, own)))
    return [box for _, box in merged(found)]


def visible(page, box):
    """(흰 여백을 뺀 자리, 다른 쪽의 그림과 같은지 견줄 8x8 그림). 가려졌거나 비어 있으면 None."""
    wide, tall = box[2] - box[0], box[3] - box[1]
    scale = max(min(1, 400 / max(wide, tall)), 3 / min(wide, tall))  # 가늘고 긴 그림도 3픽셀은 되게 그린다
    image = cropped(page, box, scale).convert("L")
    ink = image.point(lambda value: 255 * (value < 245)).getbbox()
    if not ink:
        return None
    left, top, right, bottom = (value / scale for value in ink)
    return common(box, grown((box[0] + left, box[1] + top, box[0] + right, box[1] + bottom), 3)), image.resize((8, 8), Image.BOX).tobytes()


# ---- 스캔한 쪽 ----
def is_scan(source, page, steps):
    """글까지 그림인 쪽인가. 글자를 그림에서 읽었거나, 스캐너가 그림 뒤에 글자를 숨겨 둔 쪽이다."""
    if max((area(box) for _, box in page.images), default=0) < PASTED * page.size[0] * page.size[1]:
        return False
    letters = next(source.get_objects(filter=[pdfium.FPDF_PAGEOBJ_TEXT]), None)
    return all(step["locator"].endswith(IMAGE_LOCATOR_SUFFIX) for step in steps) or bool(letters) and pdfium.FPDFTextObj_GetTextRenderMode(letters) == 3


def photos(image, unit=2):
    """스캔한 쪽에서 사진이 있는 자리. image는 1pt를 2픽셀로 그린 쪽이다. 글이 있는 곳은 종이가 사이사이 보이고, 사진은 종이가 거의 보이지 않는다."""
    image = image.convert("L")
    paper = max(range(128, 256), key=image.histogram().__getitem__)  # 가장 많은 밝기가 종이의 색이다
    cells = image.point(lambda value: 255 * (value < paper - 25)).reduce(2 * unit).point(lambda value: 255 * (value > 150))

    def closed(across, down):
        """한 방향으로만 틈을 메운다."""
        some = cells
        for pick in ImageChops.lighter, ImageChops.darker:
            some = reduce(pick, (ImageChops.offset(some, at * across, at * down) for at in range(-2, 3)))
        return some

    cells = ImageChops.darker(closed(1, 0), closed(0, 1))  # 사진 속의 흰 점은 메워지고, 나란한 사진 사이의 틈은 남는다
    for kind in (ImageFilter.MinFilter,) * 8 + (ImageFilter.MaxFilter,) * 8:  # 글자와, 색을 칠한 얇은 칸을 지운다
        cells = cells.filter(kind(3))
    data, wide, parts = cells.tobytes(), cells.width, []
    for y in range(cells.height):  # 위아래로 닿은 것끼리 모은다: [자리, 마지막으로 닿은 줄의 (왼쪽, 오른쪽, 줄)]
        for run in re.finditer(b"\xff+", data[y * wide:(y + 1) * wide]):
            left, right = run.span()
            same = [one for one in parts if any(at >= y - 1 and a < right and b > left for a, b, at in one[1])]
            parts = [one for one in parts if one not in same]
            parts.append([reduce(joined, (one[0] for one in same), (left, y, right, y + 1)), [line for one in same for line in one[1] if line[2] >= y - 1] + [(left, right, y)]])
    found = [box for _, box in merged([(0, tuple(value * unit for value in box)) for box, _ in parts])]
    return [box for box in found if min(box[2] - box[0], box[3] - box[1]) > 44]


def inside(source, box):
    """그림 box가 글이나 표를 붙인 것이면 그 안에 있는 사진들의 자리, 사진이면 None."""
    image = cropped(source, box, 2).convert("L")
    counts, (dark, light) = image.histogram(), image.getextrema()
    paper = max(range(128, 256), key=counts.__getitem__)
    found = [common(tuple(side + box[at % 2] for at, side in enumerate(one)), box) for one in photos(image)]
    if light - dark < 25 or paper < DIM or sum(map(area, found)) >= PHOTO * area(box) or sum(counts[paper - 25:paper + 26]) < PHOTO * sum(counts):
        return None
    return [common(grown(one, 8), box) for one in found]


# ---- 어느 단계의 그림인가 ----
def cell(box, page):
    """그림을 둘러싼 표의 칸. 네 쪽에 선이 모두 있지 않으면 None. 그림에 꼭 맞는 네모는 닿아 있는 네모가 있을 때만 칸이고, 없으면 그림의 테두리다."""
    (x, y), walls, tight = middle(box), [None] * 4, None
    for _, one, _ in page.shapes:
        edges = []
        if one[2] - one[0] <= THIN or one[3] - one[1] <= THIN:
            side = 0 if one[2] - one[0] <= THIN else 1
            if one[1 - side] - 1 <= (y, x)[side] <= one[3 - side] + 1:
                edges = [(side, one[side])] if one[side] <= box[side] + SLIP else [(side + 2, one[side])] if one[side + 2] >= box[side + 2] - SLIP else []
        elif area(common(one, box)) > area(box) * 0.8 and area(one) > area(box):  # 칸을 네모로 그렸다
            if all(abs(a - b) <= SLIP for a, b in zip(one, box)):
                tight = one
            else:
                edges = enumerate(one)
        for side, edge in edges:
            if walls[side] is None or (edge > walls[side] if side < 2 else edge < walls[side]):
                walls[side] = edge
    if None not in walls:
        return tuple(walls)
    return tight if tight and any(abs(one[side] - tight[(side + 2) % 4]) < 2 and area(common(grown(one, 2), tight)) for _, one, _ in page.shapes for side in range(4)) else None


def written(steps, page, zones):
    """단계의 원문 근거에 있는 글줄: [(자리, 그 글이 있는 단계들)]. zones(그림과 그 이름의 자리)에 적힌 글은 뺀다.

    네 글자까지는 원문의 한 칸과 똑같아야 한다. 순번 12는 "12 N·m"에 적힌 것이 아니다."""
    quotes = {step["no"]: bare(step["quote"]) for step in steps}
    cells = {step["no"]: {bare(part) for part in re.split(r"[|\n]", step["quote"])} for step in steps}
    found = []
    for text, box in page.texts:
        text = bare(text)
        same = [no for no, quote in quotes.items() if text and text in quote]
        if any(len(text) > 4 or text in cells[no] for no in same) and not any(holds(zone, middle(box)) for zone in zones):
            found.append((box, same))
    return found


def starts(lines):
    """한 단계에만 있는 글줄로 본 [(단계의 글이 시작하는 높이, 단계 번호)]. 위에 있는 단계부터다."""
    tops = {}
    for box, same in lines:
        if len(same) == 1:
            tops[same[0]] = min(tops.get(same[0], box[1]), box[1])
    return sorted((top, no) for no, top in tops.items())


def column(box, lines):
    """lines 가운데 그림과 같은 단에 있는 것. 좌우가 겹치는 글줄은 한 단이다."""
    left, _, right, _ = box
    while True:
        same = [one for one in lines if one[0][0] < right and one[0][2] > left]
        wider = min((one[0][0] for one in same), default=left), max((one[0][2] for one in same), default=right)
        if left <= wider[0] and wider[1] <= right:
            return same or lines
        left, right = min(left, wider[0]), max(right, wider[1])


def beside(box, page, lines, sure, room=None):
    """(그림과 같은 칸이나 같은 줄에 적힌 단계들, 없으면 같은 단에서 그림의 위아래에 적힌 글줄들). sure는 자리를 아는 단계들이다."""
    def owners(some):  # 글이 똑같아 어느 단계인지 모르는 줄뿐이면 그 단계들 모두
        return list(dict.fromkeys([same[0] for _, same in some if len(same) == 1] or [no for _, same in some for no in same if no not in sure]))

    room = room or cell(box, page) or box
    if room == box:
        lines = column(box, lines)
    row = [one for one in lines if room[1] < middle(one[0])[1] < room[3]]
    inside = [one for one in row if room[0] < middle(one[0])[0] < room[2]]
    if room != box and (len(owners(inside)) > 1 or len(inside) == len(lines)):  # 여러 단계와 그림을 함께 두른 테두리다
        return beside(box, page, inside, sure, box)
    mine = owners(inside) or owners(row)  # 여러 줄에 걸친 칸이면 그 줄들의 단계 모두
    return mine, [] if mine else lines if room == box else [one for one in lines if room[0] < middle(one[0])[0] < room[2]] or lines


def goes_first(flows, written_on):
    """글과 그림이 위아래로 번갈아 나오는 문서에서 그림이 제 글보다 먼저 나오는가. 번갈아 나오지 않으면 None. written_on은 단계의 글이 있는 쪽들이다.

    글로 시작해 그림으로 끝나는 문서는 글이 먼저다. 그렇지 않으면 그림이 위아래 글 가운데 어느 쪽과 더 가까운지로, 비슷하면 그림으로 시작해 글로 끝나는 쪽이 많은지로 정한다."""
    ends, gaps, turns = {}, 0, False  # ends는 {쪽 번호: [그림으로 시작하는가, 그림으로 끝나는가]}
    for picture, page, near, lines, zones in flows:
        zone, table = next(one for one in zones if holds(one, middle(picture.box))), cell(picture.box, page)
        if table and any(holds(table, middle(one)) for one, _ in lines):  # 글과 그림을 함께 두른 테두리
            table = None
        y, tops = middle(zone)[1], [top for top, _ in starts(near)]
        ends.setdefault(picture.page, [not tops or y < tops[0], None])[1] = not tops or y > tops[-1]
        left, _, right, _ = reduce(joined, (one for one, _ in near), zone)
        row = table or reduce(joined, (one for one in zones if one[1] < y < one[3] and one[0] < right and one[2] > left))  # 나란히 있는 그림들은 함께 본다
        above, below = [row[1] - one[3] for one, _ in near if middle(one)[1] < row[1]], [one[1] - row[3] for one, _ in near if middle(one)[1] > row[3]]
        if above and below:
            turns = True
            if not table and abs(min(above) - min(below)) > 10:
                gaps += 1 if min(below) < min(above) else -1
    if not turns:
        return None
    first, last = min(ends), max(ends)
    whole = (ends[first][0] and first <= min(written_on)) - (ends[last][1] and last >= max(written_on))
    if whole < 0:
        return False
    return gaps > 0 if gaps else whole > 0 or 2 * sum(start - end for start, end in ends.values()) > len(ends)


def follow(flow, first, last, later, torn):
    """위아래로 이어지는 글에서 그림이 보여 주는 단계들. first는 goes_first()의 값, last와 later는 앞쪽의 마지막 단계와 뒤쪽의 첫 단계, torn은 앞쪽에서 나뉜 줄의 그림인가다."""
    y = middle(flow.picture.box)[1]
    above, below = [no for top, no in starts(flow.near) if top < y], [no for top, no in starts(flow.near) if top >= y]
    if first:
        return below[:1] or later or above[-1:]
    if above:
        home = cell(min(box for box, same in flow.near if same == above[-1:]), flow.page)
        if home and not holds(home, middle(flow.picture.box)):  # 여러 단계를 적은 칸의 그림은 그 단계들의 것이다
            return [no for _, no in starts([one for one in flow.near if holds(home, middle(one[0]))])]
        return above[-1:]
    return below if first is None and not torn else last or below[:1]  # 맨 위의 그림 아래에 단계들이 이어지거나, 앞쪽에서 이어진 그림이다


def label(box, page, below=None):
    """(그림의 이름, 그 자리): 그림 바로 위나 아래, 또는 그 칸의 머리글. 없으면 빈 글과 그림의 자리. "작 업 위 치"처럼 한 글자씩 띄운 이름은 붙인다. below가 True면 아래, False면 위에서만 찾는다."""
    room, found = cell(box, page) or box, []
    for text, place in page.texts:
        head, *rest = re.split(r"(?=[(（\[])", tidy(text), maxsplit=1)
        if all(len(word) == 1 for word in head.split()):
            head = re.sub(r"\s", "", head) + " " * bool(rest)
        near = box if holds(room, middle(place)) else room  # 같은 칸에 적힌 이름은 그림에서, 머리글 칸의 이름은 칸에서 잰다
        gap = max(min(box[1], near[1]) - place[3], place[1] - max(box[3], near[3]))
        if below is not None and below != (middle(place)[1] > middle(box)[1]):
            continue
        if any(near[0] - SLIP < x < near[2] for x in (place[0], middle(place)[0])) and gap < 25 and not holds(box, middle(place)) and (named(text) or len(text) <= 20 and LABEL.search(re.sub(r"\s", "", head))):
            found.append((abs(gap), (head + "".join(rest)).strip(), place))
    return min(found)[1:] if found else ("", box)


def labels(spots, page):
    """그림마다 label(). 번호가 있는 이름 하나를 그 위와 아래의 그림이 함께 가지면, 이름을 늘 그림의 아래에 적는지 위에 적는지로 가린다."""
    names, sides = [label(box, page) for box in spots], {}
    for box, (name, place) in zip(spots, names):
        if named(name):
            sides.setdefault(place, set()).add(middle(place)[1] > middle(box)[1])
    if all(len(some) == 1 for some in sides.values()):
        return names

    def fit(side):  # 서로 다른 이름을 더 많이, 더 가까이 붙이는 쪽
        some = [(place, max(box[1] - place[3], place[1] - box[3])) for box, (name, place) in zip(spots, side) if named(name)]
        return len({place for place, _ in some}), -sum(gap for _, gap in some)

    best = max(([label(box, page, below) for box in spots] for below in (True, False)), key=fit)
    return [new if named(old[0]) else old for old, new in zip(names, best)]


# ---- 번호로 가리키는 그림 ----
def pointed(step, page, attached):
    """단계의 글이 가리키는 그림 번호들. attached는 그 쪽에서 그림에 붙은 이름 [(글, 자리)]이다. 원문 근거에 든 그림의 이름은 가리키는 말이 아니다."""
    names = [re.compile(r"\s*".join(map(re.escape, re.sub(r"\s", "", plain(text))))) for text, _ in attached if named(text)[1]]
    found, quote = [], re.sub(r"([(\[<]\s*(?:그림|사진))\s*\n\s*(?=\d)", r"\1 ", step["quote"])  # "(그림"에서 줄이 바뀌었다
    for line in quote.splitlines():
        parts = [plain(part) for part in line.split("|")]
        for name in names:
            parts = [name.sub(" ", part) for part in parts]
        known = [named(part) for part in parts]
        words = any(part.strip() and not one for part, one in zip(parts, known))  # 표의 줄에 다른 글이 함께 있다
        for part, one in zip(parts, known):
            if one and (one[1] or not words):
                here = [place for text, place in page.texts if bare(text) == bare(part)]
                if one[1] or not here or any(place in here for _, place in attached):
                    continue
            found += [key for _, _, keys in mentions(part) for key in keys]
    return list(dict.fromkeys(found))


def captions(page, attached):
    """쪽에 적힌 그림의 이름: [(자리, 번호들)]. 이름이 바로 위아래로 이어지는 그림 목차는 뺀다."""
    places = {place for _, place in attached}
    some = [(place, one) for text, place in page.texts if (one := named(text)) and (one[1] or place in places)]
    near = lambda a, b: a != b and abs(a[0] - b[0]) < SLIP and abs(a[1] - b[1]) < 2 * (a[3] - a[1])
    return [(place, keys) for place, (keys, _) in some if place in places or not any(near(place, other) for other, _ in some)]


def pages_naming(pdf, keys, known):
    """known에 없는 쪽 가운데 keys의 번호가 적힌 쪽들."""
    found = []
    with PDFIUM_LOCK, pypdfium2.PdfDocument(pdf) as document:
        for number in range(1, len(document) + 1):
            if number not in known:
                try:
                    lines = document[number - 1].get_textpage().get_text_bounded().splitlines()
                except Exception:  # 깨진 쪽
                    logging.exception("%s쪽의 글을 읽지 못함", number)
                    continue
                if any(key in keys for line in lines for _, _, some in mentions(plain(line)) for key in some):
                    found.append(number)
    return found


def nearest(wanted, places):
    """가리키는 곳마다 어느 이름인가. wanted는 [(자리, 번호)], places는 {번호: [자리, ...]}이고 자리는 (쪽, 높이)다.

    같은 번호가 장마다 다시 나오면, 늘 글의 뒤에(또는 앞에) 그림을 두는 문서인지 먼저 본다. 아니면 같은 쪽, 가까운 쪽의 것이다."""
    far = lambda at, one: (abs(at[0] - one[0]), abs(at[1] - one[1]))
    after = [min((one for one in places[key] if one >= at), default=None) for at, key in wanted]
    before = [max((one for one in places[key] if one <= at), default=None) for at, key in wanted]
    whole = [some for some in (after, before) if None not in some]
    if whole:
        return min(whole, key=lambda some: sum(abs(at[0] - one[0]) for (at, _), one in zip(wanted, some)))
    return [min(places[key], key=lambda one: far(at, one)) for at, key in wanted]


def by_number(pdf, every, pages, here, lines_of):
    """그림의 번호를 가리키는 단계가 있으면 자리보다 먼저 믿고 every를 고친다."""
    attached, wanted, places, owners = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)

    def note(number, page):
        for place, keys in captions(page, attached[number]):
            for key in keys:
                places[key].append((number, place[1], place))

    for given in every:
        if given.place and given.place not in [place for _, place in attached[given.picture.page]]:
            attached[given.picture.page].append((given.picture.label, given.place))
    for number, steps in here.items():
        if number in pages:
            page, tops = pages[number][0], {no: top for top, no in starts(lines_of.get(number, []))}
            for step in steps:
                for key in pointed(step, page, attached[number]):
                    at = [place[1] for text, place in page.texts if bare(text) in bare(step["quote"]) and any(key in keys for _, _, keys in mentions(plain(text)))]
                    wanted[step["no"]].append(((number, min(at, default=tops.get(step["no"], 0))), key))
    for number, (page, *_) in pages.items():
        note(number, page)
    if wanted:
        more = {number: seen for number in pages_naming(pdf, {key for some in wanted.values() for _, key in some}, pages) if (seen := try_look(pdf, number, []))}
        for number, (page, spots, _) in without_logos(more, defaultdict(list)).items():
            for box, (name, place) in zip(spots, labels(spots, page)):
                if named(name):
                    every.append(Given(Picture(number, box, name), [], False, place))
                    attached[number].append((name, place))
            note(number, page)

    asked = []
    for no, some in wanted.items():
        for at, (kind, number) in some:
            keys = [(kind, number)]
            if keys[0] not in places and len(number) == 2 and all((kind, (one,)) in places for one in number):  # "Fig. 1-3"은 1에서 3까지다
                keys = [(kind, (one,)) for one in range(number[0], number[1] + 1)]
            asked += [(no, at, key) for key in keys if key in places]
    for (no, *_), (number, _, place) in zip(asked, nearest([(at, key) for _, at, key in asked], places)):
        owners[number, place].append(no)

    loose = defaultdict(list)  # 표의 칸이 아니라 위아래 자리로만 붙인, 번호가 있는 그림들
    for given in every:
        if given.place and not given.firm:
            for no in given.steps:
                loose[no].append((given.picture.page, given.place))
    page_of = {step["no"]: number for number, steps in here.items() for step in steps}
    order, shown = {no: at for at, no in enumerate(page_of)}, {no for given in every for no in given.steps}

    def stays(given, no):
        """번호가 있는 그림을 자리로 본 단계에도 그대로 두는가."""
        mine = owners.get((given.picture.page, given.place), [])
        if no in mine or no in wanted:  # 다른 번호를 가리키는 단계의 그림이 아니다
            return no in mine or given.firm and not mine
        if given.firm:
            return True
        together = set(loose[no])
        if mine:  # 바로 위에 적힌 단계의 그림을 뒤에서 다시 가리킨다
            return len(together) == 1 and given.picture.page == page_of[no] and all(order[no] < order[other] for other in mine)
        others = [step["no"] for step in here[page_of[no]] if step["no"] != no]
        alone = others and not any(other in shown for other in others)
        return not any(one in owners for one in together) and not (len(together) > 1 and alone)  # 그림을 한곳에 모아 둔 문서면 누구의 것인지 모른다

    every[:] = [given._replace(steps=[*dict.fromkeys(owners.get((given.picture.page, given.place), []) + [no for no in given.steps if stays(given, no)])]) if given.place else given for given in every]
    return {(given.picture, no) for given in every if given.place for no in owners.get((given.picture.page, given.place), [])}


# ---- 부르는 곳 ----
def look(pdf, number, steps):
    """(쪽, 그림들 [(자리, 견줄 작은 그림)], 자를 때 더할 너비). 없는 쪽이면 None."""
    with PDFIUM_LOCK, pypdfium2.PdfDocument(pdf) as document:
        if number > len(document):
            return None
        source = document[number - 1]
        page = read(source)
        if not is_scan(source, page, steps):
            least = TINY * page.size[0] * page.size[1]  # 이보다 작으면 어차피 보여 주지 않는다
            spots = [seen for box in spots_of(page, steps) if area(box) >= least and (seen := visible(source, box))]
            if any(step["locator"].endswith(IMAGE_LOCATOR_SUFFIX) for step in steps):  # 단계를 읽은 표 그림은 그 단계의 그림이 아니다. 그 안의 사진만 쓴다
                parts = [(one, inside(source, one[0])) for one in spots]
                page = page._replace(sheets=[box for (box, _), some in parts if some is not None])
                spots = [each for one, some in parts for each in ([one] if some is None else [(box, b"") for box in some])]
            return page, spots, 0
        image = cropped(source, (0, 0, *page.size), 2)
    return page, [(box, b"") for box in photos(image)], 8  # 스캔한 사진은 가장자리에 걸친 표시까지 들어가게 넉넉히 자른다


def try_look(pdf, number, steps):
    """look(). 그림을 찾지 못해도 글은 보여 줄 수 있게 오류를 내지 않는다."""
    try:
        return look(pdf, number, steps)
    except Exception:
        logging.exception("%s쪽의 그림을 찾지 못함", number)


def find(pdf, steps, left_out=()):
    """단계마다 보여 줄 그림: {단계 번호: [그림, ...]}. "그림 1 참고"처럼 번호로 가리키는 그림, 원문에서 그 단계와 같은 칸이나 같은 줄, 없으면 바로 위아래에 있는 그림이다.

    left_out은 보류하거나 지워서 영상에 넣지 않는 단계들. 그 단계의 그림이 옆 단계에 붙지 않게 글의 자리만 본다."""
    quotes = [quote for step in steps if (quote := bare(step["quote"]))]
    left_out = [one for one in left_out if not any(bare(one["quote"]) in quote or quote in bare(one["quote"]) for quote in quotes)]
    here, pages = defaultdict(list), {}
    for step in (*steps, *({**one, "no": -at} for at, one in enumerate(left_out, 1))):
        if match := re.match(r"PDF (\d+)쪽", step["locator"]):
            here[int(match[1])].append(step)
    for number in sorted({*here, *(number + 1 for number in here)}):  # 글에 이어진 그림만 다음 쪽에 있기도 하다
        if seen := try_look(pdf, number, here.get(number, [])):
            pages[number] = seen

    every, flows, lines_of, columns = [], [], {}, []  # every는 읽는 차례대로 [그림, 그 단계들], columns는 표에서 단계의 글과 나란히 그림이 있는 칸들
    for number, (page, spots, margin) in without_logos(pages, here).items():
        numbers = [step["no"] for step in here.get(number, [])]
        names, titles = labels(spots, page), "|".join(bare(step["title"]) for step in here.get(number, []))
        own = {name for name, _ in names if bare(name) in titles and not (named(name) and re.fullmatch(r"\D+[\da-z.-]+", bare(name)))}  # 이름이 아니라 단계의 제목이다. 제목에 "그림 1 참고"가 있어도 "그림 1"은 이름이다
        zones = [box if name in own else joined(box, place) for box, (name, place) in zip(spots, names)]  # 그림 아래에 이름이 있으면 그 이름까지 그림으로 본다
        lines = lines_of[number] = written(here.get(number, []), page, zones)
        sure = {no for _, no in starts(lines)}
        unplaced = [step["no"] for step in here.get(number, []) if step["locator"].endswith(IMAGE_LOCATOR_SUFFIX) and not any(step["no"] in same for _, same in lines)]
        pasted = [box for box in spots if any(holds(sheet, middle(box)) for sheet in page.sheets)]  # 표 그림 안의 사진들
        for at, (box, (name, place)) in enumerate(zip(spots, names)):
            picture, room = Picture(number, common(grown(box, margin), (0, 0, *page.size)), name), cell(box, page)
            mine, near, firm = [], lines, False
            if lines and box in pasted:  # 글자로 적힌 단계의 사진이 아니다
                picture = picture._replace(label=f"원문 {number}쪽의 그림" * (len(unplaced) > 1))
                mine = [unplaced[pasted.index(box)]] if len(pasted) == len(unplaced) and min(unplaced) > 0 else unplaced
            elif lines:
                mine, near = beside(box, page, lines, sure)
                firm = bool(room) and len(mine) == 1
            elif numbers:  # 글의 자리를 모르는 스캔. 수가 같으면 차례대로 짝짓고, 아니면 함께 보여 준다
                picture = picture._replace(label=name or f"원문 {number}쪽의 그림" * (len(numbers) > 1))
                mine = numbers[at:at + 1] if len(spots) == len(numbers) and min(numbers) > 0 else numbers
            numbered = bool(named(name)) and name not in own and box not in pasted
            every.append(Given(picture, mine, firm, place if numbered else None))
            y, tops = middle(box)[1], [one[1] for one, _ in lines]
            if not mine and (box in pasted or any(sheet[1] < y and not any(sheet[1] < top < y for top in tops) for sheet in page.sheets)):
                continue  # 바로 위에 있는 것이 표 그림이면, 그 표에서 읽은 단계의 그림일 수 있다
            if mine and room:
                columns.append(room)
            elif not mine and (numbers or few_words(page, zones)):
                flows.append((len(every) - 1, room, numbers, Flow(picture, page, near, lines, zones)))

    rest = []
    for one, room, numbers, flow in flows:
        last, later = ([no for _, no in starts(lines_of.get(flow.picture.page + step, []))] for step in (-1, 1))
        if last and any(sheet[1] > max(box[1] for box, _ in lines_of[flow.picture.page - 1]) for sheet in pages[flow.picture.page - 1][0].sheets):
            last = []  # 앞쪽이 표 그림으로 끝나면 그 표에서 읽은 단계가 마지막이다
        # 앞쪽의 마지막 단계에 아직 그림이 없으면, 맨 위의 그림은 앞쪽에서 이어진 것일 수 있다. 표에서 그림이 있던 칸이면 틀림없다
        carried = last and not any(last[-1] in given.steps for given in every)
        torn = bool(carried and room and any(abs(room[0] - each[0]) + abs(room[2] - each[2]) < SLIP for each in columns))
        if len(numbers) == 1 and room and not carried:  # 단계가 하나뿐인 쪽의 칸에 있는 그림
            every[one] = every[one]._replace(steps=numbers)
        else:
            rest.append((one, flow, last[-1:], later[:1], torn))
    first = goes_first([flow for _, flow, *_ in rest], [number for number, lines in lines_of.items() if lines])
    for one, flow, last, later, torn in rest:
        every[one] = every[one]._replace(steps=follow(flow, first, last, later, torn))

    pointed_at = by_number(pdf, every, pages, here, lines_of)
    every.sort(key=lambda given: given.picture.page)
    found = {step["no"]: [given.picture for given in every if step["no"] in given.steps] for step in steps}
    return {no: sorted(some, key=lambda one: ((one, no) not in pointed_at, "위치" not in one.label))[:MOST] for no, some in found.items()}  # 번호로 가리킨 그림, 어디인지 알리는 그림을 먼저 보여 준다


def chosen(pdf, places):
    """관리자가 고른 [(쪽, (x0, y0, x1, y1), 이름), ...]을 그림으로 바꾼다. 차례는 그대로다. 쪽을 벗어난 만큼은 자르고, 없는 쪽이나 잘못된 자리는 뺀다."""
    found = []
    if not places:
        return found
    try:
        with PDFIUM_LOCK, pypdfium2.PdfDocument(pdf) as document:
            for place in places:
                try:
                    page, box, name = place
                    if not 1 <= page <= len(document):
                        raise ValueError("없는 쪽")
                    box = common(tuple(map(float, box)), (0, 0, *document.get_page_size(page - 1)))
                    if not min(box[2] - box[0], box[3] - box[1]) >= 1:  # 1pt도 안 되면 그릴 것이 없다
                        raise ValueError("쪽을 벗어남")
                    found.append(Picture(page, box, str(name or "")))
                except Exception as error:
                    logging.warning("고른 그림을 영상에 넣지 못함(%s): %s", error, place)
    except Exception:
        logging.exception("고른 그림이 있는 원문을 열지 못함")
    return found


def without_logos(pages, here):
    """쪽마다 (쪽, 읽는 차례대로 그림의 자리들, 자를 때 더할 너비). 로고, 도장, 아이콘은 뺀다. pages는 {쪽 번호: look()의 값}, here는 {쪽 번호: 그 쪽의 단계들}."""
    place, often = lambda box: tuple(round(value / 5) for value in box), defaultdict(list)
    for _, spots, _ in pages.values():
        for box, face in spots:
            often[place(box)].append(face)

    def is_shown(box, face, page, margin, several):
        share, edge = area(box) / (page.size[0] * page.size[1]), not 0.15 < middle(box)[1] / page.size[1] < 0.9  # edge는 머리글과 바닥글 자리
        same = sum(all(abs(a - b) < 6 for a, b in zip(face, other)) for other in often[place(box)])
        repeated = same > 1 and same * 2 >= len(pages)  # 쪽마다 같은 자리에 있는 같은 그림
        if repeated and (edge or share < SMALL) or margin and edge and share < SMALL:
            return False
        room = several and cell(box, page)
        return share >= (TINY if margin or any(holds(sheet, middle(box)) for sheet in page.sheets) or room and area(box) * 5 > area(room) else SMALL)

    return {number: (page, in_order(box for box, face in spots if is_shown(box, face, page, margin, len(here[number]) > 1)), margin) for number, (page, spots, margin) in pages.items()}


def few_words(page, zones):
    """머리글과 바닥글을 빼면 그림뿐인 쪽인가. 단계가 없는 쪽의 그림은 이럴 때만 앞쪽의 단계에 잇는다."""
    return sum(len(text) for text, box in page.texts if 0.1 < middle(box)[1] / page.size[1] < 0.93 and not any(holds(zone, middle(box)) for zone in zones)) < 40


def draw(pdf, picture, width, height):
    """그림이 있는 자리를 쪽에서 그대로 그린다. 두 배로 그려 줄이면 가는 선도 또렷하다."""
    with PDFIUM_LOCK, pypdfium2.PdfDocument(pdf) as document:
        wide, tall = picture.box[2] - picture.box[0], picture.box[3] - picture.box[1]
        image = cropped(document[picture.page - 1], picture.box, max(2 * width / wide, 3 / min(wide, tall)))  # 가늘고 긴 그림도 3픽셀은 되게 그린다
    return image.resize((width, height), Image.LANCZOS)
