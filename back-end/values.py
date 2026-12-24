"""값 비교: 글에서 숫자와 단위를 한 덩어리로 뽑아 원문, 승인한 단계, 퀴즈 정답을 서로 견준다.

'4. 접지선'의 4나 '볼트 1EA'의 1을 토크 '4 N·m', '1 N·m'의 근거로 치지 않는 것이 핵심이다.
"""
import re
from unicodedata import normalize

DOT = '·⋅∙•‧\u119e\u318d.*/-'
UNIT = (rf'N\s*[{DOT}]?\s*m|kgf\s*[{DOT}]?\s*c?m|lbf\s*[{DOT}]?\s*(?:ft|in)|mm|cm|kg|℃|°C|%|kV|V|A|Hz')
NUMBER = r'\d+(?:,\d{3}(?!\d))*(?:\.\d+)*'
VALUE = re.compile(rf'(?<![A-Za-z0-9.])((?:[A-Za-z]{{1,4}}-?)?{NUMBER})(?:[ \t|]*({UNIT})(?![A-Za-z]))?', re.I)
RANGE = re.compile(rf'({NUMBER})\s*([~∼〜±])\s*({NUMBER})[ \t]*({UNIT})(?![A-Za-z])', re.I)  # 35~45 N·m은 양쪽 다 N·m이다
HEADER = re.compile(rf'[(\[]\s*({UNIT})\s*[)\]][ \t]*[|:=]?[ \t]*({NUMBER})(?!\s*[.)]|\s*[A-Za-z0-9])', re.I)  # 토크(N·m) | 40
TORQUE = re.compile(r'토크[ \t]*[:：|]?[ \t]*$')  # 단위 없이 '토크: 40'이라고만 적힌 값도 토크다
MARKER = re.compile(r'^[ \t]*\(?\d+[.)][ \t]+(?=\D)', re.M)  # 줄 앞의 '4. '
WARNING = re.compile(r'^[ \t]*(?:주의(?:사항)?|경고|위험)[ \t]*[:：|][ \t]*(\S.*)$', re.M)
PLACE = re.compile(r'\d+\s*(?:단계|쪽|번째)')  # 퀴즈의 '2단계', '3쪽'은 작업 값이 아니라 자리 번호다
SENTENCE = re.compile(r'\n|(?<=[.!?])\s+')  # 주의사항은 원문의 여러 칸에서 모은 것일 수 있어 한 문장씩 견준다
FIELDS = ('title', 'detail', 'part', 'tool', 'spec', 'condition', 'direction', 'caution')
ONLY_SOURCE = ' (원문에만 있음)'


def flat(text):
    """띄어쓰기, 칸 구분, N·m 표기 차이를 없앤 글."""
    text = normalize('NFKC', text).casefold()
    text = re.sub(r'(?<=[a-z])\s*[·⋅.*/-]\s*(?=c?m(?![a-z]))', '', text)
    return re.sub(r'[\s|]+', '', text)


def plain_number(text):
    """1,500과 1500, 5.0과 5를 같은 값으로 본다."""
    text = text.replace(',', '').casefold()
    return text.rstrip('0').rstrip('.') if re.fullmatch(r'\d+\.\d+', text) else text


def plain_unit(unit):
    return re.sub(rf'[\s{DOT}]', '', unit or '').casefold()


def kind(unit):
    """토크 단위는 서로 바꿔 적어도 같은 토크 값을 고친 것으로 본다."""
    return '토크' if unit.endswith(('nm', 'kgfm', 'kgfcm', 'lbfft', 'lbfin')) else unit


def values(text):
    """글에 나온 값: {(숫자, 단위): 글에 적힌 모양}. 단위가 없으면 빈 글자, 단위 없는 토크면 '토크'다."""
    text = MARKER.sub('', normalize('NFKC', text))
    text = re.sub(r'(?<=\d)\s*[xX×]\s*(?=\d)', ' × ', text)
    text = RANGE.sub(r'\1 \4 \2 \3 \4', text)
    found = {}
    for match in VALUE.finditer(text):
        unit = plain_unit(match[2]) or ('토크' if TORQUE.search(text, 0, match.start()) else '')
        found.setdefault((plain_number(match[1]), unit), ' '.join(match[0].replace('|', ' ').split()))
    for unit, number in HEADER.findall(text):
        found.setdefault((plain_number(number), plain_unit(unit)), f'{number} {unit}')
    return found


def text_of(step):
    return '\n'.join(step[name] for name in FIELDS)


def not_in(found, known):
    """found 가운데 known에 없는 값. 단위가 있으면 숫자와 단위가 붙어 있어야 같은 값이다."""
    numbers = {number for number, _ in known}
    return [key for key in found if (key not in known if key[1] else key[0] not in numbers)]


def differences(step):
    """단계의 내용이 원문 근거와 다른 곳: [(화면에 보일 값, 안내)]. 관리자가 사유를 적고 확정해야 승인된다."""
    mine, source = values(text_of(step)), values(step['quote'])
    wrong = not_in(mine, source)
    result = [(mine[key], '원문 근거에 없는 값이에요.') for key in wrong]
    numbers = {number for number, _ in mine}
    changed = {kind(unit) for _, unit in wrong}  # 같은 단위의 값을 바꿨다고 이미 알렸으면 또 알리지 않는다
    result += [(source[key] + ONLY_SOURCE, '원문에 있는 값이 정리한 내용에서 빠졌어요.')
               for key in source if key[1] and key not in mine and kind(key[1]) not in changed and not (key[1] == '토크' and key[0] in numbers)]
    caution = step['caution'].strip()
    if any(flat(line) not in flat(step['quote']) for line in SENTENCE.split(caution)):
        result.append((f'주의사항: {caution}', '원문 근거에 그대로 없는 주의사항이에요.'))
    elif not caution:
        result += [(f'주의사항: {line.strip()}{ONLY_SOURCE}', '원문의 주의사항이 정리한 내용에서 빠졌어요.')
                   for line in WARNING.findall(normalize('NFKC', step['quote'])) if flat(line) not in flat(text_of(step))]
    return list(dict.fromkeys(result))


def wrong_answers(questions, steps):
    """승인한 단계와 값이 다른 퀴즈: [(문제 번호, 단계 번호, 다른 값들)]. 원문이 아니라 관리자가 승인한 값이 기준이다."""
    texts = {step['no']: values(text_of(step)) for step in steps}
    everything = {key: shown for found in texts.values() for key, shown in found.items()}
    result = []
    for number, one in enumerate(questions, 1):
        answer = values(PLACE.sub('', one['choices'][one['correct']]))
        reason = {key: shown for key, shown in values(one['explanation']).items() if key[1]}
        bad = [answer[key] for key in not_in(answer, texts.get(one['step'], {}))]
        bad += [reason[key] for key in not_in(reason, everything)]
        if bad:
            result.append((number, one['step'], list(dict.fromkeys(bad))))
    return result
