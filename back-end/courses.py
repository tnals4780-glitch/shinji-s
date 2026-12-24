"""교육 자료: LLM 담당이 만든 영상·퀴즈 받기, 미리보기, 자동 점검, 게시, 학습 결과. 화면은 preview.js, publish.js, learn.js."""
import json
import logging
import re
import threading
import time
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import llm
from auth import admin_user, current_user
from store import DATA, repo

VIDEOS = DATA / 'videos'
VIDEOS.mkdir(exist_ok=True)
NUMERIC = re.compile(r'토크|규격|치수|길이|온도|압력|수치|단위|N·m|(?<![a-z])mm(?![a-z])|(?<![a-z])M\d', re.I)  # 화면의 NUMERIC_ITEM과 같다
router = APIRouter()
wake = threading.Event()
progress = {}  # 만드는 중인 자료 id → LLM 담당의 기능이 알려 준 진행 상황
ROW = '''SELECT c.course_id AS id, c.manual_id AS manual, c.revision, c.status, c.error, c.created, c.published,
                m.process, m.version, m.revision_date FROM courses c JOIN manuals m ON m.manual_id=c.manual_id'''


def video_file(key):
    return VIDEOS / f'{key}.mp4'


def remove_video(key):
    try:
        video_file(key).unlink(missing_ok=True)
    except OSError:
        pass  # 누가 보고 있는 파일은 윈도우가 못 지우게 한다. 서버를 다시 켤 때 치운다


def numbered(outline):
    """(넣을 단계, 보류해서 뺄 단계). 단계 번호는 내용 확인 화면과 같은 번호를 쓴다."""
    steps = [{**step, 'no': number} for number, step in enumerate(outline, 1)]
    return [step for step in steps if not step['holds']], [step for step in steps if step['holds']]


# ---- 만들기 ----
@router.post('/manuals/{key}/generate')
def generate(key: str, options: dict | None = Body(None), admin=Depends(admin_user)):
    if options:
        raise HTTPException(501, '작업실 이미지·음성 연결은 아직 만들지 않은 기능이에요.')
    course = uuid.uuid4().hex
    with repo.connect(write=True) as db:
        row = db.execute('SELECT status, revision, mode FROM manuals WHERE manual_id=?', (key,)).fetchone()
        if not row:
            raise HTTPException(404, '작업을 찾지 못했어요. 이미 지웠을 수 있어요.')
        if row['status'] != 'approved':
            raise HTTPException(409, '내용 확인에서 승인한 뒤에 만들 수 있어요.')
        if not llm.module and row['mode'] != 'sample':
            raise HTTPException(409, 'LLM 연결 대기 중이에요. LLM 담당의 기능이 연결되면 영상과 퀴즈를 만들 수 있어요. 내용은 저장했어요.')
        if db.execute("SELECT 1 FROM courses WHERE manual_id=? AND status='generating'", (key,)).fetchone():
            raise HTTPException(409, '이미 만들고 있어요. 끝난 뒤에 다시 해 주세요.')
        db.execute("INSERT INTO courses(course_id, manual_id, revision, status, created) VALUES (?,?,?,'generating',?)",
                   (course, key, row['revision'], time.time()))
    progress[course] = '순서를 기다리는 중'
    wake.set()
    return {'id': course}


def build(course):
    """LLM 담당의 기능(예시 자료면 준비해 둔 것)에서 영상과 퀴즈를 받아 저장한다."""
    row = repo.one('''SELECT m.process, m.version, m.source, m.mode, s.outline FROM courses c
                      JOIN manuals m ON m.manual_id=c.manual_id
                      JOIN approved_snapshots s ON s.manual_id=c.manual_id AND s.revision=c.revision
                      WHERE c.course_id=?''', (course,), ('outline',))
    steps, held = numbered(row['outline'])
    making = VIDEOS / f'making-{course}.mp4'
    try:
        made = llm.content_of({'name': row['process'], 'version': row['version'], 'pdf': row['source']}, steps, making,
                              lambda text: progress.__setitem__(course, str(text)), row['mode'] == 'sample')
        making.replace(video_file(course))
    finally:
        making.unlink(missing_ok=True)
    study = [{'id': step['no'], 'title': step['title'], 'detail': step['detail'], 'locator': step['locator']} for step in steps]
    places = {step['no']: step['locator'] for step in steps}
    ready = {'status': 'ready', 'error': ''}
    body = {'study_steps': study,
            'scenes': [{**one, 'start': scene['start'], 'end': scene['end']} for one, scene in zip(study, made['scenes'])],
            'quiz': [{**one, 'locator': places[one['step']]} for one in made['quiz']],
            'cards': [], 'order': [], 'items': {'video': ready, 'quiz': ready},
            'held': [{'id': step['no'], 'title': step['title']} for step in held], 'video_seconds': made['seconds']}
    repo.execute("UPDATE courses SET status='review', body=?, error='', generated=? WHERE course_id=?",
                 (json.dumps(body, ensure_ascii=False), time.time(), course))
    clean_old(course)


def clean_old(course):
    """새로 만들었으면, 게시한 적 없고 학습 기록도 없는 예전 자료를 치운다."""
    old = repo.many('''SELECT course_id AS id FROM courses c WHERE manual_id=(SELECT manual_id FROM courses WHERE course_id=?)
                       AND course_id<>? AND status IN ('review','failed')
                       AND NOT EXISTS (SELECT 1 FROM results r WHERE r.course_id=c.course_id)''', (course, course))
    for row in old:
        repo.execute('DELETE FROM courses WHERE course_id=?', (row['id'],))
        remove_video(row['id'])


def work():
    while True:
        row = repo.one("SELECT course_id AS id FROM courses WHERE status='generating' ORDER BY created, rowid LIMIT 1")
        if not row:
            wake.wait()
            wake.clear()
            continue
        try:
            build(row['id'])
        except Exception as err:
            known = isinstance(err, llm.LlmError)
            if not known:
                logging.exception('교육 자료를 만들지 못했어요.')
            message = str(err) if known else '교육 자료를 만들지 못했어요. 다시 만들어 주세요.'
            failed = {'status': 'failed', 'error': message}
            repo.execute("UPDATE courses SET status='failed', error=?, body=? WHERE course_id=?",
                         (message, json.dumps({'items': {'video': failed, 'quiz': failed}}, ensure_ascii=False), row['id']))
        progress.pop(row['id'], None)


def start():
    """서버를 켤 때 한 번. 남은 영상 파일을 치우고 만들기를 시작한다."""
    known = {row['id'] for row in repo.many('SELECT course_id AS id FROM courses')}
    for left in VIDEOS.iterdir():
        if left.name.startswith('making-'):
            remove_video(left.stem)
        elif left.suffix == '.mp4' and left.stem not in known:
            remove_video(left.stem)
    threading.Thread(target=work, daemon=True).start()


# ---- 보기 ----
def get_course(key, user):
    """직원은 게시한 자료만 볼 수 있다."""
    row = repo.one(ROW + ' WHERE c.course_id=?', (key,))
    if not row or (user['role'] != 'admin' and row['status'] != 'published'):
        raise HTTPException(404, '자료를 찾지 못했어요. 게시를 내렸거나 지운 자료일 수 있어요.')
    return row


def body_of(key):
    return repo.one('SELECT body FROM courses WHERE course_id=?', (key,), ('body',))['body']


@router.get('/llm')
def llm_state(admin=Depends(admin_user)):
    """LLM 담당의 기능이 연결됐는지, 예시 자료를 넣을 수 있는지."""
    return {'connected': bool(llm.module), 'sample': llm.sample_ready()}


@router.get('/courses')
def courses(user=Depends(current_user)):
    rows = repo.many(ROW + ' ORDER BY c.created DESC, c.rowid DESC')
    if user['role'] != 'admin':
        return [{name: row[name] for name in ('id', 'process', 'version', 'status', 'published')}
                for row in rows if row['status'] == 'published']
    return [{**row, 'progress': progress.get(row['id'], '')} for row in rows]


@router.get('/courses/{key}')
def course(key: str, user=Depends(current_user)):
    row, body = get_course(key, user), body_of(key)
    if user['role'] != 'admin':
        # 정답과 해설은 제출한 뒤에만 준다
        body['quiz'] = [{'prompt': one['prompt'], 'choices': one['choices']} for one in body['quiz']]
        row = {name: row[name] for name in ('id', 'process', 'version', 'status', 'published')}
    return {**row, 'body': body}


@router.get('/courses/{key}/video')
def course_video(key: str, user=Depends(current_user)):
    get_course(key, user)
    if not video_file(key).is_file():
        raise HTTPException(404, '영상 파일이 없어요. 다시 만들어 주세요.')
    return FileResponse(video_file(key), media_type='video/mp4')


# ---- 자동 점검 ----
def run_checks(row):
    body = body_of(row['id'])
    manual = repo.one('SELECT status, revision FROM manuals WHERE manual_id=?', (row['manual'],))
    outline = repo.one('SELECT outline FROM approved_snapshots WHERE manual_id=? AND revision=?',
                       (row['manual'], row['revision']), ('outline',))['outline']
    steps, held = numbered(outline)
    open_issues = sum(issue not in step['holds'] for step in outline for issue in step['issues'])
    numeric = [step for step in held if any(NUMERIC.search(f"{step['title']} {issue}") for issue in step['holds'])]
    items = body.get('items', {})
    made = [items.get(kind, {}).get('status') == 'ready' for kind in ('video', 'quiz')] + [video_file(row['id']).is_file()]
    scenes, questions = body.get('scenes', []), body.get('quiz', [])
    same = [(one['id'], one['title'], one['detail']) for one in scenes] == [(s['no'], s['title'], s['detail']) for s in steps]
    known = {step['no'] for step in steps}
    grounded = bool(questions) and all(one['step'] in known and len(set(one['choices'])) == len(one['choices']) >= 2 for one in questions)
    confirmed = [{'step': step['no'], 'title': step['title'], 'value': value, 'reason': reason}
                 for step in steps for value, reason in step['confirmed'].items()]
    latest = manual['status'] == 'approved' and manual['revision'] == row['revision']
    checks = [
        ('issues', not open_issues, '확인 항목 모두 처리', f'{open_issues}개 남음' if open_issues else ''),
        ('holds', not numeric, '수치 항목 보류 없음', ', '.join(f"{step['no']}단계" for step in numeric)),
        ('revision', latest, '지금 승인한 내용과 같음', '' if latest else '만든 뒤에 내용을 고쳤어요. 승인하고 다시 만들어 주세요.'),
        ('scenes', same, '승인한 단계와 영상 장면이 같음', f'{len(scenes)}장면'),
        ('quiz', grounded, '퀴즈 정답의 원문 근거 있음', f'{len(questions)}문제'),
        ('items', all(made), '영상·퀴즈 모두 만듦', row['error']),
    ]
    if confirmed:
        checks.append(('confirmed', True, f'원문과 다르지만 확정한 값 {len(confirmed)}개', ''))
    checks = [dict(zip(('id', 'ok', 'label', 'detail'), check)) for check in checks]
    return {'passed': all(check['ok'] for check in checks), 'checks': checks, 'confirmed': confirmed,
            'held': body.get('held', []), 'video_seconds': body.get('video_seconds')}


@router.get('/courses/{key}/checks')
def checks(key: str, admin=Depends(admin_user)):
    row = get_course(key, admin)
    if row['status'] == 'generating':
        raise HTTPException(409, '아직 만드는 중이에요.')
    return run_checks(row)


# ---- 게시 ----
@router.post('/courses/{key}/publish')
def publish(key: str, admin=Depends(admin_user)):
    row = get_course(key, admin)
    if row['status'] != 'review':
        raise HTTPException(409, '이미 게시했어요.' if row['status'] == 'published' else '아직 게시할 수 있는 상태가 아니에요.')
    if not run_checks(row)['passed']:
        raise HTTPException(409, '자동 점검에 걸린 항목이 있어요. 미리보기에서 확인해 주세요.')
    with repo.connect(write=True) as db:
        # 점검하는 사이에 내용을 고쳤으면 게시하지 않는다
        done = db.execute('''UPDATE courses SET status='published', published=? WHERE course_id=? AND status='review' AND EXISTS (
                                 SELECT 1 FROM manuals m WHERE m.manual_id=courses.manual_id AND m.status='approved'
                                 AND m.revision=courses.revision)''', (time.time(), key)).rowcount
        if not done:
            raise HTTPException(409, '방금 내용이 바뀌었어요. 화면을 새로 고친 뒤 다시 해 주세요.')
        # 같은 지침서로 만든 예전 자료는 새 자료로 바꾼다. 학습 기록은 남는다
        db.execute("UPDATE courses SET status='replaced' WHERE manual_id=? AND course_id<>? AND status='published'",
                   (row['manual'], key))
    return {'ok': True}


@router.post('/courses/{key}/unpublish')
def unpublish(key: str, admin=Depends(admin_user)):
    get_course(key, admin)
    if not repo.execute("UPDATE courses SET status='review' WHERE course_id=? AND status='published'", (key,)):
        raise HTTPException(409, '게시 중인 자료가 아니에요.')
    return {'ok': True}


# ---- 퀴즈 채점과 학습 결과 ----
class Answers(BaseModel):
    answers: list[int] = Field(max_length=100)


@router.post('/courses/{key}/results/quiz')
def submit(key: str, form: Answers, user=Depends(current_user)):
    if user['role'] == 'admin':
        raise HTTPException(403, '관리자가 푼 점수는 저장하지 않아요.')
    get_course(key, user)
    questions = body_of(key)['quiz']
    if len(form.answers) != len(questions) or any(not 0 <= answer < len(one['choices'])
                                                  for answer, one in zip(form.answers, questions)):
        raise HTTPException(400, '모든 문제에 답해 주세요.')
    details = [{'correct': answer == one['correct'], 'answer': one['choices'][answer], 'expected': one['choices'][one['correct']],
                'explanation': one['explanation'], 'step': one['step'], 'locator': one['locator']}
               for answer, one in zip(form.answers, questions)]
    score = sum(one['correct'] for one in details)
    repo.execute('INSERT INTO results(username, course_id, kind, score, total, details, created) VALUES (?,?,?,?,?,?,?)',
                 (user['username'], key, 'quiz', score, len(details), json.dumps(details, ensure_ascii=False), time.time()))
    return {'score': score, 'total': len(details), 'details': details}


@router.get('/results')
def results(user=Depends(current_user)):
    """관리자는 모두, 직원은 자기 기록만. 최근 것부터."""
    mine = user['role'] != 'admin'
    return repo.many(f'''SELECT r.course_id AS course, r.kind, r.score, r.total, r.created, r.username AS email,
                                coalesce(p.name, '') AS name, m.process, m.version
                         FROM results r JOIN courses c ON c.course_id=r.course_id JOIN manuals m ON m.manual_id=c.manual_id
                         LEFT JOIN members p ON p.username=r.username
                         {'WHERE r.username=?' if mine else ''} ORDER BY r.created DESC, r.result_id DESC''',
                     (user['username'],) if mine else ())
