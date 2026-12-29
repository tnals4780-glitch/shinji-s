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
from auth import Key, admin_user
from values import OPTIONAL, differences, flat, text_of, values

MAX_BYTES = 50 * 1024 * 1024
router = APIRouter(prefix='/manuals')
wake = threading.Event()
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


def together(step):
    """한꺼번에 확인해도 되는 문구. 토크 같은 수치가 있거나 원문과 다른 곳이 있는 단계는 하나씩 봐야 해서 뺀다."""
    issues = [issue for issue in step['issues'] if READ_ONLY.match(issue) and issue not in step['holds']]
    text = f"{text_of(step)}\n{step['quote']}"
    if not issues or MEASURED.search(text) or any(unit not in OPTIONAL for _, unit in values(text)):
        return []
    return [] if any(value not in step['confirmed'] for value, _ in differences(step)) else issues


def summary(row, waiting):
    """화면 목록에 쓰는 모양. waiting은 차례대로 늘어선 (id) 목록."""
    outline = row.pop('outline')
    row['issues'] = issue_count(outline)
    row['steps'] = len(outline)
    row['ahead'] = waiting.index(row['id']) if row['id'] in waiting else 0
    if not row.pop('unread') and row['status'] == 'waiting' and not llm.module:
        row['status'] = 'llm_wait'  # 글자는 읽었고, 단계로 나눌 LLM 담당의 기능을 기다린다
    row['can_make'] = llm.can_make(row['mode'])
    row['auto_delete'] = False  # 관리자가 지울 때까지 남긴다
    return row


def waiting_ids():
    """차례를 기다리는 작업. LLM 연결을 기다리는 것은 세지 않는다."""
    left = '' if llm.module else "AND (m.status = 'converting' OR w.sections = '[]' OR w.mode = 'sample')"
    return [row['id'] for row in store.many(f'''
        SELECT m.manual_id::text AS id FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
        WHERE w.deleted_at IS NULL AND m.status IN ('converting', 'waiting') {left} ORDER BY m.manual_id''')]


def get_manual(key):
    row = store.one(f'{LIST} WHERE m.manual_id=%s', (key,))
    if not row:
        raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.')
    return row


def detail(key):
    row = get_manual(key)
    outline = row['outline']
    sections = store.one('SELECT sections FROM wisync_server.manual_work WHERE manual_id=%s', (key,))['sections']
    return {**summary(row, waiting_ids()), 'sections': sections, 'assets': [],
            'outline': [{**step, 'id': number, 'together': together(step)} for number, step in enumerate(outline, 1)],  # 화면이 id를 그대로 돌려줘 같은 단계를 알아본다(reviews.py)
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
    wake.set()
    return detail(key)


# ---- 변환: 한 번에 하나씩 차례대로 ----
def page_names(pages):
    return ', '.join(map(str, pages[:10])) + '쪽' + (f' 외 {len(pages) - 10}쪽' if len(pages) > 10 else '')


def read_source(row):
    return (store.FILES / row['source_path']).read_bytes()


def read_text(key, source):
    """쪽마다 글자를 읽어 둔다. 내용 확인에서 원문과 대조할 때도 쓴다."""
    pages = list(pdf.read_pages(source))
    blank = [page['page'] for page in pages if not page['lines'] and not page['tables']]
    if len(blank) == len(pages):
        raise pdf.UnreadablePdf('글자를 읽을 수 없는 스캔본이에요. 텍스트형 PDF로 다시 올려 주세요.')
    sections = store.clean([section for page in pages for section in pdf.sections(page)])
    note = f'글자가 없어 읽지 못한 쪽: {page_names(blank)}. 빠진 작업이 있는지 원문에서 확인해 주세요.' if blank else ''
    with store.tx() as db:
        db.execute('UPDATE wisync_server.manual_work SET sections=%s WHERE manual_id=%s', (store.as_json(sections), key))
        db.execute('UPDATE wisync.manuals SET error_message=%s WHERE manual_id=%s', (note, key))
    return sections, note


def check_outline(outline, sections):
    """단계마다 원문 근거가 그 위치의 글에 그대로 있어야 한다. 내용 확인에서 원문과 대조하기 때문이다."""
    texts = {section['locator']: flat(section['text']) for section in sections}
    for number, step in enumerate(outline, 1):
        if not step['title'].strip() or not step['quote'].strip():
            raise llm.broken(f'{number}단계의 title이나 quote가 비어 있어요.', number)
        if not step['detail'].strip() and not step['caution'].strip():  # 주의사항만 있는 단계도 있다
            raise llm.broken(f'{number}단계의 detail과 caution이 모두 비어 있어요.', number)
        if flat(step['quote']) not in texts.get(step['locator'], ''):
            raise llm.broken(f"{number}단계의 quote가 {step['locator']}의 글에 없어요.", number)
        step.update(issues=list(dict.fromkeys(step['issues'])), holds={}, confirmed={})


def convert(key):
    row = store.one('''SELECT m.source_path, coalesce(m.error_message, '') AS error, w.sections, w.mode FROM wisync.manuals m
                       JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id WHERE m.manual_id=%s''', (key,))
    if not row:
        return
    source = read_source(row)
    sections, note = (row['sections'], row['error']) if row['sections'] else read_text(key, source)
    if row['mode'] == 'sample':
        result = llm.sample_outline()
    elif llm.module:
        result = llm.outline_of(source, sections, lambda text: None)
    else:
        store.execute("UPDATE wisync.manuals SET status='waiting' WHERE manual_id=%s AND status='converting'", (key,))
        return
    outline = result['steps']
    check_outline(outline, sections)
    store.execute("UPDATE wisync.manuals SET outline=%s, status=%s, error_message=%s WHERE manual_id=%s AND status='converting'",
                  (store.as_json(outline), 'needs_review' if issue_count(outline) or note or result['note'] else 'draft',
                   '\n'.join(filter(None, [note, result['note']])), key))


def convert_next():
    """기다리는 것이 없으면 False."""
    # LLM이 연결되지 않았으면 글자를 아직 안 읽은 것과 예시 자료만 꺼낸다
    ready = '' if llm.module else "AND (w.sections = '[]' OR w.mode = 'sample')"
    row = store.one(f'''SELECT m.manual_id AS id FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                        WHERE w.deleted_at IS NULL AND m.status='waiting' {ready} ORDER BY m.manual_id LIMIT 1''')
    if not row:
        return False
    key = row['id']
    store.execute("UPDATE wisync.manuals SET status='converting' WHERE manual_id=%s", (key,))
    try:
        convert(key)
    except psycopg.OperationalError:
        raise
    except Exception as err:
        known = isinstance(err, (pdf.UnreadablePdf, llm.LlmError))
        if not known:
            logging.exception('변환하지 못했어요.')
        message = str(err) if known else '변환하지 못했어요. 다시 시도해도 안 되면 서버 담당자에게 알려 주세요.'
        store.execute("UPDATE wisync.manuals SET status='unreadable', error_message=%s WHERE manual_id=%s", (store.clean(message), key))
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
