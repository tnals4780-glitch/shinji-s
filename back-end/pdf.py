"""PDF 읽기: 쪽마다 글과 표를 꺼내고, 그림으로 읽어야 할 스캔 쪽을 고르고, 원문 쪽 그림을 만든다."""
import io
import logging
import math
import re
import threading
from bisect import bisect_left
from collections import Counter
from contextlib import contextmanager
from itertools import zip_longest

import pdfplumber
import pypdfium2

import text_lines

try:
    from ai.llm.pdf_vision import PDFIUM_LOCK as pdfium_lock  # 그림을 읽을 때도 pdfium을 쓰므로 같은 잠금이어야 한다
except ImportError:  # LLM 담당의 그림 읽기가 아직 없다
    pdfium_lock = threading.Lock()  # pdfium은 여러 스레드가 동시에 쓰면 안 된다

try:
    from ai.llm.pdf_grid import continuation, named_again, upright  # 이름이 왼쪽에 있는 표를 돌린다
except ImportError:  # LLM 담당의 표 읽기가 아직 없다
    upright = None

try:
    from ai.llm.pdf_grid import MATERIAL_NAMES, named
    from ai.llm.pdf_labels import heading_name, read_label
    from ai.llm.pdf_parts import HINTED, LABEL_ONLY, NUMBERED_STEP, SKIP, caution_rows, is_blank, is_caution, is_caution_heading, is_plain_operation, read_layout
    from ai.llm.pdf_tables import DOCUMENT, HOW, bare, is_beside, work_cell
except ImportError:  # LLM 담당의 주의사항과 작업 문장 규칙이 아직 없다
    work_cell = None

MAX_PAGES = 500
# 스캔 쪽을 가르는 기준(제안). 그림이 쪽 전체를 덮을 때 본문 글자가 이보다 적으면 스캔으로 보고, 그림이 작으면 그만큼 낮춘다.
# 표로 된 머리글(90자 안팎)만 글자인 스캔을 고르는 값이다. 작업 문장이 둘 이상 글자로 있는 쪽은 그림 안에 글줄이 있을 때만 고른다(mark_scans).
# 근거는 합성 쪽뿐이라 실제 매뉴얼로 맞춰 봐야 한다. 잘못 고르면 한 쪽에 11초쯤 더 걸리고, 놓치면 읽지 않은 그림으로 알린다
SCAN_CHARS = 225
# 번호로 시작하거나 문장으로 끝나는 줄. 머리글에는 이런 글이 드물다
SENTENCE = re.compile(r'\(?\d{1,2}[.)](?!\d)|[①-⑳Ⅰ-Ⅻ]|.*(?:[.!?]|다|시오|세요|할것|금지)$')
PICTURE = 0.03  # 쪽 넓이의 3%가 안 되는 로고와 도장은 그림으로 세지 않는다. ai/ai/llm/pdf_retrieval.py와 같다
PAGE_NUMBER = re.compile(r"\s*(?:제\s*)?[-–—]?\s*#+(?:\s*[/.]\s*#+)?\s*(?:쪽|[-–—])?\s*")
NARROW = 10  # pt. 글이 들어가지 않는 이보다 좁은 틈은 열이 아니라, 같은 세로선이 줄마다 어긋난 것으로 본다


class UnreadablePdf(ValueError):
    pass


def page_count(source):
    """열 수 있는 PDF인지 확인하고 쪽수를 돌려준다."""
    with pdfium_lock:
        try:
            document = pypdfium2.PdfDocument(source)
        except pypdfium2.PdfiumError as err:
            if 'assword' in str(err):
                raise UnreadablePdf('암호가 걸린 PDF예요. 암호를 풀고 다시 올려 주세요.') from None
            raise UnreadablePdf('열 수 없는 PDF예요. 파일이 깨지지 않았는지 확인해 주세요.') from None
        try:
            return len(document)
        finally:
            document.close()


def page_sizes(source):
    """쪽마다 (너비, 높이), 단위는 pt. page_image가 그리는 넓이와 같다."""
    with pdfium_lock:
        document = pypdfium2.PdfDocument(source)
        try:
            return [document.get_page_size(index) for index in range(len(document))]
        finally:
            document.close()


def page_image(source, number):
    """원문 한 쪽을 JPEG로. 긴 쪽을 1800픽셀로 맞춰 아주 큰 도면도 메모리를 넘기지 않게 한다."""
    with pdfium_lock:
        document = pypdfium2.PdfDocument(source)
        try:
            if not 1 <= number <= len(document):
                return None
            page = document[number - 1]
            image = page.render(scale=1800 / max(*page.get_size(), 1)).to_pil().convert('RGB')
        finally:
            document.close()
    return jpeg(image)


def jpeg(image):
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=85)
    return out.getvalue()


def crop_image(source, number, box):
    """원문 한 쪽에서 box(왼쪽 위에서 잰 x0, y0, x1, y1, pt)만 JPEG로. 긴 쪽이 1200픽셀을 넘지 않는다."""
    x0, y0, x1, y1 = box
    scale = min(1200 / max(x1 - x0, y1 - y0), 6)
    with pdfium_lock:
        document = pypdfium2.PdfDocument(source)
        try:
            page = document[number - 1]
            width, height = page.get_size()
            edge = 1 / scale  # 아주 가는 자리도 1픽셀은 되게 한다
            crop = [max(side - edge, 0) for side in (x0, height - y1, width - x1, y0)]
            image = page.render(scale=scale, crop=crop).to_pil().convert('RGB')
        finally:
            document.close()
    return jpeg(image)


def one_line(text):
    """칸 안에서 줄이 바뀐 글을 한 줄로 잇는다. '조립한/다.'처럼 말끝만 넘어간 줄은 띄우지 않는다."""
    lines = [' '.join(line.split()) for line in (text or '').splitlines()]
    result = ''
    for line in filter(None, lines):
        glue = '' if not result or re.match(r'(?:다|니다|요|함|것)(?:[\s.。)]|$)', line) else ' '
        result += glue + line
    return result


def columns_of(table, rows):
    """({세로선의 x: 열 번호}, 열마다의 너비). 글이 든 칸이 사라지지 않는 데까지, 좁은 틈을 두고 어긋난 세로선을 한 열로 묶는다."""
    ends = {}  # 세로선마다, 거기서 시작하며 글이 든 가장 좁은 칸의 오른쪽 끝
    for line, texts in zip(table.rows, rows):
        for cell, text in zip(line.cells, texts):
            if cell and text:
                ends[cell[0]] = min(cell[2], ends.get(cell[0], cell[2]))
    columns, starts, last, end = {}, [], 0, 0
    for x in sorted({cell[0] for cell in table.cells}):
        if not starts or x - last >= NARROW or x > end - 0.5:
            starts.append(x)
            end = math.inf
        columns[x], last, end = len(starts) - 1, x, min(end, ends.get(x, end))
    return columns, [round(right - left) for left, right in zip(starts, [*starts[1:], max(cell[2] for cell in table.cells)])]


def grid_of(table, rows):
    """빈 행을 뺀 줄마다 열 하나에 기호 하나를 적은 칸 자리와, 마지막 줄에 열마다의 너비(pt). 줄마다 글이 있는 칸뿐이면 ''.

    # 글이 있는 칸의 시작, > 왼쪽 칸이 이어진 자리, ^ 윗줄의 칸이 이어진 자리, . 빈칸
    """
    lines, (columns, widths) = table.rows, columns_of(table, rows)
    lefts, tops = list(columns), [min(cell[1] for cell in line.cells if cell) for line in lines]
    marks = [['.'] * len(widths) for _ in lines]
    for at, (line, texts) in enumerate(zip(lines, rows)):
        for cell, text in zip(line.cells, texts):
            if not cell:
                continue
            # 이 칸이 차지한 열과 줄의 끝. 0.5는 선이 조금 어긋난 만큼이다
            right, below = bisect_left(lefts, cell[2] - 0.5), max(bisect_left(tops, cell[3] - 0.5), at + 1)
            start, end = columns[cell[0]], columns[lefts[right]] if right < len(lefts) else len(widths)
            if text:
                marks[at][start:end] = '#' + '>' * (end - start - 1)
            for row in marks[at + 1:below]:
                row[start:end] = '^' * (end - start)
    grid = [''.join(row) for row, texts in zip(marks, rows) if any(texts)]
    return '\n'.join([*grid, ' '.join(map(str, widths))]) if set(''.join(grid)) - {'#'} else ''


def read_page(page, grids=None, places=None):
    """(표 밖의 글 줄 목록, 표 목록). 표는 행마다 칸 목록이고, 칸 위치를 맞춰 볼 수 있게 빈칸도 남긴다. grids에 목록을 주면 표마다 칸 자리(grid_of)를, places에는 (찾은 표, 빈 행까지 든 글)을 넣는다."""
    tables = page.find_tables()
    boxes = [table.bbox for table in tables]

    def outside(item):
        if item.get('object_type') != 'char':
            return True
        x, y = (item['x0'] + item['x1']) / 2, (item['top'] + item['bottom']) / 2
        return not any(left <= x <= right and top <= y <= bottom for left, top, right, bottom in boxes)

    text = (page.filter(outside) if boxes else page).extract_text() or ''
    rows = [[[one_line(cell) for cell in row] for row in table.extract()] for table in tables]
    for table, given in zip(tables, rows) if grids is not None else ():
        if any(map(any, given)):
            if places is not None:
                places.append((table, given))
            try:
                grids.append(grid_of(table, given))
            except Exception:  # 자리를 몰라도 글은 읽는다
                logging.exception('%s쪽 표의 칸 자리를 찾지 못함', page.page_number)
                grids.append('')
    rows = [[row for row in table if any(row)] for table in rows]
    return [line.strip() for line in text.splitlines() if line.strip()], [table for table in rows if table]


def picture_share(page):
    """그림이 쪽에서 차지하는 비율. 도형은 칸 장식에도 쓰여서 10분의 1만 친다(글자를 도형으로 바꾼 쪽은 이것으로 찾는다)."""
    left, top, right, bottom = page.bbox

    def area(x0, y0, x1, y1):
        return max(0, min(x1, right) - max(x0, left)) * max(0, min(y1, bottom) - max(y0, top)) / ((right - left) * (bottom - top))

    share = sum(area(one['x0'], one['top'], one['x1'], one['bottom']) for one in page.images)
    if curves := page.curves:
        share += area(min(one['x0'] for one in curves), min(one['top'] for one in curves),
                      max(one['x1'] for one in curves), max(one['bottom'] for one in curves)) / 10
    return min(share, 1)


def at_edge(page, top):
    """머리글이나 바닥글 자리인가. 틀이 같고 수치만 다른 공정표는 본문도 되풀이되므로 쪽의 위 3분의 1과 아래 10분의 1만 그 자리로 본다."""
    _, first, _, last = page.bbox
    return not (last - first) / 3 < top - first < (last - first) * 0.9


def text_rows(page):
    """{(높이, 숫자를 가린 글, 머리글이나 바닥글 자리인가, 작업 문장인가)}. 머리글과 바닥글은 여러 쪽의 같은 높이에 쪽 번호만 바뀌어 나온다."""
    rows = {}
    for char in page.chars:
        if char['text'].strip():
            top = round(char['top'])
            rows[top] = rows.get(top, '') + char['text']
    return {(top, re.sub(r'\d+', '#', text), at_edge(page, top), bool(SENTENCE.match(text))) for top, text in rows.items()}


def is_work(text):
    """작업을 시키는 문장이나 "1. 커버 분리" 같은 행인가. 주의사항은 아니다. 규칙은 AI 매뉴얼 도우미의 것이다."""
    return work_cell(text) or bool(NUMBERED_STEP.match(text)) and is_plain_operation(text) and not is_caution(text)


def only_cautions(lines):
    """그림에서 새로 읽은 줄이 없거나 주의사항뿐인가."""
    return not lines or bool(work_cell) and len(set().union(*caution_rows(lines))) == len(lines)


def tells_value(name):
    """규격, 토크, 공구, 수량, 자재처럼 작업에 쓰는 값을 적는 칸의 이름인가. 품명과 품번은 문서 머리글에도 적는 제품의 이름이라 뺀다."""
    field = heading_name(name)
    return field not in ('', '부품', '부품번호', '단위') or not field and bare(name) + '명' in MATERIAL_NAMES


def is_name(text):
    """값이 아니라 칸의 이름인가."""
    return named(text) or is_beside(text) or bool(LABEL_ONLY.fullmatch(text))


def named_cells(table, given):
    """표의 줄마다 [(칸, 글, 위쪽 칸의 이름, 바로 왼쪽 칸의 이름)]."""
    names = []  # 위쪽 이름마다 (왼쪽, 오른쪽, 이름). 나중 것이 아래에 있다
    for line, texts in zip(table.rows, given):
        cells = [(cell, text or '') for cell, text in zip(line.cells, texts) if cell]
        above = [next((name for left, right, name in reversed(names) if left <= (cell[0] + cell[2]) / 2 <= right), '') for cell, _ in cells]
        own = [text if text and is_name(text) else '' for _, text in cells]
        yield [(*cell, *near) for cell, *near in zip(cells, above, ['', *own])]
        names += [(cell[0], cell[2], name) for (cell, _), name in zip(cells, own) if name]


def cell_values(table, given):
    """표에서 작업에 쓰는 값이 적힌 (칸, 글)."""
    header = any(DOCUMENT.fullmatch(bare(text)) for texts in given for text in texts if text)
    for cells in named_cells(table, given):
        if any(not text and HOW.search(bare(above)) for _, text, above, _ in cells):
            continue  # 작업 내용 칸이 비었으면 작업은 그림에 있다
        for cell, text, above, beside in cells:
            if text and not is_name(text) and not is_blank(text) and text not in SKIP and (tells_value(above) or not header and tells_value(beside)):
                yield cell, text


def fills_work(boxes, places):
    """글이 있는 그림이 글자로 된 표의 빈 작업 내용 칸에 들었는가. 머리글 표의 로고 칸에는 그런 이름이 없다."""
    empty = [cell for table, given in places for cells in named_cells(table, given)
             for cell, text, above, beside in cells if not text and any(HOW.search(bare(name)) for name in (above, beside))]
    return any(cell[0] <= (box[0] + box[2]) / 2 <= cell[2] and cell[1] <= (box[1] + box[3]) / 2 <= cell[3] for box in boxes for cell in empty)


def table_steps(table, given):
    """AI를 부르지 않고 표의 글만으로 만드는 단계마다 (첫 칸, 내용). 주의사항뿐인 단계는 뺀다."""
    full = [(line, texts) for line, texts in zip(table.rows, given) if any(texts)]
    layout = read_layout({'locator': '1번 표', 'text': '\n'.join(' | '.join(filter(None, texts)) for _, texts in full), 'grid': grid_of(table, given)})
    found = [(block.first, block.parts.detail) for block in layout.blocks if block.parts.detail]
    for one in layout.tables:
        rows = [(numbers[0], ' | '.join(filter(None, full[numbers[0] - 1][1]))) for numbers in one.steps]
        found += [(number, row) for number, row in rows if any(kind == 'work' and not is_caution_heading(name) for name, kind, _ in one.read(row))]
    return [(next(filter(None, full[first - 1][0].cells)), text) for first, text in found if not only_cautions([text])]


def work_rows(lines, places, rows, page):
    """글자로 된 작업 내용마다 (높이, 숫자를 가린 글, 머리글이나 바닥글 자리인가). 주의사항과 제목, 이름은 넣지 않는다.

    작업 문장이 없어도 규격, 토크, 공구 칸에 값이 있거나 표의 글만으로 단계가 되면 작업 내용이다. 틀이 같은 양식은 값만 다르므로 이때는 숫자를 가리지 않는다.
    """
    if not work_cell:
        return {row[:3] for row in rows if row[3]}

    def hidden(text):
        return re.sub(r'\d+', '#', ''.join(text.split()))

    found, warned = set(), set().union(*caution_rows(lines))
    for number, line in enumerate(lines, 1):
        # 제목 없이 적은 "보호 장갑을 착용한다."는 주의사항일 수 있어, 번호가 없으면 글자로 된 작업 내용으로 믿지 않는다
        if number not in warned and is_work(line) and (NUMBERED_STEP.match(line) or not HINTED.search(line)):
            name = hidden(line)
            found.add(next((row[:3] for row in sorted(rows) if name in row[1]), (0, name, False)))
        elif number not in warned and (label := read_label(line)) and tells_value(label[1]) and label[2] and not is_blank(label[2]):
            name = hidden(line)
            top, edge = next(((row[0], row[2]) for row in sorted(rows) if name in row[1]), (0, False))
            found.add((top, line, edge))
    for table, given in places:
        for line, texts in zip(table.rows, given):
            for column, (cell, text) in enumerate(zip(line.cells, texts)):
                # 주의사항 칸의 "장갑을 착용한다."는 작업이 아니다
                if cell and text and is_work(text) and not DOCUMENT.fullmatch(bare(re.split('[:：]', text)[0])) and not any(is_caution_heading(name) for name in (given[0][column], texts[0]) if name):
                    found.add((round(cell[1]), hidden(text), at_edge(page, cell[1])))
        found.update((round(cell[1]), text, at_edge(page, cell[1])) for cell, text in cell_values(table, given))
    if (page.images or page.curves) and all(row[2] for row in found):  # 표의 단계는 그림이 있는데 다른 것으로 정하지 못한 쪽에서만 본다
        found.update((round(cell[1]), text, at_edge(page, cell[1])) for table, given in places for cell, text in table_steps(table, given))
    return found


def typed_work(lines, places, rows, page):
    try:
        return work_rows(lines, places, rows, page)
    except Exception:  # 규칙이 실패해도 꺼낸 글은 남긴다
        logging.exception('%s쪽의 작업 내용을 가려 보지 못함', page.page_number)
        return {row[:3] for row in rows if row[3]}


def mark_scans(pages):
    """쪽마다 body(머리글을 뺀 글자 수), work(글자로 된 작업 내용), scan(그림으로 읽어야 하는가)을 적는다.

    머리글 자리의 글은 그 쪽에만 있고 작업 문장일 때만 본문으로 센다. 표지처럼 긴 머리글이 한 쪽에만 있는 스캔을 놓치지 않으려는 것이다.
    그런 작업 문장이 둘 이상이면 짧더라도 본문이 글자로 있는 쪽이다. 그림 안에 글줄이 보일 때(written)만 읽고, 사진이나 도면이면 원문을 보라고 알린다.
    위쪽에 이름뿐인 표가 있고 아래가 사진인 쪽도 스캔으로 보지만, 읽어서 늦어지는 것이 그림 속 글이 빠지는 것보다 낫다.
    글자가 많은 쪽도 그림 안에 글줄이 셋 넘게 나란하면 읽는다. 주의사항만 글자이고 작업표는 그림일 수 있다. 한두 줄은 표의 칸(그림 속 표나 글자로 된 표의 빈 작업 내용 칸)에 들었고 글자로 된 작업 내용이 없을 때만 읽는다. 선이 없는 한두 줄은 로고나 이름표다.
    작업 문장이 없어도 규격, 토크, 공구 칸에 값이 있는 양식은 글자로 된 작업 내용이 있는 쪽이다(work_rows).
    여러 쪽의 머리글 자리에 되풀이되는 작은 그림은 이름이 적힌 로고라서 세지 않는다.
    above는 그림 속 글이 글자로 된 작업 내용보다 위에 있는가이다. 단계의 차례를 정하는 데 쓴다.
    """
    seen = Counter(row for page in pages for row in page['rows'])
    again = Counter(row for page in pages for row in page['work'])
    logos = Counter(box for page in pages if page['written'] for box in page['written'][2])
    for page in pages:
        page['body'] = sum(len(row[1]) for row in page['rows'] if not row[2] or (row[3] and seen[row] == 1))
        typed = sum(row[3] for row in page['rows'] if seen[row] == 1) > 1
        page['work'] = [row for row in page['work'] if not row[2] or again[row] == 1]
        many, top, boxes, lined = page['written'] or (False, 0, (), False)
        if boxes and page['picture'] < PICTURE and all(box[4] and logos[box] > 1 for box in boxes):
            page['written'] = None
        page['scan'] = (page['picture'] >= PICTURE and (not typed or bool(page['written'])) and page['body'] < SCAN_CHARS * page['picture']
                        or many or lined and bool(page['written']) and not page['work'])
        page['above'] = bool(page['written'] and page['work']) and top < min(row[0] for row in page['work'])


@contextmanager
def drawn_from(source):
    """그림 안을 볼 쪽이 있을 때 문서를 한 번만 열어 돌려주는 함수."""
    opened = []

    def drawing():
        if not opened:
            with pdfium_lock:
                opened.append(pypdfium2.PdfDocument(source))
        return opened[0]

    try:
        yield drawing
    finally:
        with pdfium_lock:
            for document in opened:
                document.close()


def written_picture(document, page):
    """쪽에서 글자층의 글을 뺀 그림에 스캔한 본문이나 표가 있으면 (글줄이 셋 넘게 나란한가, 첫 글줄의 높이, 글이 있는 그림의 자리들, 한두 줄이 표의 칸에 들었는가), 없으면 None. AI를 부르지 않는다.

    그림마다 따로 보고, 종이처럼 바탕이 고른 그림이나 도형이 있으면 사진을 가린 쪽 전체도 본다. 작업표가 여러 그림으로 나뉘어 있을 수 있다.
    사진의 무늬는 한두 줄짜리 글과 닮아서, 사진에서는 셋 넘게 나란한 글줄만 찾는다.
    """
    left, top, right, bottom = page.cropbox
    with pdfium_lock:
        sheet = document[page.page_number - 1]
        try:
            image = sheet.render(scale=text_lines.LONG / max(right - left, bottom - top, 1), grayscale=True).to_pil().convert('L')
        finally:
            sheet.close()
    x, y = image.width / (right - left), image.height / (bottom - top)
    hidden = [(int((char['x0'] - left - 2) * x), int((char['top'] - top - 2) * y), int((char['x1'] - left + 2) * x), int((char['bottom'] - top + 2) * y))
              for char in page.chars]
    long, height = max(right - left, bottom - top), page.bbox[1]
    papers, photos, boxes, tops, many, lined = [], [], [], [], False, False
    for box in sorted({tuple(round(one[name]) for name in ('x0', 'top', 'x1', 'bottom')) for one in page.images}):
        x0, y0, x1, y1 = (int(max(0, at)) for at in ((box[0] - left) * x, (box[1] - top) * y, min((box[2] - left) * x, image.width), min((box[3] - top) * y, image.height)))
        if x1 - x0 < 8 or y1 - y0 < 8:
            continue
        crop = image.crop((x0, y0, x1, y1))
        paper = text_lines.is_paper(crop)
        (papers if paper else photos).append((x0, y0, x1, y1))
        if x1 - x0 < text_lines.LONGEST * text_lines.POINT:  # 글줄이 들어갈 수 없는 그림
            continue
        part = text_lines.find_text(crop, [(a - x0, b - y0, c - x0, d - y0) for a, b, c, d in hidden if a < x1 and c > x0 and b < y1 and d > y0], paper)
        if part:
            many, lined = many or part[0], lined or part[2]
            boxes.append((*box, at_edge(page, box[1])))
            tops.append(height + (y0 / text_lines.LONG + part[1]) * long)
    if many or not papers and not page.curves:
        return (many, min(tops), () if many else tuple(boxes), lined) if tops else None
    found = text_lines.find_text(image, hidden + photos)
    if found:
        tops.append(height + found[1] * long)
        if found[0] or page.curves:  # 도형으로 바꾼 글은 자리를 모른다
            boxes = []
        elif not boxes:
            boxes = [(*(round(at) for at in (x0 / x + left, y0 / y + top, x1 / x + left, y1 / y + top)), at_edge(page, y0 / y + top)) for x0, y0, x1, y1 in papers]
    return (bool(found and found[0]), min(tops), tuple(boxes), lined or bool(found and found[2])) if tops else None


def own_tables(page, other):
    """다른 쪽에 없는 표의 번호들. 쪽마다 되풀이되는 머리글 표는 숫자만 다르다."""
    names = [[re.sub(r'\d+', '#', str(table)) for table in one['tables']] for one in (page, other)]
    return [at for at, name in enumerate(names[0]) if page['tables'][at] and name not in names[1]]


def edges_of(table, rows):
    """열마다의 왼쪽 세로선과 표의 오른쪽 끝. grid_of의 열과 같은 차례다."""
    starts = {}
    for x, column in columns_of(table, rows)[0].items():
        starts.setdefault(column, x)
    return [*starts.values(), table.bbox[2]]


def same_columns(before, after):
    """(before의 세로선마다의 자리, after의 세로선마다의 자리). 한쪽의 선이 모두 다른 쪽에도 있어야 한다(합친 칸이 있는 쪽은 선이 적다). 아니면 None.

    짝수 쪽과 홀수 쪽의 여백이 다르기도 하므로 표의 왼쪽 끝을 맞춰 놓고 본다.
    """
    few, many = sorted((before, after), key=len)
    places = [next((at for at, x in enumerate(many) if abs(x - many[0] - y + few[0]) <= 3), None) for y in few]
    if None in places or places[-1] != len(many) - 1:
        return None
    every = [*range(len(many))]
    return (every, places) if few is after else (places, every)


def join_pages(earlier, later):
    """앞 쪽의 마지막 표가 이 쪽의 첫 표로 이어지면 잇는다. 이 쪽의 마지막 표까지 앞 쪽의 표에 넣었으면 True: 그다음 쪽도 같은 표일 수 있다."""
    mine, others = own_tables(earlier, later), own_tables(later, earlier)
    if not upright or not mine or not others:
        return False
    last, first = mine[-1], others[0]
    (before, _), (after, given) = earlier['places'][last], later['places'][first]
    # 두 표 사이에 다른 글이 없어야 같은 표로 잇는다. 쪽 번호와, 두 쪽의 같은 높이에 되풀이되는 머리글과 바닥글은 세지 않는다.
    near = not any(row not in other['rows'] and not PAGE_NUMBER.fullmatch(row[1])
                   for page, other, start, end in ((earlier, later, before.bbox[3], math.inf), (later, earlier, -math.inf, after.bbox[1]))
                   for row in page['rows'] if start < row[0] < end)
    owner, at, edges = earlier['moved'].get(last) or (earlier, last, None)
    tables = owner['tables'][at], owner['grids'][at], later['tables'][first], later['grids'][first]
    if near and (named := named_again(*tables, [any(row) for row in given])):
        later['tables'][first], later['grids'][first] = named
        return False
    edges, added = edges or edges_of(*earlier['places'][last]), edges_of(after, given)
    found = continuation(*tables, same_columns(edges, added) if near else None)
    if not found:
        return False
    names, joined = found
    one, two = f"PDF {owner['page']}쪽 {at + 1}번 표", f"PDF {later['page']}쪽 {first + 1}번 표"
    names = f"{'·'.join(names)} 칸" if names else '내용'
    if not joined:
        later['table_notes'][first + 1] = f"{two}: {one}에 이어진 표인지 확실하지 않아 따로 읽었습니다. {names}은 두 쪽의 원문을 확인하세요."
        return False
    owner['tables'][at], owner['grids'][at] = joined
    notes = owner['table_notes']
    notes[at + 1] = ' '.join(filter(None, [notes.get(at + 1), f"{one}: {two}에 이어진 {names}을 함께 읽었습니다. 두 쪽의 원문을 확인하세요."]))
    later['moved'][first] = owner, at, max(edges, added, key=len)
    return first == others[-1]


def goes_on(earlier, later):
    try:
        return join_pages(earlier, later)
    except Exception:  # 잇지 못해도 쪽마다 읽은 표는 남긴다
        logging.exception('%s쪽과 %s쪽의 표를 이어 보지 못함', earlier['page'], later['page'])
        return False


def upright_page(page):
    """다음 쪽까지 이어 본 쪽을 마무리한다. 앞 쪽의 표에 넣은 표는 비우고, 이름이 왼쪽에 있는 표는 돌린다."""
    del page['places']
    for at in page.pop('moved'):
        page['tables'][at], page['grids'][at] = [], ''
    if upright:
        for at, (table, grid) in enumerate(zip(page['tables'], page['grids'])):
            if not table:
                continue
            try:
                page['tables'][at], page['grids'][at], _ = upright(table, grid)
            except Exception:
                logging.exception('%s쪽 표의 방향을 살펴보지 못함', page['page'])
    return page


def read_pages(source):
    """쪽마다 {page, lines, tables, grids, picture, rows, work, written}을 차례로 내보낸다."""
    held = []  # 다음 쪽으로 이어질 수 있어 아직 내보내지 않은 쪽들
    with pdfplumber.open(io.BytesIO(source)) as document, drawn_from(source) as drawing:
        for page in document.pages:
            grids, places = [], []
            try:
                lines, tables = read_page(page, grids, places)
                picture, rows = picture_share(page), text_rows(page)
                drawn, work = bool(page.images or page.curves), typed_work(lines, places, rows, page)
            except Exception:  # 한 쪽이 깨져도 나머지는 읽는다. 글을 못 꺼낸 쪽은 그림으로 읽어 보고, 그래도 안 되면 화면에 알린다
                lines, tables, grids, places, picture, rows, drawn, work = [], [], [], [], 1, set(), True, set()
            written = None
            if drawn and rows:  # 글자가 전혀 없는 쪽은 그림 안을 보지 않고 정한다
                try:
                    written = written_picture(drawing(), page)
                    if written and work_cell and fills_work(written[2], places):  # 한 단계뿐이면 그림에는 한 칸의 글만 있다
                        written = (*written[:3], True)
                except Exception:  # 그리지 못하면 전처럼 읽지 않고 원문을 보라고 알린다
                    logging.exception('%s쪽의 그림을 살펴보지 못함', page.page_number)
            current = {'page': page.page_number, 'lines': lines, 'tables': tables, 'grids': grids, 'picture': picture,
                       'rows': rows, 'work': work, 'written': written, 'table_notes': {}, 'places': places, 'moved': {}}
            page.close()
            if held and not goes_on(held[-1], current):
                yield from map(upright_page, held)
                held = []
            held.append(current)
        yield from map(upright_page, held)


def sections(page):
    """database의 sections 모양 {locator, text}. ai 폴더의 근거 찾기도 이 위치 이름을 쓴다. 빈칸이나 병합한 칸이 있는 표에는 칸 자리 grid(grid_of)도 넣는다."""
    name = f"PDF {page['page']}쪽"
    result = [{'locator': name, 'text': '\n'.join(page['lines'])}]
    for number, (table, grid) in enumerate(zip_longest(page['tables'], page.get('grids', ()), fillvalue=''), 1):
        if table:
            section = {'locator': f'{name} {number}번 표', 'text': '\n'.join(' | '.join(filter(None, row)) for row in table)}
            if grid:
                section['grid'] = grid
            if note := page.get('table_notes', {}).get(number):
                section['table_note'] = note
            result.append(section)
    return result
