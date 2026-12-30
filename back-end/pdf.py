"""PDF 읽기: 쪽마다 글과 표를 꺼내고, 그림으로 읽어야 할 스캔 쪽을 고르고, 원문 쪽 그림을 만든다."""
import io
import logging
import re
<<<<<<< HEAD
=======
import threading
from collections import Counter
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272

import pdfplumber
import pypdfium2

<<<<<<< HEAD
from ai.llm.pdf_vision import PDFIUM_LOCK, has_artwork, page_image

MAX_PAGES = 500
=======
import text_lines

try:
    from ai.llm.pdf_vision import PDFIUM_LOCK as pdfium_lock  # 그림을 읽을 때도 pdfium을 쓰므로 같은 잠금이어야 한다
except ImportError:  # LLM 담당의 그림 읽기가 아직 없다
    pdfium_lock = threading.Lock()  # pdfium은 여러 스레드가 동시에 쓰면 안 된다

MAX_PAGES = 500
# 스캔 쪽을 가르는 기준(제안). 그림이 쪽 전체를 덮을 때 본문 글자가 이보다 적으면 스캔으로 보고, 그림이 작으면 그만큼 낮춘다.
# 표로 된 머리글(90자 안팎)만 글자인 스캔을 고르는 값이다. 작업 문장이 둘 이상 글자로 있는 쪽은 그림 안에 글줄이 있을 때만 고른다(mark_scans).
# 근거는 합성 쪽뿐이라 실제 매뉴얼로 맞춰 봐야 한다. 잘못 고르면 한 쪽에 11초쯤 더 걸리고, 놓치면 읽지 않은 그림으로 알린다
SCAN_CHARS = 225
# 번호로 시작하거나 문장으로 끝나는 줄. 머리글에는 이런 글이 드물다
SENTENCE = re.compile(r'\(?\d{1,2}[.)](?!\d)|[①-⑳Ⅰ-Ⅻ]|.*(?:[.!?]|다|시오|세요|할것|금지)$')
PICTURE = 0.03  # 쪽 넓이의 3%가 안 되는 로고와 도장은 그림으로 세지 않는다. ai/ai/llm/pdf_retrieval.py와 같다
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272


class UnreadablePdf(ValueError):
    pass


def page_count(source):
    """열 수 있는 PDF인지 확인하고 쪽수를 돌려준다."""
    with PDFIUM_LOCK:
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


def one_line(text):
    """칸 안에서 줄이 바뀐 글을 한 줄로 잇는다. '조립한/다.'처럼 말끝만 넘어간 줄은 띄우지 않는다."""
    lines = [' '.join(line.split()) for line in (text or '').splitlines()]
    result = ''
    for line in filter(None, lines):
        glue = '' if not result or re.match(r'(?:다|니다|요|함|것)(?:[\s.。)]|$)', line) else ' '
        result += glue + line
    return result


def joined_down(table):
    """행마다, 윗행에서 세로로 이어진 열 번호. 1부터 센다. 옆으로 병합된 자리는 넣지 않는다."""
    lefts = sorted({cell[0] for cell in table.cells})
    for row in table.rows:
        reach, columns = 0, []
        for column, (left, cell) in enumerate(zip(lefts, row.cells), 1):
            if cell:
                reach = cell[2]
            elif left >= reach - 1:
                columns.append(column)
        yield columns


def read_page(page):
    """(표 밖의 글 줄 목록, 표 목록). 표는 (칸 목록, 윗행에서 이어진 열)의 행 목록이고, 칸 위치를 맞춰 볼 수 있게 빈칸도 남긴다."""
    tables = page.find_tables()
    boxes = [table.bbox for table in tables]

    def outside(item):
        if item.get('object_type') != 'char':
            return True
        x, y = (item['x0'] + item['x1']) / 2, (item['top'] + item['bottom']) / 2
        return not any(left <= x <= right and top <= y <= bottom for left, top, right, bottom in boxes)

    text = (page.filter(outside) if boxes else page).extract_text() or ''
    # 빈칸('')과 병합 등으로 별도 칸이 없는 자리(None)를 구분한다.
    rows = [[([one_line(cell) if cell is not None else None for cell in row], down)
             for row, down in zip(table.extract(), joined_down(table))] for table in tables]
    rows = [[row for row in table if any(row[0])] for table in rows]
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


def text_rows(page):
    """{(높이, 숫자를 가린 글, 머리글이나 바닥글 자리인가, 작업 문장인가)}. 머리글과 바닥글은 여러 쪽의 같은 높이에 쪽 번호만 바뀌어 나온다."""
    rows = {}
    for char in page.chars:
        if char['text'].strip():
            top = round(char['top'])
            rows[top] = rows.get(top, '') + char['text']
    # 틀이 같고 수치만 다른 공정표는 본문도 되풀이된다. 그래서 쪽의 위 3분의 1과 아래 10분의 1만 머리글과 바닥글 자리로 본다
    _, first, _, last = page.bbox
    height = last - first
    return {(top, re.sub(r'\d+', '#', text), not height / 3 < top - first < height * 0.9, bool(SENTENCE.match(text))) for top, text in rows.items()}


def mark_scans(pages):
    """쪽마다 body(머리글을 뺀 글자 수)와 scan(그림으로 읽어야 하는가)을 적는다.

    머리글 자리의 글은 그 쪽에만 있고 작업 문장일 때만 본문으로 센다. 표지처럼 긴 머리글이 한 쪽에만 있는 스캔을 놓치지 않으려는 것이다.
    그런 작업 문장이 둘 이상이면 짧더라도 본문이 글자로 있는 쪽이다. 그림 안에 글줄이 보일 때(written)만 읽고, 사진이나 도면이면 원문을 보라고 알린다.
    위쪽에 이름뿐인 표가 있고 아래가 사진인 쪽도 스캔으로 보지만, 읽어서 늦어지는 것이 그림 속 글이 빠지는 것보다 낫다.
    """
    seen = Counter(row for page in pages for row in page['rows'])
    for page in pages:
        page['body'] = sum(len(row[1]) for row in page['rows'] if not row[2] or (row[3] and seen[row] == 1))
        typed = sum(row[3] for row in page['rows'] if seen[row] == 1) > 1
        page['scan'] = page['picture'] >= PICTURE and (not typed or page['written']) and page['body'] < SCAN_CHARS * page['picture']


def written_picture(source, page):
    """쪽에서 글자층의 글을 뺀 그림에 스캔한 본문이나 표가 있는가. AI를 부르지 않는다."""
    left, top, right, bottom = page.cropbox
    with pdfium_lock:
        document = pypdfium2.PdfDocument(source)
        try:
            image = document[page.page_number - 1].render(scale=text_lines.LONG / max(right - left, bottom - top, 1), grayscale=True).to_pil().convert('L')
        finally:
            document.close()
    x, y = image.width / (right - left), image.height / (bottom - top)
    hidden = [(int((char['x0'] - left - 2) * x), int((char['top'] - top - 2) * y), int((char['x1'] - left + 2) * x), int((char['bottom'] - top + 2) * y))
              for char in page.chars]
    return text_lines.has_text(image, hidden)


def read_pages(source):
    """쪽마다 {page, lines, tables, picture, rows, written}을 차례로 내보낸다."""
    with pdfplumber.open(io.BytesIO(source)) as document:
        for page in document.pages:
            try:
                lines, tables = read_page(page)
<<<<<<< HEAD
            except Exception:  # 한 쪽이 깨져도 나머지는 읽는다. 못 읽은 쪽은 화면에 알린다
                lines, tables = [], []
            yield {'page': page.page_number, 'lines': lines, 'tables': tables,
                   'artwork': has_artwork(page, bool(lines or tables))}
=======
                picture, rows = picture_share(page), text_rows(page)
            except Exception:  # 한 쪽이 깨져도 나머지는 읽는다. 글을 못 꺼낸 쪽은 그림으로 읽어 보고, 그래도 안 되면 화면에 알린다
                lines, tables, picture, rows = [], [], 1, set()
            # 작업 문장이 둘 이상이고 본문은 짧은 쪽만 그림 안을 본다. 다른 쪽은 mark_scans가 이 값을 쓰지 않는다
            written = False
            if picture >= PICTURE and sum(row[3] for row in rows) > 1 and sum(len(row[1]) for row in rows if not row[2]) < SCAN_CHARS * picture:
                try:
                    written = written_picture(source, page)
                except Exception:  # 그리지 못하면 전처럼 읽지 않고 원문을 보라고 알린다
                    logging.exception('%s쪽의 그림을 살펴보지 못함', page.page_number)
            yield {'page': page.page_number, 'lines': lines, 'tables': tables, 'picture': picture, 'rows': rows, 'written': written}
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
            page.close()


def sections(page):
    """database의 sections 모양 {locator, text}. ai 폴더의 근거 찾기도 이 위치 이름을 쓴다."""
    name = f"PDF {page['page']}쪽"
    result = [{'locator': name, 'text': '\n'.join(page['lines'])}]
    for number, table in enumerate(page['tables'], 1):
        section = {'locator': f'{name} {number}번 표',
                   'text': '\n'.join(' | '.join(cell or '' for cell in row) for row, _ in table)}
        # 표 원문에는 열 구분만 남기고, 검수에서 제외할 위치를 1부터 센다. 세로로 이어진 칸은 머리글을 찾을 때도 쓴다.
        merged = [[line, column] for line, (row, _) in enumerate(table, 1)
                  for column, cell in enumerate(row, 1) if cell is None]
        down = [[line, column] for line, (_, columns) in enumerate(table, 1) for column in columns]
        if merged:
            section['merged_cells'] = merged
        if down:
            section['merged_down'] = down
        result.append(section)
    return result
