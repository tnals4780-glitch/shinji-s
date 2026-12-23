"""PDF 읽기: 쪽마다 글과 표를 꺼내고, 원문 쪽 그림을 만든다."""
import io
import re
import threading

import pdfplumber
import pypdfium2

MAX_PAGES = 500
pdfium_lock = threading.Lock()  # pdfium은 여러 스레드가 동시에 쓰면 안 된다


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
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=85)
    return out.getvalue()


def one_line(text):
    """칸 안에서 줄이 바뀐 글을 한 줄로 잇는다. '조립한/다.'처럼 말끝만 넘어간 줄은 띄우지 않는다."""
    lines = [' '.join(line.split()) for line in (text or '').splitlines()]
    result = ''
    for line in filter(None, lines):
        glue = '' if not result or re.match(r'(?:다|니다|요|함|것)(?:[\s.。)]|$)', line) else ' '
        result += glue + line
    return result


def read_page(page):
    """(표 밖의 글 줄 목록, 표 목록). 표는 행마다 칸 목록이고, 칸 위치를 맞춰 볼 수 있게 빈칸도 남긴다."""
    tables = page.find_tables()
    boxes = [table.bbox for table in tables]

    def outside(item):
        if item.get('object_type') != 'char':
            return True
        x, y = (item['x0'] + item['x1']) / 2, (item['top'] + item['bottom']) / 2
        return not any(left <= x <= right and top <= y <= bottom for left, top, right, bottom in boxes)

    text = (page.filter(outside) if boxes else page).extract_text() or ''
    rows = [[[one_line(cell) for cell in row] for row in table.extract()] for table in tables]
    rows = [[row for row in table if any(row)] for table in rows]
    return [line.strip() for line in text.splitlines() if line.strip()], [table for table in rows if table]


def read_pages(source):
    """쪽마다 {page, lines, tables}를 차례로 내보낸다."""
    with pdfplumber.open(io.BytesIO(source)) as document:
        for page in document.pages:
            try:
                lines, tables = read_page(page)
            except Exception:  # 한 쪽이 깨져도 나머지는 읽는다. 못 읽은 쪽은 화면에 알린다
                lines, tables = [], []
            yield {'page': page.page_number, 'lines': lines, 'tables': tables}
            page.close()


def sections(page):
    """database의 sections 모양 {locator, text}. ai 폴더의 근거 찾기도 이 위치 이름을 쓴다."""
    name = f"PDF {page['page']}쪽"
    result = [{'locator': name, 'text': '\n'.join(page['lines'])}]
    for number, table in enumerate(page['tables'], 1):
        result.append({'locator': f'{name} {number}번 표',
                       'text': '\n'.join(' | '.join(filter(None, row)) for row in table)})
    return result
