"""PDF 읽기: 쪽마다 글과 표를 꺼내고, 원문 쪽 그림을 만든다."""
import io
import re

import pdfplumber
import pypdfium2

from ai.llm.pdf_vision import PDFIUM_LOCK, has_artwork, page_image

MAX_PAGES = 500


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


def read_pages(source):
    """쪽마다 {page, lines, tables}를 차례로 내보낸다."""
    with pdfplumber.open(io.BytesIO(source)) as document:
        for page in document.pages:
            try:
                lines, tables = read_page(page)
            except Exception:  # 한 쪽이 깨져도 나머지는 읽는다. 못 읽은 쪽은 화면에 알린다
                lines, tables = [], []
            yield {'page': page.page_number, 'lines': lines, 'tables': tables,
                   'artwork': has_artwork(page, bool(lines or tables))}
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
