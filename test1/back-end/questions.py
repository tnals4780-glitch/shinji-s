"""AI 매뉴얼 도우미: 질문을 LLM 담당의 connect.ask로 넘기고 답과 출처를 돌려준다. 화면은 ask.js.

매뉴얼에서 찾기와 답 쓰기는 ai/ai/rag.py가 한다. 여기서는 물어봐도 되는 매뉴얼인지 확인하고 결과를 화면에 쓸 모양으로 바꾼다.
rag는 올린 본인의 매뉴얼만 찾고 지웠는지는 보지 않는다. 그래서 둘 다 여기서 먼저 확인하고 이유를 알려 준다.
- 관리자: 자기가 올린 매뉴얼(확인 중인 것도).
- 직원: 지금 승인한 판으로 만든 교육 자료가 게시된 매뉴얼만. rag에는 올린 관리자의 id와 approved_only=True를 넘겨
  승인한 내용에서만 찾는다. 답의 checks(원문과 다르다고 확정한 값 등 관리자가 볼 것)는 보내지 않는다.
"""
import logging
import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import llm
import store
from auth import current_user
from values import differences

try:
    from ai import connect
    from ai.llm.local import LocalModelError
    from ai.manuals import ManualError
    client = connect.client()
except Exception:
    logging.exception('AI 매뉴얼 도우미: ai/ai/connect.py를 불러오지 못했어요. 나머지 기능은 그대로 쓸 수 있어요.')
    connect = None

router = APIRouter(prefix='/questions')
one_at_a_time = threading.Lock()  # AI는 한 번에 한 질문만 답한다
in_line = threading.BoundedSemaphore(5)  # 답하는 중인 것까지 5개만 받는다. 기다리는 요청이 쌓이면 다른 화면까지 느려진다
BUSY = 'AI가 다른 질문에 답하고 있어요. 잠시 뒤 다시 물어봐 주세요.'
WAIT = 30  # 앞 질문이 끝나기를 기다리는 시간(초)
NOT_LOADED = '질문 기능을 불러오지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.'
OFF = 'AI가 꺼져 있어요. 서버 PC에서 AI를 켠 뒤 다시 물어봐 주세요.'
MODEL_ERRORS = {
    'connection': OFF,
    'missing_model': 'AI 모델이 설치되지 않았어요. 서버 담당자에게 알려 주세요.',
    'timeout': '답이 너무 오래 걸려 멈췄어요. 잠시 뒤 다시 물어봐 주세요.',
}
NOT_READY = {
    'waiting': '아직 정리하는 중이에요', 'converting': '아직 정리하는 중이에요', 'unreadable': '읽지 못한 매뉴얼이에요',
}
# 직원이 물을 수 있는 매뉴얼: 승인했고, 지금 판으로 만든 교육 자료를 게시했다
PUBLISHED = '''m.status = 'approved' AND EXISTS (SELECT 1 FROM wisync.generations g WHERE g.manual_id = m.manual_id
                                               AND g.published_at IS NOT NULL AND g.manual_revision = m.revision)'''


MANUALS = f'''SELECT m.manual_id AS id, m.title AS process, m.version_label AS version, m.revision_date::text AS revision_date,
                    m.status, m.owner_account_id AS owner, m.outline,
                    coalesce(m.revision_date, m.created_at::date) AS dated, m.created_at AS created,
                    ({PUBLISHED}) AS published
             FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id AND w.deleted_at IS NULL'''


def is_admin(user):
    return user['role'] == 'admin'


def blocked(row, admin):
    """물어볼 수 없는 이유. 물어볼 수 있으면 빈 글자."""
    if not is_admin(admin):
        return '' if row['published'] else '게시한 교육 자료가 없는 매뉴얼이에요'
    if row['owner'] != admin['id']:
        return '다른 관리자가 올린 매뉴얼이에요'
    return NOT_READY.get(row['status']) or ('정리한 내용이 없어요' if not row['outline'] else '')


def ai_problem():
    """AI를 지금 쓸 수 없는 이유의 종류(MODEL_ERRORS의 이름 등). 쓸 수 있으면 빈 글자. 모델을 돌리지 않고 켜져 있는지만 본다."""
    if not connect:
        return 'not_loaded'
    try:
        client.check_model()
    except LocalModelError as err:
        return err.code
    return ''


def ai_note():
    """서버 상태와 매뉴얼 변환 화면에 보여 줄 이유. 쓸 수 있으면 빈 글자."""
    code = ai_problem()
    return code and {'connection': 'AI가 꺼져 있어요. 서버 PC에서 AI를 켜 주세요. 켜면 기다리던 매뉴얼을 저절로 이어서 정리해요.',
                     'missing_model': MODEL_ERRORS['missing_model']}.get(code, 'AI가 응답하지 않아요. 서버 담당자에게 알려 주세요.')


def model_error(code):
    return MODEL_ERRORS.get(code) or ('AI가 답을 만들지 못했어요. 다시 물어봐 주세요.' if code else '')


@router.get('')
def ready(admin=Depends(current_user)):
    """물어볼 매뉴얼 목록과 지금 AI를 쓸 수 있는지. 직원에게는 물을 수 있는 매뉴얼만 보인다."""
    problem = NOT_LOADED if not connect else model_error(ai_problem())
    rows = store.many(f'{MANUALS} {"" if is_admin(admin) else "WHERE " + PUBLISHED} ORDER BY m.manual_id DESC')
    found = []
    for row in rows:
        newer = [other for other in rows if other['process'] == row['process'] and not blocked(other, admin)
                 and (other['dated'], other['created']) > (row['dated'], row['created'])]
        found.append({'id': str(row['id']), 'process': row['process'], 'version': row['version'],
                      'revision_date': row['revision_date'], 'created': row['created'].timestamp(), 'approved': row['status'] == 'approved',
                      'blocked': blocked(row, admin),
                      'newer': max(newer, key=lambda one: (one['dated'], one['created']))['version'] if newer else ''})
    return {'problem': problem, 'manuals': found}


class Question(BaseModel):
    manual: int = Field(ge=1, lt=2**63)
    question: str = Field(max_length=2000)


@router.post('')
def ask(body: Question, admin=Depends(current_user)):
    if not connect:
        raise HTTPException(503, NOT_LOADED)
    row = store.one(f'{MANUALS} WHERE m.manual_id=%s', (body.manual,))
    if not row or (not is_admin(admin) and not row['published']):  # 직원에게는 게시하지 않은 매뉴얼이 없는 것과 같다
        raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요. 다른 매뉴얼을 골라 주세요.')
    if reason := blocked(row, admin):
        raise HTTPException(409, f'{reason}. 다른 매뉴얼을 골라 주세요.')
    if not in_line.acquire(blocking=False):
        raise HTTPException(429, BUSY)
    try:
        if not one_at_a_time.acquire(timeout=WAIT):
            raise HTTPException(429, BUSY)
        try:
            if is_admin(admin):
                result = connect.ask(store.tx, admin['id'], body.manual, store.clean(body.question).strip())
            else:
                result = connect.ask(store.tx, row['owner'], body.manual, store.clean(body.question).strip(), approved_only=True)
        finally:
            one_at_a_time.release()
    except ManualError as err:
        code = err.code
        if code == 'invalid_question':
            raise HTTPException(400, '질문을 1자 이상 400자 이하로 적어 주세요.') from None
        if code == 'not_found':
            raise HTTPException(404, '매뉴얼을 찾지 못했어요. 다른 매뉴얼을 골라 주세요.') from None
        logging.warning('AI 매뉴얼 도우미: %s', err)
        raise HTTPException(503, model_error(err.detail)) from None
    finally:
        in_line.release()
    work = store.one('SELECT sections FROM wisync_server.manual_work WHERE manual_id=%s', (body.manual,))
    outline, origin = llm.divided(row['outline'], work['sections']), llm.source_of(work['sections'])

    def shown(one, **extra):
        return {'step': one['step_no'], 'page': one['page'], 'title': one['title'], **extra}

    def source(one):
        step = outline[one['step_no'] - 1] if one['step_no'] <= len(outline) else {}
        # 아직 확인하지 않은 문구, 원문과 다른 값, 다르지만 확정한 값. 답을 믿기 전에 봐야 한다
        checks = [*step.get('issues', []), *(f'{value}: {step["confirmed"][value]} (확정한 사유)' if value in step.get('confirmed', {})
                  else f'{value}: {why}' for value, why in (differences(step, origin(step)) if step else []))]
        # 주의사항은 매뉴얼에 적힌 그대로다. AI가 고쳐 쓰지 않도록 답에 섞지 않고 따로 보낸다. 주의사항만 있는 단계는 detail이 비어 있다
        return shown(one, detail=one['detail'], quote=one['quote'], caution=one.get('caution', step.get('caution', '')),
                     checks=checks if is_admin(admin) else [])

    return {
        # 매뉴얼은 이미 골랐으므로 choose_document는 "무엇의 순서인지 모르겠다"는 뜻이다
        'status': 'unclear' if result.status == 'choose_document' else result.status,
        # AI가 쓴 답은 한 줄이고, 그 아래 줄은 sources에도 있는 주의사항이다
        'answer': result.answer.split('\n')[0] if result.generated else result.answer,
        'generated': result.generated, 'cautions_only': getattr(result, 'cautions_only', False), 'approved': row['status'] == 'approved',
        'sources': [source(one) for one in result.sources],
        'omitted': [shown(one, reason=one['reason']) for one in result.omitted],
    }
