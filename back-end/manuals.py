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
from values import flat, unlike_source

MAX_BYTES = 50 * 1024 * 1024
router = APIRouter(prefix='/manuals')
wake = threading.Event()
ai_on = threading.Event()  # AI가 켜져 있어 올린 PDF를 정리할 수 있다. 변환하는 쪽(convert_next)이 확인해 적는다
LIST = '''SELECT m.manual_id::text AS id, m.title AS process, m.version_label AS version, m.revision_date::text AS revision_date,
                 m.source_filename AS filename, m.status, coalesce(m.error_message, '') AS error,
                 extract(epoch FROM m.created_at)::float8 AS created, w.mode, m.revision, m.outline, w.sections = '[]' AS unread
          FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id AND w.deleted_at IS NULL'''


def issue_count(outline):
    return sum(issue not in step['holds'] for step in outline for issue in step['issues'])


def summary(row, waiting):
    """화면 목록에 쓰는 모양. waiting은 차례대로 늘어선 (id) 목록."""
    outline = row.pop('outline')
    row['issues'] = issue_count(outline)
    row['steps'] = len(outline)
    row['ahead'] = waiting.index(row['id']) if row['id'] in waiting else 0
    if not row.pop('unread') and row['status'] == 'waiting' and row['mode'] != 'sample' and not ai_on.is_set():
        row['status'] = 'llm_wait'  # 글자는 읽었고, 단계로 나눌 AI를 기다린다
    row['can_make'] = llm.can_make(row['mode'])
    row['auto_delete'] = False  # 관리자가 지울 때까지 남긴다
    return row


def waiting_ids():
    """차례를 기다리는 작업. AI가 켜지기를 기다리는 것은 세지 않는다."""
    left = '' if ai_on.is_set() else "AND (m.status = 'converting' OR w.sections = '[]' OR w.mode = 'sample')"
    return [row['id'] for row in store.many(f'''
        SELECT m.manual_id::text AS id FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
        WHERE w.deleted_at IS NULL AND m.status IN ('converting', 'waiting') {left} ORDER BY m.manual_id''')]


def get_manual(key):
    row = store.one(f'{LIST} WHERE m.manual_id=%s', (key,))
    if not row:
        raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.')
    return row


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


def detail(key):
    row = get_manual(key)
    sections = store.one('SELECT sections FROM wisync_server.manual_work WHERE manual_id=%s', (key,))['sections']
    outline = for_screen(row['outline'], sections)
    return {**summary(row, waiting_ids()), 'sections': sections, 'assets': [], 'outline': outline,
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
        if revision_date > (datetime.date.today() + datetime.timedelta(days=366)).isoformat():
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


# ---- 변환: 한 번에 하나씩 차례대로 ----
def page_names(pages):
    return ', '.join(map(str, pages[:10])) + '쪽' + (f' 외 {len(pages) - 10}쪽' if len(pages) > 10 else '')


def read_source(row):
    return (store.FILES / row['source_path']).read_bytes()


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
    with store.tx() as db:
        db.execute('UPDATE wisync_server.manual_work SET sections=%s WHERE manual_id=%s', (store.as_json(sections), key))
        db.execute('UPDATE wisync.manuals SET error_message=%s WHERE manual_id=%s', (note, key))
    return sections, note


def check_outline(outline, sections):
    """단계마다 원문 근거가 그 위치의 글에 그대로 있어야 한다. 내용 확인에서 원문과 대조하기 때문이다."""
    texts = {section['locator']: flat(section['text']) for section in sections}
    for number, step in enumerate(outline, 1):
        # 주의사항만 있는 단계는 내용이 비어 있다
        if not step['title'].strip() or not step['quote'].strip() or not (step['detail'].strip() or step['caution'].strip()):
            raise llm.broken(f'{number}단계의 title, quote 또는 detail이 비어 있어요.', number)
        if flat(step['quote']) not in texts.get(step['locator'], ''):
            raise llm.broken(f"{number}단계의 quote가 {step['locator']}의 글에 없어요.", number)
        step.update(issues=list(dict.fromkeys(step['issues'])), holds={}, confirmed={})
        if step['locator'].endswith(IMAGE_LOCATOR_SUFFIX) and IMAGE_REVIEW_ISSUE not in step['issues']:
            step['issues'].append(IMAGE_REVIEW_ISSUE)


def convert(key):
    row = store.one('''SELECT m.source_path, coalesce(m.error_message, '') AS error, w.sections, w.mode FROM wisync.manuals m
                       JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id WHERE m.manual_id=%s''', (key,))
    if not row:
        return
    source = read_source(row)
    if row['mode'] == 'sample':
        sections, note = (row['sections'], row['error']) if row['sections'] else read_text(key, source)
        result = llm.sample_outline()
    elif ai_on.is_set():
        sections, note = read_text(key, source, images=True)
        result = llm.outline_of(source, sections, lambda text: None)
    else:
        if not row['sections']:
            read_text(key, source)
        return put_back(key)
    outline = result['steps']
    check_outline(outline, sections)
    store.execute("UPDATE wisync.manuals SET outline=%s, status=%s, error_message=%s WHERE manual_id=%s AND status='converting'",
                  (store.as_json(outline), 'needs_review' if issue_count(outline) or note or result['note'] else 'draft',
                   '\n'.join(filter(None, [note, result['note']])), key))


def put_back(key):
    store.execute("UPDATE wisync.manuals SET status='waiting' WHERE manual_id=%s AND status='converting'", (key,))


def next_waiting(ready=''):
    return store.one(f'''SELECT m.manual_id AS id, w.mode FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                         WHERE w.deleted_at IS NULL AND m.status='waiting' {ready} ORDER BY m.manual_id LIMIT 1''')


def wait_for_ai():
    """AI가 켜졌는지 10초 뒤에 다시 본다. 그사이 새로 올린 것이 있으면 바로 한다."""
    if wake.wait(10):
        wake.clear()
    return True


def convert_next():
    """기다리는 것이 없으면 False."""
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
        message = str(err) if known else '변환하지 못했어요. 다시 올려도 안 되면 서버 담당자에게 알려 주세요.'
        store.execute("UPDATE wisync.manuals SET status='unreadable', error_message=%s WHERE manual_id=%s", (store.clean(message), key))
    return True


def recover():
    """하던 변환이 끊겼으면 실패로 알린다. 변환은 이 서버만 하므로 남은 '변환 중'은 모두 끊긴 것이다."""
    store.execute("""UPDATE wisync.manuals SET status='unreadable', error_message='변환하던 중 서버가 멈췄어요. 다시 올려 주세요.'
                     WHERE status='converting'""")


def start():
    """서버를 켤 때 한 번. 기다리던 작업은 이어서 한다."""
    store.remove_leftovers()
    threading.Thread(target=courses.keep_working, args=(recover, convert_next, wake), daemon=True).start()
    courses.start()
