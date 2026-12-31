"""문서 안내(manuals.error_message)를 중요 경고와 일반 안내로 나누고, 관리자가 원문과 대조한 중요 경고를 푼다. 분류 규칙은 여기에만 둔다.

중요 경고는 원문의 작업이나 값이 단계에서 빠졌거나 다른 칸에 들어갔을 수 있는데 단계만 봐서는 알 수 없는 것이다. 남아 있으면 승인하고 게시할 수 없다.
일반 안내(GENERAL)만 적어 두고 나머지는 모두 중요로 본다. 예전 문구나 새로 생긴 문구를 몰라서 조용히 지나치지 않게 한다.
error_message에 남은 줄이 곧 남은 경고다. 푼 경고는 줄을 빼고 확인 기록(review_logs)에 옮긴다.
"""
import hashlib
import json
import logging
import re
from collections import Counter, defaultdict
from functools import lru_cache

import pypdfium2
from fastapi import HTTPException
from PIL import ImageDraw, ImageOps

import pdf
import store

PAGES = r'\d+(?:~\d+)?(?:, \d+(?:~\d+)?)*쪽'  # manuals.py의 page_ranges가 적는 모양
# 쪽 번호와 개수만 바뀔 수 있고, 줄 전체가 똑같아야 일반 안내다
GENERAL = [re.compile(text, re.ASCII) for text in (
    # 사진이 있는 문서마다 뜬다. 작업 내용이 그림뿐인 쪽은 다른 문구로 알리므로 여기에 넣지 않는다
    rf'그림이 있는 쪽: {PAGES}(?: 외 \d+쪽)?\. 글자가 있는 쪽이라 그림 속 글자는 읽지 않았어요\. 그림에만 있는 값이 있는지 원문에서 확인해 주세요\.',
    # 쪽 맨 위의 이름뿐인 글이다. 그 아래에서 빠진 작업은 다른 문구로 알린다
    rf'쪽 제목으로 보고 단계에 넣지 않은 글이 있는 쪽: {PAGES}\. 작업이 적혀 있는지 원문에서 확인해 주세요\.',
    # 단계에 붙일 그림 이야기다. 작업 글과 값은 빠지지 않았다
    r'단계에 넣을 그림을 찾지 못했어요\. 필요한 그림은 "전체 내용 보기·수정"에서 넣어 주세요\.',
    r'\d+단계는 찾은 그림이 \d+개라 앞의 \d+개만 넣었어요\.')]
# 중요 경고의 이름과 까닭. 승인을 막을지는 정하지 않고 화면에 보일 말만 고른다. 위에서부터 처음 맞는 것을 쓴다
KINDS = [(re.compile(found), name, why) for found, name, why in (
    (r'비교를 완료하지 못했|값 비교를 끝내지 못했', '값 비교를 못 함', '원문끼리 값이 서로 다른지 다 보지 못했어요. 규격과 수치를 원문과 직접 비교해 주세요.'),
    (r'AI 검수: ', '원문의 값', '원문에 값이 없거나 서로 달라요. 맞는 값이 단계에 들어 있는지 봐 주세요.'),
    (r'열은 규격이나 공구로 읽지 않았', '읽지 않은 열', '이 열의 값이 단계에 들어가지 않았어요. 필요한 값이면 단계에 넣어 주세요.'),
    (r'글자를 읽지 못한 쪽|작업 내용을 읽지 못한 쪽|AI가 읽지 못했|판독에 실패|새로 읽은 글이 없는 쪽|알아보지 못한 쪽|뺀 글이 있는 쪽', '읽지 못한 글', '읽지 못한 글에 작업이나 주의사항이 있을 수 있어요. 빠진 것은 단계에 넣어 주세요.'),
    (r'방향|\[병합\]|이어지는지|이어진', '값의 자리', '표의 값이 다른 칸이나 다른 단계에 들어갔을 수 있어요. 단계의 순서와 값을 원문 표와 비교해 주세요.'),
    (r'작업으로 보지 않은|목차로 보고|누락|포함되지 않은|연결되지 않은|제외했|작업 단계를 확인할 수 없|글자가 없어 읽지 못한', '빠진 작업', '원문의 작업이나 값이 단계에서 빠졌을 수 있어요. 빠진 것은 단계에 넣어 주세요.'))]
OTHER = '원문 확인', '작업이나 값이 빠졌거나 잘못 들어갔을 수 있어요. 단계와 원문을 비교해 주세요.'
CONFIRMED = '문서 경고 확인'  # 확인 기록의 항목
LISTED = re.compile(rf'[^:]*쪽: ({PAGES})(?: 외 (\d+)쪽)?\.', re.ASCII)
PLACED = re.compile(r'PDF (\d+)쪽', re.ASCII)


def lines_of(error):
    return [line for line in (error or '').split('\n') if line.strip()]


def is_general(line):
    return any(one.fullmatch(line) for one in GENERAL)


def left(error):
    """중요 경고가 남아 있는가."""
    return any(not is_general(line) for line in lines_of(error))


def page_texts(sections):
    texts = {}
    for section in sections:
        if found := PLACED.match(section['locator']):
            texts[int(found[1])] = texts.get(int(found[1]), '') + section['text'].strip()
    return texts


def pages_of(line, texts):
    """경고가 가리키는 쪽들. 쪽을 줄여 적은 예전 경고("외 3쪽")에는 글이 없는 쪽을 모두 더한다. texts는 page_texts(sections)."""
    pages = {int(number) for number in PLACED.findall(line)}
    if found := LISTED.match(line):
        for part in found[1].removesuffix('쪽').split(', '):
            first, _, last = part.partition('~')
            pages.update(range(int(first), min(int(last or first), max(texts, default=0)) + 1))
        if found[2]:
            pages.update(number for number, text in texts.items() if not text)
    return sorted(pages & texts.keys())


# ---- 쪽마다 되풀이되는 머리글 표 묶기 ----
# 머리글 표가 작업처럼 읽히면 쪽마다 같은 경고가 나와 157쪽 문서에서 157개가 된다. 같은 표라고 확인된 것만 한 번에 보게 한다.
# 문서 정보 표인지, 맨 위인지, 글·칸·그림이 같은지 하나라도 확인되지 않으면 묶지 않고 쪽마다 따로 둔다
NOT_WORK = re.compile(r'(PDF (\d+)쪽 1번 표): 작업으로 보지 않은 표입니다\. 작업이 들어 있는지 원문에서 확인하세요\.', re.ASCII)
NUMBERED = re.compile(r'(?:문서|관리)\s*(?:번호|no\.?)|(?:doc(?:ument)?\.?)\s*no\.?', re.I)
ABOUT = re.compile(r'제목|문서\s*명|(?:개정|제정|시행)\s*(?:번호|일자?|차수)?|rev(?:ision)?\.?(?:\s*no\.?)?|작성자?|검토자?|승인자?|결재|배포\s*(?:처|부서)?', re.I)
WORKING = re.compile(r'(?:순서|순번|단계|step|작업\s*(?:내용|방법|순서|명)?|공구|토크|규격|부품\s*명?|품\s*[명번]|수량|점검\s*항목|기준|방법|주의\s*사항)', re.I)
SAID = re.compile(r'(?:다|요|오|것|함)[.。]?$')
PAGE_NAME = r'(?:쪽|페이지|page)(?:\s*(?:번호|수|no\.?))?'
PAGE_CELL = re.compile(rf'(?:(?<=\n)|(?<=\| )|^)({PAGE_NAME}\s*(?:\||[:：])?\s*)(\d+\s*/\s*\d+)(?= \||\n|$)', re.I | re.ASCII)


def is_heading(text):
    """문서번호와 다른 문서 정보가 이름으로 적혀 있고, 작업표의 열 이름이나 문장이 없는 표인가."""
    cells = [cell.strip() for cell in re.split(r'\n|\|', text)]
    names = [re.split('[:：]', cell)[0].strip() for cell in cells]
    return any(map(NUMBERED.fullmatch, names)) and any(map(ABOUT.fullmatch, names)) and not any(map(WORKING.fullmatch, names)) and not any(map(SAID.search, cells))


def unnumbered(text, page, total):
    """(쪽 번호를 뺀 글, 쪽 번호). 이름이 적힌 쪽 번호 칸 하나만, 앞 숫자가 실제 순번이고 뒤 숫자가 전체 쪽수일 때만 뺀다. 표지를 세지 않은 문서는 둘 다 같은 수만큼 어긋난다."""
    found = PAGE_CELL.findall(text)
    if len(found) == 1:
        number, last = map(int, found[0][1].split('/'))
        if number - page == last - total and number > 0:
            return PAGE_CELL.sub(rf'\1#/{last}', text), ''.join(found[0][1].split())
    return text, ''


def top_of(page, letters, value):
    """(첫 표 다음 글이 시작하는 높이, 쪽 번호의 자리). 쪽의 맨 위 글자들이 이 표의 글자(letters)와 똑같지 않으면 None."""
    left, bottom, right, top = page.get_cropbox()
    if page.get_rotation() or abs(right - left - page.get_width()) > 1 or abs(top - bottom - page.get_height()) > 1:
        return None
    text, marks = page.get_textpage(), []
    for at in range(text.count_chars()):
        letter = chr(pypdfium2.raw.FPDFText_GetUnicode(text, at))
        if letter.isprintable() and not letter.isspace():
            x0, y0, x1, y1 = text.get_charbox(at, loose=True)  # 줄 높이. 글자 모양의 높이는 '-'와 '가'가 다르다
            marks.append((letter, x0 - left, top - y1, x1 - left, top - y0, at))  # 왼쪽 위에서 잰 자리
    marks.sort(key=lambda mark: mark[2] + mark[4])
    mine, rest = sorted(marks[:len(letters)], key=lambda mark: mark[5]), marks[len(letters):]
    end = min((mark[2] for mark in rest), default=top - bottom)
    if Counter(mark[0] for mark in mine) != Counter(letters) or rest and max(m[2] + m[4] for m in mine) + 4 > rest[0][2] + rest[0][4]:
        return None
    if not value:
        return end, None
    joined = ''.join(mark[0] for mark in mine)
    if joined.count(value) != 1:
        return None
    number = mine[(at := joined.index(value)):at + len(value)]
    box = min(m[1] for m in number) - 1, min(m[2] for m in number) - 1, max(m[3] for m in number) + 1, max(m[4] for m in number) + 1
    others = [m for m in mine if m not in number]
    return end, box, others


@lru_cache(64)
def same_tops(path, wanted):
    """쪽 위쪽을 그려 쪽 번호 말고는 그림까지 똑같은 쪽끼리 묶는다. wanted는 (쪽, 표의 글자, 쪽 번호)들. 157쪽에 0.3초쯤 걸려 기억해 둔다."""
    groups, scale = defaultdict(list), 2
    with pdf.pdfium_lock:
        document = pypdfium2.PdfDocument((store.FILES / path).read_bytes())
        try:
            tops = {number: found for number, letters, value in wanted if (found := top_of(document[number - 1], letters, value))}
            boxes = [found[1] for found in tops.values() if found[1]]
            hide = boxes and [*map(min, *[box[:2] for box in boxes], boxes[0][:2]), *map(max, *[box[2:] for box in boxes], boxes[0][2:])]
            for number, found in tops.items():
                if hide and any(m[1] < hide[2] and m[3] > hide[0] and m[2] < hide[3] and m[4] > hide[1] for m in found[2]):
                    continue  # 쪽 번호를 가리면 다른 글자도 가려진다
                page = document[number - 1]
                image = page.render(scale=scale, grayscale=True, crop=(0, max(page.get_height() - found[0] + 1, 0), 0, 0)).to_pil().convert('L')
                if hide:
                    ImageDraw.Draw(image).rectangle([side * scale for side in hide], fill=255)
                drawn = ImageOps.invert(image).getbbox()  # 표 아래의 빈 자리는 쪽마다 다를 수 있다
                image = image.crop((0, 0, image.width, drawn[3] if drawn else 0))
                groups[hashlib.sha256(image.tobytes()).digest(), image.size].append(number)
        finally:
            document.close()
    return [numbers for numbers in groups.values() if len(numbers) > 1]


def repeated(manual, lines, sections):
    """같은 머리글 표의 경고끼리 묶은 [{줄 차례: 표 이름}]."""
    tables, total, found = {section['locator']: section for section in sections}, max(page_texts(sections), default=0), defaultdict(dict)
    for at, line in enumerate(lines):
        if (one := NOT_WORK.fullmatch(line)) and (table := tables.get(one[1])) and is_heading(table['text']):
            text, value = unnumbered(table['text'], int(one[2]), total)
            letters = ''.join(letter for letter in table['text'] if letter != '|' and not letter.isspace())
            found[text, table.get('grid', '')][int(one[2])] = at, one[1], letters, value
    found = [pages for pages in found.values() if len(pages) > 1]
    if not found:
        return []
    path, result = store.one('SELECT source_path FROM wisync.manuals WHERE manual_id=%s', (manual,))['source_path'], []
    for pages in found:
        try:
            same = same_tops(path, tuple((number, letters, value) for number, (_, _, letters, value) in pages.items()))
        except Exception:  # 견주지 못하면 묶지 않는다
            logging.exception('되풀이되는 표를 견주지 못함')
            continue
        result += [{pages[number][0]: pages[number][1] for number in numbers} for numbers in same]
    return result


def split(manual, revision, error, sections):
    """화면에 보낼 {important, general}.

    id에는 매뉴얼, 저장 번호, 지금 남은 경고 모두, 그 가운데 몇 번째인지가 들어간다. 그래서 다른 매뉴얼, 다시 분석하기 전(다시 분석하면 저장 번호가
    오른다), 이미 푼 경고, 글이 똑같은 다른 경고의 id와 모두 다르다. 되풀이되는 머리글 표로 묶은 경고에는 표 이름들(tables)과 표의 글(table)이 있다.
    """
    lines, important, texts = lines_of(error), [], page_texts(sections)
    groups = {min(group): group for group in repeated(manual, lines, sections)}
    skip = {at for first, group in groups.items() for at in group if at != first}
    whole = hashlib.sha256(json.dumps([int(manual), revision, lines]).encode()).hexdigest()  # 경고가 수천 개일 수 있어 한 번만 센다
    for at, line in enumerate(lines):
        if is_general(line) or at in skip:
            continue
        group = groups.get(at, {})
        name, why = next(((name, why) for found, name, why in KINDS if found.search(line)), OTHER)
        mark = hashlib.sha256(json.dumps([whole, sorted(group.items()) or at]).encode()).hexdigest()
        one = {'id': mark, 'at': sorted(group) or [at], 'text': line, 'kind': name, 'why': why, 'pages': pages_of(line, texts), 'tables': [], 'table': ''}
        if group:
            one |= {'pages': sorted(int(PLACED.match(table)[1]) for table in group.values()), 'tables': [group[place] for place in sorted(group)],
                    'table': next(section['text'] for section in sections if section['locator'] == group[at])}
        important.append(one)
    return {'important': important, 'general': [line for line in lines if is_general(line)]}


def refuse(error, doing):
    """중요 경고가 남아 있으면 409. doing은 '승인'이나 '게시'."""
    if left(error):
        raise HTTPException(409, f'문서에 확인하지 않은 중요 경고가 있어 {doing}할 수 없어요. 내용 확인 위쪽에서 원문과 비교하고 하나씩 확인해 주세요.')


def confirm(key, form, admin):
    """중요 경고 하나(같은 머리글 표로 묶은 것이면 그 묶음)를 푼다. 경고를 빼는 것과 기록을 남기는 것은 한 묶음이라, 하나라도 실패하면 둘 다 취소된다."""
    reason = store.clean(form.reason).strip()
    if not re.search('[가-힣A-Za-z0-9]', reason):  # 밑줄이나 보이지 않는 글자만 적은 것은 받지 않는다
        raise HTTPException(400, '원문에서 무엇을 확인했는지 적어 주세요.')
    with store.tx() as db:
        row = db.execute('''SELECT m.status, m.revision, m.error_message, w.sections FROM wisync.manuals m
                            JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                            WHERE m.manual_id=%s AND w.deleted_at IS NULL FOR UPDATE OF m''', (key,)).fetchone()
        if not row:
            raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.')
        if row['status'] not in ('draft', 'needs_review', 'approved'):
            raise HTTPException(409, '아직 내용을 확인할 수 있는 상태가 아니에요.')
        now = split(key, row['revision'], row['error_message'], row['sections'])['important']
        one = next((one for one in now if one['id'] == form.id), None)
        if form.revision != row['revision'] or not one or one['text'] != form.text or one['tables'] != form.tables:
            raise HTTPException(409, '그사이 내용이나 경고가 바뀌었어요. 화면을 새로 고친 뒤 다시 확인해 주세요.')
        if missing := set(one['pages']) - set(form.pages):
            raise HTTPException(400, f"아직 보지 않은 쪽이 있어요: {', '.join(map(str, sorted(missing)))}쪽. 원문을 보고 표시해 주세요.")
        if set(form.pages) - set(one['pages']):
            raise HTTPException(409, '이 경고와 상관없는 쪽이 들어 있어요. 화면을 새로 고친 뒤 다시 확인해 주세요.')
        lines = lines_of(row['error_message'])
        rest = [line for at, line in enumerate(lines) if at not in one['at']]
        db.execute('UPDATE wisync.manuals SET error_message=%s WHERE manual_id=%s', ('\n'.join(rest), key))
        seen = f"원문 {', '.join(map(str, one['pages']))}쪽을 봄" if one['pages'] else '원문을 봄'
        if one['tables']:
            seen = f"{len(one['tables'])}쪽에 똑같이 되풀이되는 머리글 표로 함께 확인"
        texts = page_texts(row['sections'])
        # 단계는 그대로라 저장 번호를 올리지 않는다. 승인한 매뉴얼은 만든 자료를 그대로 게시할 수 있다. 승인 전의 기록은 다른 기록처럼 다음 번호로 적는다
        db.cursor().executemany('''INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action, item, old_value, new_value, reason, locator)
                                   VALUES (%s, %s, %s, '확인', %s, %s, %s, %s, %s)''',
                                [(key, row['revision'] + (row['status'] != 'approved'), admin['id'], CONFIRMED, lines[at], seen, reason,
                                  ', '.join(f'PDF {page}쪽' for page in pages_of(lines[at], texts))) for at in one['at']])
