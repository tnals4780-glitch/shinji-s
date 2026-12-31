"""교육 자료: LLM 담당이 만든 영상·퀴즈 받기, 미리보기, 자동 점검, 게시, 학습 결과. 화면은 preview.js, publish.js, learn.js."""
import logging
import re
import struct
import threading
import time
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

import llm
import questions
import store
from auth import Key, admin_user, current_user
from values import measures, doubled_answers, prompt_words, written_answers, wrong_answers

NUMERIC = re.compile(r'토크|규격|치수|길이|온도|압력|수치|단위|N·m|(?<![a-z])mm(?![a-z])|(?<![a-z])M\d', re.I)  # 화면의 NUMERIC_ITEM과 같다
router = APIRouter()
wake = threading.Event()
progress = {}  # 만드는 중인 자료 id → LLM 담당의 기능이 알려 준 진행 상황
ROW = '''SELECT g.generation_id::text AS id, g.manual_id::text AS manual, g.manual_revision AS revision, coalesce(g.error_message, '') AS error,
                CASE WHEN g.status IN ('waiting', 'generating') THEN 'generating' WHEN g.status = 'failed' THEN 'failed'
                     WHEN g.published_at IS NOT NULL THEN 'published' WHEN w.replaced THEN 'replaced' ELSE 'review' END AS status,
                extract(epoch FROM g.created_at)::float8 AS created, extract(epoch FROM g.published_at)::float8 AS published,
                m.title AS process, m.version_label AS version, m.revision_date::text AS revision_date, w.note,
                w.source_generation_id::text AS source,
                (SELECT v.duration_seconds::float8 FROM wisync.contents c JOIN wisync.content_videos v ON v.content_id = c.content_id
                 WHERE c.generation_id = g.generation_id LIMIT 1) AS seconds
         FROM wisync.generations g JOIN wisync_server.generation_work w ON w.generation_id = g.generation_id
         JOIN wisync.manuals m ON m.manual_id = g.manual_id
         JOIN wisync_server.manual_work k ON k.manual_id = m.manual_id AND k.deleted_at IS NULL'''


def is_making(db, manual):
    return db.execute("SELECT 1 FROM wisync.generations WHERE manual_id=%s AND status IN ('waiting', 'generating')",
                      (manual,)).fetchone() is not None


PART_SIZE = 60


def video_parts(db, key):
    # 단일 영상에는 하위 행이 없다. 구 자료도 같은 방식으로 읽는다.
    return db.execute('''SELECT coalesce(p.part_no, 1) AS number, coalesce(p.file_path, v.file_path) AS path,
                                coalesce(p.start_seconds, 0)::float8 AS start,
                                coalesce(p.duration_seconds, v.duration_seconds)::float8 AS duration,
                                v.duration_seconds::float8 AS total, v.file_path AS first_path
                         FROM wisync.content_videos v JOIN wisync.contents c USING (content_id)
                         LEFT JOIN wisync.video_parts p USING (content_id)
                         WHERE c.generation_id=%s ORDER BY p.part_no''', (key,)).fetchall()


def numbered(outline):
    """(넣을 단계, 보류해서 뺄 단계). 단계 번호는 내용 확인 화면과 같은 번호를 쓴다."""
    steps = [{**step, 'no': number} for number, step in enumerate(outline, 1)]
    return [step for step in steps if not step['holds']], [step for step in steps if step['holds']]


# ---- 만들기 ----
@router.post('/manuals/{key}/generate')
def generate(key: Key, options: dict | None = Body(None), admin=Depends(admin_user)):
    if options:
        raise HTTPException(501, '작업실 이미지·음성 연결은 아직 쓸 수 없는 기능이에요.')
    with store.tx() as db:
        row = db.execute('''SELECT m.status, m.revision, w.mode FROM wisync.manuals m JOIN wisync_server.manual_work w
                            ON w.manual_id = m.manual_id WHERE m.manual_id=%s AND w.deleted_at IS NULL FOR UPDATE''', (key,)).fetchone()
        if not row:
            raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.')
        if row['status'] != 'approved':
            raise HTTPException(409, '내용 확인에서 승인한 뒤에 만들 수 있어요.')
        if not llm.can_make(row['mode']):
            raise HTTPException(409, '영상과 퀴즈를 만드는 AI는 아직 연결되지 않았어요. 연결되면 만들 수 있어요. 내용은 저장했어요.')
        if is_making(db, key):
            raise HTTPException(409, '이미 만들고 있어요. 끝난 뒤에 다시 해 주세요.')
        course = db.execute('INSERT INTO wisync.generations(manual_id, manual_revision) VALUES (%s, %s) RETURNING generation_id',
                            (key, row['revision'])).fetchone()['generation_id']
        db.execute('INSERT INTO wisync_server.generation_work(generation_id) VALUES (%s)', (course,))
    progress[course] = '순서를 기다리는 중'
    wake.set()
    return {'id': str(course)}


def for_lesson(steps):
    return [{**step, 'title': llm.lesson_title(step)} for step in steps]


def approved_steps(course):
    outline = store.one('''SELECT s.outline FROM wisync.generations g JOIN wisync.approved_outlines s
                           ON s.manual_id = g.manual_id AND s.revision = g.manual_revision
                           WHERE g.generation_id=%s''', (course,))['outline']
    return numbered(outline)


def build(course):
    """LLM 담당의 기능(예시 자료면 준비해 둔 것)에서 영상과 퀴즈를 받아 저장한다."""
    row = store.one('''SELECT m.manual_id, m.title, m.version_label, m.source_path, w.mode, g.manual_revision AS revision,
                              k.source_generation_id AS source FROM wisync.generations g
                       JOIN wisync.manuals m ON m.manual_id = g.manual_id
                       JOIN wisync_server.generation_work k ON k.generation_id = g.generation_id
                       JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id WHERE g.generation_id=%s''', (course,))
    steps = for_lesson(approved_steps(course)[0])
    # 관리자가 저장한 작업자 자리(이 판). 설비 설정이 있는 매뉴얼의 함체 장면만 쓴다(014)
    stands = {one['step']: (one['x'], one['y']) for one in store.many(
        '''SELECT step_no AS step, stand_x::float8 AS x, stand_y::float8 AS y FROM wisync.scene_stands
           WHERE manual_id=%s AND revision=%s''', (row['manual_id'], row['revision']))}
    origin = source_quiz(row['source']) if row['source'] else None
    if row['source'] and origin is None:
        raise llm.LlmError('퀴즈를 옮겨 올 원래 자료를 찾지 못했어요. 원래 자료가 지워졌을 수 있어요. 새로 만들어 주세요.')
    count = max(1, (len(steps) + PART_SIZE - 1) // PART_SIZE)
    pdf = (store.FILES / row['source_path']).read_bytes()
    groups = None
    if row['mode'] != 'sample':
        from ai.process_preview import prepare
        groups = prepare(pdf, steps)
        count = len(groups)
    paths = [store.new_path('videos', '.mp4') for _ in range(count)]
    path = paths[0]
    making = (store.FILES / path).with_name(f'making-{course}.mp4')
    pending = [making] + [making.with_name(f'making-{course}-{n}.mp4') for n in range(2, count + 1)]
    try:
        # 이 매뉴얼로 전에 만든 자료가 있으면 다시 만드는 것이다. 지난번과 다른 퀴즈가 나오게 자료 번호를 variant로 넘긴다
        again = store.one('SELECT 1 FROM wisync.generations WHERE manual_id=%s AND generation_id<>%s LIMIT 1', (row['manual_id'], course))
        manual = {'name': row['title'], 'version': row['version_label'], 'pdf': pdf,
                  'variant': course if again else 0, 'stands': stands}
        if origin is not None:  # 영상만 다시 만들기: 원래 자료의 퀴즈를 그대로(모델을 부르지 않고 variant도 쓰지 않는다)
            manual.update(quiz=origin['quiz'], variant=0)
        if count > 1:
            manual['video_paths'] = list(map(str, pending))
        made = llm.content_of(manual, steps, making, lambda text: progress.__setitem__(course, str(text)), row['mode'] == 'sample')
        if origin is not None:
            made['quiz'] = origin['quiz']  # 예시 자료(sample)도 원래 퀴즈를 쓴다
        if count > 1:
            made['parts'] = align_parts(pending, paths, made, groups)
        else:
            made['seconds'] = mp4_seconds(making) or made['seconds']
        for source, dest in zip(pending, paths, strict=True):
            source.replace(store.FILES / dest)
        save_content(course, path, steps, made, stands, origin)
    except Exception:
        for dest in paths:
            store.remove_file(dest)
        raise
    finally:
        for source in pending:
            source.unlink(missing_ok=True)
    clean_old(row['manual_id'], course)


def mp4_seconds(path):
    """mp4 파일에 적힌 실제 길이(초). 읽지 못하면 None. 알려 준 길이가 실제보다 길면 끝까지 봐도 퀴즈가 열리지 않는다."""
    with open(path, 'rb') as file:
        while len(head := file.read(8)) == 8:
            size, kind = struct.unpack('>I4s', head)
            left = struct.unpack('>Q', file.read(8))[0] - 16 if size == 1 else size - 8
            if kind != b'moov':
                if left < 0:  # 파일 끝까지 이어지는 칸이거나 깨진 파일
                    return None
                file.seek(left, 1)
                continue
            data = file.read(left)
            if b'mvhd' not in data:
                return None
            at = data.find(b'mvhd') + 4
            try:
                scale, length = struct.unpack_from('>IQ', data, at + 20) if data[at] else struct.unpack_from('>II', data, at + 12)
            except (struct.error, IndexError):
                return None
            return length / scale if scale and length else None


def align_parts(files, paths, made, groups=None):
    start = 0
    parts = []
    offset = 0
    for index, file in enumerate(files):
        duration = mp4_seconds(file) if file.is_file() else None
        stop = start + (len(groups[index]) if groups else PART_SIZE)
        group = made['scenes'][start:stop]
        start = stop
        if not duration or not group or group[0]['start'] != 0 or offset + duration > llm.MAX_SECONDS:
            raise llm.LlmError(f'{index + 1}편 영상 길이를 확인할 수 없어요. 다시 만들어 주세요.')
        if abs(group[-1]['end'] - duration) > 0.5 or any(
                a['end'] > b['start'] for a, b in zip(group, group[1:])):
            raise llm.LlmError(f'{index + 1}편의 장면 순서나 영상 길이가 맞지 않아요.')
        end = round(offset + duration, 2)
        for scene in group:
            scene['start'] = round(offset + scene['start'], 2)
            scene['end'] = min(end, round(offset + scene['end'], 2))
            if scene['start'] >= scene['end']:
                raise llm.LlmError(f'{index + 1}편 장면 시간이 맞지 않아요.')
        group[-1]['end'] = end
        parts.append((index + 1, paths[index], offset, round(end - offset, 2)))
        offset = end
    made['seconds'] = offset
    return parts


def source_quiz(source):
    """영상만 다시 만들 때 옮겨 올 퀴즈(문제 번호 차례, 뺀 문제도 포함)와 확인·빼기 결정. 원래 자료가 없으면 None."""
    with store.tx() as db:
        rows = db.execute('''SELECT q.question_no AS no, q.prompt, q.step_label::int AS step, coalesce(q.explanation, '') AS explanation,
                                     array_agg(h.label ORDER BY h.choice_no) AS choices,
                                     array_position(array_agg(h.is_correct ORDER BY h.choice_no), true) - 1 AS correct,
                                     k.decision, k.account_id, k.decided_at
                              FROM wisync.generations g JOIN wisync.contents c ON c.generation_id = g.generation_id
                              JOIN wisync.quiz_questions q ON q.content_id = c.content_id
                              JOIN wisync.quiz_choices h ON h.question_id = q.question_id
                              LEFT JOIN wisync_server.quiz_checks k ON k.question_id = q.question_id
                              WHERE g.generation_id=%s AND g.status='ready'
                              GROUP BY q.question_id, k.decision, k.account_id, k.decided_at ORDER BY q.question_no''', (source,)).fetchall()
    if not rows or [one['no'] for one in rows] != list(range(1, len(rows) + 1)):
        return None
    return {'quiz': [{'prompt': one['prompt'], 'choices': list(one['choices']), 'correct': one['correct'], 'step': one['step'],
                      'explanation': one['explanation']} for one in rows],
            'checks': {one['no']: (one['decision'], one['account_id'], one['decided_at']) for one in rows if one['decision']}}


def save_content(course, path, steps, made, stands=None, source=None):
    with store.tx() as db:
        def add(kind):
            return db.execute('INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, %s) RETURNING content_id',
                              (course, kind)).fetchone()['content_id']

        video, quiz = add('video'), add('quiz')
        db.execute('INSERT INTO wisync.content_videos(content_id, file_path, duration_seconds) VALUES (%s, %s, %s)',
                   (video, path, made['seconds']))
        if made.get('parts'):
            db.cursor().executemany('''INSERT INTO wisync.video_parts
                (content_id, part_no, file_path, start_seconds, duration_seconds) VALUES (%s,%s,%s,%s,%s)''',
                [(video, *part) for part in made['parts']])
        db.cursor().executemany('''INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, caution, locator, start_seconds, end_seconds)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)''',
                                [(video, step['no'], step['title'], step['detail'], step['caution'], step['locator'], scene['start'], scene['end'])
                                 for step, scene in zip(steps, made['scenes'])])  # 순서가 같은 것은 llm.py가 확인했다
        for number, one in enumerate(made['quiz'], 1):
            question = db.execute('''INSERT INTO wisync.quiz_questions(content_id, question_no, prompt, step_label, explanation)
                                     VALUES (%s, %s, %s, %s, %s) RETURNING question_id''',
                                  (quiz, number, one['prompt'], str(one['step']), one['explanation'])).fetchone()['question_id']
            db.cursor().executemany('INSERT INTO wisync.quiz_choices(question_id, choice_no, label, is_correct) VALUES (%s, %s, %s, %s)',
                                    [(question, place, label, place == one['correct'] + 1) for place, label in enumerate(one['choices'], 1)])
            decided = source and source['checks'].get(number)
            if decided:  # 영상만 다시 만들기: 관리자의 확인·빼기 결정(누가, 언제)을 그대로 옮긴다
                db.execute('''INSERT INTO wisync_server.quiz_checks(question_id, decision, account_id, decided_at)
                              VALUES (%s, %s, %s, %s)''', (question, *decided))
        db.execute('UPDATE wisync_server.generation_work SET note=%s, stands=%s WHERE generation_id=%s',
                   (made.get('note', ''), Jsonb({str(k): list(v) for k, v in (stands or {}).items()}), course))
        db.execute("UPDATE wisync.generations SET status='ready', finished_at=now() WHERE generation_id=%s", (course,))


# 치워도 되는 자료: 게시하지 않았고 영상을 보거나 퀴즈를 푼 기록도 없다. 지우면 기록도 함께 지워진다
UNUSED = '''SELECT g.generation_id AS id FROM wisync.generations g
            JOIN wisync_server.generation_work w ON w.generation_id = g.generation_id
            WHERE g.status IN ('ready', 'failed') AND g.published_at IS NULL AND NOT w.replaced
              AND NOT EXISTS (SELECT 1 FROM wisync.content_results r JOIN wisync.contents c ON c.content_id = r.content_id
                              WHERE c.generation_id = g.generation_id)
              AND NOT EXISTS (SELECT 1 FROM wisync.video_watches v JOIN wisync.contents c ON c.content_id = v.content_id
                              WHERE c.generation_id = g.generation_id)'''


def clean_old(manual, course):
    """새로 만들었으면 쓰지 않는 예전 자료를 치운다."""
    for row in store.many(UNUSED + ' AND g.manual_id=%s AND g.generation_id<>%s', (manual, course)):
        with store.tx() as db:
            # 그사이 게시했을 수 있다. 아무도 못 바꾸게 잠근 뒤 한 번 더 본다
            db.execute('SELECT 1 FROM wisync.generations WHERE generation_id=%s FOR UPDATE', (row['id'],))
            # 퀴즈 결과는 contents, 시청 기록은 content_videos를 가리킨다. 저장하는 중인 기록이 있으면 끝날 때까지 기다린다
            db.execute('SELECT 1 FROM wisync.contents WHERE generation_id=%s FOR UPDATE', (row['id'],))
            db.execute('''SELECT 1 FROM wisync.content_videos WHERE content_id IN
                          (SELECT content_id FROM wisync.contents WHERE generation_id=%s) FOR UPDATE''', (row['id'],))
            if not db.execute(UNUSED + ' AND g.generation_id=%s', (row['id'],)).fetchone():
                continue
            videos = [part['path'] for part in video_parts(db, row['id'])]
            db.execute('DELETE FROM wisync.generations WHERE generation_id=%s', (row['id'],))
        for path in videos:
            store.remove_file(path)


def make_next():
    """기다리는 것이 없으면 False."""
    row = store.one("SELECT generation_id AS id FROM wisync.generations WHERE status='waiting' ORDER BY generation_id LIMIT 1")
    if not row:
        return False
    course = row['id']
    store.execute("UPDATE wisync.generations SET status='generating' WHERE generation_id=%s", (course,))
    try:
        build(course)
    except psycopg.OperationalError:
        raise
    except Exception as err:
        known = isinstance(err, llm.LlmError)
        if not known:
            logging.exception('교육 자료를 만들지 못했어요.')
        store.execute("UPDATE wisync.generations SET status='failed', finished_at=now(), error_message=%s WHERE generation_id=%s",
                      (store.clean(str(err)) if known else '교육 자료를 만들지 못했어요. 다시 만들어 주세요.', course))
    progress.pop(course, None)
    return True


def recover():
    """만들다 끊긴 것은 실패로 알린다. 순서를 기다리던 것은 이어서 만든다."""
    store.execute("""UPDATE wisync.generations SET status='failed', finished_at=now(), error_message='만들던 중 서버가 멈췄어요. 다시 만들어 주세요.'
                     WHERE status='generating'""")


def keep_working(recover, do_next, wake):
    """할 일이 있으면 하나씩 하고 없으면 기다린다. 데이터베이스가 끊기면 다시 이어질 때까지 기다렸다가 계속한다."""
    ready = False
    while True:
        try:
            if not ready:
                recover()
                ready = True
            if not do_next():
                wake.wait()
                wake.clear()
        except psycopg.OperationalError as err:
            logging.error('데이터베이스에 연결하지 못해 기다리고 있어요. %s', err)
            ready = False
            time.sleep(5)


def start():
    threading.Thread(target=keep_working, args=(recover, make_next, wake), daemon=True).start()


# ---- 보기 ----
GONE = '자료를 찾지 못했어요. 게시를 내렸거나 지운 자료일 수 있어요.'


def get_course(key, user):
    """직원은 게시한 자료만 볼 수 있다."""
    row = store.one(ROW + ' WHERE g.generation_id=%s', (key,))
    if not row or (user['role'] != 'admin' and row['status'] != 'published'):
        raise HTTPException(404, GONE)
    return row


def body_of(row):
    """화면에 보여 줄 영상 장면과 퀴즈."""
    if row['status'] in ('generating', 'failed'):
        item = {'status': row['status'], 'error': row['error']}
        return {'items': {'video': item, 'quiz': item}} if row['status'] == 'failed' else {}
    with store.tx() as db:
        parts = video_parts(db, row['id'])
        found = db.execute('''SELECT s.scene_no AS id, s.title, s.caption AS detail, s.caution, s.locator, v.duration_seconds::float8 AS seconds,
                                     s.start_seconds::float8 AS start, s.end_seconds::float8 AS end
                              FROM wisync.contents c JOIN wisync.content_videos v ON v.content_id = c.content_id
                              JOIN wisync.video_scenes s ON s.content_id = v.content_id
                              WHERE c.generation_id=%s ORDER BY s.scene_no''', (row['id'],)).fetchall()
        # 관리자가 뺀 문제(quiz_checks의 removed)는 미리보기·학습·채점에 쓰지 않는다
        quiz = db.execute('''SELECT q.question_no AS no, q.prompt, q.step_label::int AS step, coalesce(q.explanation, '') AS explanation,
                                    array_agg(h.label ORDER BY h.choice_no) AS choices,
                                    array_position(array_agg(h.is_correct ORDER BY h.choice_no), true) - 1 AS correct,
                                    k.decision = 'checked' AS checked
                             FROM wisync.contents c JOIN wisync.quiz_questions q ON q.content_id = c.content_id
                             JOIN wisync.quiz_choices h ON h.question_id = q.question_id
                             LEFT JOIN wisync_server.quiz_checks k ON k.question_id = q.question_id
                             WHERE c.generation_id=%s AND k.decision IS DISTINCT FROM 'removed'
                             GROUP BY q.question_id, k.decision ORDER BY q.question_no''', (row['id'],)).fetchall()
        # 뺀 문제는 관리자 미리보기에서 되돌릴 수 있게 번호(처음 번호)와 문제 글을 따로 준다
        removed = db.execute('''SELECT q.question_no AS no, q.prompt FROM wisync.contents c JOIN wisync.quiz_questions q ON q.content_id = c.content_id
                                JOIN wisync_server.quiz_checks k ON k.question_id = q.question_id
                                WHERE c.generation_id=%s AND k.decision = 'removed' ORDER BY q.question_no''', (row['id'],)).fetchall()
    seconds = found[0]['seconds'] if found else None
    scenes = [{name: value for name, value in scene.items() if name != 'seconds'} for scene in found]
    places = {scene['id']: scene['locator'] for scene in scenes}
    ready = {'status': 'ready', 'error': ''}
    approved = approved_steps(row['id'])
    lesson = for_lesson(approved[0])
    written = set(written_answers(quiz, lesson))
    unknown = prompt_words(quiz, lesson)  # 문제 글에서 원문에 없는 낱말(관리자 확인 필요)
    quiz = [{**one, 'checked': bool(one['checked']), 'written': number in written, 'unknown': unknown.get(number, [])}
            for number, one in enumerate(quiz, 1)]
    return {'note': row.get('note') or '', 'removed_quiz': len(removed), 'removed_questions': [dict(one) for one in removed], 'study_steps': [{name: scene[name] for name in ('id', 'title', 'detail', 'locator')} for scene in scenes],
            'parts': [part['start'] for part in parts],
            'scenes': scenes, 'quiz': [{**one, 'locator': places.get(one['step'], '')} for one in quiz],
            'cards': [], 'order': [], 'items': {'video': ready, 'quiz': ready}, 'video_seconds': seconds,
            'held': [{'id': step['no'], 'title': step['title']} for step in approved[1]]}


@router.get('/llm')
def llm_state(admin=Depends(admin_user)):
    """LLM 담당의 기능이 연결됐는지(connected 매뉴얼 정리, content 영상·퀴즈), 지금 쓸 수 없으면 그 이유(problem), 예시 자료를 넣을 수 있는지."""
    return {'connected': bool(llm.module), 'problem': questions.ai_note() if llm.module else '', 'content': llm.can_generate, 'sample': llm.sample_ready()}


@router.get('/courses')
def courses(user=Depends(current_user)):
    rows = store.many(ROW + ' ORDER BY g.generation_id DESC')
    if user['role'] != 'admin':
        seen, quiz = watched_by(user), quiz_of(user)
        return [{**{name: row[name] for name in ('id', 'process', 'version', 'status', 'published', 'seconds')}, 'watched': int(row['id']) in seen,
                 'quiz': {name: value for name, value in quiz.get(int(row['id']), {}).items() if name != 'last'} or None}
                for row in rows if row['status'] == 'published']
    return [{**row, 'progress': progress.get(int(row['id']), '')} for row in rows]


ADMIN_ONLY = ('note', 'removed_quiz', 'removed_questions')  # 직원 응답 body에서 빼는 것


@router.get('/courses/{key}')
def course(key: Key, user=Depends(current_user)):
    row = get_course(key, user)
    body = body_of(row)
    if user['role'] != 'admin':
        # 정답과 해설은 제출한 뒤에만 준다
        body['quiz'] = [{'prompt': one['prompt'], 'choices': one['choices']} for one in body['quiz']]
        watch = store.one(WATCH + ' WHERE w.account_id=%s AND c.generation_id=%s', (user['id'], key))
        for name in ADMIN_ONLY:  # 관리자에게만 보이는 메모와 뺀 문제
            body.pop(name, None)
        row = {**{name: row[name] for name in ('id', 'process', 'version', 'status', 'published')},
               **(watch or {'watched': False, 'position': 0, 'seen': 0}), 'quiz': quiz_of(user).get(int(key))}
    return {**row, 'body': body}


@router.get('/courses/{key}/video')
def course_video(key: Key, user=Depends(current_user), part: int = 1):
    get_course(key, user)
    path = video_path(key, part)
    if not path:
        raise HTTPException(404, '영상 파일이 없어요. 다시 만들어 주세요.')
    if user['role'] != 'admin':  # 처음 연 때를 적어 둔다
        try:
            store.execute('''INSERT INTO wisync.video_watches(account_id, content_id)
                             SELECT %s, content_id FROM wisync.contents WHERE generation_id=%s AND content_kind='video'
                             ON CONFLICT DO NOTHING''', (user['id'], key))
        except psycopg.errors.ForeignKeyViolation:  # 여는 순간에 자료가 지워졌다
            raise HTTPException(404, GONE) from None
    return FileResponse(path, media_type='video/mp4')


def video_path(key, part=1, expected=None):
    """영상 파일의 자리. 없으면 None."""
    with store.tx() as db:
        parts = video_parts(db, key)
    if not 1 <= part <= len(parts):
        return None
    if expected is not None and [p['start'] for p in parts] != expected:
        return None
    if parts[0]['first_path'] != parts[0]['path']:
        return None
    offset = 0
    for number, item in enumerate(parts, 1):
        path = store.FILES / item['path']
        if item['number'] != number or item['start'] != offset or not path.is_file() or not path.stat().st_size:
            return None
        if len(parts) > 1:
            if expected is not None and abs((mp4_seconds(path) or 0) - item['duration']) > 0.01:
                return None
            offset = round(offset + item['duration'], 2)
    if len(parts) > 1 and offset != parts[0]['total']:
        return None
    return store.FILES / parts[part - 1]['path']


# ---- 자동 점검 ----
def run_checks(row):
    body = body_of(row)
    manual = store.one('SELECT status, revision FROM wisync.manuals WHERE manual_id=%s', (row['manual'],))
    steps, held = approved_steps(row['id'])
    open_issues = sum(issue not in step['holds'] for step in steps + held for issue in step['issues'])
    # 그림에서 읽은 단계는 문구가 아니라 단계의 글로 본다. 일반 문구로 저장된 예전 보류도 걸린다
    numeric = [step for step in held if any(NUMERIC.search(f"{step['title']} {issue}") for issue in step['holds'])
               or (step['locator'].endswith(llm.IMAGE_SUFFIX) and measures(step))]
    items = body.get('items', {})
    scenes, questions = body.get('scenes', []), body.get('quiz', [])
    starts = [scene['start'] for scene in scenes[::PART_SIZE]] if len(scenes) > PART_SIZE else [0]
    if body.get('note', '').startswith(('[공정별 영상]', '[공정 검토]')):
        from ai.process_preview import prepare
        source = store.one('SELECT source_path FROM wisync.manuals WHERE manual_id=%s', (row['manual'],))
        pdf = store.FILES / source['source_path']
        parts = prepare(pdf.read_bytes(), steps) if pdf.is_file() else []
        first = {part[0]['no'] for part in parts}
        starts = [scene['start'] for scene in scenes if scene['id'] in first]
        if len(starts) != len(first):
            starts = []
    made = [items.get(kind, {}).get('status') == 'ready' for kind in ('video', 'quiz')]
    made.append(video_path(row['id'], expected=starts) is not None)
    lesson = for_lesson(steps)
    # 011 전에 만든 장면은 주의사항이 빈 글이다. 비어 있으면 견주지 않는다. 예전에 만든 장면의 제목은 승인한 제목 그대로다
    same = len(scenes) == len(steps) and all(
        (one['id'], one['detail'], one['caution'] or s['caution']) == (s['no'], s['detail'], s['caution']) and one['title'] in (s['title'], shown['title'])
        for one, s, shown in zip(scenes, steps, lesson))
    known = {step['no'] for step in steps}
    grounded = bool(questions) and all(one['step'] in known and len(set(one['choices'])) == len(one['choices']) >= 2 for one in questions)
    wrong = wrong_answers(questions, lesson) if grounded else []  # 원문 제목에 남은 옛 값을 정답의 근거로 치지 않는다
    doubled = doubled_answers(questions, lesson) if grounded else []
    confirmed = [{'step': step['no'], 'title': step['title'], 'value': value, 'reason': reason}
                 for step in steps for value, reason in step['confirmed'].items()]
    latest = manual['status'] == 'approved' and manual['revision'] == row['revision']
    quiz_note = ' '.join([f"퀴즈 {number}번의 답이 승인한 {step}단계의 값과 달라요({', '.join(found)})." for number, step, found in wrong]
                         + [f"퀴즈 {number}번에 정답과 같은 값이거나 승인한 값인 보기가 또 있어요({', '.join(found)})."
                            for number, found in doubled])
    # (이름, 통과했는지, 통과했을 때의 문구, 걸렸을 때의 문구)
    checks = [
        ('issues', not open_issues, '확인할 항목을 모두 처리했어요', f'확인할 항목이 {open_issues}개 남았어요'),
        ('holds', not numeric, '보류한 수치 항목이 없어요', f"보류한 수치 항목이 있어요({', '.join(str(step['no']) + '단계' for step in numeric)})"),
        ('revision', latest, '지금 승인한 내용과 같아요', '만든 뒤에 내용을 고쳤어요. 승인하고 다시 만들어 주세요.'),
        ('scenes', same, f'승인한 단계와 영상 장면이 같아요({len(scenes)}장면)', '영상 장면이 승인한 단계와 달라요. 다시 만들어 주세요.'),
        ('quiz', grounded and not wrong and not doubled, f'퀴즈 정답의 숫자가 승인한 값과 같아요({len(questions)}문제)',
         quiz_note or '퀴즈의 보기나 근거 단계가 맞지 않아요. 다시 만들어 주세요.'),
        ('items', all(made), '영상과 퀴즈를 모두 만들었어요', f"영상이나 퀴즈를 만들지 못했어요. {row['error']}".strip()),
    ]
    written = written_answers(questions, lesson)
    unchecked = [number for number, one in enumerate(questions, 1) if number in written and not one.get('checked')]
    if written:  # 정답이 글이거나 문제 글에 원문에 없는 낱말이 있어 값으로 못 견주는 문제는 관리자가 '확인함'이나 '이 문제 빼기'를 눌러야 게시한다
        checks.append(('written', not unchecked, f'직접 확인할 퀴즈를 모두 확인했어요({len(written)}문제)',
                       f"퀴즈 {', '.join(map(str, unchecked))}번을 원문과 비교해 '확인함'이나 '이 문제 빼기'를 눌러 주세요"))
    if confirmed:
        checks.append(('confirmed', True, f'원문과 다르지만 확정한 값이 {len(confirmed)}개 있어요', ''))
    checks = [{'id': name, 'ok': ok, 'label': good if ok else bad} for name, ok, good, bad in checks]
    return {'passed': all(check['ok'] for check in checks), 'checks': checks, 'confirmed': confirmed,
            'written': written, 'unchecked': unchecked,  # 정답이 글이라 관리자가 직접 봐야 하는 문제, 그 가운데 아직 안 본 것
            'removed_quiz': body.get('removed_quiz', 0),
            'held': body.get('held', []), 'video_seconds': body.get('video_seconds')}


@router.get('/courses/{key}/checks')
def checks(key: Key, admin=Depends(admin_user)):
    row = get_course(key, admin)
    if row['status'] == 'generating':
        raise HTTPException(409, '아직 만드는 중이에요.')
    return run_checks(row)


class QuizCheck(BaseModel):
    decision: Literal['checked', 'removed', 'none']  # 확인함, 이 문제 빼기, 되돌리기


@router.post('/courses/{key}/quiz/{number}/check')
def check_question(key: Key, number: Key, form: QuizCheck, admin=Depends(admin_user)):
    """게시 전 퀴즈 한 문제를 '확인함'이나 '뺌'으로 적는다. number는 문제의 처음 번호(question_no)다."""
    row = get_course(key, admin)
    if row['status'] != 'review':
        raise HTTPException(409, '게시하기 전에만 퀴즈를 확인하거나 뺄 수 있어요.')
    with store.tx() as db:
        db.execute('SELECT 1 FROM wisync.generations WHERE generation_id=%s FOR UPDATE', (key,))  # 동시에 빼서 문제가 0개가 되지 않게
        found = db.execute('''SELECT q.question_id FROM wisync.contents c JOIN wisync.quiz_questions q ON q.content_id = c.content_id
                              WHERE c.generation_id=%s AND q.question_no=%s''', (key, number)).fetchone()
        if not found:
            raise HTTPException(404, '퀴즈 문제를 찾지 못했어요. 화면을 새로 고쳐 주세요.')
        if form.decision == 'removed':
            left = db.execute('''SELECT count(*) AS n FROM wisync.contents c JOIN wisync.quiz_questions q ON q.content_id = c.content_id
                                 LEFT JOIN wisync_server.quiz_checks k ON k.question_id = q.question_id
                                 WHERE c.generation_id=%s AND k.decision IS DISTINCT FROM 'removed' AND q.question_id<>%s''',
                              (key, found['question_id'])).fetchone()['n']
            if not left:
                raise HTTPException(409, '퀴즈는 한 문제 이상 있어야 해요. 다른 문제를 남기거나 다시 만들어 주세요.')
        if form.decision == 'none':
            db.execute('DELETE FROM wisync_server.quiz_checks WHERE question_id=%s', (found['question_id'],))
        else:
            db.execute('''INSERT INTO wisync_server.quiz_checks(question_id, decision, account_id) VALUES (%s, %s, %s)
                          ON CONFLICT (question_id) DO UPDATE SET decision=EXCLUDED.decision, account_id=EXCLUDED.account_id,
                          decided_at=now()''', (found['question_id'], form.decision, admin['id']))
    return run_checks(get_course(key, admin))


# ---- 게시 ----
class Publish(BaseModel):
    same_name: Literal['ask', 'keep', 'down'] = 'ask'  # 이름이 같은 게시 자료: 물어보기, 같이 두기, 내리기


@router.post('/courses/{key}/publish')
def publish(key: Key, form: Publish = Publish(), admin=Depends(admin_user)):
    row = get_course(key, admin)
    if row['status'] != 'review':
        raise HTTPException(409, '이미 게시했어요.' if row['status'] == 'published' else '아직 게시할 수 있는 상태가 아니에요.')
    if not run_checks(row)['passed']:
        raise HTTPException(409, '자동 점검에 걸린 항목이 있어요. 미리보기에서 확인해 주세요.')
    with store.tx() as db:
        # 같은 이름을 동시에 게시해도 서로를 보고 물어볼 수 있게 차례대로 한다
        db.execute("SELECT pg_advisory_xact_lock(hashtext('wisync publish'))")
        others = db.execute('''SELECT g.generation_id AS id, m.title AS process, m.version_label AS version FROM wisync.generations g
                               JOIN wisync.manuals m ON m.manual_id = g.manual_id
                               JOIN wisync_server.manual_work k ON k.manual_id = m.manual_id AND k.deleted_at IS NULL
                               WHERE g.published_at IS NOT NULL AND m.manual_id<>%s AND lower(m.title)=lower(%s)
                               ORDER BY g.generation_id''', (row['manual'], row['process'])).fetchall()
        if others and form.same_name == 'ask':
            return JSONResponse({'detail': '이름이 같은 자료를 이미 게시하고 있어요. 예전 자료를 내릴지 골라 주세요.', 'code': 'same_name',
                                 'same': [{'process': one['process'], 'version': one['version']} for one in others]}, status_code=409)
        # 점검하는 사이에 내용을 고쳤으면 게시하지 않는다
        now = db.execute('SELECT status, revision FROM wisync.manuals WHERE manual_id=%s FOR UPDATE', (row['manual'],)).fetchone()
        if not now or now['status'] != 'approved' or now['revision'] != row['revision'] or not db.execute(
                "UPDATE wisync.generations SET published_at=now() WHERE generation_id=%s AND status='ready' AND published_at IS NULL",
                (key,)).rowcount:
            raise HTTPException(409, '방금 내용이 바뀌었어요. 화면을 새로 고친 뒤 다시 해 주세요.')
        if form.same_name == 'down':
            db.execute('UPDATE wisync.generations SET published_at=NULL WHERE generation_id = ANY(%s)', ([one['id'] for one in others],))
        # 같은 매뉴얼로 만든 예전 자료는 새 자료로 바꾼다. 학습 기록은 남는다
        old = db.execute('''UPDATE wisync.generations SET published_at=NULL WHERE manual_id=%s AND generation_id<>%s
                            AND published_at IS NOT NULL RETURNING generation_id''', (row['manual'], key)).fetchall()
        for one in old:
            db.execute('UPDATE wisync_server.generation_work SET replaced=true WHERE generation_id=%s', (one['generation_id'],))
    return {'ok': True}


@router.post('/courses/{key}/unpublish')
def unpublish(key: Key, admin=Depends(admin_user)):
    get_course(key, admin)
    if not store.execute('UPDATE wisync.generations SET published_at=NULL WHERE generation_id=%s AND published_at IS NOT NULL', (key,)):
        raise HTTPException(409, '게시 중인 자료가 아니에요.')
    return {'ok': True}


# ---- 영상 시청 ----
FASTEST = 2  # 브라우저에서 고를 수 있는 가장 빠른 재생 속도
GAP = 60  # 화면은 보는 동안 몇 초마다 위치를 알린다. 이만큼(초) 소식이 없으면 그 사이에 봤다고 치지 않는다
WATCH = '''SELECT w.watched_at IS NOT NULL AS watched, w.position_seconds::float8 AS position, w.seen_seconds::float8 AS seen
           FROM wisync.video_watches w JOIN wisync.contents c ON c.content_id = w.content_id'''
watching = {}  # (계정, 자료): [보기 시작한 때, 그때까지 본 곳, 마지막으로 알린 때]. 서버를 다시 켜면 저장한 곳부터 다시 잰다


def watched_by(user):
    return {row['id'] for row in store.many('''SELECT c.generation_id AS id FROM wisync.video_watches w
                                               JOIN wisync.contents c ON c.content_id = w.content_id
                                               WHERE w.account_id=%s AND w.watched_at IS NOT NULL''', (user['id'],))}


def reachable(who, seen):
    """실제로 흐른 시간에 볼 수 있는 가장 먼 곳. 영상을 보지 않고 위치만 보내는 요청을 막는다."""
    now = time.monotonic()
    start = watching.get(who)
    if not start or now - start[2] > GAP:
        start = watching[who] = [now, seen, now]
    start[2] = now
    return start[1] + (now - start[0]) * FASTEST + 2  # 2초는 요청이 늦게 닿는 만큼


class Position(BaseModel):
    seconds: float = Field(ge=0, le=999999, allow_inf_nan=False)


@router.post('/courses/{key}/position')
def position(key: Key, form: Position, user=Depends(current_user)):
    """이어 볼 위치를 적고, 어디까지 본 것으로 적었는지 알려 준다."""
    get_course(key, user)
    if user['role'] == 'admin':
        return {'seen': 0}  # 관리자의 시청은 기록하지 않는다
    with store.tx() as db:
        row = db.execute('''SELECT w.content_id, w.seen_seconds::float8 AS seen, w.watched_at IS NOT NULL AS watched,
                                   v.duration_seconds::float8 AS total
                            FROM wisync.video_watches w JOIN wisync.contents c ON c.content_id = w.content_id
                            JOIN wisync.content_videos v ON v.content_id = w.content_id
                            WHERE w.account_id=%s AND c.generation_id=%s FOR UPDATE OF w''', (user['id'], key)).fetchone()
        if not row:
            raise HTTPException(409, '영상을 연 기록이 없어요. 영상을 다시 열어 주세요.')
        here = min(form.seconds, row['total'] or form.seconds)
        if not row['watched']:  # 처음 볼 때는 본 곳까지만 옮길 수 있다
            here = min(here, max(row['seen'], reachable((user['id'], key), row['seen'])))
        seen = max(row['seen'], here)
        db.execute('UPDATE wisync.video_watches SET position_seconds=%s, seen_seconds=%s WHERE account_id=%s AND content_id=%s',
                   (here, seen, user['id'], row['content_id']))
    return {'seen': seen}


@router.post('/courses/{key}/watched')
def watched(key: Key, user=Depends(current_user)):
    """영상을 끝까지 봤다고 화면이 알린다. 적어 둔 본 곳이 끝에 닿지 않았으면 받지 않는다."""
    get_course(key, user)
    if user['role'] == 'admin':
        return {'ok': True}  # 관리자의 시청은 기록하지 않는다
    # 적힌 길이와 실제 파일의 길이가 조금 다를 수 있다. 다 본 영상은 다음에 처음부터 연다
    if not store.execute('''UPDATE wisync.video_watches w SET watched_at=coalesce(w.watched_at, now()), position_seconds=0
                            FROM wisync.contents c JOIN wisync.content_videos v ON v.content_id = c.content_id
                            WHERE c.content_id = w.content_id AND w.account_id=%s AND c.generation_id=%s
                              AND (w.watched_at IS NOT NULL OR w.seen_seconds >= CASE
                                  WHEN EXISTS (SELECT 1 FROM wisync.video_parts p WHERE p.content_id=v.content_id)
                                  THEN v.duration_seconds
                                  ELSE coalesce(v.duration_seconds, 0) * 0.95 - 2 END)''',
                         (user['id'], key)):
        raise HTTPException(409, '영상을 끝까지 본 뒤에 퀴즈를 풀 수 있어요.')
    watching.pop((user['id'], key), None)
    return {'ok': True}


# ---- 퀴즈 채점과 학습 결과 ----
def quiz_of(user):
    """푼 퀴즈마다 첫 점수(first), 모두 맞힌 적이 있는지(done), 낸 횟수(tries), 아직 틀린 문제 수(left), 이어 풀 때 쓸 마지막 답(last)."""
    found = {}
    for row in store.many('''SELECT c.generation_id AS id, r.score, r.total, r.details FROM wisync.content_results r
                             JOIN wisync.contents c ON c.content_id = r.content_id
                             WHERE r.account_id=%s AND r.content_kind='quiz' ORDER BY r.content_result_id''', (user['id'],)):
        one = found.setdefault(row['id'], {'first': row['score'], 'total': row['total'], 'done': False, 'tries': 0})
        one['tries'] += 1
        one['done'] = one['done'] or row['score'] == row['total']
        one['left'] = 0 if one['done'] else row['total'] - row['score']
        one['last'] = None if one['done'] else without_answers(row['details'])
    return found


def without_answers(details):
    """모두 맞히기 전에는 정답과 해설을 주지 않는다. 그대로 베껴 다시 낼 수 있기 때문이다."""
    return [{name: one[name] for name in ('correct', 'answer', 'step', 'locator')} for one in details]


class Answers(BaseModel):
    answers: list[int] = Field(max_length=100)
    tries: int | None = Field(None, ge=0)  # 화면이 알고 있는, 지금까지 낸 횟수


@router.post('/courses/{key}/results/quiz')
def submit(key: Key, form: Answers, user=Depends(current_user)):
    if user['role'] == 'admin':
        raise HTTPException(403, '관리자가 푼 점수는 저장하지 않아요.')
    row = get_course(key, user)
    if key not in watched_by(user):
        return JSONResponse({'detail': '영상을 끝까지 본 뒤에 퀴즈를 풀 수 있어요.', 'code': 'not_watched'}, status_code=409)
    questions = body_of(row)['quiz']
    if len(form.answers) != len(questions) or any(not 0 <= answer < len(one['choices'])
                                                  for answer, one in zip(form.answers, questions)):
        raise HTTPException(400, '모든 문제에 답해 주세요.')
    details = [{'correct': answer == one['correct'], 'answer': one['choices'][answer], 'expected': one['choices'][one['correct']],
                'explanation': one['explanation'], 'step': one['step'], 'locator': one['locator']}
               for answer, one in zip(form.answers, questions)]
    score = sum(one['correct'] for one in details)
    with store.tx() as db:
        # 창 두 개에서 같은 퀴즈를 내면 한 번만 적는다. 동시에 내도 차례대로 센다
        db.execute("SELECT pg_advisory_xact_lock(hashtext('wisync quiz'), %s)", (user['id'],))
        sent = db.execute('''SELECT count(*) AS n FROM wisync.content_results r JOIN wisync.contents c ON c.content_id = r.content_id
                             WHERE r.account_id=%s AND r.content_kind='quiz' AND c.generation_id=%s''', (user['id'], key)).fetchone()['n']
        saved = False
        if form.tries is not None and form.tries != sent:
            # 저장한 뒤 연결이 끊겨 결과를 못 받은 직원이 같은 답을 다시 내면, 새로 적지 않고 그 결과를 돌려준다
            last = db.execute('''SELECT r.details FROM wisync.content_results r JOIN wisync.contents c ON c.content_id = r.content_id
                                 WHERE r.account_id=%s AND r.content_kind='quiz' AND c.generation_id=%s
                                 ORDER BY r.content_result_id DESC LIMIT 1''', (user['id'], key)).fetchone()
            saved = form.tries + 1 == sent and [one['answer'] for one in last['details']] == [one['answer'] for one in details]
            if not saved:
                return JSONResponse({'detail': '이미 낸 퀴즈예요. 퀴즈 목록에서 다시 열어 주세요.', 'code': 'already_sent'}, status_code=409)
        try:
            result = saved or db.execute('''INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total, details)
                                   SELECT content_id, content_kind, %s, %s, %s, %s FROM wisync.contents
                                   WHERE generation_id=%s AND content_kind='quiz' RETURNING content_result_id''',
                                (user['id'], score, len(details), store.as_json(details), key)).fetchone()
        except psycopg.errors.ForeignKeyViolation:  # 내는 순간에 자료가 지워졌다
            result = None
        if not result:  # 푸는 사이에 관리자가 지웠다
            raise HTTPException(404, GONE)
    if score < len(details):
        details = without_answers(details)
    return {'score': score, 'total': len(details), 'details': details}


@router.get('/results/learners')
def learners(admin=Depends(admin_user)):
    """누가 아직 안 했는지 볼 때 쓴다. 직원과 부서, 지금 게시한 자료, 영상을 연 기록(watches: 사원 번호, 자료, 끝까지 봤는지)."""
    with store.directory() as db:
        people = db.execute('''SELECT e.employee_number AS number, e.name, d.name AS department,
                                      CASE WHEN e.employment_status = 'terminated' THEN 'left' WHEN a.account_id IS NULL THEN 'none'
                                           WHEN a.status = 'active' THEN 'on' ELSE 'off' END AS state
                               FROM wisync.employees e JOIN wisync.departments d ON d.department_id = e.department_id
                               LEFT JOIN wisync.user_accounts a ON a.employee_id = e.employee_id
                               ORDER BY e.employee_number''').fetchall()
    courses = store.many(f'{ROW} WHERE g.published_at IS NOT NULL ORDER BY g.published_at DESC')
    watches = store.many('''SELECT e.employee_number AS number, c.generation_id::text AS course,
                                   bool_or(w.watched_at IS NOT NULL) AS done
                            FROM wisync.video_watches w JOIN wisync.contents c ON c.content_id = w.content_id
                            JOIN wisync.generations g ON g.generation_id = c.generation_id AND g.published_at IS NOT NULL
                            JOIN wisync_server.manual_work k ON k.manual_id = g.manual_id AND k.deleted_at IS NULL
                            JOIN wisync.user_accounts a ON a.account_id = w.account_id
                            JOIN wisync.employees e ON e.employee_id = a.employee_id
                            GROUP BY e.employee_number, c.generation_id''')
    return {'people': people, 'courses': [{key: one[key] for key in ('id', 'process', 'version')} for one in courses], 'watches': watches}


@router.get('/results')
def results(user=Depends(current_user)):
    """관리자는 모두, 직원은 자기 기록만. 최근 것부터. 지운 매뉴얼의 기록도 남는다."""
    mine = user['role'] != 'admin'
    return store.many(f'''SELECT c.generation_id::text AS course, r.content_kind AS kind, r.score, r.total,
                                 extract(epoch FROM r.created_at)::float8 AS created, e.employee_number AS number, e.name,
                                 m.title AS process, m.version_label AS version, k.deleted_at IS NOT NULL AS deleted
                          FROM wisync.content_results r JOIN wisync.contents c ON c.content_id = r.content_id
                          JOIN wisync.generations g ON g.generation_id = c.generation_id JOIN wisync.manuals m ON m.manual_id = g.manual_id
                          JOIN wisync_server.manual_work k ON k.manual_id = m.manual_id
                          JOIN wisync.user_accounts a ON a.account_id = r.account_id JOIN wisync.employees e ON e.employee_id = a.employee_id
                          {'WHERE r.account_id=%s' if mine else ''} ORDER BY r.content_result_id DESC''',
                      (user['id'],) if mine else None)
