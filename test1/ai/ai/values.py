"""값 비교 규칙: back-end/values.py에서 그대로 옮겼다(출처: back-end/values.py, 43dc917 이후 판).
ai는 back-end를 import할 수 없어(서버 밖에서도 시험·실행한다) 퀴즈 검증에 쓰는 부분만 옮긴다.
back-end를 고치면 여기도 같이 고친다. tests/test_content.py의 ValuesCopyTest가 두 쪽 결과가 같은지 본다.
"""
import re
from unicodedata import normalize

DOT = '·⋅∙•‧\u119e\u318d.*/-'
# 한글 단위는 뒤에 다른 글자가 붙어 뜻이 달라지는 낱말(초과, 분할, 회로, 개월)을 뺀다
UNIT = (rf'N\s*[{DOT}]?\s*m|kgf\s*[{DOT}]?\s*c?m|lbf\s*[{DOT}]?\s*(?:ft|in)|MPa|kPa|bar|psi|rpm|EA|mm|cm|kg|℃|°C|°|%|kV|kW|V|A|W|Hz|m|g|L'
        r'|초(?!과)|분(?![할의기류해])|시간|회(?![사로])|바퀴|개(?![월소정])')
OPTIONAL = ('', 'ea', '분', '시간')  # 원문에만 있어도 알리지 않는 것: 단위 없는 숫자, 수량, 표마다 적힌 작업 시간
COUNT = 'ea'  # 표에서는 수량 칸에 단위 없이 숫자만 적는 일이 많다
NUMBER = r'\d+(?:,\d{3}(?!\d))*(?:\.\d+)*'
VALUE = re.compile(rf'(?<![A-Za-z0-9.])((?:(?<![\w)\]])[-±])?(?:[A-Za-z]{{1,4}}-?)?{NUMBER})(?:[ \t|]*({UNIT})(?![A-Za-z0-9]))?', re.I)
RANGE = re.compile(rf'({NUMBER})\s*([~∼〜±])\s*({NUMBER})[ \t]*({UNIT})(?![A-Za-z0-9])', re.I)  # 35~45 N·m은 양쪽 다 N·m이다
HEADER = re.compile(rf'[(\[]\s*({UNIT})\s*[)\]][ \t]*[|:=]?[ \t]*({NUMBER})(?!\s*[.)]|\s*[A-Za-z0-9])', re.I)  # 토크(N·m) | 40
TORQUE = re.compile(r'토크[ \t]*[:：|]?[ \t]*$')  # 단위 없이 '토크: 40'이라고만 적힌 값도 토크다
MARKER = re.compile(r'^[ \t]*\(?\d+[.)][ \t]+(?=\D)', re.M)  # 줄 앞의 '4. '
WARNING = re.compile(r'^[ \t]*(?:주의(?:사항)?|경고|위험)[ \t]*[:：|][ \t]*(\S.*)$', re.M)
PLACE = re.compile(r'\d+\s*(?:단계|쪽|번째)')  # 퀴즈의 '2단계', '3쪽'은 작업 값이 아니라 자리 번호다
SENTENCE = re.compile(r'\n|(?<=[.!?])\s+')  # 주의사항은 원문의 여러 칸에서 모은 것일 수 있어 한 문장씩 견준다
BOUND = re.compile(r'[ \t|]*(이상|이하|초과|미만)')
TURN = re.compile(r'(\d+)[ \t]*(?:차|회차)(?![가-힣])')  # '1차 5 N·m, 2차 12 N·m'의 1차, 2차


def tidy(text):
    return normalize('NFKC', text).replace('\u2212', '-').replace('\u2013', '-')


def flat(text):
    """띄어쓰기, 칸 구분, N·m 표기 차이를 없앤 글."""
    text = normalize('NFKC', text).casefold()
    # 토크 단위(N·m, kgf·cm)에서만 뺀다. 줄을 넘거나 'BOLT - M8'의 줄표를 빼면 정상 원문을 못 찾는다. 화면의 review.js와 같은 식이다
    text = re.sub(r'(?<![a-z])([kcm]?n|k?gf)[ \t]*[·⋅.*/-][ \t]*(?=c?m(?![a-z0-9]))', r'\1', text)
    return re.sub(r'[\s|]+', '', text)


def plain_number(text):
    """1,500과 1500, 5.0과 5를 같은 값으로 본다."""
    text = text.replace(',', '').casefold()
    return text.rstrip('0').rstrip('.') if re.fullmatch(r'[-±]?\d+\.\d+', text) else text


def plain_unit(unit):
    unit = re.sub(rf'[\s{DOT}]', '', unit or '').casefold()
    return COUNT if unit == '개' else unit


def readable(text):
    text = MARKER.sub('', tidy(text))
    text = re.sub(r'(?<=\d)\s*[xX×]\s*(?=\d)', ' × ', text)
    return RANGE.sub(r'\1 \4 \2 \3 \4', text)


def found_in(text):
    """글에 나온 값을 차례대로: (숫자, 단위), 글에 적힌 모양, 이상·이하, 몇 차. text는 readable을 거친 글."""
    for match in VALUE.finditer(text):
        unit = plain_unit(match[2]) or ('토크' if TORQUE.search(text, max(0, match.start() - 20), match.start()) else '')
        bound = BOUND.match(text, match.end())
        turns = TURN.findall(text, max(match.start() - 40, text.rfind('\n', 0, match.start()) + 1), match.start())
        yield ((plain_number(match[1]), unit), ' '.join(match[0].replace('|', ' ').split()),
               bound[1] if bound else '', turns[-1] if turns else '')


def values(text):
    """글에 나온 값: {(숫자, 단위): 글에 적힌 모양}. 단위가 없으면 빈 글자, 단위 없는 토크면 '토크'다."""
    text = readable(text)
    found = {}
    for key, shown, _, _ in found_in(text):
        found.setdefault(key, shown)
    for unit, number in HEADER.findall(text):
        found.setdefault((plain_number(number), plain_unit(unit)), f'{number} {unit}')
    return found


def not_in(found, known):
    """found 가운데 known에 없는 값. 단위가 있으면 숫자와 단위가 붙어 있어야 같은 값이다."""
    numbers = {number for number, _ in known}
    return [key for key in found if key not in known and
            (key[0] not in numbers if not key[1] else key[1] != COUNT or (key[0], '') not in known)]


def same_value(a, b):
    """두 글의 값이 같은지. 숫자 모음이 같고 숫자마다 단위가 같거나 한쪽에 단위가 없으면(수량 EA 포함) 같다.
    '2.0 N·m'와 '2 N·m', '2.0N·m', '2'는 같은 값이다. 값이 없는 글은 같다고 보지 않는다. ai/ai/values.py에 같은 규칙이 있다."""
    a, b = values(PLACE.sub('', a)), values(PLACE.sub('', b))
    units_a, units_b = {}, {}
    for found, units in ((a, units_a), (b, units_b)):
        for number, unit in found:
            units.setdefault(number, set()).add('' if unit == COUNT else unit)
    if not a or not b or units_a.keys() != units_b.keys():
        return False
    return all(x == y or '' in x or '' in y for x, y in ((units_a[n], units_b[n]) for n in units_a))
