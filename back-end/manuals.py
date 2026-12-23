"""매뉴얼: PDF 업로드, 글자 읽기, LLM 담당의 단계 목록 받기, 작업 목록, 삭제, 원문 쪽 그림. 관리자만 쓴다. 화면은 upload.js, home.js."""
import datetime
import json
import logging
import re
import threading
import time
import uuid
from unicodedata import normalize

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

import courses
import llm
import pdf
from auth import admin_user
from store import repo

MAX_BYTES = 50 * 1024 * 1024
router = APIRouter(prefix='/manuals')
wake = threading.Event()
LIST = '''manual_id AS id, process, version, revision_date, filename, status, error, created, mode, revision,
          owner_username AS owner, outline, sections='[]' AS unread'''


def flat(text):
    """띄어쓰기, 칸 구분, N·m 표기 차이를 없앤 글."""
    text = normalize('NFKC', text).casefold()
    text = re.sub(r'(?<=[a-z])\s*[·⋅.*/-]\s*(?=c?m(?![a-z]))', '', text)
    return re.sub(r'[\s|]+', '', text)


def issue_count(outline):
    return sum(issue not in step['holds'] for step in outline for issue in step['issues'])


def summary(row, waiting):
    """화면 목록에 쓰는 모양. waiting은 차례대로 늘어선 (id) 목록."""
    outline = row.pop('outline')
    row['issues'] = issue_count(outline)
    row['steps'] = len(outline)
    row['ahead'] = waiting.index(row['id']) if row['id'] in waiting else 0
    if row.pop('unread') == 0 and row['status'] == 'waiting' and not llm.module:
        row['status'] = 'llm_wait'  # 글자는 읽었고, 단계로 나눌 LLM 담당의 기능을 기다린다
    row['auto_delete'] = False  # 관리자가 지울 때까지 남긴다
    return row


def waiting_ids():
    """차례를 기다리는 작업. LLM 연결을 기다리는 것은 세지 않는다."""
    left = '' if llm.module else "AND (status='converting' OR sections='[]' OR mode='sample')"
    return [row['id'] for row in repo.many(f'''SELECT manual_id AS id FROM manuals
                                               WHERE status IN ('converting','waiting') {left} ORDER BY created, rowid''')]


def get_manual(key):
    row = repo.one(f'SELECT {LIST} FROM manuals WHERE manual_id=?', (key,), ('outline',))
    if not row:
        raise HTTPException(404, '작업을 찾지 못했어요. 이미 지웠을 수 있어요.')
    return row


def detail(key):
    row = get_manual(key)
    outline = row['outline']
    more = repo.one('SELECT sections, assets FROM manuals WHERE manual_id=?', (key,), ('sections', 'assets'))
    return {**summary(row, waiting_ids()), **more, 'outline': outline, 'analysis_available': row['status'] == 'approved'}


@router.get('')
def manuals(admin=Depends(admin_user)):
    waiting = waiting_ids()
    return [summary(row, waiting) for row in
            repo.many(f'SELECT {LIST} FROM manuals ORDER BY created DESC, rowid DESC', keys=('outline',))]


@router.get('/same')
def same(process: str, version: str, admin=Depends(admin_user)):
    waiting = waiting_ids()
    return [summary(row, waiting) for row in
            repo.many(f'SELECT {LIST} FROM manuals WHERE process=? AND version=? ORDER BY created DESC, rowid DESC',
                      (process.strip(), version.strip()), ('outline',))]


def save_upload(source, filename, process, version, revision_date, username, mode='llm'):
    if not source.startswith(b'%PDF-') and b'%PDF-' not in source[:1024]:
        raise HTTPException(400, 'PDF 파일이 아니에요. PDF만 올릴 수 있어요.')
    try:
        pages = pdf.page_count(source)
    except pdf.UnreadablePdf as err:
        raise HTTPException(400, str(err)) from None
    if not 1 <= pages <= pdf.MAX_PAGES:
        raise HTTPException(400, f'{pdf.MAX_PAGES}쪽 이하 PDF만 올릴 수 있어요. 이 파일은 {pages}쪽이에요.')
    key = uuid.uuid4().hex
    with repo.connect(write=True) as db:
        family = process.casefold()
        # 같은 이름·판을 일부러 새로 올리면 묶음 이름만 다르게 해 따로 둔다
        if db.execute('SELECT 1 FROM manuals WHERE family=? AND version=?', (family, version)).fetchone():
            family += '\n' + key
        db.execute('''INSERT INTO manuals(manual_id, family, version, process, filename, source, sections, outline, assets,
                                          status, mode, created, revision_date, owner_username)
                      VALUES (?,?,?,?,?,?,'[]','[]','[]','waiting',?,?,?,?)''',
                   (key, family, version, process, filename, source, mode, time.time(), revision_date, username))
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
        if not hasattr(file, 'read') or not file.size:
            raise HTTPException(400, 'PDF 파일을 골라 주세요.')
        if file.size > MAX_BYTES:
            raise HTTPException(413, '50MB 이하 파일만 올릴 수 있어요.')
        filename = re.split(r'[\\/]', file.filename or '')[-1][:200] or 'manual.pdf'
        source = await file.read()
    return await run_in_threadpool(save_upload, source, filename, process, version, revision_date, admin['username'])


@router.post('/sample')
def add_sample(admin=Depends(admin_user)):
    """예시 자료 넣기. LLM 담당의 기능이 없어도 내용 확인부터 학습까지 해 볼 수 있다."""
    if not llm.sample_ready():
        raise HTTPException(404, '자료 폴더에 예시 자료가 없어요.')
    info = llm.sample_json('info.json')
    return save_upload((llm.SAMPLE / 'manual.pdf').read_bytes(), 'manual.pdf', info['process'], info['version'],
                       info['revision_date'], admin['username'], 'sample')


@router.get('/{key}')
def manual(key: str, admin=Depends(admin_user)):
    return detail(key)


@router.get('/{key}/pages/{number}')
def page(key: str, number: int, admin=Depends(admin_user)):
    row = repo.one('SELECT source FROM manuals WHERE manual_id=?', (key,))
    image = row and pdf.page_image(row['source'], number)
    if not image:
        raise HTTPException(404, '원문 쪽을 찾지 못했어요.')
    return Response(image, media_type='image/jpeg')


@router.delete('/{key}')
def remove(key: str, admin=Depends(admin_user)):
    with repo.connect(write=True) as db:
        if not db.execute('SELECT 1 FROM manuals WHERE manual_id=?', (key,)).fetchone():
            raise HTTPException(404, '이미 지운 작업이에요.')
        if db.execute("SELECT 1 FROM courses WHERE manual_id=? AND status='generating'", (key,)).fetchone():
            raise HTTPException(409, '교육 자료를 만드는 중이에요. 끝난 뒤에 지워 주세요.')
        videos = [row['course_id'] for row in db.execute('SELECT course_id FROM courses WHERE manual_id=?', (key,))]
        db.execute('DELETE FROM results WHERE course_id IN (SELECT course_id FROM courses WHERE manual_id=?)', (key,))
        for table in ('publication_requests', 'courses', 'approved_snapshots', 'review_log', 'manuals'):
            db.execute(f'DELETE FROM {table} WHERE manual_id=?', (key,))
    for name in videos:
        courses.remove_video(name)
    return {'ok': True}


# ---- 변환: 한 번에 하나씩 차례대로 ----
def page_names(pages):
    return ', '.join(map(str, pages[:10])) + '쪽' + (f' 외 {len(pages) - 10}쪽' if len(pages) > 10 else '')


def set_waiting(key):
    repo.execute("UPDATE manuals SET status='waiting' WHERE manual_id=? AND status='converting'", (key,))


def read_text(key, source):
    """쪽마다 글자를 읽어 둔다. 내용 확인에서 원문과 대조할 때도 쓴다."""
    pages = list(pdf.read_pages(source))
    blank = [page['page'] for page in pages if not page['lines'] and not page['tables']]
    if len(blank) == len(pages):
        raise pdf.UnreadablePdf('글자를 읽을 수 없는 스캔본이에요. 텍스트형 PDF로 다시 올려 주세요.')
    sections = [section for page in pages for section in pdf.sections(page)]
    note = f'글자가 없어 읽지 못한 쪽: {page_names(blank)}. 빠진 작업이 있는지 원문에서 확인해 주세요.' if blank else ''
    repo.execute('UPDATE manuals SET sections=?, error=? WHERE manual_id=?',
                 (json.dumps(sections, ensure_ascii=False), note, key))
    return sections, note


def check_outline(outline, sections):
    """단계마다 원문 근거가 그 위치의 글에 그대로 있어야 한다. 내용 확인에서 원문과 대조하기 때문이다."""
    texts = {section['locator']: flat(section['text']) for section in sections}
    for number, step in enumerate(outline, 1):
        if not all(step[name].strip() for name in ('title', 'detail', 'quote')):
            raise llm.LlmError(f'LLM 결과의 형식이 맞지 않아요: {number}단계의 title, detail, quote가 비어 있어요.')
        if flat(step['quote']) not in texts.get(step['locator'], ''):
            raise llm.LlmError(f"LLM 결과의 형식이 맞지 않아요: {number}단계의 원문 근거가 {step['locator']}에 없어요.")
        step.update(issues=list(dict.fromkeys(step['issues'])), holds={}, confirmed={})


def convert(key):
    row = repo.one('SELECT source, sections, error, mode FROM manuals WHERE manual_id=?', (key,), ('sections',))
    if not row:
        return
    sections, note = (row['sections'], row['error']) if row['sections'] else read_text(key, row['source'])
    if row['mode'] == 'sample':
        result = llm.sample_outline()
    elif llm.module:
        result = llm.outline_of(row['source'], sections, lambda text: None)
    else:
        return set_waiting(key)
    outline = result['steps']
    check_outline(outline, sections)
    repo.execute("""UPDATE manuals SET outline=?, status=?, error=? WHERE manual_id=? AND status='converting'""",
                 (json.dumps(outline, ensure_ascii=False), 'needs_review' if issue_count(outline) else 'draft',
                  ' '.join(filter(None, [note, result['note']])), key))


def work():
    # LLM이 연결되지 않았으면 글자를 아직 안 읽은 것과 예시 자료만 꺼낸다
    ready = '' if llm.module else "AND (sections='[]' OR mode='sample')"
    while True:
        row = repo.one(f"SELECT manual_id AS id FROM manuals WHERE status='waiting' {ready} ORDER BY created, rowid LIMIT 1")
        if not row:
            wake.wait()
            wake.clear()
            continue
        key = row['id']
        repo.execute("UPDATE manuals SET status='converting' WHERE manual_id=?", (key,))
        try:
            convert(key)
        except Exception as err:
            known = isinstance(err, (pdf.UnreadablePdf, llm.LlmError))
            if not known:
                logging.exception('변환하지 못했어요.')
            message = str(err) if known else '변환하지 못했어요. 다시 올려도 안 되면 서버 창의 기록을 확인해 주세요.'
            repo.execute("UPDATE manuals SET status='unreadable', error=? WHERE manual_id=?", (message, key))


def start():
    """서버를 켤 때 한 번. 하던 변환이 끊겼으면 실패로 알리고, 기다리던 작업은 이어서 한다."""
    repo.recover_interrupted_jobs()
    threading.Thread(target=work, daemon=True).start()
    courses.start()
