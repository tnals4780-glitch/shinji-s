"""열 이름을 몰라도 칸의 글로 작업표를 찾아 행마다 한 단계로 읽는다. 모델 없이 정하므로 같은 표는 늘 같게 읽는다.

- 번호와 작업 열의 이름이 분명한 표는 지금처럼 모델에 보낸다(Table로 만들지 않는다).
- 대부분의 칸이 작업 문장인 열이 있으면 작업표다. 고장 조치표, 점검 기록, 대장, 개정 이력은 문장이 있어도 작업표가 아니다.
"""
import io
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache

from ai.llm.pdf_labels import WORK_NAME, heading_name
from ai.llm.pdf_parts import (
    SENTENCE, _column_kind, _is_label, _name_row, _names_work, _process_title, _said, column_values, is_blank, is_caution, is_caution_heading, marker, names_columns, table_header,
)
from ai.llm.pdf_retrieval import ADDED, TOLD, WORK_COLUMNS, large_images, prepare_pdf_step_input, tells_doing

INDEX = re.compile(r"(?:단계|step)?\s*\d{1,3}[.)]?|[A-Z][.)]?|[가나다라마바사아자차카타파하][.)]?|[①-⑳⑴-⒇]|[(（]\d{1,2}[)）]|[가-힣A-Z]-?\d{1,2}|\d{1,2}-\d{1,2}", re.I)
WORK_LIKE = re.compile(r"(?:할\s*일|요령|방법|동작|절차|조치|지시|내용|행동)(?:\s*(?:사항|내용))?$|^작업")
# 할 일을 적는 열이 분명한 이름. 이런 열이 있는 표를 작업표로 읽지 못하면 칸에 모르는 말만 있어도 알린다. "내용"은 무엇이든 적는 열이라 넣지 않는다.
HOW = re.compile(r"(?:할\s*일|요령|방법|절차|조치|지시|행동)(?:\s*(?:사항|내용))?$|^작업(?:명|\s*내용)?$")
TROUBLE = re.compile(r"증상|원인|현상|대책|고장|알람|에러|오류|trouble|symptom|cause", re.I)
HISTORY = re.compile(r"^개정|^변경\s*(?:내용|이력|사항|일)|이력$|^rev|버전|관리\s*번호|^교정|취득|제조\s*번호|자산", re.I)
RECORD = re.compile(r"결과|판정|측정[값치]|일자|날짜|(?:점검|검사|확인|시행|조치)일$|(?:점검|검사|확인|작성|승인|검토)자$|서명|이상\s*유무|^date$|^result$", re.I)
RESULT = re.compile(r"양호|정상|합격|불합격|불량|이상\s*(?:없음|있음|무|유)|적합|부적합|완료|OK|NG|O|X|[○◯×✓✔☑√]|pass|fail", re.I)
DATE = re.compile(r"(?:19|20)?\d{2}\s*[-./년]\s*\d{1,2}\s*[-./월]\s*\d{1,2}\s*[일.]?|(?:19|20)\d{2}\s*[-./년]\s*\d{1,2}\s*월?")
PHOTO = re.compile(r"[(（\[<]?\s*(?:사진|그림|도면|photo|picture|fig(?:ure)?\.?)\s*[-#.]?\s*(\d{1,3})?\s*[)）\]>]?(?:[.:]\s*.{0,20})?", re.I)  # "사진 1", "[그림 2]"
DOCUMENT = re.compile(r"문서(?:번호|명|제목)|(?:개정|제정|작성|승인|검토|확인|결재|배포|시행)(?:번호|일자?|자|이력|내용|처)|개정|제정|작성|승인|검토|결재|배포|rev\.?(?:no\.?)?", re.I)  # 문서를 알리는 머리표의 이름
INFO = re.compile(r"(?:총|전체|표준)?(?:작업|소요|총|대상|적용|사용|해당)?(?:설비|장비|모델|기종|제품|차종|라인|부서|장소|시간|기간|인원|날짜|일자?|담당|난이도|등급|목적|범위|페이지|쪽)(?:명|자|번호)?|작업자")  # 표에 붙은 머리표의 이름
NOTE = re.compile(r"(?:비고|참고|메모|notes?|(?:특이|특기|전달|기타)사항)란?|[합소총누]?계", re.I)
NOT_WORK = "작업으로 보지 않은 표입니다. 작업이 들어 있는지 원문에서 확인하세요."


def bare(text):
    """괄호와 빈칸을 뺀 이름"""
    return "".join(re.split(r"[(（\[]", text)[0].split()) or "".join(text.split())


def is_beside(text):
    """작업표에 붙은 줄의 이름인가: 비고, 합계, 작성, 문서번호, 총 작업 시간"""
    return any(names.fullmatch(bare(text)) for names in (NOTE, DOCUMENT, INFO))


@dataclass(frozen=True)
class Table:
    rows: tuple  # 이 표의 행 번호 모두
    steps: tuple = ()  # 단계마다 행 번호들. 비어 있으면 작업표가 아니다.
    names: tuple = ()  # 열 이름. 앞 쪽에서 이어진 표면 앞 표의 이름이고, 모르면 빈 글자다.
    kinds: tuple = ()
    work: int = -1  # 작업 열. 칸 수가 맞는 행이 없어 자리를 모르면 -1
    record: bool = False  # 고장 조치표, 기록, 대장, 이력
    said: bool = False  # 작업표가 아닌데 문장이 들어 있다.
    left: tuple = ()  # 작업표에서 어느 단계에도 넣지 않은 행 번호
    nouns: bool = False  # 순번이 있고 "실시 요령"처럼 할 일을 적는 열이 있어, 이름으로 끝나는 칸도 작업으로 읽는 표
    strict: bool = False  # 첫 열이 순번이나 작업이라, 거기에 "비고"나 "작성"이 적힌 줄은 단계가 아닌 표
    beside: bool = False  # 단계로 셀 뻔한 그런 줄이 있는가

    def aligned(self, row):
        """칸을 열에 맞춘 목록. 빈칸이 빠져 칸 수가 모자라면 순번과 작업 칸으로 맞추고, 알 수 없으면 None."""
        cells = [cell.strip() for cell in row.split("|")]
        width = len(self.kinds)
        if self.strict and is_beside(cells[0]):
            return None
        if len(cells) == width:
            return cells
        place = _work_place(cells, self.nouns)
        if place is None or self.work < 0 or len(cells) > width:
            return None
        result = [""] * width
        before, columns = cells[:place], list(range(self.work))
        if before and columns and self.kinds[0] == "index" and INDEX.fullmatch(before[0]):
            result[0], before, columns = before[0], before[1:], columns[1:]
        after, following = cells[place + 1:], list(range(self.work + 1, width))
        if (before and len(before) != len(columns)) or (after and len(after) != len(following)):
            return None
        for cell, column in zip([*before, cells[place], *after], [*(columns if before else ()), self.work, *following]):
            result[column] = cell
        return result

    def read(self, row):
        """행의 (열 이름, 열의 쓰임, 글). 열을 맞출 수 없으면 이름 없이 작업 칸만 가린다."""
        if cells := self.aligned(row):
            return list(zip(self.names, self.kinds, cells))
        cells = [cell.strip() for cell in row.split("|")]
        place = _work_place(cells, self.nouns)
        return [("", "work" if index == place else "index" if index == 0 and INDEX.fullmatch(cell) else "", cell) for index, cell in enumerate(cells)]

    def facts(self, rows):
        """알 수 있는 열의 값. 한 단계의 여러 행과 같은 칸으로 읽는 두 열은 원문 순서대로 잇는다."""
        return column_values(self.names, [self.aligned(row) or () for row in rows])

    def index_of(self, row):
        cells = [cell.strip() for cell in row.split("|")]
        return cells[0] if cells and INDEX.fullmatch(cells[0]) and (self.work != 0) else ""


TAIL = re.compile(rf"(?:{ADDED})+(?=[.。]?$)")


@lru_cache(4096)
def work_cell(text):
    """칸에 작업을 시키는 문장이 있는가."""
    parts = [TAIL.sub("", part) for part in re.split(r"(?<=[가-힣][.。])\s+", text.strip())]
    return any(not is_caution(part) and (tells_doing(part) or bool(re.search(r"(?:것|[가-힣]{2}(?:함|기))[.。]?$", part) and SENTENCE.search(part))
                                         or bool(re.search(r"기[.。]?$", part) and WORK_NAME.search(part.rstrip(".。")))) for part in parts)


def _doing(cell):
    """"경계선 긋기", "뒷면 연마"처럼 하는 일의 이름으로 끝나는 칸. 열 이름이 할 일을 적는 열일 때만 본다."""
    return len(cell) <= 40 and _names_work(TAIL.sub("", cell).rstrip(" .。"))


def _work_place(cells, nouns):
    """작업을 적은 첫 칸의 자리. 없으면 None."""
    place = next((index for index, cell in enumerate(cells) if work_cell(cell)), None)
    return next((index for index, cell in enumerate(cells) if index and _doing(cell)), None) if place is None and nouns else place


def _named_work(cell):
    return len(cell) <= 40 and bool(WORK_NAME.search(TAIL.sub("", cell).rstrip(" .。")))


def _is_work_name(label):
    return "".join(label.split()).casefold() in {"".join(name.split()) for name in WORK_COLUMNS}


def _mostly(cells, test):
    said = [cell for cell in cells if cell and not is_blank(cell)]
    return bool(said) and 2 * sum(bool(test(cell)) for cell in said) > len(said)


def _is_record(names, columns):
    if any(TROUBLE.search(name) or HISTORY.search(name) for name in names):
        return True
    for name, cells in zip(names, columns):
        # 적어 넣을 빈칸은 작업표에도 있다. 이미 적힌 결과나 사람, 날짜가 있어야 기록이다.
        if RECORD.search(name) and _mostly(cells, lambda cell: not SENTENCE.search(cell)) and 2 * sum(map(bool, cells)) > len(cells):
            return True
    return any(_mostly(cells, RESULT.fullmatch) or _mostly(cells, DATE.fullmatch) for cells in columns)


def read_table(rows, carried=None):
    """표의 [(행 번호, 글)]을 Table로."""
    numbers = tuple(number for number, _ in rows)
    split = [(number, [cell.strip() for cell in text.split("|")], text) for number, text in rows]
    top = next((place for place, (_, cells, _) in enumerate(split) if sum(map(bool, cells)) > 1), 0)
    first = split[top][1]
    lead = next((cell for cell in first if cell), "")
    # "챙길 것"은 문장처럼 끝나지만 열 이름이다.
    # "윤활유 주입 | 사진 1"은 이름이 없는 표의 첫 줄이다.
    pictured = any(re.search(r"\d", cell) and PHOTO.fullmatch(cell) for cell in first) and not any(_column_kind(cell) or heading_name(cell) for cell in first)
    headed = not (any(work_cell(cell) and not re.fullmatch(r"(?!.*[을를]\s).{1,8}것", cell) for cell in first) or INDEX.fullmatch(lead) or pictured)
    body = [item for item in split[top + headed:] if not (headed and item[1] == first)]
    width = len(first) if headed else max(len(cells) for _, cells, _ in split)
    follows = not headed and carried is not None and len(carried.names) == width
    names = carried.names if follows else tuple(first) if headed else ("",) * width
    full = [cells for _, cells, _ in body if len(cells) == width]
    columns = [[cells[place] for cells in full] for place in range(width)]
    asks = any(map(WORK_LIKE.search, names)) and not any(map(HISTORY.search, names))
    # "공정명 | 작업 시간 | 공구"처럼 공정마다 한 줄인 표인가
    placed = [(0, [(place, place + 1, cell) for place, cell in enumerate(cells) if cell], range(width)) for cells in [names, *(cells for _, cells, _ in body)]]
    process = bool(names[0] and _process_title(placed[0][1])[0] and any(map(_is_label, names[2:])) and names_columns(placed))
    said = process or any(TOLD.search(cell) or work_cell(cell) for _, cells, _ in split for cell in cells) or asks and any(
        any(map(HOW.search, names)) and _said(cell) and not INDEX.fullmatch(cell) or _doing(cell) and place and (len(cells) != width or WORK_LIKE.search(names[place]))
        for _, cells, _ in body for place, cell in enumerate(cells))
    if _is_record(names, columns) or follows and carried.record:
        return Table(numbers, names=names, record=True, said=said)
    nouns = asks and _mostly([cells[0] for _, cells, _ in body], INDEX.fullmatch)
    best, work = (), -1
    for place, cells in enumerate(columns):
        cells = [cell for cell in cells if cell and not is_blank(cell)]
        like = nouns and place > 0 and bool(WORK_LIKE.search(names[place]))
        told, named = sum(map(work_cell, cells)), sum((_doing if like else _named_work)(cell) and not work_cell(cell) for cell in cells)
        known = _is_work_name(names[place])
        if (told or known or like) and 2 * (told + named) > len(cells) and (score := (known, told, -place)) > (best or (False, 0, -width)):
            best, work = score, place
    if work < 0 and process and _mostly(columns[0], _named_work):  # 이름만 적혀 있으면 공정명이 할 일이다
        work = 0
    if work < 0 and not full:
        # 빈칸이 빠져 칸 수가 맞는 행이 하나도 없는 표
        if not _mostly([" | ".join(cells) for _, cells, _ in body], lambda row: _work_place(row.split(" | "), nouns) is not None):
            return Table(numbers, names=names, said=said)
        work = next((place for place, name in enumerate(names) if WORK_LIKE.search(name)), -1)
    elif work < 0:
        return Table(numbers, names=names, said=said)
    kinds = [_column_kind(name) for name in names]
    if work > 0 and not kinds[0] and _mostly([cells[0] for _, cells, _ in body], INDEX.fullmatch):
        kinds[0] = "index"
    kinds = ["" if kind == "work" and place != work else kind for place, kind in enumerate(kinds)]
    if work >= 0:
        kinds[work] = "work"
    nouns = nouns and work >= 0 and bool(WORK_LIKE.search(names[work]))
    strict = kinds[0] in ("index", "title", "work") and not _mostly([cells[0] for _, cells, _ in body], is_beside)
    table = Table(numbers, names=names, kinds=tuple(kinds), work=work, nouns=nouns, strict=strict)
    steps, left, beside = [], [number for number, cells, _ in split[:top] if any(map(work_cell, cells))], False
    for number, cells, text in body:
        if strict and len(cells) != width and (is_caution_heading(cells[0]) or bare(cells[0]) == "작성자"):
            left.append(number)
            beside = True
            continue
        aligned = table.aligned(text)
        mine = aligned[work] if aligned and work >= 0 else ""
        if not mine and (not aligned or work < 0 or _column_kind(names[work]) == "title"):  # 작업명 칸을 아래로 합친 행은 다른 칸의 작업 문장이 한 단계다
            mine = next(filter(work_cell, cells), "")
        if strict and is_beside(cells[0]):
            mine, beside = "", beside or bool(mine) or len(cells) == width
        if not mine and len([cell for cell in cells if cell]) > 1 and table.index_of(text):
            mine = next((cell for cell in cells[1:] if (_doing if nouns else _named_work)(cell)), "")
        if mine and _said(mine) and not (is_caution(mine) and not table.index_of(text) and steps):
            steps.append([number])
        elif steps and steps[-1][-1] == number - 1 and any(cells) and (not table.index_of(text) or is_caution(mine)) and (
                len([cell for cell in cells if cell]) > 1 or any(map(is_caution, cells))
                or aligned and any(cell and heading_name(name) for cell, name in zip(aligned, names))):
            steps[-1].append(number)  # 위아래로 합친 칸의 나머지 행
        elif any(re.search(r"[가-힣A-Za-z]", cell) for cell in cells):
            left.append(number)
    return replace(table, steps=tuple(map(tuple, steps)), left=tuple(left), beside=beside) if steps else Table(numbers, names=names, said=said)


def _runs(section, lines, taken):
    rows = [(number, text) for number, text in enumerate(lines, 1) if text.strip()]
    if section.get("locator", "").endswith("표"):
        rows = [row for row in rows if row[0] not in taken]
        return [rows] if any("|" in text for _, text in rows) else []
    runs = []
    for number, text in rows:
        if "|" not in text or number in taken:
            continue
        if runs and runs[-1][-1][0] == number - 1:
            runs[-1].append((number, text))
        else:
            runs.append([(number, text)])
    return [run for run in runs if len(run) > 1]


def _tables(run):
    """사이 없이 붙어 한 표로 잡힌 표들을 둘째 이름 줄에서 나눈다."""
    from ai.llm.pdf_grid import is_names  # pdf_grid가 이 모듈을 쓰므로 여기서 불러온다.
    rows = [[cell.strip() for cell in text.split("|") if cell.strip()] for _, text in run]
    # 위에 붙은 머리표의 줄 다음에 나오는 이름 줄은 첫 이름 줄이다. 바로 윗줄도 이름이면 두 단 이름이다.
    table = [is_names(cells) or len(cells) > 1 and (bool(INDEX.fullmatch(cells[0])) or any(map(work_cell, cells))) for cells in rows]
    starts = [place for place, cells in enumerate(rows) if place > 1 and any(table[:place - 1]) and is_names(cells) and cells not in rows[:place]]
    return [run[start:end] for start, end in zip([0, *starts], [*starts, len(run)])]


def read_tables(section, taken=(), carried=None):
    """(모델에 보내지 않을 표 목록, 다음 쪽으로 이어질 수 있는 마지막 표, {표 바로 위 행의 번호: 작업표인가}). 번호가 있고 작업 열의 이름이 분명한 표는 모델에 보낸다."""
    lines, result, last, over = section["text"].splitlines(), [], None, {}
    for run, under in ((part, place > 0) for run in _runs(section, lines, taken) for place, part in enumerate(_tables(run))):
        table = read_table(run, last or carried)
        header = table_header({"text": "\n".join(text for _, text in run)})
        prepared, _ = prepare_pdf_step_input({"lines": [{"id": number, "text": text} for number, text in run], **({"table_header": header} if header else {})})
        numbered = [row for row in prepared["numbered_line_ids"] if any(row == number and "|" in text for number, text in run)]
        known = any(map(_is_work_name, header.split("|")))
        if table.record:
            sent = known and numbered
        elif table.steps:
            sent = known and len(numbered) >= len(table.steps) and not table.beside
        else:
            sent = numbered
        last = table
        if not under:
            over[table.rows[0] - 1] = bool(table.steps)
        if under or not sent:  # 모델에는 첫 표의 이름만 알려 주므로 그 아래에 붙은 표는 보내지 않는다
            result.append(table)
    return result, last if last and last.rows[-1] >= len(lines) else None, over


def _places(pdf, numbers):
    """쪽마다 (쪽 번호, 표 밖의 글 줄, 글이 든 표의 자리, 큰 그림의 자리). 서버(back-end/pdf.py의 read_page)와 같은 방법으로 읽는다."""
    import pdfplumber  # 자리를 볼 쪽이 있을 때만 불러온다.

    try:
        with pdfplumber.open(io.BytesIO(pdf)) as document:
            for number in numbers:
                page = document.pages[number - 1]
                tables = page.find_tables()
                boxes = [table.bbox for table in tables]
                outside = page.filter(lambda item: item["object_type"] != "char" or not any(
                    left <= (item["x0"] + item["x1"]) / 2 <= right and top <= (item["top"] + item["bottom"]) / 2 <= bottom
                    for left, top, right, bottom in boxes))
                yield (number, [line for line in outside.extract_text_lines() if line["text"].strip()],
                       [box for box, table in zip(boxes, tables) if any(cell and cell.strip() for row in table.extract() for cell in row)],
                       large_images(page))
                page.close()
    except Exception:  # 손상된 PDF는 pdfminer 안에서 여러 종류의 오류를 낸다. 자리를 모르면 제목을 가리지 못할 뿐이므로 분석은 이어 간다.
        return


def rows_at_top(pdf, texts):
    """{쪽: 그 위에 표나 큰 그림이 없는 글의 행 번호}. texts는 {쪽: 글의 행}. 원본에서 읽은 글이 다르면 자리를 알 수 없으므로 넣지 않는다."""
    return {number: {row for row, line in enumerate(lines, 1) if not any(box[3] <= (line["top"] + line["bottom"]) / 2 for box in [*tables, *images])}
            for number, lines, tables, images in (_places(pdf, texts) if texts else ()) if [line["text"].strip() for line in lines] == texts[number]}


def rows_over_tables(pdf, sections):
    """{쪽의 위치: {표 바로 위 행의 번호: 작업표인가}}. 서버가 쪽의 글과 표를 따로 넘기므로, 이름뿐인 번호 행과 표가 함께 있는 쪽만 원본에서 자리를 본다."""
    texts, tables, found = {}, defaultdict(dict), defaultdict(dict)
    for section in sections:
        lines = section["text"].splitlines()
        if place := re.fullmatch(r"PDF (\d+)쪽(?: (\d+)번 표)?", section["locator"]):
            if place[2]:
                tables[int(place[1])][int(place[2])] = bool(read_table([*enumerate(lines, 1)]).steps)
            else:
                texts[int(place[1])] = lines
    pages = [number for number, works in tables.items() if any(_name_row(text) and (any(works.values()) or not _names_work(marker(text)[2])) for text in texts.get(number, ()))]
    for number, lines, boxes, _ in _places(pdf, pages) if pages else ():
        if [line["text"].strip() for line in lines] != texts[number]:
            continue  # 원본에서 읽은 글이 넘어온 글과 다르면 행 번호를 믿을 수 없다.
        for index, (left, top, right, _) in enumerate(boxes, 1):
            if index not in tables[number]:
                continue
            works = tables[number][index]
            above = [row for row, line in enumerate(lines, 1) if line["bottom"] <= top + 1 and line["x0"] < right and line["x1"] > left]
            if above:
                rows = found[f"PDF {number}쪽"]
                rows[above[-1]] = works or rows.get(above[-1], False)
    return found
