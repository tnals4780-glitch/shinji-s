"""내용 확인: 고친 단계 저장, 승인, 검수 기록. 관리자만 쓴다. 화면은 review.js, edit.js."""
import csv
import io
import json
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from auth import admin_user
from llm import Step
from manuals import detail, flat, issue_count
from store import repo

router = APIRouter(prefix='/manuals')
TEXTS = {'title': '제목', 'detail': '작업 설명', 'part': '부품', 'tool': '공구', 'spec': '규격',
         'condition': '적용 조건', 'direction': '방향', 'caution': '주의사항', 'quote': '원문 근거', 'locator': '원문 위치'}
UNIT = r'N\s*[·⋅.*/-]?\s*m|kgf\s*[·⋅.*/-]?\s*c?m|lbf\s*[·⋅.*/-]?\s*(?:ft|in)|mm|cm|kg|℃|°C|%|kV|V|A|Hz'
VALUE = re.compile(rf'(?<![A-Za-z0-9.])(?:[A-Za-z]{{1,4}}-?)?\d+(?:[.,]\d+)*(?:\s*(?:{UNIT})(?![A-Za-z]))?', re.I)


class Review(BaseModel):
    steps: list[Step] = Field(max_length=5000)
    revision: int
    approve: bool = False
    without_held: bool = False


def in_source(value, quote):
    """값의 숫자가 원문에 따로 떨어져 있고, 단위도 원문에 있는지. '4'가 '40' 안에 있는 것은 치지 않는다."""
    number = re.match(r'(?:[A-Za-z]{1,4}-?)?\d+(?:[.,]\d+)*', value)[0]
    before = r'(?<![A-Za-z0-9])'
    if number[0].isdigit():  # 1.4의 4, 1,500의 500은 다른 값이다. 'M10,5EA'의 쉼표는 나열이다
        before += r'(?<![0-9]\.)' + (r'(?<![0-9],)' if re.match(r'\d{3}(?!\d)', number) else '')
    found = re.search(rf'{before}{re.escape(number)}(?![0-9]|\.[0-9]|,[0-9]{{3}}(?![0-9]))', quote, re.I)
    return bool(found) and flat(value[len(number):]) in flat(quote)


def values(step):
    text = '\n'.join(step[key] for key in ('title', 'detail', 'part', 'tool', 'spec', 'condition', 'direction', 'caution'))
    return list(dict.fromkeys(' '.join(value.split()) for value in VALUE.findall(text)))


def is_held(step):
    return bool(step['holds'])


def check_steps(old, new, sections):
    """새 단계 목록을 확인하고 (정리한 목록, 원문과 다른 값, 기록할 일)을 돌려준다."""
    texts = {section['locator']: flat(section['text']) for section in sections}
    left = list(old)
    result, mismatches, log = [], [], []
    for number, step in enumerate(new, 1):
        step = {**step, **{key: step[key].strip() for key in TEXTS}}
        if not step['title'] or not step['detail'] or not step['quote']:
            raise HTTPException(400, f'{number}단계의 작업 제목, 작업 설명, 원문 근거를 적어 주세요.')
        if step['locator'] not in texts:
            raise HTTPException(400, f'{number}단계의 원문 위치를 골라 주세요.')
        if flat(step['quote']) not in texts[step['locator']]:
            raise HTTPException(400, f"{number}단계의 원문 근거가 {step['locator']}에 없어요. 원문 글자를 그대로 넣어 주세요.")
        before = next((one for one in left if (one['locator'], one['quote']) == (step['locator'], step['quote'])), None)
        if before:
            left.remove(before)
        base = before or Step(title='', detail='', quote='', locator='').model_dump()
        # 확인할 문구는 LLM이 준 것만 남긴다. 화면은 해결한 문구를 빼고 보낸다
        step['issues'] = [issue for issue in base['issues'] if issue in step['issues']]
        step['holds'] = {issue: reason.strip()[:500] for issue, reason in step['holds'].items()
                         if issue in step['issues'] and reason.strip()}
        found = values(step)
        step['confirmed'] = {value: reason.strip()[:500] for value, reason in step['confirmed'].items()
                             if value in found and reason.strip()}
        mismatches += [{'step': number, 'title': step['title'], 'value': value, 'message': '원문 근거에 없는 값이에요.'}
                       for value in found if value not in step['confirmed'] and not in_source(value, step['quote'])]

        def note(action, item='', was='', now='', reason=''):
            log.append((action, number, step['title'], item, was, now, reason, step['locator']))

        if not before:
            note('단계 추가', now=step['detail'])
        edits = [key for key in TEXTS if before and base[key] != step[key]]
        for key in edits:
            note('수정', TEXTS[key], base[key], step[key])
        for issue in base['issues']:
            if issue not in step['issues']:
                note('확인', issue, now=step['spec'] if 'spec' in edits else step['detail'])
        for issue, reason in step['holds'].items():
            if base['holds'].get(issue) != reason:
                note('보류', issue, reason=reason)
        for value, reason in step['confirmed'].items():
            if base['confirmed'].get(value) != reason:
                note('원문과 다른 값 확정', now=value, reason=reason)
        result.append(step)
    if len(result) < len(old):
        raise HTTPException(400, '단계 수가 줄었어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    return result, mismatches, log


@router.put('/{key}/review')
def review(key: str, form: Review, admin=Depends(admin_user)):
    row = repo.one('SELECT status, revision, outline, sections FROM manuals WHERE manual_id=?', (key,), ('outline', 'sections'))
    if not row:
        raise HTTPException(404, '작업을 찾지 못했어요. 이미 지웠을 수 있어요.')
    if row['status'] not in ('draft', 'needs_review', 'approved'):
        raise HTTPException(409, '아직 내용을 확인할 수 있는 상태가 아니에요.')
    stale = HTTPException(409, '다른 창에서 먼저 고쳤어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    if row['revision'] != form.revision:
        raise stale
    outline, mismatches, log = check_steps(row['outline'], [step.model_dump() for step in form.steps], row['sections'])
    if mismatches:
        return JSONResponse({'detail': '원문과 다른 값이 있어요. 사유를 적고 확정해 주세요.', 'code': 'source_mismatch',
                             'mismatches': mismatches}, status_code=422)
    now = time.time()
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
    text = json.dumps(outline, ensure_ascii=False)
    with repo.connect(write=True) as db:
        done = db.execute('UPDATE manuals SET outline=?, status=?, revision=revision+1, reviewed=? WHERE manual_id=? AND revision=?',
                          (text, status, now, key, form.revision)).rowcount
        if not done:
            raise stale
        if form.approve:
            db.execute('INSERT INTO approved_snapshots(manual_id, revision, outline, created) VALUES (?,?,?,?)',
                       (key, form.revision + 1, text, now))
        db.executemany('''INSERT INTO review_log(manual_id, revision, created, actor_username, action, step, title, item,
                                                 old_value, new_value, reason, locator)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                       [(key, form.revision + 1, now, admin['username'], *line) for line in log])
    return detail(key)


def safe_cell(value):
    """엑셀이 수식으로 읽지 않게 한다."""
    value = '' if value is None else str(value)
    return "'" + value if re.match(r'\s*[=+@-]', value) else value


@router.get('/{key}/review-log.csv')
def review_log(key: str, admin=Depends(admin_user)):
    detail(key)
    rows = repo.many('''SELECT l.*, coalesce(m.name, '') AS name FROM review_log l
                        LEFT JOIN members m ON m.username=l.actor_username
                        WHERE l.manual_id=? ORDER BY l.review_log_id''', (key,))
    out = io.StringIO()
    sheet = csv.writer(out)
    sheet.writerow(['일시', '담당자', '이메일', '한 일', '단계', '작업 제목', '항목', '전 값', '새 값', '사유', '원문 위치'])
    for row in rows:
        when = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(row['created']))
        sheet.writerow([safe_cell(value) for value in (when, row['name'], row['actor_username'], row['action'], row['step'], row['title'],
                                                       row['item'], row['old_value'], row['new_value'], row['reason'], row['locator'])])
    return Response('\ufeff' + out.getvalue(), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="review-log.csv"'})


@router.get('/{key}/analysis.json')
def analysis(key: str, admin=Depends(admin_user)):
    row = repo.one('''SELECT m.process, m.version, m.revision_date, m.filename, s.revision, s.created, s.outline
                      FROM approved_snapshots s JOIN manuals m ON m.manual_id=s.manual_id
                      WHERE s.manual_id=? ORDER BY s.revision DESC LIMIT 1''', (key,), ('outline',))
    if not row:
        raise HTTPException(404, '아직 승인한 내용이 없어요.')
    return Response(json.dumps(row, ensure_ascii=False, indent=2), media_type='application/json',
                    headers={'Content-Disposition': 'attachment; filename="analysis.json"'})
