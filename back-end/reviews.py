"""내용 확인: 고친 단계 저장, 승인, 확인 기록. 관리자만 쓴다. 화면은 review.js, edit.js."""
import csv
import difflib
import io
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import store
from auth import Key, admin_user
from llm import Step
from manuals import detail, issue_count, together
from values import differences, flat

router = APIRouter(prefix='/manuals')
TEXTS = {'title': '제목', 'detail': '작업 설명', 'part': '부품', 'tool': '공구', 'spec': '규격',
         'condition': '적용 조건', 'direction': '방향', 'caution': '주의사항', 'quote': '원문 근거', 'locator': '원문 위치'}


class Known(Step):
    id: int = 0  # 이 저장 번호에서 몇 번째 단계였는지. 새로 넣은 단계는 0이다


class Removed(BaseModel):
    id: int  # 이 저장 번호에서 몇 번째 단계였는지
    reason: str = Field(max_length=500)


class Review(BaseModel):
    steps: list[Known] = Field(max_length=5000)
    revision: int
    approve: bool = False
    without_held: bool = False
    removed: list[Removed] = Field([], max_length=5000)  # 관리자가 지운 단계. 여기에 없는데 빠진 단계가 있으면 저장하지 않는다
    together: bool = False  # 여러 단계를 목록으로 보고 한꺼번에 확인했다


def is_held(step):
    return bool(step['holds'])


def pair_steps(old, new, removed=()):
    """새 단계마다 고치기 전의 단계 번호를 찾는다. 새로 넣은 단계는 None이다. 원문 근거나 위치를 고쳐도 같은 단계로 알아본다."""
    left = {number: step for number, step in enumerate(old, 1) if number not in removed}
    pairs = []
    for step in new:
        number = step.pop('id')
        pairs.append(number if left.pop(number, None) else None)
    for place, step in enumerate(new):  # id를 모르는 예전 화면에서 보낸 것은 원문이 같은 단계를 찾는다
        same = pairs[place] is None and next((number for number, one in left.items()
                                              if (one['locator'], one['quote']) == (step['locator'].strip(), step['quote'].strip())), None)
        if same:
            left.pop(same)
            pairs[place] = same
    if left:  # 지운다고 하지 않은 단계가 조용히 사라지지 않게 한다
        raise HTTPException(409, f'{min(left)}단계를 찾지 못했어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    return pairs


def moved(pairs):
    """다른 단계와 앞뒤가 바뀐 단계의 고치기 전 번호. 앞 단계를 지우거나 새로 넣어서 번호만 달라진 것은 뺀다."""
    now = [number for number in pairs if number]
    same = difflib.SequenceMatcher(None, sorted(now), now, autojunk=False).get_matching_blocks()
    return set(now) - {now[place] for block in same for place in range(block.b, block.b + block.size)}


def check_steps(old, new, sections, every, removed):
    """새 단계 목록을 확인하고 (정리한 목록, 원문과 다른 값, 기록할 일)을 돌려준다.

    원문과 다른 값은 고치거나 항목을 확인한 단계에서만 알리고, 승인할 때(every)는 보류해서 뺄 단계만 빼고 모두 알린다.
    확인할 때 함께 알려야, 확정한 단계가 승인할 때 다시 나오지 않는다.
    """
    texts = {section['locator']: flat(section['text']) for section in sections}
    result, mismatches, log = [], [], []
    for number, reason in sorted(removed.items()):
        if not 1 <= number <= len(old):
            raise HTTPException(409, '지울 단계를 찾지 못했어요. 화면을 새로 고친 뒤 다시 해 주세요.')
        if not reason:
            raise HTTPException(400, f'{number}단계를 지우는 이유를 적어 주세요.')
        gone = old[number - 1]
        # 기록의 동작은 데이터베이스가 받는 낱말만 쓸 수 있어 '수정'으로 적는다. 지운 글은 여기에만 남으므로 모두 적는다
        log.append(('수정', number, gone['title'], '단계 지우기', '\n'.join(f'{name}: {gone[key]}' for key, name in TEXTS.items() if gone[key]),
                    '', reason, gone['locator']))
    if any(step['id'] in removed for step in new):  # 지운 단계를 새 단계로 다시 넣으면 확인할 항목이 빠진다
        raise HTTPException(400, '지운 단계가 저장할 내용에 그대로 있어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    if not new:
        raise HTTPException(400, '단계를 모두 지울 수는 없어요. 하나는 남겨 주세요.')
    pairs = pair_steps(old, new, removed)
    # 확인할 항목이 남은 단계를 지우고 같은 원문으로 새로 넣으면, 확인하지 않은 채 항목만 없어진다
    unchecked = {(old[number - 1]['locator'], flat(old[number - 1]['quote'])): number for number in removed if old[number - 1]['issues']}
    for was_number, step in zip(pairs, new):
        number = None if was_number else unchecked.get((step['locator'].strip(), flat(step['quote'])))
        if number:
            raise HTTPException(400, f'지운 {number}단계에 확인할 항목이 남아 있어서 같은 원문으로 새 단계를 넣을 수 없어요. '
                                     '"지운 단계 되돌리기"를 눌러 그 단계를 고치고, 새로 넣은 단계는 지워 주세요.')
    shuffled = moved(pairs)
    for number, (was_number, step) in enumerate(zip(pairs, new), 1):
        before = old[was_number - 1] if was_number else None
        step = {**step, **{key: step[key].strip() for key in TEXTS}}
        if not step['title'] or not step['quote']:
            raise HTTPException(400, f'{number}단계의 작업 제목과 원문 근거를 적어 주세요.')
        if not step['detail'] and before and before['detail'].strip():
            raise HTTPException(400, f'{number}단계의 작업 설명을 적어 주세요. 있던 설명은 비울 수 없어요.')
        if not step['detail'] and not step['caution']:
            raise HTTPException(400, f'{number}단계의 작업 설명이나 주의사항을 적어 주세요.')
        if step['locator'] not in texts:
            raise HTTPException(400, f'{number}단계의 원문 위치를 골라 주세요.')
        if flat(step['quote']) not in texts[step['locator']]:
            raise HTTPException(400, f"{number}단계의 원문 근거가 {step['locator']}에 없어요. 원문 글자를 그대로 넣어 주세요.")
        base = before or Step(title='', detail='', quote='', locator='').model_dump()
        # 확인할 문구는 LLM이 준 것만 남긴다. 화면은 해결한 문구를 빼고 보낸다
        step['issues'] = [issue for issue in base['issues'] if issue in step['issues']]
        step['holds'] = {issue: reason.strip()[:500] for issue, reason in step['holds'].items()
                         if issue in step['issues'] and reason.strip()}
        found, reasons = differences(step), step['confirmed']
        step['confirmed'] = {value: step['confirmed'][value].strip()[:500] for value, _ in found
                             if step['confirmed'].get(value, '').strip()}
        if (every and not is_held(step)) or not before or any(base[key] != step[key] for key in (*TEXTS, 'issues', 'confirmed')):
            mismatches += [{'step': number, 'title': step['title'], 'value': value, 'message': message}
                           for value, message in found if value not in step['confirmed']]
        edits = [key for key in TEXTS if before and base[key] != step[key]]
        # 고치지 않고 그대로 확인하면 왜 그대로 써도 되는지 사유를 받는다
        kept = {} if edits else {issue: reasons.get(issue, '').strip()[:500] for issue in base['issues'] if issue not in step['issues']}
        mismatches += [{'step': number, 'title': step['title'], 'value': issue, 'kept': True,
                        'message': '내용을 고치지 않았어요. 그대로 써도 되는 이유를 적어 주세요.'} for issue, reason in kept.items() if not reason]

        def note(action, item='', was='', now='', reason=''):
            log.append((action, number, step['title'], item, was, now, reason, step['locator']))

        if not before:
            note('단계 추가', now=step['detail'] or step['caution'])
        if was_number in shuffled:
            note('수정', '단계 순서', f'{was_number}단계', f'{number}단계')
        for key in edits:
            note('수정', TEXTS[key], base[key], step[key])
        for issue in base['issues']:
            if issue not in step['issues']:
                note('확인', issue, now=step['spec'] if 'spec' in edits else step['detail'] or step['caution'], reason=kept.get(issue, ''))
        for issue, reason in step['holds'].items():
            if base['holds'].get(issue) != reason:
                note('보류', issue, reason=reason)
        for value, reason in step['confirmed'].items():
            if base['confirmed'].get(value) != reason:
                note('원문과 다른 값 확정', now=value, reason=reason)
        result.append(step)
    return result, mismatches, log


@router.put('/{key}/review')
def review(key: Key, form: Review, admin=Depends(admin_user)):
    row = store.one('''SELECT m.status, m.outline, m.revision, w.sections FROM wisync.manuals m
                       JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                       WHERE m.manual_id=%s AND w.deleted_at IS NULL''', (key,))
    if not row:
        raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.')
    if row['status'] not in ('draft', 'needs_review', 'approved'):
        raise HTTPException(409, '아직 내용을 확인할 수 있는 상태가 아니에요.')
    stale = HTTPException(409, '다른 창에서 먼저 고쳤어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    if row['revision'] != form.revision:
        raise stale
    if form.together:
        known = dict(enumerate(row['outline'], 1))
        for step in form.steps:
            base = known.get(step.id)
            if base and not set(base['issues']) - set(step.issues) <= set(together(base)):
                raise HTTPException(409, f'{step.id}단계는 수치가 있거나 원문과 다른 곳이 있어요. 하나씩 확인해 주세요.')
    outline, mismatches, log = check_steps(row['outline'], store.clean([step.model_dump() for step in form.steps]),
                                           row['sections'], form.approve,
                                           {one.id: store.clean(one.reason).strip() for one in form.removed})
    if mismatches:
        return JSONResponse({'detail': '사유가 필요한 항목이 있어요. 사유를 적고 확정해 주세요.', 'code': 'source_mismatch',
                             'mismatches': mismatches}, status_code=422)
    if not form.approve and outline == row['outline']:
        return detail(key)  # 바뀐 것이 없으면 승인한 상태를 그대로 둔다
    status = 'needs_review' if any(step['issues'] for step in outline) else 'draft'
    if form.approve:
        if issue_count(outline):
            raise HTTPException(409, f'아직 확인하지 않은 항목이 {issue_count(outline)}개 있어요.')
        held = [step for step in outline if is_held(step)]
        if held and not form.without_held:
            raise HTTPException(409, '보류한 항목이 있어요. 보류한 내용은 빼고 만들지 골라 주세요.')
        if len(held) == len(outline):
            raise HTTPException(409, '모든 단계가 보류 중이라 만들 내용이 없어요.')
        status = 'approved'
        log.append(('승인', None, '', f'보류한 단계 {len(held)}개 제외' if held else '', '', '', '', ''))
    with store.tx() as db:
        # 저장 번호가 그대로일 때만 저장한다. 그사이 다른 사람이 저장했으면 덮어쓰지 않는다
        if not db.execute('''UPDATE wisync.manuals SET outline=%s, status=%s, revision=revision+1
                             WHERE manual_id=%s AND revision=%s AND EXISTS (SELECT 1 FROM wisync_server.manual_work w
                                   WHERE w.manual_id=manuals.manual_id AND w.deleted_at IS NULL)''',
                          (store.as_json(outline), status, key, form.revision)).rowcount:
            raise stale
        if form.approve:
            db.execute('INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, %s, %s)',
                       (key, form.revision + 1, store.as_json(outline)))
        db.cursor().executemany('''INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action, step, title, item,
                                                                 old_value, new_value, reason, locator)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                                [(key, form.revision + 1, admin['id'], *line) for line in log])
    return detail(key)


def safe_cell(value):
    """엑셀이 수식으로 읽지 않게 한다."""
    value = '' if value is None else str(value)
    return "'" + value if re.match(r'\s*[=+@-]', value) else value


@router.get('/{key}/review-log.csv')
def review_log(key: Key, admin=Depends(admin_user)):
    detail(key)
    rows = store.many('''SELECT l.*, a.admin_login_id AS actor FROM wisync.review_logs l
                         JOIN wisync.user_accounts a ON a.account_id = l.actor_account_id
                         WHERE l.manual_id=%s ORDER BY l.review_log_id''', (key,))
    out = io.StringIO()
    sheet = csv.writer(out)
    sheet.writerow(['일시', '담당자', '한 일', '단계', '작업 제목', '항목', '전 값', '새 값', '사유', '원문 위치'])
    for row in rows:
        when = row['created_at'].astimezone().strftime('%Y-%m-%d %H:%M:%S')
        sheet.writerow([safe_cell(value) for value in (when, row['actor'], row['action'], row['step'], row['title'],
                                                       row['item'], row['old_value'], row['new_value'], row['reason'], row['locator'])])
    return Response('\ufeff' + out.getvalue(), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="review-log.csv"'})


@router.get('/{key}/analysis.json')
def analysis(key: Key, admin=Depends(admin_user)):
    detail(key)
    row = store.one('''SELECT m.title AS process, m.version_label AS version, m.revision_date::text AS revision_date,
                              m.source_filename AS filename, s.revision, extract(epoch FROM s.created_at)::float8 AS created, s.outline
                       FROM wisync.approved_outlines s JOIN wisync.manuals m ON m.manual_id = s.manual_id
                       WHERE s.manual_id=%s ORDER BY s.revision DESC LIMIT 1''', (key,))
    if not row:
        raise HTTPException(404, '아직 승인한 내용이 없어요.')
    return Response(json.dumps(row, ensure_ascii=False, indent=2), media_type='application/json',
                    headers={'Content-Disposition': 'attachment; filename="analysis.json"'})
