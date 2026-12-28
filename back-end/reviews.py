"""내용 확인: 고친 단계 저장, 승인, 확인 기록. 관리자만 쓴다. 화면은 review.js, edit.js.

제목과 주의사항은 원문 그대로 두고 고치지 않는다. 고칠 수 있는 것은 내용과 부품·공구·규격 같은 칸이다.
"""
import csv
import io
import json
import re
from bisect import bisect_left, bisect_right
from itertools import accumulate

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import store
from ai.llm.pdf_parts import parts_of, whole_sentences
from ai.manuals import TITLE_LIMIT
from auth import Key, admin_user
from llm import Step
from manuals import detail, divided, issue_count, source_parts
from values import differences, flat, not_in, values

router = APIRouter(prefix='/manuals')
LOCKED = {'title': '제목은', 'caution': '주의사항은'}
TEXTS = {'title': '제목', 'detail': '내용', 'part': '부품', 'tool': '공구', 'spec': '규격',
         'condition': '적용 조건', 'direction': '방향', 'caution': '주의사항', 'quote': '원문 근거', 'locator': '원문 위치'}


class Review(BaseModel):
    steps: list[Step] = Field(max_length=5000)
    revision: int
    approve: bool = False
    without_held: bool = False


def is_held(step):
    return bool(step['holds'])


def has_spec(text, spec):
    """규격이 글에 있는지. M8과 M80, 2.5와 12.5는 다른 규격이다. "M8, M10"처럼 여러 값이면 모두 있어야 한다."""
    literal, found = re.escape(' '.join(spec.split())), values(spec)
    return bool(literal and (re.search(rf'(?<![A-Za-z0-9])(?<!\d[.,]){literal}(?![A-Za-z0-9]|[.,]\d)', ' '.join(text.split()))
                             or found and not not_in(found, values(text))))


def source_rows(section, quote):
    """근거가 든 원문의 행 전체. 원문에 없으면 빈 글자.

    행이나 문장의 일부만 남기면 제목이 잘리거나 주의사항이 내용으로 바뀌므로 통째로 넣는다.
    """
    rows, wanted = [flat(row) for row in section['text'].splitlines()], ''.join(map(flat, quote.splitlines()))
    text, starts, found = ''.join(rows), [0, *accumulate(map(len, rows))], []
    at = text.find(wanted)
    while at >= 0:
        end = at + len(wanted)
        first, last = bisect_right(starts, at), bisect_left(starts, end)
        found.append(((starts[first - 1], starts[last]) != (at, end), first, last))  # 행 전체와 같은 자리를 먼저 쓴다
        at = text.find(wanted, at + 1)
    return whole_sentences(section, *min(found)[1:]).strip() if found else ''


def take(left, step):
    """원문 근거, 제목, 주의사항이 그대로인 단계를 left에서 꺼낸다. 없으면 None."""
    for index, one in enumerate(left):
        if (one['locator'] == step['locator'] and all(one[key].strip() == step[key] for key in LOCKED)
                and flat(one['quote']) == flat(step['quote'])):
            return left.pop(index)


def from_source(number, step, left, old, places):
    """(제목과 주의사항을 원문에서 가져온 단계, 그 전 단계). 더하거나 원문 근거를 바꾼 단계면 전 단계가 None이다."""
    locator, section = step['locator'], places.get(step['locator'])
    if not flat(step['quote']):
        raise HTTPException(400, f'{number}단계의 원문 근거를 적어 주세요.')
    if not section:
        raise HTTPException(400, f'{number}단계의 원문 위치를 골라 주세요.')
    same = next((one for one in left if one['locator'] == locator and flat(one['quote']) == flat(step['quote'])), None)
    if same and (step['title'] or step['caution']):  # 원문에서 다시 가져올 단계는 둘 다 비워 보낸다
        for key, name in LOCKED.items():
            if step[key] != same[key].strip():
                raise HTTPException(400, f'{number}단계의 {name} 원문 그대로 두어야 해서 고칠 수 없어요. 내용은 고칠 수 있어요.')
    quote = source_rows(section, step['quote'])
    if not quote:
        raise HTTPException(400, f'{number}단계의 원문 근거가 {locator}에 없어요. 원문 글자를 그대로 넣어 주세요.')
    if same:
        left.remove(same)
    parts = parts_of(section, quote, '\n'.join(one['caution'] for one in old if one['locator'] == locator))
    return {**step, 'quote': quote, 'title': parts.title[:TITLE_LIMIT].rstrip(), 'caution': parts.caution,
            'detail': step['detail'] or parts.detail}, same


def lost_caution(left, old, new, places):
    """근거를 바꾼 단계(left)에 있었는데 이제 어느 단계의 근거에도 없는 주의사항. 다른 단계로 옮긴 것은 괜찮다."""
    def quoted(steps, locator):
        return flat('\n'.join(step['quote'] for step in steps if step['locator'] == locator))

    for step in left:
        texts = quoted(old, step['locator']), flat(places[step['locator']]['text'])
        after = quoted(new, step['locator'])
        for line in filter(flat, step['caution'].splitlines()):
            if after.count(flat(line)) < min(text.count(flat(line)) for text in texts):
                return line.strip()
    return ''


def check_steps(old, new, sections, every=False):
    """새 단계 목록을 확인하고 (정리한 목록, 원문과 다른 값, 기록할 일)을 돌려준다.

    원문과 다른 값은 고치거나 항목을 확인한 단계에서만 알리고, 승인할 때(every)는 보류해서 뺄 단계만 빼고 모두 알린다.
    확인할 때 함께 알려야, 확정한 단계가 승인할 때 다시 나오지 않는다.
    """
    places = {section['locator']: section for section in sections}
    left, result, mismatches, log = list(old), [], [], []
    new = [{**step, **{key: step[key].strip() for key in TEXTS}} for step in new]
    # 그대로인 단계부터 짝을 지어야, 같은 근거로 더한 단계를 고친 단계로 잘못 보지 않는다
    for number, (step, before) in enumerate([(step, take(left, step)) for step in new], 1):
        if not before:
            step, before = from_source(number, step, left, old, places)
            before = before or take(left, step)
        if before and flat(before['quote']) == flat(step['quote']):
            step['quote'] = before['quote']  # 띄어쓰기만 다른 근거는 고친 것으로 남기지 않는다
        base = before or Step(title='', detail='', quote='', locator='').model_dump()
        if not step['detail'] and (base['detail'] or not step['caution']):
            raise HTTPException(400, f'{number}단계의 내용을 적어 주세요.')
        spec, old_spec = step['spec'], base['spec']
        spec_changed = spec.split() != old_spec.split()
        detail_changed_with_spec = step['detail'] != base['detail'] and has_spec(base['detail'], spec)
        if spec and (spec_changed or detail_changed_with_spec):
            # 근거를 바꾼 단계의 규격은 고칠 수 없는 원문 제목에만 있을 수 있다
            if not has_spec(step['detail'], spec) and (before or not has_spec(step['quote'], spec)):
                raise HTTPException(400, f'{number}단계의 규격과 내용이 달라요. 전체 내용 보기·수정에서 두 값을 맞춰 주세요.')
            if spec_changed and step['detail'] == base['detail'] and has_spec(step['detail'], old_spec) and not has_spec(spec, old_spec):
                raise HTTPException(400, f'{number}단계 내용에 이전 규격이 남아 있어요. 전체 내용 보기·수정에서 확인해 주세요.')
        # 확인할 문구는 LLM이 준 것만 남긴다. 화면은 해결한 문구를 빼고 보낸다
        step['issues'] = [issue for issue in base['issues'] if issue in step['issues']]
        step['holds'] = {issue: reason.strip()[:500] for issue, reason in step['holds'].items()
                         if issue in step['issues'] and reason.strip()}
        found, reasons = differences(step, source_parts(step, places)), step['confirmed']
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
            note('단계 추가', now=step['detail'])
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
    if len(result) < len(old):
        raise HTTPException(400, '단계 수가 줄었어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    if lost := lost_caution(left, old, result, places):
        raise HTTPException(400, f'원문 근거를 바꾸면서 주의사항이 빠졌어요: 「{lost[:80]}」 주의사항은 지울 수 없으니, '
                                 '이 글이 든 원문 근거를 그대로 두거나 다른 단계의 근거에 넣어 주세요.')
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
    old = divided(row['outline'], {section['locator']: section for section in row['sections']})
    outline, mismatches, log = check_steps(old, store.clean([step.model_dump() for step in form.steps]), row['sections'], form.approve)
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
