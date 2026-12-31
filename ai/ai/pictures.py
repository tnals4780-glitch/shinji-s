"""작업지침서 PDF에서 단계마다 보여 줄 그림을 찾아 그린다.

작업할 곳을 알리는 화살표와 동그라미는 그림 위에 따로 그려져 있을 때가 많다. 그래서 그림만 꺼내지 않고, 표시까지 들어가는 자리를 쪽에서 잘라 보이는 대로 그린다.
자리는 모두 보이는 쪽의 왼쪽 위에서 잰 (x0, 위, x1, 아래)이고 단위는 pt다.
"""
import ctypes
import logging
import re
from collections import defaultdict, namedtuple
from functools import reduce

import pypdfium2
import pypdfium2.raw as pdfium
from PIL import Image, ImageChops, ImageFilter

from ai.llm.pdf_vision import IMAGE_LOCATOR_SUFFIX, PDFIUM_LOCK
from ai.quiz import bare, tidy

MOST = 6  # 한 단계에 보여 줄 그림 수
SMALL, TINY = 0.015, 0.005  # 쪽 넓이의 1.5%가 안 되는 로고와 도장은 그림으로 세지 않는다. 단계가 여럿인 표의 칸에 있거나 스캔한 사진이면 0.5%까지 센다
WHOLE, PASTED = 0.8, 0.4  # 쪽을 80% 넘게 덮는 그림은 스캔한 쪽이거나 바탕이다. 글까지 그림에서 읽은 쪽이면 40%만 덮어도 스캔이다
THIN = SLIP = 5  # pt. 이보다 얇은 도형은 선이고, 그림은 칸의 선을 이만큼 넘을 수 있다
# 그림 위나 아래에 적힌 그림의 이름. 번호가 있거나("그림 3 …"), 짧은 글에 이런 말이 있다. 나쁜 예를 따라 하지 않게 함께 보여 준다
NUMBERED = re.compile(r"\W*(?:그림|사진|도|fig(?:ure)?|photo)\W*\d", re.I)
LABEL = re.compile(r"위치|방향|전경|상세|확대|단면|조립도|배선도|[전후좌우상하정측배]면도?$|작업[전후]$|양호|양품|정상|불량|잘못|올바른|좋은|나쁜|틀린|맞는|^(?:ok|ng|o|x|good|bad|before|after)$", re.I)

Picture = namedtuple("Picture", "page box label")  # 쪽 번호, 그 쪽에서의 자리, 그림의 이름(없으면 빈 글)
Page = namedtuple("Page", "size images shapes texts")  # images [(그린 차례, 자리)], shapes [(그린 차례, 자리, 네모인가)], texts [(글, 자리)]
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


def spots_of(page):
    """그림마다 표시까지 들어가는 자리."""
    found = []
    for at, box in merged([one for one in page.images if area(one[1]) < WHOLE * page.size[0] * page.size[1]]):
        marks = [shape for after, shape, square in page.shapes if after > at and is_mark(shape, square, box)]
        whole, room = box, cell(box, page) or (0, 0, *page.size)
        for shape in marks:
            whole = joined(whole, shape)
        for text, place in page.texts:  # 그림 밖으로 나온 선 끝에 적힌 이름
            if len(text) <= 20 and holds(room, middle(place)) and any(area(common(grown(shape, 6), place)) and not holds(box, middle(place)) for shape in marks):
                whole = joined(whole, place)
        found.append((at, whole))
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


def label(box, page):
    """(그림의 이름, 그 자리): 그림 바로 위나 아래, 또는 그 칸의 머리글. 없으면 빈 글과 그림의 자리. "작 업 위 치"처럼 한 글자씩 띄운 이름은 붙인다."""
    room, found = cell(box, page) or box, []
    for text, place in page.texts:
        head, *rest = re.split(r"(?=[(（\[])", tidy(text), maxsplit=1)
        if all(len(word) == 1 for word in head.split()):
            head = re.sub(r"\s", "", head) + " " * bool(rest)
        near = box if holds(room, middle(place)) else room  # 같은 칸에 적힌 이름은 그림에서, 머리글 칸의 이름은 칸에서 잰다
        gap = max(min(box[1], near[1]) - place[3], place[1] - max(box[3], near[3]))
        if any(near[0] - SLIP < x < near[2] for x in (place[0], middle(place)[0])) and gap < 25 and not holds(box, middle(place)) and (NUMBERED.match(text) or len(text) <= 20 and LABEL.search(re.sub(r"\s", "", head))):
            found.append((abs(gap), (head + "".join(rest)).strip(), place))
    return min(found)[1:] if found else ("", box)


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
            return page, [seen for box in spots_of(page) if area(box) >= least and (seen := visible(source, box))], 0
        image = cropped(source, (0, 0, *page.size), 2)
    return page, [(box, b"") for box in photos(image)], 8  # 스캔한 사진은 가장자리에 걸친 표시까지 들어가게 넉넉히 자른다


def find(pdf, steps, left_out=()):
    """단계마다 보여 줄 그림: {단계 번호: [그림, ...]}. 원문에서 그 단계와 같은 칸이나 같은 줄, 없으면 바로 위아래에 있는 그림이다.

    left_out은 보류하거나 지워서 영상에 넣지 않는 단계들. 그 단계의 그림이 옆 단계에 붙지 않게 글의 자리만 본다."""
    quotes = [quote for step in steps if (quote := bare(step["quote"]))]
    left_out = [one for one in left_out if not any(bare(one["quote"]) in quote or quote in bare(one["quote"]) for quote in quotes)]
    here, pages = defaultdict(list), {}
    for step in (*steps, *({**one, "no": -at} for at, one in enumerate(left_out, 1))):
        if match := re.match(r"PDF (\d+)쪽", step["locator"]):
            here[int(match[1])].append(step)
    for number in sorted({*here, *(number + 1 for number in here)}):  # 글에 이어진 그림만 다음 쪽에 있기도 하다
        try:
            if seen := look(pdf, number, here[number]):
                pages[number] = seen
        except Exception:  # 그림을 찾지 못해도 글은 보여 준다
            logging.exception("%s쪽의 그림을 찾지 못함", number)

    every, flows, lines_of, columns = [], [], {}, []  # every는 읽는 차례대로 [그림, 그 단계들], columns는 표에서 단계의 글과 나란히 그림이 있는 칸들
    for number, (page, spots, margin) in without_logos(pages, here).items():
        numbers = [step["no"] for step in here[number]]
        names, titles = [label(box, page) for box in spots], "|".join(bare(step["title"]) for step in here[number])
        zones = [box if bare(name) in titles else joined(box, place) for box, (name, place) in zip(spots, names)]  # 그림 아래에 이름이 있으면 그 이름까지 그림으로 본다
        lines = lines_of[number] = written(here[number], page, zones)
        sure = {no for _, no in starts(lines)}
        for at, (box, (name, _)) in enumerate(zip(spots, names)):
            picture, room = Picture(number, common(grown(box, margin), (0, 0, *page.size)), name), cell(box, page)
            mine, near = [], lines
            if lines:
                mine, near = beside(box, page, lines, sure)
            elif numbers:  # 글의 자리를 모르는 스캔. 수가 같으면 차례대로 짝짓고, 아니면 함께 보여 준다
                picture = picture._replace(label=name or f"원문 {number}쪽의 그림" * (len(numbers) > 1))
                mine = numbers[at:at + 1] if len(spots) == len(numbers) and min(numbers) > 0 else numbers
            every.append([picture, mine])
            if mine and room:
                columns.append(room)
            elif not mine and (numbers or few_words(page, zones)):
                flows.append((every[-1], room, numbers, Flow(picture, page, near, lines, zones)))

    rest = []
    for one, room, numbers, flow in flows:
        last, later = ([no for _, no in starts(lines_of.get(flow.picture.page + step, []))] for step in (-1, 1))
        # 앞쪽의 마지막 단계에 아직 그림이 없으면, 맨 위의 그림은 앞쪽에서 이어진 것일 수 있다. 표에서 그림이 있던 칸이면 틀림없다
        carried = last and not any(last[-1] in mine for _, mine in every)
        torn = bool(carried and room and any(abs(room[0] - each[0]) + abs(room[2] - each[2]) < SLIP for each in columns))
        if len(numbers) == 1 and room and not carried:  # 단계가 하나뿐인 쪽의 칸에 있는 그림
            one[1] = numbers
        else:
            rest.append((one, flow, last[-1:], later[:1], torn))
    first = goes_first([flow for _, flow, *_ in rest], [number for number, lines in lines_of.items() if lines])
    for one, flow, last, later, torn in rest:
        one[1] = follow(flow, first, last, later, torn)

    found = {step["no"]: [picture for picture, mine in every if step["no"] in mine] for step in steps}
    return {no: sorted(some, key=lambda one: "위치" not in one.label)[:MOST] for no, some in found.items()}  # 어디인지 알리는 그림을 먼저 보여 준다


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
        return share >= (TINY if margin or room and area(box) * 5 > area(room) else SMALL)

    return {number: (page, in_order(box for box, face in spots if is_shown(box, face, page, margin, len(here[number]) > 1)), margin) for number, (page, spots, margin) in pages.items()}


def few_words(page, zones):
    """머리글과 바닥글을 빼면 그림뿐인 쪽인가. 단계가 없는 쪽의 그림은 이럴 때만 앞쪽의 단계에 잇는다."""
    return sum(len(text) for text, box in page.texts if 0.1 < middle(box)[1] / page.size[1] < 0.93 and not any(holds(zone, middle(box)) for zone in zones)) < 40


def draw(pdf, picture, width, height):
    """그림이 있는 자리를 쪽에서 그대로 그린다. 두 배로 그려 줄이면 가는 선도 또렷하다."""
    with PDFIUM_LOCK, pypdfium2.PdfDocument(pdf) as document:
        image = cropped(document[picture.page - 1], picture.box, 2 * width / (picture.box[2] - picture.box[0]))
    return image.resize((width, height), Image.LANCZOS)
