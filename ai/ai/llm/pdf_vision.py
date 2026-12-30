"""Render PDF pages and read text that is only visible in the page image."""
import io
import re
import threading
from pathlib import Path

from pydantic import BaseModel, Field


PROMPT = Path(__file__).resolve().parents[1] / 'prompts' / 'pdf_image_text.md'
IMAGE_LOCATOR_SUFFIX = ' 이미지 판독'
IMAGE_REVIEW_ISSUE = 'AI 검수: 이미지에서 읽은 문구를 원본과 대조하세요.'
PDFIUM_LOCK = threading.Lock()


class ImageText(BaseModel):
    lines: list[str] = Field(max_length=150)


def page_image(source, number):
    """Render a page as JPEG, with the long side limited to 1800 pixels."""
    import pypdfium2

    with PDFIUM_LOCK, pypdfium2.PdfDocument(source) as document:
        if not 1 <= number <= len(document):
            return None
        page = document[number - 1]
        bitmap = page.render(scale=1800 / max(*page.get_size(), 1))
        image = bitmap.to_pil().convert('RGB')
    with io.BytesIO() as out:
        image.save(out, 'JPEG', quality=85)
        return out.getvalue()


def has_artwork(page, has_text):
    left, top, right, bottom = page.cropbox
    return any(image['x0'] < right and image['x1'] > left and image['top'] < bottom and image['bottom'] > top
               for image in page.images) or bool(page.curves or (not has_text and (page.rects or page.lines)))


def _squeezed(text):
    return ''.join(text.split()).casefold()


def _already_read(line, known):
    """글자층의 한 행에 칸이 모두 있으면 같은 행을 다시 읽은 것이다. 12.5 안의 2.5처럼 값의 일부만 같으면 새 글이다."""
    cells = [cell for cell in (_squeezed(cell).strip(',.;:') for cell in line.split('|')) if cell]
    patterns = [r'(?<![0-9a-z])' + (r'(?<![0-9][.,])' if cell[0].isdigit() else '') + re.escape(cell) + r'(?![0-9a-z]|[.,][0-9])'
                for cell in cells]
    return bool(cells) and any(all(re.search(pattern, row) for pattern in patterns) for row in known)


def read_image_section(client, source, number, known_text):
    result = client.run_image(PROMPT, {'page': number, 'text_layer': known_text[:3000]},
                              page_image(source, number), ImageText)
    known = [_squeezed(line) for line in known_text.splitlines() if line.strip()]
    seen, lines = set(), []
    for line in result.lines:
        line = ' '.join(line.split())
        key = _squeezed(line)
        if key and key not in seen and len(line) <= 1000 and not _already_read(line, known):
            seen.add(key)
            lines.append(line)
    return {'locator': f'PDF {number}쪽{IMAGE_LOCATOR_SUFFIX}', 'text': '\n'.join(lines)}
