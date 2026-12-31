"""작업자 위치 조정: 관리자가 미리보기에서 함체 장면의 작업자 자리를 옮겨 저장하고, 영상만 다시 만든다. 화면은 preview.js.

- 저장: wisync.scene_stands(014) 매뉴얼·승인 판(revision)·단계 번호마다 바닥 좌표(그림 단위)만. 자동 자리는 저장하지 않는다.
- 저장만으로는 영상이 바뀌지 않는다. '위치를 반영해 영상 다시 만들기'(remake)를 누르면 새 자료를 만들며 퀴즈와
  확인·빼기 결정은 원래 자료에서 그대로 옮긴다(courses.build). 게시한 영상과 직원 기록은 바꾸지 않는다.
- 동시 수정: 줄마다 row_version. 기대한 값과 다르면 409로 알리고 덮어쓰지 않는다.
- 다시 승인해서 판이 바뀌면 예전 자리는 쓰지 않고, 다시 볼 단계(recheck)만 알린다.
"""
import threading
from collections import OrderedDict

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import courses
import store
from auth import Key, admin_user

router = APIRouter()
_cache = OrderedDict()  # (과정, 판) → 자동 자리로 만든 편들(prepare 결과). PDF를 끌 때마다 다시 읽지 않는다
_cache_lock = threading.Lock()
_draw_lock = threading.Lock()  # 정지 그림은 브라우저를 띄우므로 한 번에 하나씩
FIXED = '이 장면은 정해진 동작(조이기 등) 그림이라 위치를 바꿀 수 없어요.'
NO_CONFIG = '이 매뉴얼은 설비 설정이 없어 지금 방식 그림으로 만들어요. 위치를 바꿀 수 없어요.'
NO_PLACE = '이 쪽의 작업 위치가 설비 설정에 없어 지금 방식 그림으로 만들어요. 위치를 바꿀 수 없어요.'
CHANGED = '다른 관리자가 먼저 바꿨어요. 화면을 새로 고친 뒤 다시 해 주세요.'


class Refused(Exception):
    """화면이 읽는 모양({detail: 쉬운 말, code: 짧은 코드, ...})으로 답하는 거절. main.py가 JSON으로 바꾼다."""

    def __init__(self, status, body):
        super().__init__(body['detail'])
        self.status, self.body = status, body


def error(status, code, detail, **more):
    raise Refused(status, {'code': code, 'detail': detail, **more})


def refused(request, err):
    return JSONResponse(err.body, status_code=err.status)


class Spot(BaseModel):
    x: float = Field(ge=-2000, le=2000, allow_inf_nan=False)
    y: float = Field(ge=-2000, le=2000, allow_inf_nan=False)


class Save(Spot):
    version: int = Field(ge=0, lt=2**31)  # 화면이 받은 row_version. 저장한 적 없으면 0


class Item(Save):
    step: int = Field(ge=1, lt=2**31)


class Many(BaseModel):
    items: list[Item] = Field(min_length=1, max_length=200)


def course_of(key, admin):
    """관리자만. 지금 승인한 판으로 만든 자료여야 한다(다시 승인했으면 새 자료에서 한다)."""
    row = courses.get_course(key, admin)
    if row['status'] in ('generating', 'failed', 'replaced'):
        error(409, 'not_ready', '영상이 준비된 자료에서만 위치를 바꿀 수 있어요.')
    manual = store.one('SELECT status, revision FROM wisync.manuals WHERE manual_id=%s', (row['manual'],))
    if not manual or manual['status'] != 'approved' or manual['revision'] != row['revision']:
        error(409, 'revision_changed', '다시 승인해서 판이 바뀌었어요. 새로 만든 자료에서 다시 해 주세요.')
    return row


def auto_parts(row):
    """자동 자리로 만든 편들. 영상(courses.build)과 같은 단계·같은 계획."""
    from ai.process_preview import prepare
    key = (row['id'], row['revision'])
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    source = store.one('SELECT source_path FROM wisync.manuals WHERE manual_id=%s', (row['manual'],))
    pdf = (store.FILES / source['source_path']).read_bytes()
    parts = prepare(pdf, courses.for_lesson(courses.approved_steps(row['id'])[0]))
    with _cache_lock:
        _cache[key] = parts
        while len(_cache) > 4:
            _cache.popitem(last=False)
    return parts


def saved_of(db, row):
    return {one['step']: one for one in db.execute(
        '''SELECT step_no AS step, stand_x::float8 AS x, stand_y::float8 AS y, row_version AS version, saved_at, saved_by
           FROM wisync.scene_stands WHERE manual_id=%s AND revision=%s''', (row['manual'], row['revision'])).fetchall()}


def with_saved(parts, saved):
    """저장한 자리를 넣은 편들(영상에 들어갈 모습). 설 수 없게 된 자리는 넣지 않는다(영상도 같다)."""
    from ai import scene_plan as sp
    out = []
    for part in parts:
        copied = [dict(step) for step in part]
        for step in copied:
            spot = saved.get(step['no'])
            if spot and step.get('cabinet') and not sp.stand_reason(step['cabinet'], (spot['x'], spot['y'])):
                step['cabinet'] = sp.with_stand(step['cabinet'], (spot['x'], spot['y']))
        out.append(copied)
    return out


def adjustable(step):
    if step.get('operation'):
        return FIXED
    if 'scene_notes' not in step:
        return NO_CONFIG
    if not step.get('cabinet'):
        return NO_PLACE
    return ''


def find(parts, number):
    for part in parts:
        for step in part:
            if step['no'] == number:
                return part, step
    error(422, 'bad_step', f'{number}단계는 이 자료의 영상에 없어요(보류했거나 없는 단계).')


def checked(parts, number, x, y):
    """(편, 단계, 바꾼 계획). 설 수 없거나 조정할 수 없으면 오류."""
    from ai import scene_plan as sp
    from ai import stand_edit
    part, step = find(parts, number)
    why = adjustable(step)
    if why:
        error(409, 'not_adjustable', why)
    reason = stand_edit.check(part, number, (x, y))
    if reason:
        error(422, 'stand_blocked', reason, reason=reason)
    return part, step, sp.with_stand(step['cabinet'], (x, y))


def scene_row(step, spot):
    plan = step.get('cabinet')
    why = adjustable(step)
    row = {'step': step['no'], 'title': step['title'], 'adjustable': not why, 'reason': why,
           'saved': [spot['x'], spot['y']] if spot else None, 'version': spot['version'] if spot else 0}
    if plan:
        from ai import scene_plan as sp
        now = plan
        if spot and not sp.stand_reason(plan, (spot['x'], spot['y'])):
            now = sp.with_stand(plan, (spot['x'], spot['y']))
        elif spot:
            row['stale'] = sp.stand_reason(plan, (spot['x'], spot['y']))  # 설정이 바뀌어 저장한 자리에 설 수 없게 됨
        row.update(auto=list(plan['auto_stand']), stand=list(now['stand']), reach=bool(now['reach'] or not now['work_point']),
                   place=list(sp.location_key(plan)), view=plan['view'])
    return row


def stands_used(db, key):
    found = db.execute('SELECT stands FROM wisync_server.generation_work WHERE generation_id=%s', (key,)).fetchone()
    return {int(k): v for k, v in (found['stands'] if found else {}).items()}


@router.get('/courses/{key}/stands')
def list_stands(key: Key, admin=Depends(admin_user)):
    row = course_of(key, admin)
    parts = auto_parts(row)
    with store.tx() as db:
        saved = saved_of(db, row)
        used = stands_used(db, key)
        before = db.execute('''SELECT DISTINCT step_no AS step FROM wisync.scene_stands WHERE manual_id=%s AND revision =
                               (SELECT max(revision) FROM wisync.scene_stands WHERE manual_id=%s AND revision < %s)
                               ORDER BY 1''', (row['manual'], row['manual'], row['revision'])).fetchall()
        making = courses.is_making(db, row['manual'])
    steps = [step for part in parts for step in part]
    numbers = {step['no'] for step in steps}
    now = {number: [spot['x'], spot['y']] for number, spot in saved.items()}
    rows = [scene_row(step, saved.get(step['no'])) for step in steps]
    # 지금 자리(저장한 자리, 없으면 자동 자리)로 함체 그림을 그릴 수 없으면(설비가 작업자를 가림 등) 영상은 그 장면을 지금 방식
    # 그림으로 만든다(iso_video.cabinet_runs). 관리자가 다른 자리로 옮기면 함체 그림이 되므로 까닭을 알린다
    from ai import stand_edit
    placed = with_saved(parts, saved)
    for one, (part, step) in zip(rows, ((part, step) for part in placed for step in part)):
        if one['adjustable']:
            why = stand_edit.check(part, step['no'], tuple(step['cabinet']['stand']))
            one['draw_off'] = why if why in stand_edit.DRAW_OFF else ''
    return {'revision': row['revision'], 'scenes': rows,
            'recheck': [one['step'] for one in before if one['step'] in numbers],
            'remake': {'needed': now != {n: list(v) for n, v in used.items()}, 'making': making}}


@router.post('/courses/{key}/stands/{step}/preview')
def preview(key: Key, step: Key, spot: Spot, admin=Depends(admin_user)):
    """그 자리에 세운 도착 정지 그림. 저장하지 않는다. 설 수 없으면 ok=false와 까닭(그림 없음)."""
    from ai import stand_edit
    row = course_of(key, admin)
    with store.tx() as db:
        parts = with_saved(auto_parts(row), saved_of(db, row))
    try:
        _, _, plan = checked(parts, step, spot.x, spot.y)
    except Refused as exc:
        if exc.body['code'] == 'stand_blocked':
            return {'ok': False, 'reason': exc.body['reason']}
        raise
    with _draw_lock:
        png, box, size = stand_edit.still_png(plan)
    return {'ok': True, 'stand': list(plan['stand']), 'reach': bool(plan['reach'] or not plan['work_point']),
            'image': stand_edit.data_url(png), 'box': list(box), 'size': list(size)}


@router.get('/courses/{key}/stands/{step}/image')
def image(key: Key, step: Key, admin=Depends(admin_user)):
    """지금 자리(저장한 자리, 없으면 자동 자리)의 정지 그림."""
    from ai import stand_edit
    row = course_of(key, admin)
    with store.tx() as db:
        parts = with_saved(auto_parts(row), saved_of(db, row))
    _, found = find(parts, step)
    why = adjustable(found)
    if why:
        error(409, 'not_adjustable', why)
    plan = found['cabinet']
    with _draw_lock:
        png, box, size = stand_edit.still_png(plan)
    return {'ok': True, 'stand': list(plan['stand']), 'reach': bool(plan['reach'] or not plan['work_point']),
            'image': stand_edit.data_url(png), 'box': list(box), 'size': list(size)}


def write(db, row, number, x, y, version, admin):
    """한 줄 저장. 기대한 row_version과 다르면 409(덮어쓰지 않는다)."""
    if version == 0:
        made = db.execute('''INSERT INTO wisync.scene_stands(manual_id, revision, step_no, stand_x, stand_y, saved_by)
                             VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING row_version''',
                          (row['manual'], row['revision'], number, round(x, 1), round(y, 1), admin['id'])).fetchone()
    else:
        made = db.execute('''UPDATE wisync.scene_stands SET stand_x=%s, stand_y=%s, saved_by=%s, saved_at=now(), row_version=row_version + 1
                             WHERE manual_id=%s AND revision=%s AND step_no=%s AND row_version=%s RETURNING row_version''',
                          (round(x, 1), round(y, 1), admin['id'], row['manual'], row['revision'], number, version)).fetchone()
    if not made:
        error(409, 'stand_changed', CHANGED, step=number)
    return made['row_version']


@router.put('/courses/{key}/stands/{step}')
def save(key: Key, step: Key, form: Save, admin=Depends(admin_user)):
    row = course_of(key, admin)
    with store.tx() as db:
        db.execute('SELECT 1 FROM wisync.manuals WHERE manual_id=%s FOR SHARE', (row['manual'],))  # 그사이 다시 승인하지 못하게
        current = db.execute('SELECT revision FROM wisync.manuals WHERE manual_id=%s', (row['manual'],)).fetchone()
        if current['revision'] != row['revision']:
            error(409, 'revision_changed', '다시 승인해서 판이 바뀌었어요. 새로 만든 자료에서 다시 해 주세요.')
        parts = with_saved(auto_parts(row), saved_of(db, row))
        _, _, plan = checked(parts, step, form.x, form.y)
        version = write(db, row, step, form.x, form.y, form.version, admin)
    return {'step': step, 'saved': [round(form.x, 1), round(form.y, 1)], 'version': version, 'reach': bool(plan['reach'] or not plan['work_point'])}


@router.put('/courses/{key}/stands')
def save_many(key: Key, form: Many, admin=Depends(admin_user)):
    """같은 작업 위치 단계에 한꺼번에(한 트랜잭션. 하나라도 틀리면 모두 저장하지 않는다)."""
    row = course_of(key, admin)
    if len({one.step for one in form.items}) != len(form.items):
        error(422, 'bad_step', '같은 단계가 두 번 들어 있어요.')
    with store.tx() as db:
        db.execute('SELECT 1 FROM wisync.manuals WHERE manual_id=%s FOR SHARE', (row['manual'],))
        parts = with_saved(auto_parts(row), saved_of(db, row))
        done = []
        for one in form.items:
            try:
                _, _, plan = checked(parts, one.step, one.x, one.y)
            except Refused as exc:
                raise Refused(exc.status, dict(exc.body, step=one.step, detail=f"{one.step}단계: {exc.body['detail']}")) from None
            done.append({'step': one.step, 'saved': [round(one.x, 1), round(one.y, 1)],
                         'version': write(db, row, one.step, one.x, one.y, one.version, admin),
                         'reach': bool(plan['reach'] or not plan['work_point'])})
    return {'items': done}


@router.delete('/courses/{key}/stands/{step}')
def reset(key: Key, step: Key, version: int, admin=Depends(admin_user)):
    """자동 위치로 되돌리기(저장한 줄을 지운다)."""
    row = course_of(key, admin)
    parts = auto_parts(row)
    _, found = find(parts, step)
    with store.tx() as db:
        gone = db.execute('''DELETE FROM wisync.scene_stands WHERE manual_id=%s AND revision=%s AND step_no=%s AND row_version=%s
                             RETURNING 1''', (row['manual'], row['revision'], step, version)).fetchone()
        if not gone:
            error(409, 'stand_changed', CHANGED, step=step)
    return {'step': step, 'saved': None, 'version': 0, 'stand': list(found['cabinet']['auto_stand']) if found.get('cabinet') else None}


@router.get('/courses/{key}/stands/{step}/same')
def same(key: Key, step: Key, x: float, y: float, admin=Depends(admin_user)):
    """같은 작업 위치(함체·칸·높이·가로 자리가 같은) 다른 단계와, 그 단계에 (x, y)를 쓰면 바뀌는 것."""
    from ai import scene_plan as sp
    from ai import stand_edit
    row = course_of(key, admin)
    with store.tx() as db:
        saved = saved_of(db, row)
        parts = with_saved(auto_parts(row), saved)
    _, base = find(parts, step)
    if adjustable(base):
        error(409, 'not_adjustable', adjustable(base))
    place = sp.location_key(base['cabinet'])
    out = []
    for part in parts:
        for other in part:
            if other['no'] == step or not other.get('cabinet') or other.get('operation') or sp.location_key(other['cabinet']) != place:
                continue
            reason = stand_edit.check(part, other['no'], (x, y))
            after = None if reason else sp.with_stand(other['cabinet'], (x, y))
            spot = saved.get(other['no'])
            out.append({'step': other['no'], 'title': other['title'], 'now': list(other['cabinet']['stand']),
                        'saved': bool(spot), 'version': spot['version'] if spot else 0, 'reason': reason,
                        'reach': bool(after and (after['reach'] or not after['work_point']))})
    return {'place': list(place), 'items': out}


@router.post('/courses/{key}/remake-video')
def remake(key: Key, admin=Depends(admin_user)):
    """위치를 반영해 영상만 다시 만든다. 새 자료(검토 전)를 만들고, 퀴즈와 확인·빼기 결정은 이 자료에서 옮겨 온다.
    만드는 동안과 실패했을 때 이 자료는 그대로다. 게시한 영상과 직원 기록도 바꾸지 않는다."""
    row = course_of(key, admin)
    if row['status'] not in ('review', 'published'):
        error(409, 'not_ready', '영상이 준비된 자료에서만 다시 만들 수 있어요.')
    with store.tx() as db:
        manual = db.execute('''SELECT m.status, m.revision FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                               WHERE m.manual_id=%s AND w.deleted_at IS NULL FOR UPDATE''', (row['manual'],)).fetchone()
        if not manual or manual['status'] != 'approved' or manual['revision'] != row['revision']:
            error(409, 'revision_changed', '다시 승인해서 판이 바뀌었어요. 새로 만든 자료에서 다시 해 주세요.')
        if courses.is_making(db, row['manual']):
            error(409, 'making', '이미 만들고 있어요. 끝난 뒤에 다시 해 주세요.')
        made = db.execute('INSERT INTO wisync.generations(manual_id, manual_revision) VALUES (%s, %s) RETURNING generation_id',
                          (row['manual'], row['revision'])).fetchone()['generation_id']
        db.execute('INSERT INTO wisync_server.generation_work(generation_id, source_generation_id) VALUES (%s, %s)', (made, key))
    courses.progress[made] = '순서를 기다리는 중'
    courses.wake.set()
    return JSONResponse({'id': str(made), 'source': str(key)}, status_code=202)
