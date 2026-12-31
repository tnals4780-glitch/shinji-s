"""내용 확인: 고친 단계 저장, 승인, 확인 기록. 관리자만 쓴다. 화면은 review.js, edit.js.

글자로 읽은 단계의 제목과 주의사항은 고치지 못한다. 그림에서 읽은 단계는 "판독 고치기"(fix_reading)로 보낼 때만 고친다.
글자로 읽은 단계를 지우고 같은 원문으로 다시 넣을 때도 지운 단계의 제목과 주의사항을 그대로 써야 한다.
"""
import csv
import difflib
import io
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt

import doc_notes
import pictures
import store
from auth import Key, admin_user
from llm import IMAGE_SUFFIX, MAX_PICTURES, PictureIds, Step, divided, source_of
from manuals import detail, issue_count, read_from_image, together
from values import differences, flat

router = APIRouter(prefix='/manuals')
TEXTS = {'title': '제목', 'detail': '작업 설명', 'part': '부품', 'tool': '공구', 'spec': '규격',
         'condition': '적용 조건', 'direction': '방향', 'caution': '주의사항', 'quote': '원문 근거', 'locator': '원문 위치'}

LOCKED = {'title': '제목은', 'caution': '주의사항은'}
AGAIN = '있던 단계의 제목으로 같은 원문을 다시 넣음'
PICTURES = '그림 번호'
GONE_PICTURES = '지운 단계의 그림 번호'  # 기록에서 '단계 지우기' 다음 줄들 가운데 하나
ALL_OUT = '그림을 모두 뺌'  # GONE_PICTURES의 전 값. 그림을 일부러 모두 뺀 단계를 지웠다
LEFT_PICTURES = '되살리지 못한 그림 번호'  # 지운 단계들의 그림만으로 한 단계에 넣을 수를 넘었다
UNCHECKED = '지운 단계의 확인할 항목'  # 기록에서 '단계 지우기' 바로 다음 줄들. 사유는 보류한 까닭이다


class Known(Step):
    id: int = 0  # 이 저장 번호에서 몇 번째 단계였는지. 새로 넣은 단계는 0이다
    pictures: PictureIds | None = None  # 보내지 않으면(그림 번호를 모르는 화면) 있던 번호를 그대로 둔다
    fix_reading: bool = False  # 그림에서 잘못 읽은 제목이나 주의사항을 관리자가 고친다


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


def picture_names(step):
    return ', '.join(map(str, step['pictures']))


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


def fields_text(step):
    """기록에 남길 단계의 모든 칸. 둘째 줄부터 두 칸 들여써서, 글 안에 '주의사항: '이 있어도 read_fields가 칸을 헷갈리지 않는다."""
    return '\n'.join(f'{name}: {step[key]}'.replace('\n', '\n  ') for key, name in TEXTS.items() if step[key])


def read_fields(text):
    """fields_text가 적은 글을 다시 칸으로 나눈다. 들여쓰지 않은 예전 기록도 칸의 차례로 읽는다."""
    names, step, place = list(TEXTS), dict.fromkeys(TEXTS, ''), -1
    for line in text.split('\n'):
        found = next((at for at in range(place + 1, len(names)) if line.startswith(f'{TEXTS[names[at]]}: ')), None)
        if found is not None:
            place = found
            step[names[place]] = line.split(': ', 1)[1]
        elif place >= 0:
            step[names[place]] += '\n' + line.removeprefix('  ')
    return step


def source_lines(quotes, locators, sections):
    """원문 근거가 놓인 원문의 줄들. 줄의 일부만 겹쳐도 같은 줄이다. 같은 글이 여러 곳에 있으면 모두 넣는다."""
    pages = {locator.removesuffix(IMAGE_SUFFIX) for locator in locators if locator.endswith(IMAGE_SUFFIX)}
    result = set()
    for section in sections:
        if section['locator'] not in locators and not any(section['locator'].startswith(page) for page in pages):
            continue
        rows = [flat(row) for row in section['text'].splitlines()]
        text, owner = ''.join(rows), [number for number, row in enumerate(rows) for _ in row]
        for quote in filter(None, map(flat, quotes)):
            at = text.find(quote)
            while at >= 0:
                result |= {(section['locator'], number) for number in owner[at:at + len(quote)]}
                at = text.find(quote, at + 1)
    return result


def words(step):
    return [' '.join(step[key].split()) for key in LOCKED]


def step_lines(step, history, sections):
    """단계가 쓰는 원문의 줄들. 근거를 다른 곳으로 옮겼으면 옮기기 전의 것도 넣는다."""
    places = {TEXTS['quote']: [step['quote']], TEXTS['locator']: [step['locator']]}
    for row in history:
        if row['title'] == step['title'] and row['item'] in places:
            places[row['item']] += [row['old_value'], row['new_value']]
            places[TEXTS['locator']].append(row['locator'])
    return source_lines(places[TEXTS['quote']], places[TEXTS['locator']], sections)


def gone_checks(gone, history, sections, known):
    """지운 단계마다 지울 때 남아 있던 확인할 항목, 보류, 그림 번호. 같은 단계를 여러 번 지웠으면 마지막 것만 본다. now는 이번에 지우는 것이다.

    known은 이 매뉴얼의 그림 번호들. 기록의 값이 숫자가 아니거나 여기에 없으면 건너뛴다. 기록 한 줄이 잘못됐다고 저장이 막히면 안 된다.
    """
    steps, last = {}, None
    for row in history:
        if row['item'] == '단계 지우기':
            last = {**read_fields(row['old_value']), 'issues': [], 'holds': {}, 'pictures': [], 'no_pictures': False, 'now': False}
            steps[last['locator'], flat(last['quote']), *words(last)] = last
        elif row['item'] == UNCHECKED and last:
            last['issues'].append(row['old_value'])
            if row['reason']:
                last['holds'][row['old_value']] = row['reason']
        elif row['item'] == GONE_PICTURES and last:
            last['no_pictures'] = row['old_value'] == ALL_OUT
            last['pictures'] = [number for number in map(int, re.findall(r'(?<![\w.-])[0-9]{1,19}(?![\w.-])', row['old_value'])) if number in known]
    for step in gone:
        steps[step['locator'], flat(step['quote']), *words(step)] = {**step, 'now': True}
    return [{**step, 'lines': step_lines(step, history, sections)} for step in steps.values()]


def returned_checks(before, step, checks, history, sections):
    """단계를 지웠다가 같은 원문으로 다시 넣으면 남아 있던 확인할 항목, 보류, 그림 번호도 돌아온다. (항목, 보류, 그림 번호, 그림을 일부러 모두 뺐는지)를 돌려준다.

    먼저 같은 원문으로 단계를 더하고 원래 단계를 지우거나, 더한 단계의 근거를 지운 단계의 원문으로 옮겨도 같다.
    """
    if not checks or before and not any(row['action'] == '단계 추가' and row['title'] == before['title'] for row in history):
        return [], {}, [], False
    lines = source_lines([step['quote']], [step['locator']], sections)
    was = source_lines([before['quote']], [before['locator']], sections) if before else set()
    found = [one for one in checks if lines & one['lines'] and (one['now'] or not was & one['lines'])]
    exact = [one for one in found if words(one) == words(step) and flat(one['quote']) == flat(step['quote'])]  # 한 줄을 여러 단계가 나눠 쓰기도 한다
    issues, holds, numbers = [], {}, []
    for one in exact or found:
        issues += [issue for issue in one['issues'] if issue not in issues]
        holds |= one['holds']
        numbers += one['pictures']
    return issues, holds, numbers, any(one['no_pictures'] for one in exact or found)


def gone_steps(gone, history, sections):
    """지운 글자 단계들. 전에 지운 것은 기록(history)에서, 이번에 지우는 것(gone)은 저장된 단계에서 가져온다.

    근거를 다른 곳으로 옮긴 뒤 지운 단계는 옮기기 전의 근거도 그 단계의 원문으로 본다.
    관리자가 새 원문으로 더했던 단계는 원문에서 온 제목이 아니므로 뺀다.
    """
    steps = [{**read_fields(row['old_value']), 'now': False} for row in history if row['item'] == '단계 지우기'] + [{**step, 'now': True} for step in gone]
    added = [read_fields(row['new_value']) for row in history if row['action'] == '단계 추가' and row['reason'] != AGAIN]
    result = []
    for step in steps:
        if not step['title'] or read_from_image(step, sections):
            continue
        lines = source_lines([step['quote']], [step['locator']], sections)
        if any(one['title'] == step['title'] and lines & source_lines([one['quote']], [one['locator']], sections) for one in added):
            continue
        result.append({**step, 'lines': step_lines(step, history, sections)})
    return result


def check_returned(number, before, step, gone, history, sections):
    """지운 글자 단계와 같은 원문을 쓰면서 제목이나 주의사항이 다른 단계를 막는다. 관리자가 더한 단계만 본다."""
    added = not before or any(row['action'] == '단계 추가' and row['title'] == step['title'] for row in history)
    if not gone or not added or read_from_image(step, sections):
        return
    if any(words(one) == words(step) and flat(one['quote']) == flat(step['quote']) for one in gone):
        return
    moved = not before or (before['locator'], before['quote']) != (step['locator'], step['quote'])
    lines = source_lines([step['quote']], [step['locator']], sections)
    for one in gone:
        if (moved or one['now']) and lines & one['lines'] and words(one) != words(step):
            title, caution = words(one)
            raise HTTPException(400, f"{number}단계는 지운 단계와 같은 원문을 써요. 제목과 주의사항은 지운 단계와 똑같이 적어 주세요. 제목은 「{title}」, "
                                     f"주의사항은 {f'「{caution}」' if caution else '비워 두기'}예요. 필요 없는 단계라면 {number}단계를 지워 주세요.")


def check_locked(number, before, step, sections, fixing):
    """제목과 주의사항을 고쳐도 되는지. 출처는 요청이 아니라 저장된 단계(before)로 정한다. 고친 칸이 있으면 True."""
    image = read_from_image(before, sections)
    if image != read_from_image(step, sections):  # 글자로 읽은 단계를 그림 단계로 바꾼 뒤 고치는 길을 막는다
        raise HTTPException(400, f'{number}단계의 원문 위치와 근거는 글자로 읽은 글과 이미지에서 읽은 글 사이에서 바꿀 수 없어요.')
    changed = [key for key in LOCKED if step[key] != before[key].strip()]
    step.update({key: before[key] for key in LOCKED if key not in changed})
    if not changed:
        return False
    name = LOCKED[changed[0]]
    if not image:
        raise HTTPException(400, f'{number}단계의 {name} 원문 글자를 그대로 가져온 것이라 고칠 수 없어요. 작업 설명과 규격 같은 칸은 고칠 수 있어요.')
    if not fixing:
        raise HTTPException(400, f'{number}단계의 {name} 이미지에서 읽은 것이에요. 잘못 읽었으면 "판독 고치기"를 눌러 고쳐 주세요.')
    if (step['locator'], flat(step['quote'])) != (before['locator'], flat(before['quote'])):
        raise HTTPException(400, f'{number}단계의 판독을 고칠 때는 원문 위치와 근거를 함께 바꿀 수 없어요. 따로 저장해 주세요.')
    return True


def check_steps(old, new, sections, every, removed, history=(), known=()):
    """새 단계 목록을 확인하고 (정리한 목록, 원문과 다른 값, 기록할 일)을 돌려준다.

    원문과 다른 값은 고치거나 항목을 확인한 단계에서만 알리고, 승인할 때(every)는 보류해서 뺄 단계만 빼고 모두 알린다.
    확인할 때 함께 알려야, 확정한 단계가 승인할 때 다시 나오지 않는다.
    history는 이 매뉴얼의 확인 기록이다. 지운 단계의 제목과 주의사항을 여기서 안다. known은 이 매뉴얼의 그림 번호들이다.
    """
    texts, source = {section['locator']: flat(section['text']) for section in sections}, source_of(sections)
    result, mismatches, log = [], [], []
    for number, reason in sorted(removed.items()):
        if not 1 <= number <= len(old):
            raise HTTPException(409, '지울 단계를 찾지 못했어요. 화면을 새로 고친 뒤 다시 해 주세요.')
        if not reason:
            raise HTTPException(400, f'{number}단계를 지우는 이유를 적어 주세요.')
        gone = old[number - 1]
        # 기록의 동작은 데이터베이스가 받는 낱말만 쓸 수 있어 '수정'으로 적는다. 지운 글은 여기에만 남으므로 모두 적는다
        log.append(('수정', number, gone['title'], '단계 지우기', fields_text(gone), '', reason, gone['locator']))
        log += [('수정', number, gone['title'], UNCHECKED, issue, '', gone['holds'].get(issue, ''), gone['locator']) for issue in gone['issues']]
        if gone['pictures'] or gone['no_pictures']:
            log.append(('수정', number, gone['title'], GONE_PICTURES, picture_names(gone) or ALL_OUT, '', '', gone['locator']))
    if any(step['id'] in removed for step in new):  # 지운 단계를 새 단계로 다시 넣으면 확인할 항목이 빠진다
        raise HTTPException(400, '지운 단계가 저장할 내용에 그대로 있어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    if not new:
        raise HTTPException(400, '단계를 모두 지울 수는 없어요. 하나는 남겨 주세요.')
    fixing = [step.pop('fix_reading') for step in new]
    pairs = pair_steps(old, new, removed)
    # 확인할 항목이 남은 단계를 지우고 같은 원문으로 새로 넣으면, 확인하지 않은 채 항목만 없어진다
    unchecked = {(old[number - 1]['locator'], flat(old[number - 1]['quote'])): number for number in removed if old[number - 1]['issues']}
    for was_number, step in zip(pairs, new):
        number = None if was_number else unchecked.get((step['locator'].strip(), flat(step['quote'])))
        if number:
            raise HTTPException(400, f'지운 {number}단계에 확인할 항목이 남아 있어서 같은 원문으로 새 단계를 넣을 수 없어요. '
                                     '"지운 단계 되돌리기"를 눌러 그 단계를 고치고, 새로 넣은 단계는 지워 주세요.')
    cut = [old[number - 1] for number in sorted(removed)]
    gone, checks = gone_steps(cut, history, sections), gone_checks(cut, history, sections, known)
    written = gone + [{**step, 'lines': source_lines([step['quote']], [step['locator']], sections)} for step in old if not read_from_image(step, sections)] \
        if None in pairs else []
    shuffled = moved(pairs)
    for number, (was_number, step) in enumerate(zip(pairs, new), 1):
        before = old[was_number - 1] if was_number else None
        step = {**step, **{key: step[key].strip() for key in TEXTS}}
        if not step['title'] or not flat(step['quote']):
            raise HTTPException(400, f'{number}단계의 작업 제목과 원문 근거를 적어 주세요.')
        if not step['detail'] and before and before['detail'].strip():
            raise HTTPException(400, f'{number}단계의 작업 설명을 적어 주세요. 있던 설명은 비울 수 없어요.')
        if not step['detail'] and not step['caution']:
            raise HTTPException(400, f'{number}단계의 작업 설명이나 주의사항을 적어 주세요.')
        if step['locator'] not in texts:
            raise HTTPException(400, f'{number}단계의 원문 위치를 골라 주세요.')
        if flat(step['quote']) not in texts[step['locator']]:
            raise HTTPException(400, f"{number}단계의 원문 근거가 {step['locator']}에 없어요. 원문 글자를 그대로 넣어 주세요.")
        fixed = bool(before) and check_locked(number, before, step, sections, fixing[number - 1])
        check_returned(number, before, step, gone, history, sections)
        base = before or Step(title='', detail='', quote='', locator='').model_dump()
        issues, holds, numbers, all_out = returned_checks(before, step, checks, history, sections)
        sent = base['pictures'] if step['pictures'] is None else step['pictures']
        numbers = list(dict.fromkeys(numbers))
        numbers, left = numbers[:MAX_PICTURES], numbers[MAX_PICTURES:]
        step['pictures'] = list(dict.fromkeys(sent + numbers))
        if len(step['pictures']) > MAX_PICTURES:  # 화면에서 보낸 것만 줄이면 되게, 돌아오는 것은 넘칠 만큼 두지 않는다
            raise HTTPException(400, f"{number}단계에 지운 단계의 그림 {len(numbers)}개가 돌아와서 그림이 모두 {len(step['pictures'])}개예요. "
                                     f"한 단계에는 {MAX_PICTURES}개까지 넣을 수 있어요. 이 단계의 원문 그림에서 {len(step['pictures']) - MAX_PICTURES}개를 빼고 다시 저장해 주세요.")
        # 있던 그림을 모두 빼면 일부러 뺀 것으로 적어 둔다. 아직 그림을 찾지 못한 단계와 가른다. 화면이 보낸 값은 쓰지 않는다
        step['no_pictures'] = not step['pictures'] and bool(base['pictures'] or base['no_pictures'] or all_out)
        if issues:  # 이번 저장에서는 풀 수 없다. 돌아온 항목을 화면에서 보고 확인해야 한다
            base = {**base, 'issues': list(dict.fromkeys(base['issues'] + issues)), 'holds': base['holds'] | holds}
            step.update(issues=list(dict.fromkeys(step['issues'] + issues)), holds=step['holds'] | holds)
        # 확인할 문구는 LLM이 준 것만 남긴다. 화면은 해결한 문구를 빼고 보낸다
        held = base['holds'] if fixed else {}  # 판독을 고치는 저장에서는 보류가 풀리지 않는다. 보류는 따로 푼다
        step['issues'] = [issue for issue in base['issues'] if issue in step['issues'] or issue in held]
        step['holds'] = {issue: reason.strip()[:500] for issue, reason in step['holds'].items()
                         if issue in step['issues'] and reason.strip()}
        step['holds'] = held | step['holds']
        # 바꾸지 않고 확정한 값도 없는 단계는 저장할 때 다시 견주지 않는다. 승인할 때는 모두 견준다
        same = not every and before and all(base[key] == step[key] for key in (*TEXTS, 'issues', 'confirmed')) and not step['confirmed']
        found, reasons = [] if same else differences(step, source(step)), step['confirmed']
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
            lines = source_lines([step['quote']], [step['locator']], sections)
            note('단계 추가', now=fields_text(step), reason=AGAIN if any(one['title'] == step['title'] and lines & one['lines'] for one in written) else '')
        if was_number in shuffled:
            note('수정', '단계 순서', f'{was_number}단계', f'{number}단계')
        for key in edits:
            note('수정', TEXTS[key], base[key], step[key], '이미지 판독 오류 정정' if key in LOCKED else '')
        if left:
            note('수정', LEFT_PICTURES, ', '.join(map(str, left)))
        if base['pictures'] != step['pictures']:
            note('수정', PICTURES, picture_names(base), picture_names(step))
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
    row = store.one('''SELECT m.status, m.outline, m.revision, m.error_message, w.sections FROM wisync.manuals m
                       JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                       WHERE m.manual_id=%s AND w.deleted_at IS NULL''', (key,))
    if not row:
        raise HTTPException(404, '매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.')
    if row['status'] not in ('draft', 'needs_review', 'approved'):
        raise HTTPException(409, '아직 내용을 확인할 수 있는 상태가 아니에요.')
    stale = HTTPException(409, '다른 창에서 먼저 고쳤어요. 화면을 새로 고친 뒤 다시 해 주세요.')
    if row['revision'] != form.revision:
        raise stale
    old = divided(row['outline'], row['sections'])  # 화면에 보낸 모양과 견준다
    if form.together:
        known, source = dict(enumerate(old, 1)), source_of(row['sections'])
        for step in form.steps:
            base = known.get(step.id)
            if base and not set(base['issues']) - set(step.issues) <= set(together(base, source)):
                raise HTTPException(409, f'{step.id}단계는 수치가 있거나 원문과 다른 곳이 있어요. 하나씩 확인해 주세요.')
    history = store.many("""SELECT action, title, item, old_value, new_value, reason, locator FROM wisync.review_logs
                            WHERE manual_id=%s AND (action='단계 추가' OR item IN ('단계 지우기', %s, %s, '원문 근거', '원문 위치')) ORDER BY review_log_id""", (key, UNCHECKED, GONE_PICTURES))
    outline, mismatches, log = check_steps(old, store.clean([step.model_dump() for step in form.steps]),
                                           row['sections'], form.approve,
                                           {one.id: store.clean(one.reason).strip() for one in form.removed}, history, pictures.ids(key))
    if number := pictures.wrong_step(key, outline):  # 저장할 때와 승인할 때 모두 본다. 데이터베이스는 막지 못한다
        raise HTTPException(400, f'{number}단계의 그림이 이 매뉴얼에 없어요. 그림을 다시 골라 주세요.')
    if mismatches:
        return JSONResponse({'detail': '사유가 필요한 항목이 있어요. 사유를 적고 확정해 주세요.', 'code': 'source_mismatch',
                             'mismatches': mismatches}, status_code=422)
    if not form.approve and outline == old:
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
        doc_notes.refuse(row['error_message'], '승인')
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
            doc_notes.refuse(db.execute('SELECT error_message FROM wisync.manuals WHERE manual_id=%s', (key,)).fetchone()['error_message'], '승인')  # 그사이 생긴 경고
            db.execute('INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, %s, %s)',
                       (key, form.revision + 1, store.as_json(outline)))
        db.cursor().executemany('''INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action, step, title, item,
                                                                 old_value, new_value, reason, locator)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                                [(key, form.revision + 1, admin['id'], *line) for line in log])
    return detail(key)


class Seen(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: StrictInt
    id: str = Field(max_length=64)
    text: str = Field(max_length=20000)
    pages: list[StrictInt] = Field(max_length=5000)  # 원문을 봤다고 표시한 쪽
    tables: list[str] = Field([], max_length=5000)  # 되풀이되는 머리글 표로 묶은 경고면 표 이름 모두
    reason: str = Field(max_length=500)  # 원문과 비교해 무엇을 확인했는지


@router.post('/{key}/notes/confirm')
def confirm_note(key: Key, form: Seen, admin=Depends(admin_user)):
    """문서의 중요 경고 하나를 원문과 대조했다고 적고 푼다. 한 번에 하나만 된다."""
    doc_notes.confirm(key, form, admin)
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
