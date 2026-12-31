"""쪽 그림에 글줄(스캔한 본문이나 표)이 있는지 본다. AI를 부르지 않고 Pillow로만 잰다. pdf.py가 글과 그림이 함께 있는 쪽에만 쓴다.

바탕보다 어두운 곳에서 긴 줄(표의 칸, 도면의 선)을 지우고, 남은 획을 옆으로 이어 덩어리로 만든다.
글줄은 납작하고 곧은 덩어리가 위아래로 셋 넘게 나란하다. 사진과 도면에도 그런 덩어리가 조금 있지만 드문드문하다.
한두 줄뿐이면 바탕이 종이처럼 고르고 글 말고 다른 것이 거의 없을 때만 글로 본다.
"""
import re
from statistics import mean, pstdev

from PIL import Image, ImageChops, ImageFilter

LONG = 1400  # 긴 쪽을 이 픽셀로 그린 그림을 받는다
POINT = LONG / 842  # A4로 쳤을 때 1포인트의 픽셀 수. 아래 길이는 모두 포인트다
# 기준(제안). 합성 그림 275장으로 정했다. 실제 매뉴얼로 맞춰 봐야 한다
LENGTH = 325  # 나란한 글줄의 길이 합. 이름이 긴 단자대 그림은 297, 네 줄짜리 세 칸 표는 357이다
SHARE = 0.45  # 글줄처럼 생긴 것 가운데 나란한 것의 비율. 빽빽한 회로도는 0.38까지, 잡음이 섞인 스캔은 0.51부터다
# 한두 줄뿐인 글은 나란한 줄로 알 수 없어, 그림에 글 말고 다른 것이 거의 없는지 본다
WORDS = 0.9  # 종이보다 어두운 것 가운데 글줄처럼 생긴 것의 몫. 쪽을 꽉 채운 회로도는 0.82까지, 얼룩이 있는 두 줄은 0.98이다
LONGEST = 50  # 가장 긴 덩어리. 얼룩은 30, '토크: 18 N·m'는 72다
FRAME = 0.6  # 표의 가로줄과 세로줄이 그림을 지나는 몫. 배전반 사진의 레일과 덕트도 이렇게 지나서, 글이 든 칸의 바탕이 고른지도 본다(plain)
DARK = 0.6  # 그림에서 어두운 곳의 몫. 이보다 크면 바탕이 검은 그림이라 표의 줄을 믿지 않는다
EVEN = 0.9  # 바탕에서 가장 많은 밝기 넷의 몫. 네 가지 색을 칠한 표까지 종이는 0.93부터, 글이 있는 것처럼 보인 사진은 0.84까지다


def shifted(image, step, across):
    moved = Image.new('L', image.size, 0)
    moved.paste(image, (-step, 0) if across else (0, -step))
    return moved


def long_lines(ink, across):
    """24포인트 넘게 곧게 이어진 줄만 남긴다. 글자의 획은 이보다 짧다.

    조금 기운 줄도 이어지게 줄의 두께 쪽으로만 한 픽셀씩 불린다. 길이 쪽으로 불리면 영어 글자끼리 붙어 줄로 보인다.
    """
    ink = ImageChops.lighter(ink, ImageChops.lighter(shifted(ink, 1, not across), shifted(ink, -1, not across)))
    length = int(24 * POINT)
    steps, size = [], 1
    while size < length:
        steps.append(min(size, length - size))
        size += steps[-1]
    for step in steps:
        ink = ImageChops.darker(ink, shifted(ink, step, across))
    result, box = Image.new('L', ink.size, 0), ink.getbbox()
    if not box:
        return result
    # 긴 줄이 지나는 띠만 되살린다. 사진에는 긴 줄이 거의 없다
    band = (0, box[1], ink.width, box[3]) if across else (box[0], 0, box[2], ink.height)
    ink = ink.crop(band)
    for step in steps:
        ink = ImageChops.lighter(ink, shifted(ink, -step, across))
    result.paste(ink, band)
    return result


def boxes(mask):
    """이어진 덩어리마다 [왼쪽, 위, 오른쪽, 아래, 넓이]."""
    width, height = mask.size
    data, parent, found, last = mask.tobytes(), [], [], []

    def root(at):
        while parent[at] != at:
            parent[at] = parent[parent[at]]
            at = parent[at]
        return at

    for y in range(height):
        row, first = [], 0
        for match in re.finditer(b'\xff+', data[y * width:(y + 1) * width]):
            left, right = match.span()
            me = len(parent)
            parent.append(me)
            found.append([left, y, right, y + 1, right - left])
            while first < len(last) and last[first][1] < left:
                first += 1
            at = first
            while at < len(last) and last[at][0] <= right:  # 바로 윗줄에서 닿은 조각과 합친다
                other = root(last[at][2])
                if other != me:
                    a, b = found[me], found[other]
                    found[other] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]]
                    parent[me] = me = other
                at += 1
            row.append((left, right, me))
        last = row
    return [found[at] for at in range(len(parent)) if parent[at] == at]


def even(ink, box):
    """획 사이가 일정한가. 빗금, 환기 구멍, 지그재그는 일정하고 글은 들쭉날쭉하다."""
    left, top, right, bottom = box
    for part in (0.35, 0.5, 0.65):
        y = int(top + (bottom - top) * part)
        gaps = [len(gap) for gap in re.findall(b'\xff(\0+)(?=\xff)', ink.crop((left, y, right, y + 1)).tobytes())]
        if len(gaps) >= 10 and pstdev(gaps) < mean(gaps) / 4:
            return True
    return False


def strokes(image, hidden):
    """(바탕보다 어두운 획, 가로로 긴 줄, 세로로 긴 줄). 글자층의 글이 있는 자리(hidden, 픽셀)와 긴 줄은 획에서 뺀다."""
    image = image.filter(ImageFilter.BoxBlur(1))  # 스캔 잡음을 누른다
    paper = image.reduce(8).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.BoxBlur(2)).resize(image.size, Image.BILINEAR)
    ink = ImageChops.subtract(paper.point(lambda value: int(value * 0.86)), image).point(lambda value: 255 if value else 0)
    for box in hidden:
        ink.paste(0, box)
    rules, sides = long_lines(ink, True), long_lines(ink, False)
    return ImageChops.subtract(ink, ImageChops.lighter(rules, sides)), rules, sides


def is_paper(image):
    """바탕이 종이처럼 고른가. 흰 종이나 회색 종이, 색칠한 칸은 밝기가 몇 가지뿐이고, 사진의 바탕은 조금씩 달라진다."""
    tones, share = image.reduce(8).filter(ImageFilter.MaxFilter(5)).histogram(), 0
    whole = sum(tones)
    for _ in range(4):
        most = max(range(256), key=lambda tone: sum(tones[tone - tone // 50:tone + tone // 50 + 1]))
        near = slice(most - most // 50, most + most // 50 + 1)
        share += sum(tones[near])
        tones[near] = [0] * len(tones[near])
    return share >= EVEN * whole


def flat_pieces(ink):
    """글줄처럼 납작하고 곧은 덩어리: (왼쪽, 가운데 높이, 길이, 두께). 단위는 포인트."""
    joined = ink
    for step in (1, 2, 4, 8):  # 9포인트 안에서 이웃한 획을 잇는다
        joined = ImageChops.lighter(joined, shifted(joined, step, True))
    unit, result = 2 / POINT, []
    for left, top, right, bottom, area in boxes(joined.reduce(2).point(lambda value: 255 if value >= 100 else 0)):
        width, height = (right - left) * unit, (bottom - top) * unit
        thick = area * unit * unit / width
        # 기운 줄은 길수록 상자가 높아진다. 3도쯤까지 받는다
        if width >= 14 and 4 < thick < 24 and height <= thick * 1.6 + width * 0.05 and not even(ink, (left * 2, top * 2, right * 2, bottom * 2)):
            result.append((left * unit, (top + bottom) / 2 * unit, width, thick))
    return sorted(result, key=lambda one: one[1])


def stacked(pieces):
    """위아래로 셋 넘게 나란한 덩어리."""
    above, below, pairs = [1] * len(pieces), [1] * len(pieces), []
    for i, (left, middle, width, thick) in enumerate(pieces):
        for k in range(i + 1, len(pieces)):
            left2, middle2, width2, thick2 = pieces[k]
            if middle2 - middle > thick * 4:
                break
            if middle2 - middle >= thick * 0.9 and max(thick, thick2) <= 1.7 * min(thick, thick2) \
                    and min(left + width, left2 + width2) - max(left, left2) >= min(width, width2) / 2:
                pairs.append((i, k))
    for i, k in pairs:
        above[k] = max(above[k], above[i] + 1)
    for i, k in reversed(pairs):
        below[i] = max(below[i], below[k] + 1)
    return [one for one, up, down in zip(pieces, above, below) if up + down - 1 >= 3]


def crossed(rules, left, top, right, bottom, share):
    """이 자리(포인트)의 가로를 share 넘게 지나는 가로줄이 있는가."""
    box = [int(max(0, at) * POINT) for at in (left, top, right, bottom)]
    if box[2] <= box[0] or box[3] <= box[1]:
        return False
    part = rules.crop(box)
    return part.resize((part.width, 1), Image.BOX).point(lambda value: 255 if value else 0).histogram()[255] >= part.width * share


def ruled(piece, rules, top, bottom):
    """글이 있는 자리의 top과 bottom 높이 사이에 100포인트쯤 이어진 가로줄이 있는가."""
    left, _, width, _ = piece
    starts = (left - 5, left + width - 95)  # 맨 왼쪽 칸과 맨 오른쪽 칸은 한쪽으로만 이어진다
    return any(crossed(rules, start, top, start + max(100, width), bottom, 0.8) for start in starts)


def in_table(piece, rules):
    """표의 칸에 든 글인가. 바로 위와 바로 아래에 가로줄이 있다. 배선도의 상자와 래더의 줄은 짧거나 멀다."""
    _, middle, _, thick = piece
    return ruled(piece, rules, middle - 2 * thick, middle - 0.4 * thick) and ruled(piece, rules, middle + 0.4 * thick, middle + 2 * thick)


def named(piece, rules):
    """도면의 지시선이나 배선이 옆에 붙은 이름인가."""
    left, middle, width, thick = piece
    return any(crossed(rules, start, middle - thick * 0.7, start + 20, middle + thick * 0.7, 0.4) for start in (left - 20, left + width))


def measure(pieces, rules):
    """(나란한 글줄의 길이 합, 글줄처럼 생긴 것 가운데 나란한 것의 비율)"""
    rows = stacked(pieces)
    # 부품 번호와 단자 이름처럼 짧은 글은 덜 센다. 표의 칸은 짧아도 그대로 센다
    length = sum(one[2] if in_table(one, rules) else 0 if named(one, rules) else max(0, one[2] - 25) for one in rows)
    return length, sum(one[2] for one in rows) / (sum(one[2] for one in pieces) or 1)


def apart(one, other, rules, sides):
    """서로 다른 칸에 든 글인가. 사이에 가로줄이나 세로줄이 있다. 로고의 이름과 그 아래 설명은 높이가 달라도 한 칸이다."""
    upper, lower = sorted((one, other), key=lambda piece: piece[1])
    if ruled(upper, rules, upper[1] + upper[3] * 0.4, lower[1]):
        return True
    left, right = sorted((one, other))
    # 덩어리는 이웃한 획을 이으면서 왼쪽으로 9포인트쯤 늘어나 있다. 큰 글자의 획은 글자보다 길지 않아 위아래로 조금 넓게 본다
    start, end, top, bottom = (int(max(0, at) * POINT) for at in (left[0] + left[2], right[0] + 9, upper[1] - upper[3] * 0.8, lower[1] + lower[3] * 0.8))
    return end > start and max(sides.crop((start, top, end, bottom)).resize((end - start, 1), Image.BOX).tobytes()) > 230


def crossing(mask, side):
    """그림의 너비(side가 0)나 높이(1)를 거의 다 지나는 줄의 자리(포인트)."""
    places = sorted((one[1 - side] + one[3 - side]) / 2 / POINT for one in boxes(mask) if one[2 + side] - one[side] >= mask.size[side] * FRAME)
    return [place for at, place in enumerate(places) if not at or place - places[at - 1] > 4]


def plain(image, left, top, right, bottom):
    """칸(포인트)의 바탕이 한 가지 밝기인가. 표의 칸은 종이지만, 사진 속 레일과 덕트 사이는 밝기가 여러 가지다."""
    box = [int(at * POINT) for at in (left + 1.5, top + 1.5, right - 1.5, bottom - 1.5)]
    if box[2] - box[0] < 12 or box[3] - box[1] < 12:
        return False
    tones = image.crop(box).reduce(4).filter(ImageFilter.MaxFilter(5)).histogram()
    return max(sum(tones[tone - tone // 50:tone + tone // 50 + 1]) for tone in range(256)) >= EVEN * sum(tones)


def table_rows(image, pieces, rules, sides):
    """표의 틀에서 글이 든 줄의 수. 사진이 든 표는 글줄이 서로 멀어 나란하지 않지만, 가로줄과 세로줄이 함께 지나고 글이 든 칸의 바탕이 고르고 이름 줄처럼 여러 칸에 글이 든 줄이 있다."""
    columns, lines = crossing(sides, 1), crossing(rules, 0)
    if len(columns) < 3:
        return 0
    # 덩어리는 이웃한 획을 이으면서 왼쪽으로 9포인트쯤 늘어나 있다
    counts = [sum(any(top < middle < bottom and left - 2 <= start + 9 and start + width <= right + 9 for start, middle, width, _ in pieces) and plain(image, left, top, right, bottom)
                  for left, right in zip(columns, columns[1:])) for top, bottom in zip(lines, lines[1:])]
    return sum(map(bool, counts)) if max(counts, default=0) > 1 else 0


def words_share(image, hidden, pieces):
    """종이보다 어두운 것(긴 줄, 사진의 어두운 곳도) 가운데 글줄처럼 생긴 것의 몫."""
    image = image.filter(ImageFilter.BoxBlur(1))
    tones = image.histogram()
    gray = max(range(250), key=tones.__getitem__)  # 흰 여백 말고 가장 많은 밝기
    flat = sum(tones[max(0, gray - 12):gray + 13])
    # 쪽의 4분의 1을 넘고 고르면 회색 종이다. 사진은 밝기가 여러 가지다
    paper = gray if flat > max(sum(tones) / 4, sum(tones[:250]) * 0.75) else 255
    dark = image.point(lambda value: 255 if value < paper * 0.86 else 0)
    for box in hidden:
        dark.paste(0, box)
    words = Image.new('L', image.size, 0)
    for left, middle, width, thick in pieces:
        box = [int(at * POINT) for at in (left - 1, middle - thick, left + width + 1, middle + thick)]
        words.paste(dark.crop(box), box)
    return words.histogram()[255] / (dark.histogram()[255] or 1)


def find_text(image, hidden=(), few=True):
    """(글줄이 셋 넘게 나란한가, 첫 글줄의 높이, 한두 줄이 표의 칸에 들었는가). 높이는 LONG을 1로 친다. 글줄이 없으면 None. few가 거짓이면 한두 줄은 찾지 않는다."""
    ink, rules, sides = strokes(image, hidden)
    pieces = flat_pieces(ink)
    length, share = measure(pieces, rules)
    if length >= LENGTH and share >= SHARE:
        return True, min(one[1] for one in stacked(pieces)) / 842, False
    # 검은 바탕에 흰 글인 로고는 글자 사이의 바탕이 획과 줄로 보인다. 머리줄만 검은 표는 검은 곳이 반쯤이다
    dark = sum(image.histogram()[:128]) > DARK * image.width * image.height
    rows = 0 if dark else table_rows(image, pieces, rules, sides)
    if rows > 1:  # 배전반 사진이 드물게 여기 걸린다. 글자로 된 작업이 없는 쪽에서만 읽게, 줄이 몇이든 한두 줄짜리 표와 같게 친다
        return False, min(one[1] for one in pieces) / 842, True
    if not few or max((one[2] for one in pieces), default=0) < LONGEST:
        return None
    # 한두 줄짜리 표는 칸의 선 때문에 글의 몫이 작다. 글줄처럼 생긴 것이 거의 다 칸에 들어 있는지 본다
    cells = [one for one in pieces if in_table(one, rules)]
    lined = sum(one[2] for one in cells) >= WORDS * sum(one[2] for one in pieces)
    if lined or words_share(image, hidden, pieces) >= WORDS:
        # 한 칸에만 글이 있으면 상자에 든 로고나 스티커다
        return False, min(one[1] for one in pieces) / 842, lined and not dark and any(apart(cells[0], one, rules, sides) for one in cells[1:])
    return None


def has_text(image, hidden=()):
    return find_text(image, hidden, is_paper(image)) is not None
