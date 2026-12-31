"""표의 칸 자리를 다룬다. 서버는 표를 글로 넘길 때 빈칸을 빼고 칸 자리를 grid로 따로 넘긴다(back-end/pdf.py의 grid_of).

- upright: 이름이 왼쪽에 있거나 한 줄에 단계가 여러 개인 표를, 이름이 맨 위이고 한 줄이 한 단계인 모양으로 돌린다. 글을 저장하기 전에 한 번 한다.
- spread: 저장된 글에 빈칸을 되살려 줄마다 칸을 머리글에 맞춘다. 읽을 때마다 하고, 저장된 글은 그대로 둔다.
"""
import re
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from ai.llm.pdf_labels import heading_name
from ai.llm.pdf_parts import COLUMN_FIELDS, ONE_PROCESS, PLAIN_COLUMN, PROCESS_NAME, SENTENCE, _column_kind, _forms, _is_label, _mark, _process_title, _said, is_caution, is_header, names_columns
from ai.llm.pdf_retrieval import MATERIAL_COLUMNS, _compact, _view
from ai.llm.pdf_tables import DOCUMENT, HOW, INDEX, INFO, PHOTO, RECORD, RESULT, TROUBLE, _named_work, bare, is_beside, work_cell

UP, SIDE, UNKNOWN = "", "side", "unknown"
MATERIAL_NAMES = {"".join(name.split()) for name in MATERIAL_COLUMNS}
UNSURE = "표가 가로인지 세로인지 방향을 정하지 못해 위에서 아래로 읽었습니다. 단계의 순서와 내용을 원문에서 확인하세요."
PERSONAL = re.compile(r"담당|작업자|인원|서명|날짜|일자|목적|구분|장소|부서|시간|기간")  # 단계가 아니라 작업 전체를 알리는 표의 이름
PHASE = re.compile(r"준비|점검|확인|검사|작업|정리|조치|청소|마무리|마감|완료|시작|종료")  # 이름 줄이 아니라 작업의 차례일 수 있는 말
CHECKED = re.compile(r"확인|점검|검사|측정|관리|체크")
MEASURE = re.compile(r"온도|압력|토크|전압|전류|시간|방향|길이|폭|간격|두께|깊이|수량")  # 이름으로도 쓰고, 확인할 것으로도 적는 말
PHASE_COLUMN = re.compile(r"[가-힣]+\s+(?:전|중|후)")
TURN = re.compile(r"\d\s*(?:차|회|단)")  # "토크" 아래에 나누어 적는 말
ORDER = re.compile(r"no\.?|번호|순번|순서|단계|step|차례|순|공정(?:번호|순서)?|작업(?:번호|순서)", re.I)  # 순번 줄의 이름
# 뜻은 몰라도 이름의 끝에 오는 말: 작업 이름, 토크 값, 체결 부위
LIKELY = re.compile(r"(?:이름|명칭|순서|값|크기|치수|호칭|부위|장비|자재|재료|도구|공구|준비물|부품|품목|물건|요인|포인트|체결력|토크|번호|대상|항목|단위|주기|설명|요점|조작|진행|실시|횟수)(?:사항)?$")
# "하는 일", "조심할 점"처럼 풀어 쓴 열 이름
SPOKEN = re.compile(r"[가-힣]*(?:는|은|할|한|릴|울|쓸|볼|길|을|둘|인)\s*(?:일|것|곳|점|법|때|값|작업|연장|도구|물건|부위|순서|자리)$")


@dataclass(frozen=True)
class Cell:
    """글이 있는 칸 하나. bottom과 right는 이 칸 바로 다음 줄과 열이다."""
    text: str
    top: int
    left: int
    bottom: int
    right: int


# ---- 글과 자리 ----
def cells_of(rows, grid=""):
    """줄마다 글이 있는 칸의 목록과 grid를 칸들로. 어긋나면 None."""
    marks = grid.split("\n")[:-1] if grid else ["#" * len(row) for row in rows]  # 마지막 줄은 열의 너비다
    if [line.count("#") for line in marks] != [len(row) for row in rows] or len(set(map(len, marks))) != 1:
        return None
    cells = []
    for top, (row, line) in enumerate(zip(rows, marks)):
        for text, found in zip(row, re.finditer("#>*", line)):
            left, right = found.span()
            bottom = next((under for under in range(top + 1, len(marks)) if marks[under][left] != "^"), len(marks))
            cells.append(Cell(text, top, left, bottom, right))
    return cells


def written(cells):
    """칸들을 (줄마다 글이 있는 칸의 목록, grid)로. 빈칸이나 병합한 칸이 없으면 grid는 빈 글자다."""
    height, width = max(cell.bottom for cell in cells), max(cell.right for cell in cells)
    rows, marks = [[] for _ in range(height)], [["."] * width for _ in range(height)]
    for cell in sorted(cells, key=lambda cell: (cell.top, cell.left)):
        rows[cell.top].append(cell.text)
        size = cell.right - cell.left
        marks[cell.top][cell.left:cell.right] = "#" + ">" * (size - 1)
        for under in marks[cell.top + 1:cell.bottom]:
            under[cell.left:cell.right] = "^" * size
    marks = ["".join(line) for line, row in zip(marks, rows) if row]
    # 돌린 표에는 잰 너비가 없으므로 모두 같다고 적는다.
    return [row for row in rows if row], "\n".join([*marks, " ".join(["60"] * width)]) if set("".join(marks)) - {"#"} else ""


def _flip(cells):
    """줄과 열을 바꾼 칸들"""
    return [Cell(cell.text, cell.left, cell.top, cell.right, cell.bottom) for cell in cells]


def _tight(cells):
    """글이 시작하는 줄과 열만 남긴다."""
    tops, lefts = sorted({cell.top for cell in cells}), sorted({cell.left for cell in cells})
    return [Cell(cell.text, bisect_left(tops, cell.top), bisect_left(lefts, cell.left), bisect_left(tops, cell.bottom), bisect_left(lefts, cell.right))
            for cell in cells]


def _height(cells):
    return max(cell.bottom for cell in cells)


def _width(cells):
    return max(cell.right for cell in cells)


def _rows(cells):
    rows = defaultdict(list)
    for cell in sorted(cells, key=lambda cell: (cell.top, cell.left)):
        rows[cell.top].append(cell)
    return rows


# ---- 이름인가 ----
_bare = lru_cache(4096)(bare)


@lru_cache(4096)
def _field(text):
    """표의 이름으로만 쓰는 말이면 그 쓰임."""
    name = _bare(text)
    if len(name) > 12:
        return ""
    if kind := _column_kind(text):
        return kind
    if len(name) <= 5 and TROUBLE.search(name):
        return "trouble"
    if len(name) <= 5 and HOW.search(name):
        return "work"
    return "field" if heading_name(text) or name in COLUMN_FIELDS or name in MATERIAL_NAMES else ""


@lru_cache(4096)
def named(text):
    """이름으로도 쓰는 말: 비고, 확인 사항, 하는 일"""
    name = _bare(text)
    return bool(_field(text) or len(name) <= 8 and (PLAIN_COLUMN.search(name) or RECORD.search(text) or SPOKEN.fullmatch(text.strip()) or LIKELY.search(name)))


@lru_cache(4096)
def _own_value(name, text):
    """이름으로도 쓰는 말이지만 그 이름의 값인가: "사용 공구 | 측정기", "확인 항목 | 온도"."""
    return heading_name(name) == heading_name(text) == "공구" or bool(CHECKED.search(name) and MEASURE.fullmatch(_bare(text)))


@lru_cache(4096)
def _nameable(text):
    """이름일 수 있는 짧은 말. 값, 순번, 문장은 아니다."""
    if named(text):
        return True
    plain = re.sub(r"[(（\[][^()（）\[\]]*[)）\]]", "", text).strip()
    return (0 < len("".join(plain.split())) <= 14 and not re.search(r"\d", plain) and not INDEX.fullmatch(plain) and not SENTENCE.search(plain)
            and not work_cell(plain) and not RESULT.fullmatch(plain) and not is_caution(plain) and bool(re.search(r"[가-힣]|[A-Za-z]{2}", plain)))


def _names(cells):
    """(맨 위에 적은 이름들, 이름을 적은 줄의 수). "준비물" 아래에 "공구 | 규격"을 적은 두 단 이름은 아랫단이 이름이고, "토크" 아래의 "1차"는 "토크(1차)"다."""
    upper, lower = ([cell for cell in cells if cell.top == row] for row in (0, 1))
    if _process_title([(cell.left, cell.right, cell.text) for cell in upper])[0]:
        rows, start = _rows(cells), upper[0].left
        tall = [cell for cell in cells if cell.left <= start < cell.right and cell.bottom - cell.top > 1]
        if not names_columns([(row, [(cell.left, cell.right, cell.text) for cell in rows[row]], [start] * (not any(cell.top < row < cell.bottom for cell in tall)))
                              for row in sorted(rows)]):
            return upper, 1
    if (len(upper) < 2 or not lower or not all(_nameable(cell.text) or cell.top and TURN.fullmatch(cell.text.strip()) for cell in [*upper, *lower])
            or not any(named(cell.text) for cell in [*upper, *lower]) or any(cell.bottom > 2 for cell in lower) or _height(cells) < 3):
        return upper, 1
    over = {column: cell for cell in upper if cell.bottom == 1 for column in range(cell.left, cell.right)}
    above = {cell: over.get(cell.left) for cell in lower}
    if any(not name or cell.right > name.right or cell.right - cell.left == name.right - name.left for cell, name in above.items()):
        return upper, 1
    names = [Cell(cell.text, 0, column, 1, column + 1) for cell in upper if cell in above.values() for column in range(cell.left, cell.right)
             if not any(one.left <= column < one.right for one in lower)]
    names += [cell for cell in upper if cell not in above.values()]
    for cell, over in above.items():
        known = _field(cell.text) and heading_name(over.text) != "공구"  # 공구 아래의 규격은 공구의 크기다
        names.append(Cell(cell.text if known else over.text + ("(%s)" if "(" not in over.text else " %s") % cell.text, 0, cell.left, 1, cell.right))
    return sorted(names, key=lambda cell: cell.left), 2


def _flat(cells):
    """두 단 이름을 한 단으로 줄인 칸들"""
    names, deep = _names(cells)
    return cells if deep == 1 else [Cell(cell.text, 0, cell.left, 1, cell.right) for cell in names] + [
        Cell(cell.text, cell.top - 1, cell.left, cell.bottom - 1, cell.right) for cell in cells if cell.top > 1]


def _count_of(text):
    """"1", "2단계", "③", "STEP 4", "사진 2"의 번호"""
    text = text.strip()
    if found := re.fullmatch(r"(?:단계|step|no\.?|공정|순서)?\s*[-#(（]?\s*(\d{1,3})\s*[)）.]?\s*(?:단계|번|차|공정)?", text, re.I) or PHOTO.fullmatch(text):
        return int(found[1] or 0)
    return "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳".find(text) + 1 if len(text) == 1 else 0


def _in_a_row(numbers):
    return len(numbers) > 1 and all(number and number == numbers[0] + place for place, number in enumerate(numbers))


# ---- 이름이 왼쪽인 표 ----
@lru_cache(4096)
def _sort(text):
    """칸에 적힌 것의 종류. 표는 이름을 따라 같은 종류의 글이 이어진다."""
    return "번호" if INDEX.fullmatch(text.strip()) else "작업" if work_cell(text) else "주의" if is_caution(text) else "값" if re.search(r"\d", text) else "말"


def _alike(lines):
    """줄마다 이웃한 두 칸의 종류가 같은 비율"""
    pairs = [one == other for line in lines for one, other in zip(line, line[1:])]
    return sum(pairs) / len(pairs) if pairs else 0


@lru_cache(4096)
def _pure(text):
    """이름으로만 읽을 말. "전원 확인"처럼 하는 일의 이름은 아니다."""
    return bool(_field(text) or PHASE.fullmatch(_bare(text))) or named(text) and not _named_work(text)


@lru_cache(4096)
def _titled(text):
    """표에 붙은 줄이나 둘째 표의 이름인가. "확인"이나 "전원 확인"처럼 행의 이름일 수 있는 말은 아니다."""
    return (_pure(text) or _is_label(text) or is_beside(text)) and not (
        PHASE.fullmatch(_bare(text)) or ONE_PROCESS.fullmatch(text.strip()) or _named_work(text) or is_caution(text))


def is_names(texts):
    """칸의 글들이 표의 이름 줄인가"""
    return len(texts) > 1 and all(map(_nameable, texts)) and 2 * sum(map(_titled, texts)) > len(texts)


def _is_work(name, values):
    """왼쪽 이름과 그 줄의 값이 작업이나 작업 이름인가"""
    kind, said = _field(name), [value for value in values if _said(value)]
    if kind == "work":
        return bool(said) and not any(_pure(value) or RESULT.fullmatch(value.strip()) for value in said)
    return kind == "title" and bool(said) and 2 * sum(_named_work(value) or work_cell(value) for value in said) > len(said)


def _all_work(values):
    said = [value for value in values if _said(value)]
    return bool(said) and all(work_cell(value) or _named_work(value) for value in said)


def direction(cells):
    """이름이 맨 위인가(UP), 왼쪽인가(SIDE), 정할 수 없는가(UNKNOWN). cells는 _tight로 다듬은 한 덩어리다."""
    cells = _flip(_flat(_flip(_flat(cells)))) if cells else cells
    width = _width(cells) if cells else 0
    if width < 2:
        return UP
    rows = _rows(cells)
    left, top = [cell for cell in cells if cell.left == 0], [cell.text for cell in rows[0] if cell.left > 0]
    lines = [(cell.text, [one.text for one in rows[cell.top] if one.left > 0]) for cell in left]  # [(왼쪽 이름, 그 줄의 값들)]
    values = [[cell.text for cell in one if cell.left > 0] for one in rows.values()]
    fields, heads = [_field(name) for name, _ in lines], sum(bool(_field(text)) for text in top)
    strict, known = sum(map(bool, fields)), sum(named(name) for name, _ in lines)
    # "준비, 작업, 정리"는 이름이 아니라 차례다. 공구나 주의사항처럼 분명한 이름이 그만큼 더 있으면 "작업 | 공구 | 확인 | 주의사항"의 이름이다. 값이 한 칸씩이면 더 많아야 한다.
    phases = [name for name, _ in lines if PHASE.fullmatch(_bare(name))]
    others = sum(bool(_field(name)) for name, _ in lines if name not in phases)
    nameable = len(left) > 1 and all(_nameable(name) for name, _ in lines)
    labels = nameable and (len(phases) < 2 or sum(_bare(name) != "작업" for name in phases) + (width == 2) <= others)
    every = labels and known == len(left)
    # "공정명 | 축 고정"처럼 온 줄에 하나뿐인 작업 이름은 양식의 제목일 수 있다.
    works = [name for name, said in lines if _is_work(name, said) and (width == 2 or len(said) > 1 or _field(name) == "work")]
    # 이름은 몰라도 줄 전체가 하는 일인 줄
    acts = [name for name, said in lines if not _field(name) and _all_work(said)]
    counted = [numbers for name, said in lines if ORDER.fullmatch(_bare(name)) and said and all(numbers := [_count_of(text) for text in said])]
    if not counted and sum(bool(PHASE_COLUMN.fullmatch(text)) for text in top) >= 2:
        return UNKNOWN
    busy = any(sum(map(work_cell, one)) > 1 and 2 * sum(map(work_cell, one)) >= sum(map(_said, one)) for one in values)
    # 가운데에 이름만 적힌 줄이 있으면 이름이 여러 줄에 나뉜 양식이다.
    split = any(sum(bool(_field(cell.text)) and (cell == one[0] or not _own_value(one[0].text, cell.text)) for cell in one) > 1 for row, one in rows.items() if row)
    sure = labels and works and strict > 1  # 왼쪽이 이름 줄인 것이 분명한가
    if heads and heads >= strict or split or not busy and any(DOCUMENT.fullmatch(_bare(cell.text)) for cell in cells) or not sure and 2 * sum(map(_pure, top)) > len(top):
        return UP
    if width == 2:  # 이름 한 열과 값 한 열
        info = any(PERSONAL.search(_bare(name)) for name, _ in lines)  # 단계가 아니라 작업 전체를 알리는 표
        told = any(_field(name) == "work" for name in works) or any(work_cell(text) for name, said in lines if name in acts for text in said)
        if labels and (counted and (works or acts) or told and (every and (works or not info) or strict > 1 and 2 * strict >= len(left)) or works and every and not info):
            return SIDE
        # "준비 | 작업 | 공구"의 값이 한 칸씩이면 한 단계의 이름일 수도, 차례마다 한 줄일 수도 있다.
        clear = [name for name, _ in lines if name not in phases and _pure(name)]
        doing = any(_field(name) == "work" for name in works) or not info and any(name in clear and any(map(work_cell, said)) for name, said in lines if name in acts)
        return UNKNOWN if nameable and clear and doing else UP
    told = any(work_cell(text) for name, said in lines if name in acts for text in said)
    if labels and works and (strict > 1 or every) or every and told or (works or busy or labels and acts) and any(map(_in_a_row, counted)):
        return SIDE
    across = _alike([list(map(_sort, one)) for one in values])
    down = _alike([[_sort(cell.text) for cell in cells if cell.left == column and cell.top > 0] for column in range(1, width)])
    if busy and labels and (across >= down and (strict or every) or across - down >= 0.5 and 2 * known >= len(left)):
        return SIDE
    if not busy or down > across or any(map(_field, [*top, *(name for name, said in lines[:1] if not labels and not _is_work(name, said))])) or 2 * sum(bool(INDEX.fullmatch(name.strip())) for name, _ in lines) >= len(left):
        return UP
    return UNKNOWN


def _blocks(cells):
    """[(줄 전체를 덮은 칸 또는 None, 한 덩어리의 칸들)]. 왼쪽 이름이 처음부터 되풀이되는 곳에서도 나눈다."""
    rows, width = _rows(cells), _width(cells)
    result, block, first = [], [], ""
    for row in sorted(rows):
        mine = rows[row]
        if len(mine) == 1 and width > 1 and mine[0].right - mine[0].left == width:
            result += [(None, block)] if block else []
            result.append((mine[0], []))
            block, first = [], ""
            continue
        lead = _compact(mine[0].text) if mine[0].left == 0 and _nameable(mine[0].text) else ""
        if lead and lead == first and all(cell.bottom <= row for cell in block):
            result.append((None, block))
            block = []
        first = first or lead
        block += mine
    return result + ([(None, block)] if block else [])


def _turned(blocks):
    """이름이 왼쪽인 덩어리들을 이름이 맨 위인 한 표로. 덩어리마다 이름이 다르면 이름으로 열을 맞춘다. 맞출 수 없으면 None."""
    parts = [(band, [] if band else _flip(_tight(block))) for band, block in blocks]
    heads = [_names(part) for band, part in parts if not band]
    first = next(part for band, part in parts if not band)
    top, same = [cell for cell in first if cell.top < heads[0][1]], all(head == heads[0] for head in heads)
    if not same and any(deep > 1 for _, deep in heads):
        return None
    places, size, keyed = {}, {}, []  # {이름: 돌린 표의 첫 열}, {이름: 열의 수}, 덩어리마다 {원래 열: (이름, 그 이름에서 몇째 열)}
    for (names, _), part in zip(heads, (part for band, part in parts if not band)):
        seen, keys, key = defaultdict(int), {}, ("", 0)
        for column in range(_width(part)):
            if found := next((name for name in names if name.left == column), None):
                seen[_compact(found.text)] += 1
                key, start = (_compact(found.text), seen[_compact(found.text)]), column
            elif not column:
                start = 0
            keys[column] = key, column - start
            size[key] = max(size.get(key, 0), column - start + 1)
        keyed.append(keys)
    for key in size:
        places[key] = sum(size[one] for one in places)
    width, out, down, headed = sum(size.values()), [], 0, False
    for band, part in parts:
        if band:
            out.append(Cell(band.text, down, 0, down + 1, width))
            down += 1
            continue
        (names, deep), keys = heads.pop(0), keyed.pop(0)
        if not headed:
            texts = {key: name.text for keys, (names, _) in zip([keys, *keyed], [(names, deep), *heads]) for name in names for key in [keys[name.left][0]]}
            out += [Cell(cell.text, cell.top + down, cell.left, cell.bottom + down, cell.right) for cell in top] if same else [
                Cell(text, down, places[key], down + 1, places[key] + 1) for key, text in texts.items()]
            down, headed = down + deep, True
        for cell in part:
            if cell.top >= deep:
                columns = [places[key] + at for key, at in (keys[column] for column in range(cell.left, cell.right))]
                reach = next((at for at, column in enumerate(columns) if column != columns[0] + at), len(columns))  # 떨어진 열로 옮긴 데까지는 잇지 않는다
                out.append(Cell(cell.text, down + cell.top - deep, columns[0], down + cell.bottom - deep, columns[0] + reach))
        down += _height(part) - deep
    return out


# ---- 한 줄에 단계가 여러 개인 표 ----
def _numbered(cells):
    """칸마다 "1. …"인 표를 번호 순서로, 칸 하나를 한 줄로. 사진 이름처럼 그 칸의 위나 아래에 딸린 칸은 그 단계 바로 다음 줄에 둔다. 아니면 None."""
    marks = {cell: _mark(cell.text) for cell in cells}
    steps = [cell for cell in cells if marks[cell][1] and re.search(r"[가-힣A-Za-z]{2}", marks[cell][2]) and cell.right - cell.left < max(_width(cells), 2)]
    if len(steps) < 2 or len({marks[cell][0] for cell in steps}) > 1 or not any(work_cell(marks[cell][2]) or _named_work(marks[cell][2]) for cell in steps):
        return None
    rows, tops = _rows(steps), sorted({cell.top for cell in steps})
    if max(map(len, rows.values())) < 2:
        return None
    across = sorted(steps, key=lambda cell: (cell.top, cell.left))
    order = next((one for one in (across, sorted(steps, key=lambda cell: (cell.left, cell.top))) if _in_a_row([marks[cell][1] for cell in one])), None)
    if not order:
        return None
    # 번호가 있는 줄마다 한 묶음이다. 첫 번호 줄 위에 줄이 있으면 딸린 칸은 위에 있다.
    starts = [top - tops[0] for top in tops]
    owned, loose = defaultdict(list), []
    for cell in sorted(set(cells) - set(steps), key=lambda cell: (cell.top, cell.left)):
        band = max((place for place, start in enumerate(starts) if start <= cell.top), default=0)
        owner = next((step for step in rows[tops[band]] if step.left <= cell.left < step.right and cell.right <= step.right), None)
        if owner:
            owned[owner].append(cell)
        else:
            loose.append(cell)
    if any(marks[cell][1] and marks[cell][0] == marks[steps[0]][0] for cell in loose) or any(work_cell(cell.text) for cell in loose if cell.right - cell.left < _width(cells)):
        return None
    texts = [cell.text for cell in loose if cell.top < tops[0] and not starts[0] or cell.top < order[0].top and cell.right - cell.left == _width(cells)]
    texts += [one.text for cell in order for one in (cell, *owned[cell])]
    texts += [cell.text for cell in loose if cell.text not in texts]
    return [[text] for text in texts], ""


def _doubled(cells):
    """같은 이름이 좌우로 되풀이되는 표를 한 벌로 잇는다. 번호가 줄을 따라 가면 줄 순서로, 아니면 왼쪽 벌을 끝낸 뒤 오른쪽 벌로. 아니면 None."""
    rows, width, height = _rows(cells), _width(cells), _height(cells)
    head = next((row for row in sorted(rows) if len(rows[row]) > 1), None)
    if head is None or any(cell.bottom - cell.top > 1 for cell in rows[head]):
        return None
    names = {cell.left: _compact(cell.text) for cell in rows[head]}
    for size in range(1, width // 2 + 1):
        if width % size or any(cell.left // size != (cell.right - 1) // size for cell in cells if cell.top >= head and cell.right - cell.left < width):
            continue
        halves = [[cell for cell in cells if cell.top >= head and cell.left // size == half and cell.right - cell.left < width] for half in range(width // size)]
        same = len(names) == width and all(names[column] == names[column % size] for column in range(width)) and all(_nameable(cell.text) for cell in rows[head])
        firsts = [[_count_of(next((cell.text for cell in half if cell.top == row and cell.left % size == 0), "")) for row in range(head + same, height)] for half in halves]
        down, across = [number for half in firsts for number in half if number], [number for line in zip(*firsts) for number in line if number]
        if not same and not (size > 1 and all(map(any, firsts)) and (_in_a_row(down) or _in_a_row(across)) and not any(named(cell.text) for cell in rows[head])):
            continue
        body = [cell for half in halves for cell in half if cell.top >= head + same]
        if not body or size == 1 and not same or not any(work_cell(cell.text) for cell in body) and not (same and any(_field(cell.text) in ("work", "title") for cell in rows[head][:size])):
            return None
        bands = [cell for cell in cells if cell.top < head or cell.right - cell.left == width]
        if any(cell.top > head for cell in bands if cell.top < max(one.top for one in body)):
            return None  # 가운데에 줄 전체를 덮은 칸이 있으면 어느 벌의 것인지 모른다
        out = [Cell(cell.text, cell.top, 0, cell.top + 1, size) for cell in bands if cell.top < head]
        out += [Cell(cell.text, head, cell.left, head + 1, cell.right) for cell in halves[0] if same and cell.top == head]
        lines = height - head - same
        by_line = not _in_a_row(down) and _in_a_row(across)
        for half, one in enumerate(halves):
            for cell in one:
                if same and cell.top == head:
                    continue
                row = cell.top - head - same
                place = row * len(halves) + half if by_line else half * lines + row
                deep = 1 if by_line else cell.bottom - cell.top
                out.append(Cell(cell.text, head + same + place, cell.left % size, head + same + place + deep, cell.left % size + cell.right - cell.left))
        out += [Cell(cell.text, head + same + lines * len(halves) + number, 0, head + same + lines * len(halves) + number + 1, size) for number, cell in enumerate(cell for cell in bands if cell.top > head)]
        return written(_tight(out))
    return None


def _captions(rows):
    """사진 이름만 적힌 줄"""
    return [row for row, one in rows.items() if all(PHOTO.fullmatch(cell.text.strip()) for cell in one)]


def _photos(cells):
    """사진 이름 줄이 있고 칸마다 단계가 하나인 표를 칸마다 한 줄로. 아니면 None."""
    rows, width = _rows(cells), _width(cells)
    photo = _captions(rows)
    works = [row for row, one in rows.items() if row not in photo and any(work_cell(cell.text) or _named_work(cell.text) for cell in one)]
    if (len(works) != len(photo) or not photo or any(max(len(rows[row]) for row in kind) < 2 for kind in (photo, works))
            or any(cell.right - cell.left > 1 or cell.bottom - cell.top > 1 for cell in cells)
            or not any(work_cell(cell.text) for row in works for cell in rows[row])):  # 이름뿐이면 돌려도 단계로 읽지 못한다
        return None
    first = min(min(photo), min(works))
    starts = [row - (min(works) - first) for row in works]
    if any(row < first for row in rows) or any(work_cell(cell.text) for row in rows if row not in works for cell in rows[row]):
        return None
    out, down = [], 0
    for place, start in enumerate(starts):
        end = starts[place + 1] if place + 1 < len(starts) else _height(cells)
        band = [row for row in range(start, end) if row in rows]
        for cell in (cell for row in band for cell in rows[row]):
            order = [row for row in band if row in works] + [row for row in band if row not in works]
            out.append(Cell(cell.text, down + cell.left, order.index(cell.top), down + cell.left + 1, order.index(cell.top) + 1))
        down += width
    return written(_tight(out))


def _crowded(cells):
    """돌리지는 못했지만 한 줄에 단계가 여러 개로 보이는 표인가: 이름 없이 "3 | 4"로 시작하는 표, "1. … | 2. …"나 사진 이름 줄이 있는 표"""
    rows = _rows(cells)
    if _in_a_row([_count_of(cell.text) for cell in rows[0]]) and any(work_cell(cell.text) for cell in cells):
        return True
    if any(_field(cell.text) for cell in rows[0]):
        return False
    marks = [[number for _, number, body in map(_mark, (cell.text for cell in one)) if number and re.search(r"[가-힣A-Za-z]{2}", body)] for one in rows.values()]
    return any(len(set(one)) > 1 for one in marks) or any(len(rows[row]) > 1 for row in _captions(rows)) and any(
        sum(work_cell(cell.text) or _named_work(cell.text) for cell in one) > 1 for one in rows.values())


def _paired(cells):
    """이름과 값이 한 줄에 번갈아 적힌 한 단계의 표를 이름이 맨 위인 모양으로. 아니면 None."""
    rows, width = _rows(cells), _width(cells)
    beside = {(cell.top, cell.right): cell.text for cell in cells}  # {(줄, 오른쪽 끝): 글}. 바로 왼쪽 칸을 찾는 데 쓴다
    names = [column for column in range(width) if (mine := [cell for cell in cells if cell.left == column]) and all(_nameable(cell.text) for cell in mine)
             and 2 * sum(_pure(cell.text) and not _own_value(beside.get((cell.top, column), ""), cell.text) for cell in mine) >= len(mine) and any(_field(cell.text) for cell in mine)]
    if len(names) < 2 or names[0] != 0 or any(right - left < 2 for left, right in zip(names, [*names[1:], width])):
        return None
    pairs = []
    for row in sorted(rows):
        for cell in rows[row]:
            if cell.left in names:
                pairs.append([cell, None])
            elif not pairs or pairs[-1][0].top != row or pairs[-1][1] or _field(cell.text) and not _own_value(pairs[-1][0].text, cell.text):
                return None
            else:
                pairs[-1][1] = cell
    fields = [_field(name.text) for name, _ in pairs]
    if (sum(map(bool, fields)) < 3 or any(DOCUMENT.search(name.text) for name, _ in pairs)
            or not any(kind == "work" and value and _said(value.text) for kind, (_, value) in zip(fields, pairs))
            and not (all(fields) and any(kind == "title" and value and _named_work(value.text) for kind, (_, value) in zip(fields, pairs)))):
        return None
    columns, records, first = {}, [], _compact(pairs[0][0].text)
    for name, value in pairs:
        key = _compact(name.text)
        if key == first:
            records.append(defaultdict(int))
        records[-1][key] += 1
        column = columns.setdefault((key, records[-1][key]), [len(columns), name.text, []])
        column[2].append((len(records), value))
    out = [Cell(text, 0, place, 1, place + 1) for place, text, _ in columns.values()]
    out += [Cell(value.text, row, place, row + 1, place + 1) for place, _, values in columns.values() for row, value in values if value]
    return written(out)


def _headed(cells):
    """가로 작업표 위에 한 표로 붙어, 단계가 아니라 작업 전체를 알리는 머리표의 줄 수: 문서번호, 온 단계를 덮은 작업명, "작업명 | 덮개 교체 | 작업자 | 2명", 단계의 세로선과 어긋난 줄"""
    def about(text):
        name = _bare(text)
        return bool(INFO.fullmatch(name) or DOCUMENT.fullmatch(name) or _field(text) and not PHASE.fullmatch(name))

    rows, width, count = _rows(cells), _width(cells), 0
    lines = {row: (one[0].text, [cell.text for cell in one[1:]]) for row, one in rows.items() if len(one) > 1}
    first = next((row for row, (name, values) in lines.items() if len(values) > 1 and (
        ORDER.fullmatch(_bare(name)) and _in_a_row(list(filter(None, map(_count_of, values)))) or (_is_work(name, values) or not _field(name) and _all_work(values)) and not about(values[1]))), None)
    if first is None:  # 단계가 하나인 표는 작업내용과 공구나 주의사항이 있고 작업자나 작성일이 없을 때만 문서번호 줄을 뺀다
        first = next((row for row, (name, _) in lines.items() if not DOCUMENT.fullmatch(_bare(name))), 0)
        card = [line for row, line in lines.items() if row >= first]
        if (any(len(values) > 1 or PERSONAL.search(_bare(name)) or DOCUMENT.fullmatch(_bare(name)) for name, values in card)
                or not any(heading_name(name) or _field(name) == "caution" for name, _ in card) or not any(_field(name) == "work" and _is_work(name, values) for name, values in card)):
            return 0
    places, below = {cell.left for cell in cells if cell.top >= first}, [_compact(one[0].text) for row, one in rows.items() if row >= first]
    numbered = ORDER.fullmatch(_bare(rows[first][0].text))
    for row in (row for row in rows if row < first):
        name, *values = rows[row]
        if not values:
            continue
        kind, wide = _field(name.text), len(values) == 1 and values[0].right == width
        if not (DOCUMENT.fullmatch(_bare(name.text)) or any(cell.left not in places for cell in values) or len(values) > 1 and not about(values[0].text) and about(values[1].text)
                or wide and (kind == "title" or _compact(name.text) in below or not kind and (numbered or INFO.fullmatch(_bare(name.text)) or not named(name.text)))):
            break
        count = row + 1
    return 0 if any(cell.top < count < cell.bottom for cell in cells) else count


def upright(rows, grid=""):
    """(줄, grid, 방향). 이름이 맨 위이고 한 줄이 한 단계인 모양으로 돌린다. 그런 표가 아니면 그대로 돌려준다."""
    rows = [[cell for cell in row if cell] for row in rows]
    cells = cells_of(rows, grid)
    if not cells or _width(cells) < 2:
        return rows, grid, UP
    cells = _tight(cells)
    if _width(cells) < 2:
        return rows, grid, UP
    if found := _paired(cells):
        return *found, SIDE
    # 왼쪽 끝에서 표의 끝까지 이어진 "작업 순서" 칸은 이름이 아니라 표의 제목이다. 머리표의 줄처럼 떼어 놓고 본다.
    title = next((cell for cell in cells if cell.left == 0 and cell.bottom == _height(cells) and cell.bottom - cell.top > 1), None)
    head = _headed([cell for cell in cells if cell != title])
    if title and all(len(line) == 1 for row, line in _rows(cells).items() if head <= row < title.top):
        head = title.top
    elif title:
        title, head = None, _headed(cells)
    if head or title:
        shift = title.right if title else 0
        rest, marks, way = upright(*written([Cell(cell.text, cell.top - head, cell.left - shift, cell.bottom - head, cell.right - shift) for cell in cells if cell.top >= head and cell != title]))
        if way == SIDE:  # 떼어 놓은 줄은 한 칸으로 이어 적어 열 이름과 섞이지 않게 한다
            above, below = [*_rows([cell for cell in cells if cell.top < head]).values(), *([[title]] if title else [])], cells_of(rest, marks)
            return *written([Cell(" ".join(cell.text for cell in line), at, 0, at + 1, _width(below)) for at, line in enumerate(above)] + [
                Cell(cell.text, cell.top + len(above), cell.left, cell.bottom + len(above), cell.right) for cell in below]), SIDE
        if title and way == UNKNOWN:
            return rows, grid, UNKNOWN
    blocks = _blocks(cells)
    ways = [direction(_tight(block)) for band, block in blocks if not band]
    if ways and all(way == SIDE for way in ways) and (turned := _turned(blocks)):
        return *written(_tight(turned)), SIDE
    if any(row and PROCESS_NAME.match(row[0]) for row in rows):
        lines = [" | ".join(row) for row in rows]
        if _forms({"text": "\n".join(lines), "grid": grid}, lines):
            return rows, grid, UP
    if found := _doubled(cells) or _numbered(cells) or _photos(cells):
        return *found, SIDE
    if SIDE in ways or UNKNOWN in ways or _crowded(cells):
        return rows, grid, UNKNOWN
    return rows, grid, UP


def _side_rows(cells):
    """[(왼쪽 이름, 그 줄의 값들)]"""
    rows = _rows(cells)
    return [(cell.text, [one.text for one in rows[cell.top] if one.left > 0]) for cell in cells if cell.left == 0]


def _kind(name):
    """같은 것을 적는 이름인지 견줄 말"""
    return heading_name(name) or _column_kind(name) or _compact(name)


def _known(names):
    return all(named(name) or _is_label(name) for name in names)


def continuation(first, first_grid, second, second_grid, columns=None):
    """앞 쪽의 가로 작업표에서 공구나 규격 같은 줄만 다음 쪽으로 이어진 표: (이어진 줄의 이름들, 합친 (줄, grid)). 확실하지 않으면 합친 표는 None이고, 이어진 표가 아니면 None.

    columns: (first의 세로선마다의 자리, second의 세로선마다의 자리). 두 표 사이에 다른 글이 없고 세로선이 맞을 때만 준다.
    """
    one, other = (cells_of([[text for text in row if text] for row in rows], grid) for rows, grid in ((first, first_grid), (second, second_grid)))
    if not one or not other:
        return None
    head, rows = _headed(one), _rows(other)

    def written_before(row):
        """앞 쪽의 순번 줄이나 머리표를 다시 적은 줄인가. 머리표는 쪽 번호만 다르기도 하다."""
        return any([cell.text for cell in row] == [cell.text for cell in line] or top < head and [re.sub(r"\d+", "#", cell.text) for cell in row] == [
            re.sub(r"\d+", "#", cell.text) for cell in line] for top, line in _rows(one).items())

    rest = [row for row in rows.values() if not written_before(row)]
    other = [cell for row in rest for cell in row]
    body = _tight([cell for cell in one if cell.top >= head])
    before, after = _side_rows(body), _side_rows(other)
    old, names = [name for name, _ in before], [name for name, _ in after]
    counted, recounted = ([bool(ORDER.fullmatch(_bare(name)) and values and all(map(_count_of, values))) for name, values in lines] for lines in (before, after))  # 순번 줄인가
    if (not other or all(counted) or not all(map(_nameable, names)) or any(DOCUMENT.fullmatch(_bare(name)) for name in [*old, *names])
            or any(_field(cell.text) and not _own_value(row[0].text, cell.text) for row in (_rows(body)[0], rest[0]) for cell in row if cell.left > 0)):
        return None
    kinds = [_kind(name) for name in names]
    again = len(set(kinds)) < len(kinds) or not set(kinds).isdisjoint(map(_kind, old))
    # 작업 줄이 있으면 다른 단계의 온전한 표다. 순번 줄이 새로 있으면 "진행"처럼 다른 뜻으로도 쓰는 이름도 작업 줄로 본다.
    if again and any(_is_work(name, values) or _all_work(values) and not (_field if any(recounted) else named)(name) for name, values in after):
        return None
    # 앞 쪽에 작업 줄 하나만 남았거나 순번과 공구만 있고 작업은 다음 쪽에 있으면, 앞 쪽만으로는 방향을 모른다.
    sure = direction(body) == SIDE or (_is_work(*before[0]) if len(before) == 1 else
                                              any(_in_a_row(list(map(_count_of, values))) for _, values in before) and direction(_tight(other)) == SIDE)
    if columns and _known(names) and not again and (sure or _known(old) and (_width(body) > 2 or any(counted))):  # 값이 한 열뿐이면 품명과 규격을 적은 머리표일 수 있다
        tops, down = [row[0].top for row in rest], _height(one)
        joined = written([Cell(cell.text, cell.top, columns[0][cell.left], cell.bottom, columns[0][cell.right]) for cell in one] + [
            Cell(cell.text, down + tops.index(cell.top), columns[1][cell.left], down + bisect_left(tops, cell.bottom), columns[1][cell.right]) for cell in other])
        whole = all(row[0].left == 0 or any(cell.left == 0 and cell.top < row[0].top < cell.bottom for cell in other) for row in rest)  # 이름이 없는 줄이 없는가
        if whole and upright(*joined)[2] == SIDE:
            return names, joined
    return (names, None) if sure and (columns or names and _known(names)) else None


def named_again(first, first_grid, second, second_grid, filled=()):
    """앞 쪽의 가로 표에 번호로 이어진 이름 없는 표를, 이름을 다시 적은 모양의 (줄, grid)로. 이어진 표가 아니면 None.

    filled: second의 줄마다 글이 있었는가. 서버는 빈 줄을 빼고 넘기므로, 어느 이름의 줄이 비었는지 이것으로 안다.
    """
    one, other = (cells_of([[text for text in row if text] for row in rows], grid) for rows, grid in ((first, first_grid), (second, second_grid)))
    if not one or not other:
        return None
    rows, other = _rows(one), _tight(other)
    # 앞 표의 마지막 번호 줄. 이름이 두 단이면 이름은 여러 열이다.
    top = next((row for row in sorted(rows, reverse=True) if _count_of(rows[row][-1].text) and all(
        _count_of(cell.text) or ORDER.fullmatch(_bare(cell.text)) for cell in rows[row])), None)
    if top is None:
        return None
    numbers, deep = [cell for cell in rows[top] if _count_of(cell.text)], _height(one) - top
    start = numbers[0].left
    names = [Cell(cell.text, cell.top - top, cell.left, cell.bottom - top, cell.right) for cell in one if cell.top >= top and cell.left < start]
    places = [*range(deep)] if _height(other) == deep else [row for row, full in enumerate(filled) if full] if len(filled) == deep else []
    if (len(places) != _height(other) or not _in_a_row([_count_of(cell.text) for cell in [*numbers, *_rows(other)[0]]])
            or {cell.top for cell in names} | {0} != set(range(deep)) or any(cell.right > start for cell in names)):
        return None
    named = written([*names, *(Cell(cell.text, places[cell.top], cell.left + start, places[cell.bottom - 1] + 1, cell.right + start) for cell in other)])
    return named if upright(*named)[2] == SIDE else None


# ---- 읽을 때 빈칸 되살리기 ----
def spread(section):
    """grid로 빈칸을 되살린 section. 이름마다 한 열로 맞추고, 온 줄을 덮은 칸, 순번뿐인 줄, 표에 붙은 줄은 그대로 둔다.

    merged_cells: 빈칸이 아니라 왼쪽이나 윗칸과 합친 (줄, 열). merged_above: 윗줄의 칸과 합친 자리의 {줄: [(그 칸의 줄, 열 이름, 글)]}
    """
    if not section.get("grid"):
        return section
    lines = section["text"].splitlines()
    if _forms(section, lines):  # 공정표는 칸의 너비까지 보고 읽는다
        return section
    cells = cells_of([[cell.strip() for cell in line.split("|") if cell.strip()] for line in lines], section["grid"])
    plain = {key: value for key, value in section.items() if key != "grid"}
    if not cells:
        return plain
    cells = _tight(cells)
    rows, width = _rows(cells), _width(cells)
    wide = [row for row in range(len(lines)) if len(rows[row]) > 1]

    def names_at(row):
        return _names([Cell(cell.text, cell.top - row, cell.left, cell.bottom - row, cell.right) for cell in cells if cell.top >= row])

    # 아는 이름이 없는 첫 줄은 이름마다 한 열이거나 두 단일 때만 이름이다. "공정명 | 덮개 조립"처럼 값이 여러 열을 덮은 줄은 아니다.
    first = rows[wide[0]] if wide else []
    head = next((row for row in wide if is_header(lines[row])), wide[0] if first and all(_nameable(cell.text) for cell in first) and (
        all(cell.right - cell.left == 1 for cell in first) or names_at(wide[0])[1] > 1) else None)
    # 이름 줄을 모르면, 본문으로 시작하고 여러 열을 덮은 칸이 없을 때만 빈칸을 되살린다. 칸 수가 같아지면 머리표가 이름 줄로 읽힌다.
    if head is None and first and (not any(INDEX.fullmatch(cell.text) or work_cell(cell.text) for cell in first) or any(cell.right - cell.left > 1 for row in wide for cell in rows[row])):
        return plain
    names, deep = [], 0
    for row in (head - 1, head) if head is not None else ():  # 아랫단만 이름으로 알아본 두 단 이름이면 한 줄 위부터다
        if row in wide and deep < 2:
            names, deep = names_at(row)
            head = row if deep > 1 or row == head else head
    start = 0 if head is None else head + deep
    firsts = [cell for cell in cells if cell.left == 0 and cell.top >= start]
    numbered = 2 * sum(bool(INDEX.fullmatch(cell.text)) for cell in firsts) > len(firsts)

    def own(row):
        """이 표의 한 행인가. "비고 | 신품 사용"이나 "총 작업 시간 | 5분"처럼 표에 붙은 줄은 칸이 이름과 맞지 않는다."""
        lead, texts = rows[row][0], [cell.text for cell in rows[row]]
        across = any(sum(name.left < cell.right and cell.left < name.right for name in names) > 1 for cell in rows[row])  # 이름 여러 개에 걸친 칸이 있는가
        if len(texts) == 1 and (across or INDEX.fullmatch(lead.text)):
            return False
        if INDEX.fullmatch(lead.text) or any(cell.top < row < cell.bottom for cell in firsts):  # 순번이 있거나 첫 칸이 윗줄에서 이어진 행
            return True
        works = any(work_cell(text) or _named_work(text) and not PHASE.fullmatch(_bare(text)) for text in texts)
        return not _titled(lead.text) and (works or not across and not (numbered and lead.left == 0))

    # 이름 줄이 또 있으면 그 줄부터는 붙어 있는 다른 표다.
    end = next((row for row in wide if head is not None and row >= start and lines[row] != lines[head] and is_names([cell.text for cell in rows[row]])), len(lines))
    filled = {row for row in range(start, end) if own(row)}
    body = [cell for cell in cells if cell.top in filled]
    # 이름 줄 위에 붙은 "설비명 | 감속기"는 칸을 나누지 않아야 이름 줄로 읽히지 않는다.
    told = head is not None and all(len(rows[row]) < 2 or named(rows[row][0].text) or INFO.fullmatch(_bare(rows[row][0].text)) or DOCUMENT.fullmatch(_bare(rows[row][0].text))
                                    or _nameable(rows[row][0].text) and any(cell.right - cell.left > 1 for cell in rows[row][1:]) for row in range(head))
    # 이름 하나 아래에 칸이 나란히 둘이면 같은 이름의 열을 둘 둔다.
    owner, label = {}, {}
    for name in [*names, *(Cell("", 0, column, 1, column + 1) for column in range(width) if not any(name.left <= column < name.right for name in names))]:
        mine = [cell for cell in body if name.left <= cell.left < name.right]
        starts = {cell.left for cell in mine} if len({cell.top for cell in mine}) < len(mine) else set()
        for column in range(name.left, name.right):
            owner[column] = max((start for start in starts if start <= column), default=name.left)
            label[owner[column]] = name.text
        numbers = [_count_of(cell.text) for cell in mine if cell.left == name.left]
        if len(starts) > 1 and _field(name.text) in ("work", "title") and numbers and numbers[0] and numbers == [*range(numbers[0], numbers[0] + len(numbers))]:
            label[name.left] = "번호"  # "작업내용" 하나가 번호 칸과 글 칸을 덮었다
    columns = sorted({owner[cell.left] for cell in [*names, *body]})
    result, merged, above = [], [], defaultdict(list)
    for row, line in enumerate(lines):
        if head is not None and head <= row < head + deep:
            line = " | ".join(label[column] for column in columns)
        elif told and row < head:
            line = " ".join(cell.text for cell in rows[row])
        elif row in filled:
            texts = {owner[cell.left]: cell.text for cell in rows[row]}
            line = " | ".join(texts.get(column, "") for column in columns)
            for at, column in enumerate(columns, 1):
                over = column not in texts and next((cell for cell in body if cell.top <= row < cell.bottom and cell.left <= column < cell.right), None)
                if over:
                    merged.append((row + 1, at))
                    if over.top < row and owner[over.left] == column:
                        above[row + 1].append((over.top + 1, label[column], over.text))
        result.append(line)
    return {**plain, "text": "\n".join(result), "merged_cells": merged, "merged_above": dict(above)}


def folded(rows):
    """저장된 글의 줄들로 적은 근거. 되살린 글은 이름을 되풀이해 적기도 하므로 근거로 쓰지 않는다."""
    return "\n".join(filter(None, (" ".join(_view(row).split()) if "|" in row else row for row in rows)))


def unsure(sections):
    """방향을 정하지 못한 표의 안내."""
    return [f"{section['locator']}: {UNSURE}" for section in sections if section["locator"].endswith("표")
            and upright([[cell.strip() for cell in line.split("|")] for line in section["text"].splitlines()], section.get("grid", ""))[2] == UNKNOWN]
