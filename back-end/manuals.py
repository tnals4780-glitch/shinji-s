"""매뉴얼: PDF 업로드, 글자 읽기, LLM 담당의 단계 목록 받기, 작업 목록, 삭제, 원문 쪽 그림. 관리자만 쓴다. 화면은 upload.js, home.js."""
import datetime
import logging
import re
import threading

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

import courses
import llm
import pdf
import store
from ai import rag
from ai.llm.pdf_parts import parts_of
from ai.llm.pdf_vision import IMAGE_LOCATOR_SUFFIX, IMAGE_REVIEW_ISSUE
from auth import Key, admin_user
<<<<<<< HEAD
from values import flat, unlike_source
=======
from values import OPTIONAL, differences, flat, measures, text_of, values
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272

MAX_BYTES = 50 * 1024 * 1024
MAX_IMAGES = 300  # 문서 하나에서 그림으로 읽는 쪽 수. 한 쪽에 11초쯤이라 300쪽이면 55분쯤 걸린다
router = APIRouter(prefix='/manuals')
wake = threading.Event()
<<<<<<< HEAD
ai_on = threading.Event()  # AI가 켜져 있어 올린 PDF를 정리할 수 있다. 변환하는 쪽(convert_next)이 확인해 적는다
=======
ai_off = threading.Event()  # AI가 꺼져 있어 올린 PDF를 정리하지 못하고 기다린다. 변환하는 쪽(convert_next)이 확인해 적는다
progress = {}  # 변환 중인 매뉴얼 번호 → 화면에 보일 진행 상황
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
LIST = '''SELECT m.manual_id::text AS id, m.title AS process, m.version_label AS version, m.revision_date::text AS revision_date,
                 m.source_filename AS filename, m.status, coalesce(m.error_message, '') AS error,
                 extract(epoch FROM m.created_at)::float8 AS created, w.mode, m.revision, m.outline, w.sections = '[]' AS unread
          FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id AND w.deleted_at IS NULL'''


def issue_count(outline):
    return sum(issue not in step['holds'] for step in outline for issue in step['issues'])


# 읽어 보고 맞으면 되는 확인. 목록으로 보고 한꺼번에 확인할 수 있다
READ_ONLY = re.compile(r'^(?:작업 순서가 명확한지|단계 제목을 원문과 대조|단계 제목이 \d+자를 넘어)')

# "60도", "간격 5", "φ6"처럼 단위를 못 읽는 수치와 재는 말. 놓치는 것보다 하나 더 보는 편이 안전하다
MEASURED = re.compile(r'토크(?!\s*(?:렌치|게이지|드라이버))|온도|습도|압력|공압|전압|전류|간격|간극|두께|직경|지름|길이|깊이|높이|무게|하중|속도|주기'
                      r'|\d\s*(?:도|[Tt]\b|%|분(?!류)|시간|초)|[φΦ⌀±]\s*\d')


def together(step, source):
    """한꺼번에 확인해도 되는 문구. 토크 같은 수치가 있거나 원문과 다른 곳이 있는 단계는 하나씩 봐야 해서 뺀다. source는 llm.source_of(sections)."""
    issues = [issue for issue in step['issues'] if READ_ONLY.match(issue) and issue not in step['holds']]
    text = f"{text_of(step)}\n{step['quote']}"
    if not issues or MEASURED.search(text) or any(unit not in OPTIONAL for _, unit in values(text)):
        return []
    return [] if any(value not in step['confirmed'] for value, _ in differences(step, source(step))) else issues


def summary(row, waiting):
    """화면 목록에 쓰는 모양. waiting은 차례대로 늘어선 (id) 목록."""
    outline = row.pop('outline')
    row['issues'] = issue_count(outline)
    row['steps'] = len(outline)
    row['ahead'] = waiting.index(row['id']) if row['id'] in waiting else 0
<<<<<<< HEAD
    if not row.pop('unread') and row['status'] == 'waiting' and row['mode'] != 'sample' and not ai_on.is_set():
        row['status'] = 'llm_wait'  # 글자는 읽었고, 단계로 나눌 AI를 기다린다
=======
    unread = row.pop('unread')
    if row['status'] == 'waiting' and (row['mode'] != 'sample' and ai_off.is_set() if llm.module else not unread):
        row['status'] = 'llm_wait'  # AI가 켜지기를 기다린다. LLM 담당의 기능이 없으면 글자까지 읽어 두고 기다린다
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    row['can_make'] = llm.can_make(row['mode'])
    row['progress'] = progress.get(int(row['id']), '')
    row['auto_delete'] = False  # 관리자가 지울 때까지 남긴다
    return row


def waiting_ids():
<<<<<<< HEAD
    """차례를 기다리는 작업. AI가 켜지기를 기다리는 것은 세지 않는다."""
    left = '' if ai_on.is_set() else "AND (m.status = 'converting' OR w.sections = '[]' OR w.mode = 'sample')"
=======
    """차례를 기다리는 작업. AI를 기다리는 것은 세지 않는다."""
    left = "AND (m.status = 'converting' OR w.sections = '[]' OR w.mode = 'sample')" if not llm.module \
        else "AND (m.status = 'converting' OR w.mode = 'sample')" if ai_off.is_set() else ''
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    return [row['id'] for row in store.many(f'''
        SELECT m.manual_id::text AS id FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
        WHERE w.deleted_at IS NULL AND m.status IN ('converting', 'waiting') {left} ORDER BY m.manual_id''')]


def get_manual(key):
    row = store.one(f'{LIST} WHERE m.manual_id=%s', (key,))
    if not row:
        raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.')
    return row


<<<<<<< HEAD
def source_parts(step, places):
    """원문 근거를 분석할 때와 같은 규칙으로 나눈 제목·내용·주의사항. places는 {원문 위치: 원문}."""
    section = places.get(step['locator']) or {'locator': step['locator'], 'text': step['quote']}
    return parts_of(section, step['quote'], step['caution'])


def divided(outline, places):
    """예전에 정리한 단계는 내용에 제목과 주의사항이 섞여 있다. 저장된 글은 두고, 읽을 때 AI 매뉴얼 도우미와 같은 규칙으로 나눈다."""
    result = []
    for step in outline:
        split, source = rag.divided(step, places.get(step['locator'])), flat(step['quote'] + step['caution'])
        # 원문에 없는 문장은 사람이 내용에 적은 것이라 옮기지 않는다
        result.append(split if all(flat(line) in source for line in split['caution'].splitlines()) else step)
    return result


def for_screen(outline, sections):
    """화면에만 쓰는 값을 더한 단계 목록. 저장하지 않는다.

    source_detail은 원문에서 제목과 주의사항을 뺀 내용이고, 확인할 항목이 있는 단계에만 넣는다.
    shown_title은 고친 내용과 제목의 값이 어긋날 때 교육 화면에 제목 대신 보일 글이다.
    source_differs는 제목(title)과 주의사항(caution) 가운데 저장된 글이 원문과 다른 것이다. 원문에서 다시 가져올 수 있다.
    """
    places = {section['locator']: section for section in sections}
    result = []
    for step in divided(outline, places):
        parts = source_parts(step, places)
        differs = unlike_source(step, parts)
        written = flat(step['detail'] + step['caution'])
        if 'caution' not in differs and any(flat(line) not in written for line in parts.caution.splitlines()):
            differs.append('caution')  # 원문의 주의사항이 빠졌다
        extra = {'source_detail': parts.detail} if step['issues'] else {}
        if (shown := rag.shown_title(step)) != step['title']:
            extra['shown_title'] = shown
        if differs:
            extra['source_differs'] = differs
        result.append({**step, **extra})
    return result
=======
def read_from_image(step, sections):
    """저장된 원문 근거가 그림에서만 읽은 글인지. 같은 쪽의 글자로 읽은 글에도 있으면 글자로 읽은 단계로 본다."""
    page = step['locator'].removesuffix(llm.IMAGE_SUFFIX)
    return page != step['locator'] and not any(
        flat(step['quote']) in flat(section['text']) for section in sections
        if section['locator'].startswith(page) and not section['locator'].endswith(llm.IMAGE_SUFFIX))
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272


def detail(key):
    row = get_manual(key)
    sections = store.one('SELECT sections FROM wisync_server.manual_work WHERE manual_id=%s', (key,))['sections']
<<<<<<< HEAD
    outline = for_screen(row['outline'], sections)
    return {**summary(row, waiting_ids()), 'sections': sections, 'assets': [], 'outline': outline,
=======
    outline, source = llm.divided(row['outline'], sections), llm.source_of(sections)
    return {**summary(row, waiting_ids()), 'sections': sections, 'assets': [],
            'outline': [{**step, 'id': number, 'together': together(step, source), 'from_image': read_from_image(step, sections)} for number, step in enumerate(outline, 1)],  # 화면이 id를 그대로 돌려줘 같은 단계를 알아본다(reviews.py)
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
            'analysis_available': row['status'] == 'approved'}


@router.get('')
def manuals(admin=Depends(admin_user)):
    waiting = waiting_ids()
    return [summary(row, waiting) for row in store.many(f'{LIST} ORDER BY m.manual_id DESC')]


@router.get('/same')
def same(process: str, version: str, admin=Depends(admin_user)):
    waiting = waiting_ids()
    return [summary(row, waiting) for row in
            store.many(f'{LIST} WHERE m.title=%s AND m.version_label=%s ORDER BY m.manual_id DESC',
                       (process.strip(), version.strip()))]


def save_upload(source, filename, process, version, revision_date, owner, mode='llm'):
    if not source.startswith(b'%PDF-') and b'%PDF-' not in source[:1024]:
        raise HTTPException(400, 'PDF 파일이 아니에요. PDF만 올릴 수 있어요.')
    try:
        pages = pdf.page_count(source)
    except pdf.UnreadablePdf as err:
        raise HTTPException(400, str(err)) from None
    if not 1 <= pages <= pdf.MAX_PAGES:
        raise HTTPException(400, f'{pdf.MAX_PAGES}쪽 이하 PDF만 올릴 수 있어요. 이 파일은 {pages}쪽이에요.')
    if store.disk()['percent'] >= store.FULL:
        raise HTTPException(507, f'저장 공간이 {store.FULL}% 넘게 차서 올릴 수 없어요. 서버 담당자에게 저장 공간을 늘려 달라고 해 주세요.')
    path = store.new_path('manuals', '.pdf')
    (store.FILES / path).write_bytes(source)
    try:
        with store.tx() as db:
            key = db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, revision_date, source_path, source_filename)
                                VALUES (%s, %s, %s, %s, %s, %s) RETURNING manual_id''',
                             (owner, process, version, revision_date, path, filename)).fetchone()['manual_id']
            db.execute('INSERT INTO wisync_server.manual_work(manual_id, mode) VALUES (%s, %s)', (key, mode))
    except Exception:
        store.remove_file(path)
        raise
    ai_off.clear()  # 앞에서 확인한 것일 수 있어 다시 확인한 뒤 알린다
    wake.set()
    return detail(key)


@router.post('')
async def upload(request: Request, admin=Depends(admin_user)):
    # 로그인과 크기를 먼저 확인하고 나서 파일을 받는다
    if not request.headers.get('content-length', '').isdigit():
        raise HTTPException(411, '파일 크기를 알 수 없어요. 다시 올려 주세요.')
    if int(request.headers['content-length']) > MAX_BYTES + 100_000:
        raise HTTPException(413, '50MB 이하 파일만 올릴 수 있어요.')
    async with request.form(max_files=1, max_fields=10) as form:
        file = form.get('file')
        process, version = (' '.join(str(form.get(name) or '').split()) for name in ('process', 'version'))
        if not process or not version or len(process) > 120 or len(version) > 40:
            raise HTTPException(400, '매뉴얼 이름(120자 이하)과 판(40자 이하)을 적어 주세요.')
        try:
            revision_date = datetime.date.fromisoformat(str(form.get('revision_date'))).isoformat()
        except ValueError:
            raise HTTPException(400, '개정일을 골라 주세요.') from None
        today = datetime.date.today().isoformat()
        if revision_date > f'{int(today[:4]) + 1}{today[4:]}':  # 1년 뒤 같은 날짜까지. 화면의 upload.js와 같다
            raise HTTPException(400, '개정일이 1년 넘게 남은 날짜예요. 연도를 확인해 주세요.')
        if not hasattr(file, 'read') or not file.size:
            raise HTTPException(400, 'PDF 파일을 골라 주세요.')
        if file.size > MAX_BYTES:
            raise HTTPException(413, '50MB 이하 파일만 올릴 수 있어요.')
        filename = re.split(r'[\\/]', file.filename or '')[-1][:200] or 'manual.pdf'
        source = await file.read()
    return await run_in_threadpool(save_upload, source, filename, process, version, revision_date, admin['id'])


@router.post('/sample')
def add_sample(admin=Depends(admin_user)):
    """예시 자료 넣기. LLM 담당의 기능이 없어도 내용 확인부터 학습까지 해 볼 수 있다."""
    if not llm.sample_ready():
        raise HTTPException(404, '자료 폴더에 예시 자료가 없어요.')
    info = llm.sample_json('info.json')
    return save_upload((llm.SAMPLE / 'manual.pdf').read_bytes(), 'manual.pdf', info['process'], info['version'],
                       info['revision_date'], admin['id'], 'sample')


@router.get('/{key}')
def manual(key: Key, admin=Depends(admin_user)):
    return detail(key)


@router.get('/{key}/pages/{number}')
def page(key: Key, number: int, admin=Depends(admin_user)):
    get_manual(key)
    row = store.one('SELECT source_path FROM wisync.manuals WHERE manual_id=%s', (key,))
    image = (store.FILES / row['source_path']).is_file() and pdf.page_image(read_source(row), number)
    if not image:
        raise HTTPException(404, '원문 쪽을 찾지 못했어요.')
    return Response(image, media_type='image/jpeg')


@router.delete('/{key}')
def remove(key: Key, admin=Depends(admin_user)):
    """목록과 학습에서 빼고 지운 사람과 때를 남긴다. 교육을 했다는 증거인 학습 기록과 그때의 자료는 그대로 둔다."""
    with store.tx() as db:
        row = db.execute('''SELECT 1 FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                            WHERE m.manual_id=%s AND w.deleted_at IS NULL FOR UPDATE''', (key,)).fetchone()
        if not row:
            raise HTTPException(404, '이미 지운 매뉴얼이에요.')
        if courses.is_making(db, key):
            raise HTTPException(409, '교육 자료를 만드는 중이에요. 끝난 뒤에 지워 주세요.')
        db.execute('UPDATE wisync_server.manual_work SET deleted_at=now(), deleted_by=%s WHERE manual_id=%s', (admin['id'], key))
    return {'ok': True}


@router.post('/{key}/retry')
def retry(key: Key, admin=Depends(admin_user)):
    """읽지 못한 매뉴얼을 다시 올리지 않고, 저장해 둔 PDF로 처음부터 다시 정리한다."""
    with store.tx() as db:
        if not db.execute("""UPDATE wisync.manuals m SET status='waiting', error_message=NULL FROM wisync_server.manual_work w
                             WHERE w.manual_id = m.manual_id AND m.manual_id=%s AND m.status='unreadable' AND w.deleted_at IS NULL""", (key,)).rowcount:
            raise HTTPException(409, '다시 시도할 수 있는 상태가 아니에요. 목록을 새로고침해 주세요.')
        db.execute("UPDATE wisync_server.manual_work SET sections='[]' WHERE manual_id=%s", (key,))
    ai_off.clear()
    wake.set()
    return detail(key)


# ---- 변환: 한 번에 하나씩 차례대로 ----
def page_names(pages):
    return ', '.join(map(str, pages[:10])) + '쪽' + (f' 외 {len(pages) - 10}쪽' if len(pages) > 10 else '')


def page_ranges(pages, most=None):
    """이어진 쪽은 묶는다: 1~3, 7쪽. most를 주면 그만큼만 적고 나머지는 수만 적는다."""
    groups = []
    for number in pages:
        if groups and groups[-1][1] == number - 1:
            groups[-1][1] = number
        else:
            groups.append([number, number])
    left = sum(last - first + 1 for first, last in groups[most:]) if most else 0
    return ', '.join(str(first) if first == last else f'{first}~{last}' for first, last in groups[:most]) + '쪽' + (f' 외 {left}쪽' if left else '')


def read_source(row):
    return (store.FILES / row['source_path']).read_bytes()


<<<<<<< HEAD
def read_text(key, source, images=False):
    """쪽마다 글자를 읽어 둔다. 내용 확인에서 원문과 대조할 때도 쓴다. 그림 속 글자는 AI가 켜져 있을 때(images) 읽는다."""
    sections, blank, failed, count = [], [], [], 0
    for page in pdf.read_pages(source):
        count += 1
        found = pdf.sections(page)
        if images and page['artwork']:
            try:
                seen = llm.read_image(source, page['page'], '\n'.join(section['text'] for section in found if section['text']))
            except llm.AiOff:
                raise
            except llm.LlmError as err:
                failed.append((page['page'], err))
            else:
                found += [seen] if seen and seen['text'] else []
        if not any(section['text'] for section in found) and (images or not page['artwork']):
            blank.append(page['page'])
        sections += found
    if len(blank) == count:
        raise failed[0][1] if failed else pdf.UnreadablePdf('PDF에서 읽을 수 있는 글자를 찾지 못했어요. 파일이 바르게 열리는지 확인해 주세요.')
    notes = [f'글자를 읽지 못한 쪽: {page_names(blank)}. 빠진 작업이 있는지 원문에서 확인해 주세요.'] if blank else []
    if failed:
        notes.append(f'그림 속 글자를 읽지 못한 쪽: {page_names([number for number, _ in failed])}. 원문에서 확인해 주세요.')
    sections, note = store.clean(sections), ' '.join(notes)
=======
UNREAD = '그림에서 글자를 읽지 못한 쪽'
MARK = re.compile(r'\[(?:판독불가|병합)\]')  # ai/ai/prompts/pdf_image_text.md가 읽지 못한 칸과 이어진 칸에 적게 하는 표시


def row_key(*rows):
    """같은 행인지 견줄 (글, 숫자, 칸 경계, 줄 경계). 띄어쓰기와 빈칸, 쌍점은 무시한다. 숫자는 따로 견줘 12.5와 2.5를 다른 행으로 본다."""
    rows = [MARK.sub('', row) for row in rows]
    text, cells, seams = '', set(), set()
    for row in rows:
        seams.add(len(text))
        for cell in row.split('|'):
            cells.add(len(text))
            text += re.sub('[:：]', '', flat(cell))
    start, end = len(text) - len(text.lstrip('.,;')), len(text.rstrip('.,;'))
    cells, seams = ({at - start for at in places if start < at < end} for places in (cells, seams))
    return text[start:end], re.findall(r'\d+(?:[.,]\d+)*', ' '.join(rows)), cells - seams, seams


def same_row(one, other):
    """글과 숫자가 같고, 둘 다 칸이 있으면 칸 경계도 같은가. 줄이 바뀐 자리는 칸 경계일 수도 아닐 수도 있어 견주지 않는다."""
    seams = one[3] | other[3]
    return one[:2] == other[:2] and (not one[2] or not other[2] or one[2] - seams == other[2] - seams)


def new_rows(lines, text):
    """그림에서 읽은 줄 가운데 그 쪽에서 이미 꺼낸 글(text)에 없는 것. 두세 줄로 나뉜 글을 한 줄로 이어 읽은 것도 이미 있는 글이다."""
    rows = [row for row in text.splitlines() if row.strip()]
    known = [row_key(*rows[at:at + size]) for size in (1, 2, 3) for at in range(len(rows) - size + 1)]
    result = []
    for line in lines:
        key = row_key(line)
        if key[0] and not any(same_row(key, one) for one in known):
            known.append(key)
            result.append(line)
    return result


def read_images(key, source, pages):
    """스캔 쪽의 글 {쪽 번호: 글}과 알릴 것 목록, 읽지 못한 까닭 {까닭: 쪽 번호들}. 그사이 매뉴얼을 지웠으면 None."""
    found, unread, notes = {}, {}, {'그림에서 새로 읽은 글이 없는 쪽': [], '일부 글자를 알아보지 못한 쪽': [], '한 줄이 너무 길어 뺀 글이 있는 쪽': []}
    for count, page in enumerate(pages, 1):
        number = page['page']
        if count > MAX_IMAGES:  # 성공한 수가 아니라 대상의 차례로 센다
            unread.setdefault(f'그림으로 읽는 것은 문서 하나에 {MAX_IMAGES}쪽까지예요.', []).append(number)
            continue
        if not store.one('SELECT 1 FROM wisync_server.manual_work WHERE manual_id=%s AND deleted_at IS NULL', (key,)):
            return None
        progress[key] = f'스캔한 쪽을 읽는 중 · {min(len(pages), MAX_IMAGES)}쪽 가운데 {count}번째 (원문 {number}쪽)'
        text = '\n'.join(section['text'] for section in pdf.sections(page))
        try:
            lines = [' '.join(line.split()) for line in llm.read_image(source, number, text)]
        except llm.UnreadImage as err:
            unread.setdefault(str(err), []).append(number)
            continue
        kept = [line for line in lines if len(line) <= 1000]  # 이보다 긴 줄은 같은 말을 되풀이한 잘못된 답이다
        if len(kept) < len(lines):
            notes['한 줄이 너무 길어 뺀 글이 있는 쪽'].append(number)
        if any('[판독불가]' in line for line in kept):
            notes['일부 글자를 알아보지 못한 쪽'].append(number)
        if not any(row_key(line)[0] for line in kept):  # 빈 답
            if page['body']:
                notes['그림에서 새로 읽은 글이 없는 쪽'].append(number)
            else:
                unread.setdefault('AI가 글자를 찾지 못했어요. 글자가 없거나 알아보기 어려운 그림이에요.', []).append(number)
        elif rows := new_rows(kept, text):
            found[number] = '\n'.join(rows)
    return found, [f'{name}: {page_ranges(numbers)}. 원문에서 확인해 주세요.' for name, numbers in notes.items() if numbers], unread


def read_text(key, source, images=False):
    """쪽마다 글자를 읽어 둔다. 내용 확인에서 원문과 대조할 때도 쓴다. 스캔 쪽은 images일 때 그림으로 읽는다. 그사이 지웠으면 None."""
    pages = list(pdf.read_pages(source))
    pdf.mark_scans(pages)
    scans = [page for page in pages if page['scan']]
    blank = [page['page'] for page in pages if not page['lines'] and not page['tables']]
    found, notes, unread = {}, [], {}
    if scans and images and llm.can_read_images():
        if not (read := read_images(key, source, scans)):
            return None
        found, notes, unread = read
        # 스캔 쪽뿐인데 하나도 못 읽었으면 머리글만 남는다. 정리할 것이 없으므로 까닭을 알린다
        if unread and not found and len({page['page'] for page in scans} | set(blank)) == len(pages):
            raise pdf.UnreadablePdf(f"스캔한 쪽에서 글자를 읽지 못했어요. {' '.join(unread)} 다시 시도하거나, 더 또렷한 PDF나 텍스트형 PDF로 올려 주세요.")
    elif scans:
        unread = {'스캔한 쪽인데 그림을 읽는 기능을 쓰지 못했어요.': [page['page'] for page in scans]}
    if len(blank) == len(pages) and not found:
        raise pdf.UnreadablePdf('글자를 읽을 수 없는 스캔본이에요. 텍스트형 PDF로 다시 올려 주세요.')
    sections = []
    for page in pages:
        sections += pdf.sections(page)
        if page['page'] in found:
            sections.append({'locator': f"PDF {page['page']}쪽{llm.IMAGE_SUFFIX}", 'text': found[page['page']]})
    sections = store.clean(sections)
    check = '빠진 작업이 있는지 원문에서 확인해 주세요.'
    notes = [f'{UNREAD}: {page_ranges(numbers)}. {reason} {check}' for reason, numbers in unread.items()] + notes
    if empty := [page['page'] for page in pages if page['page'] in blank and not page['scan']]:
        notes.insert(0, f'글자가 없어 읽지 못한 쪽: {page_names(empty)}. {check}')
    if pictures := [page['page'] for page in pages if page['picture'] >= pdf.PICTURE and not page['scan'] and page['page'] not in blank]:
        notes.append(f'그림이 있는 쪽: {page_ranges(pictures, 10)}. 글자가 있는 쪽이라 그림 속 글자는 읽지 않았어요. 그림에만 있는 값이 있는지 원문에서 확인해 주세요.')
    note = '\n'.join(notes)
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    with store.tx() as db:
        db.execute('UPDATE wisync_server.manual_work SET sections=%s WHERE manual_id=%s', (store.as_json(sections), key))
        db.execute('UPDATE wisync.manuals SET error_message=%s WHERE manual_id=%s', (note, key))
    return sections, note


def image_issue(step):
    """그림에서 읽은 단계는 원문과 견줘 봐야 승인된다. 수치가 있으면 어떤 값인지 적는다. 보류한 채로 게시하지 못하게 막는 것은 courses.py다."""
    found = measures(step)
    if not found:
        return llm.vision.IMAGE_REVIEW_ISSUE
    return f"이미지에서 읽은 수치를 원본과 대조하세요: {', '.join(found[:5])}{f' 외 {len(found) - 5}개' if len(found) > 5 else ''}"


def check_outline(outline, sections):
    """단계마다 원문 근거가 그 위치의 글에 그대로 있어야 한다. 내용 확인에서 원문과 대조하기 때문이다."""
    texts = {section['locator']: flat(section['text']) for section in sections}
    for number, step in enumerate(outline, 1):
<<<<<<< HEAD
        # 주의사항만 있는 단계는 내용이 비어 있다
        if not step['title'].strip() or not step['quote'].strip() or not (step['detail'].strip() or step['caution'].strip()):
            raise llm.broken(f'{number}단계의 title, quote 또는 detail이 비어 있어요.', number)
        if flat(step['quote']) not in texts.get(step['locator'], ''):
            raise llm.broken(f"{number}단계의 quote가 {step['locator']}의 글에 없어요.", number)
        step.update(issues=list(dict.fromkeys(step['issues'])), holds={}, confirmed={})
        if step['locator'].endswith(IMAGE_LOCATOR_SUFFIX) and IMAGE_REVIEW_ISSUE not in step['issues']:
            step['issues'].append(IMAGE_REVIEW_ISSUE)
=======
        if not step['title'].strip() or not step['quote'].strip():
            raise llm.broken(f'{number}단계의 title이나 quote가 비어 있어요.', number)
        if not step['detail'].strip() and not step['caution'].strip():  # 주의사항만 있는 단계도 있다
            raise llm.broken(f'{number}단계의 detail과 caution이 모두 비어 있어요.', number)
        if flat(step['quote']) not in texts.get(step['locator'], ''):
            raise llm.broken(f"{number}단계의 quote가 {step['locator']}의 글에 없어요.", number)
        step.update(issues=list(dict.fromkeys(step['issues'])), holds={}, confirmed={})
        if llm.vision and step['locator'].endswith(llm.IMAGE_SUFFIX):
            step['issues'] = [issue for issue in step['issues'] if issue != llm.vision.IMAGE_REVIEW_ISSUE] + [image_issue(step)]
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272


def convert(key):
    row = store.one('''SELECT m.source_path, coalesce(m.error_message, '') AS error, w.sections, w.mode FROM wisync.manuals m
                       JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id WHERE m.manual_id=%s''', (key,))
    if not row:
        return
    source = read_source(row)
<<<<<<< HEAD
=======
    with_ai = bool(llm.module) and row['mode'] != 'sample'
    # AI 없이 읽어 둔 글에는 스캔 쪽이 빠져 있어, AI가 연결되면 다시 읽는다
    read = (row['sections'], row['error']) if row['sections'] and not with_ai else read_text(key, source, with_ai)
    if not read:
        return
    sections, note = read
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    if row['mode'] == 'sample':
        sections, note = (row['sections'], row['error']) if row['sections'] else read_text(key, source)
        result = llm.sample_outline()
<<<<<<< HEAD
    elif ai_on.is_set():
        sections, note = read_text(key, source, images=True)
        result = llm.outline_of(source, sections, lambda text: None)
=======
    elif with_ai:
        progress[key] = '작업 단계를 정리하는 중'
        try:
            result = llm.outline_of(source, sections, lambda text: None)
            if result['note'] and not llm.is_on():  # 값을 견주는 중에 꺼지면 오류 없이 알림만 남는다. 기다렸다가 처음부터 다시 한다
                raise llm.LlmError(str(llm.module.ManualError('model_unavailable')))
        except llm.LlmError as err:  # 읽지 못한 스캔 쪽 때문에 단계가 없을 수 있어 까닭을 함께 알린다
            raise llm.LlmError('\n'.join([str(err), *(line for line in note.split('\n') if line.startswith(UNREAD))])) from err
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    else:
        if not row['sections']:
            read_text(key, source)
        return put_back(key)
    outline = result['steps']
    check_outline(outline, sections)
    store.execute("UPDATE wisync.manuals SET outline=%s, status=%s, error_message=%s WHERE manual_id=%s AND status='converting'",
                  (store.as_json(outline), 'needs_review' if issue_count(outline) or note or result['note'] else 'draft',
                   '\n'.join(filter(None, [note, result['note']])), key))


<<<<<<< HEAD
def put_back(key):
    store.execute("UPDATE wisync.manuals SET status='waiting' WHERE manual_id=%s AND status='converting'", (key,))


=======
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
def next_waiting(ready=''):
    return store.one(f'''SELECT m.manual_id AS id, w.mode FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                         WHERE w.deleted_at IS NULL AND m.status='waiting' {ready} ORDER BY m.manual_id LIMIT 1''')


def wait_for_ai():
<<<<<<< HEAD
    """AI가 켜졌는지 10초 뒤에 다시 본다. 그사이 새로 올린 것이 있으면 바로 한다."""
=======
    """AI가 켜졌는지 10초 뒤에 다시 본다. 그사이 새로 올린 것이 있으면 바로 본다."""
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    if wake.wait(10):
        wake.clear()
    return True


def convert_next():
    """기다리는 것이 없으면 False."""
<<<<<<< HEAD
    row = next_waiting()
    if not row:
        return False
    if row['mode'] != 'sample':
        if llm.is_on():
            ai_on.set()
        else:
            ai_on.clear()
            row = next_waiting("AND (w.sections = '[]' OR w.mode = 'sample')")  # 글자 읽기와 예시 자료는 AI 없이도 한다
            if not row:
                return bool(llm.module) and wait_for_ai()  # 연결 파일이 없으면 서버를 다시 켜야 한다
=======
    # LLM이 연결되지 않았으면 글자를 아직 안 읽은 것과 예시 자료만 꺼낸다
    row = next_waiting('' if llm.module else "AND (w.sections = '[]' OR w.mode = 'sample')")
    if not row:
        return False
    if llm.module and row['mode'] != 'sample':
        if llm.is_on():
            ai_off.clear()
        else:
            ai_off.set()
            row = next_waiting("AND w.mode = 'sample'")  # 예시 자료는 AI 없이도 한다
            if not row:
                return wait_for_ai()
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    key = row['id']
    store.execute("UPDATE wisync.manuals SET status='converting' WHERE manual_id=%s", (key,))
    try:
        convert(key)
    except psycopg.OperationalError:
        raise
    except llm.AiOff:  # 정리하는 중에 AI가 꺼졌다
        ai_on.clear()
        put_back(key)
        return wait_for_ai()
    except Exception as err:
        known = isinstance(err, (pdf.UnreadablePdf, llm.LlmError))
        if not known:
            logging.exception('변환하지 못했어요.')
        if isinstance(err, llm.LlmError) and row['mode'] != 'sample' and not llm.is_on():  # 정리하는 중에 AI가 꺼졌다. 켜지면 처음부터 다시 한다
            store.execute("UPDATE wisync.manuals SET status='waiting', error_message=NULL WHERE manual_id=%s AND status='converting'", (key,))
        else:
            message = str(err) if known else '변환하지 못했어요. 다시 시도해도 안 되면 서버 담당자에게 알려 주세요.'
            store.execute("UPDATE wisync.manuals SET status='unreadable', error_message=%s WHERE manual_id=%s", (store.clean(message), key))
    finally:
        progress.pop(key, None)
    return True


def recover():
    """하던 변환이 끊겼으면 실패로 알린다. 변환은 이 서버만 하므로 남은 '변환 중'은 모두 끊긴 것이다."""
    store.execute("""UPDATE wisync.manuals SET status='unreadable', error_message='변환하던 중 서버가 멈췄어요. 다시 시도해 주세요.'
                     WHERE status='converting'""")


def start():
    """서버를 켤 때 한 번. 기다리던 작업은 이어서 한다."""
    store.remove_leftovers()
    threading.Thread(target=courses.keep_working, args=(recover, convert_next, wake), daemon=True).start()
    courses.start()
