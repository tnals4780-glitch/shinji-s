"""쪽 그림에 글줄(스캔한 본문이나 표)이 있는지 본다. AI를 부르지 않고 Pillow로만 잰다. pdf.py가 글과 그림이 함께 있는 쪽에만 쓴다.

바탕보다 어두운 곳에서 긴 줄(표의 칸, 도면의 선)을 지우고, 남은 획을 옆으로 이어 덩어리로 만든다.
글줄은 납작하고 곧은 덩어리가 위아래로 셋 넘게 나란하다. 사진과 도면에도 그런 덩어리가 조금 있지만 드문드문하다.
한두 줄뿐이면 글 말고 다른 것이 거의 없을 때만 글로 본다.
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
    for step in steps:
        ink = ImageChops.lighter(ink, shifted(ink, -step, across))
    return ink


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
    """(바탕보다 어두운 획, 가로로 긴 줄). 글자층의 글이 있는 자리(hidden, 픽셀)와 긴 줄은 획에서 뺀다."""
    image = image.filter(ImageFilter.BoxBlur(1))  # 스캔 잡음을 누른다
    paper = image.reduce(8).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.BoxBlur(2)).resize(image.size, Image.BILINEAR)
    ink = ImageChops.subtract(paper.point(lambda value: int(value * 0.86)), image).point(lambda value: 255 if value else 0)
    for box in hidden:
        ink.paste(0, box)
    rules = long_lines(ink, True)
    return ImageChops.subtract(ink, ImageChops.lighter(rules, long_lines(ink, False))), rules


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


def in_table(piece, rules):
    """표의 칸에 든 글인가. 바로 위와 바로 아래에 100포인트쯤 이어진 가로줄이 있다. 배선도의 상자와 래더의 줄은 짧거나 멀다."""
    left, middle, width, thick = piece
    starts = (left - 5, left + width - 95)  # 맨 왼쪽 칸과 맨 오른쪽 칸은 한쪽으로만 이어진다
    return all(any(crossed(rules, start, middle + top * thick, start + max(100, width), middle + bottom * thick, 0.8) for start in starts)
               for top, bottom in ((-2, -0.4), (0.4, 2)))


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


def has_text(image, hidden=()):
    ink, rules = strokes(image, hidden)
    pieces = flat_pieces(ink)
    length, share = measure(pieces, rules)
    if length >= LENGTH and share >= SHARE:
        return True
    return max((one[2] for one in pieces), default=0) >= LONGEST and words_share(image, hidden, pieces) >= WORDS
