"""값 비교: 글에서 숫자와 단위를 한 덩어리로 뽑아 원문, 승인한 단계, 퀴즈 정답을 서로 견준다.

'4. 접지선'의 4나 '볼트 1EA'의 1을 토크 '4 N·m', '1 N·m'의 근거로 치지 않는 것이 핵심이다.
값이 같아도 순서, 이상·이하, 방향, '하지 않는다'가 뒤집히면 다른 작업이 되므로 그것도 견준다.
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
NAMED = re.compile(r'^[ \t]*(부품|공구)[ \t]*[:：|][ \t]*(\S.*)$', re.M)
# 한쪽에만 있으면 뜻이 뒤집힌 것으로 보는 말
OPPOSITES = [
    (re.compile(r'(?<!반)(?<!반 )시계\s*방향'), re.compile(r'반\s*시계')),
    (re.compile(r'왼쪽|왼편|좌측'), re.compile(r'오른쪽|오른편|우측')),
    (re.compile(r'위쪽|위로|상단'), re.compile(r'아래쪽|아래로|하단')),
    (re.compile(r'켜|켠|켭|켤'), re.compile(r'끄[고며면기는지]|끈다|끕|꺼')),
    (re.compile(r'조인|조여|조이|조입|체결'), re.compile(r'푼다|풀어|풉니|풀고|풀지|해체')),
    (re.compile(r'투입'), re.compile(r'차단')),
    (re.compile(r'전에'), re.compile(r'후에|뒤에|다음에')),
]
NOT = re.compile(r'(\S{1,8})지\s*(?:않|말|마[십시세라]|못)')  # 켜지 않는다 → 켜
BAN = re.compile(r'금지|안\s*(?:된다|됩니다|돼요)|말\s*것')
FIELDS = ('title', 'detail', 'part', 'tool', 'spec', 'condition', 'direction', 'caution')
ONLY_SOURCE = ' (원문에만 있음)'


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


def kind(unit):
    """토크 단위는 서로 바꿔 적어도 같은 토크 값을 고친 것으로 본다."""
    return '토크' if unit.endswith(('nm', 'kgfm', 'kgfcm', 'lbfft', 'lbfin')) else unit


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


# 그림에서 읽은 글에만 쓴다. UNIT에 없는 단위도 수치로 보려는 것이고, 원문과 값을 견주는 규칙(values, differences)은 이것을 쓰지 않는다
SIZE = (r'[pnμmcdhkMG]?(?:Pa|Hz|Wh|VA|Ah|lx|lm|cd|bar|cal|Ω|N|g|L|l|V|W|A)|[pnμmckMG][JFT]|d[Bb][Am]?|mol|mmHg|mmAq|mmH2O|[Tt]orr|inch|[°˚]\s*\u030a?\s*[CF]|\u030a\s*[CF]|‰|″|′′'
        r'|도(?![면구금장색])|옴|와트|암페어|데시벨|럭스|뉴턴|헤르츠|파스칼|리터|그램|미터|밀리|센티|퍼센트|마력')
NOT_SIZE = r'(?:ea|pcs?|sets?|qty|x|of|to|or|and|the|st|nd|rd|th|no|rev|ver|on|off|ok|ng|am|pm|led|pcb|plc|pin|kit|box)'  # 수량, 차례, 흔한 낱말
CODE = re.compile(r'(?<![A-Za-z0-9])(?!(?:[cm]?m[23]|(?:min|s|h)-1)(?![A-Za-z0-9]))[A-Za-z]+[-_.]?\d+(?:[-_.]\d+)*')  # M8, WI-000-0001, Rev.3
MEASURE = re.compile(rf'(?<![A-Za-z0-9.])[-±]?{NUMBER}(?:[ \t|]*(?:{SIZE})|[ \t]*(?!(?i:{NOT_SIZE})(?![A-Za-z]))[A-Za-zμΩ]{{1,3}})[23]?(?![A-Za-z0-9])')
MEASURE_HEADER = re.compile(rf'[(\[]\s*(?:{SIZE})\s*[)\]][ \t]*[|:=]?[ \t]*{NUMBER}(?!\s*[.)]|\s*[A-Za-z0-9])')  # 힘(kN) | 5
# 아래는 MEASURE가 못 보는 표기다. 볼트는 부품 이름이기도 해서 숫자 바로 뒤에 올 때만 본다
AMOUNT = rf'(?<![A-Za-z0-9.])[-±]?{NUMBER}'
KOREAN = (r'인치|피트|야드|파운드|온스|갤런|톤(?!백)|기압(?!계)|칼로리|루멘|칸델라|제곱|세제곱|평방|입방'
          r'|킬로|메가|기가|헥토|나노|마이크로(?!스위치| 스위치)|마이크론|미크론|룩스|프로(?!그램|파일|젝트|세[스서]|토|브|펠)')
ENGLISH = (r'(?i:inch(?:es)?|feet|foot|yards?|pounds?|ounces?|gallons?|lit(?:er|re)s?|(?:kilo|centi|milli|micro)?(?:met(?:er|re)|gram)s?|tons|tonnes?'
           r'|degrees?|volts?|watts?|amps|amperes?|ohms?|newtons?|psi[agd]|bar[ag])')
KNOWN = rf'(?:{SIZE}|{KOREAN}|{ENGLISH}|[cmkn]?m|k?g|k?gf|℃|%(?:RH)?|°|rpm|psi|ppm|lb|ft|in|r|h|s|sec|min)[23]?'  # 괄호 안에는 (A), (EA)처럼 다른 말도 흔해 아는 단위만 본다
EXTRA = [
    re.compile(rf'{AMOUNT}[ \t|]*[(\[][ \t]*{KNOWN}(?:[{DOT}]{KNOWN})*[ \t]*[)\]]'),  # 45 [N], 45(kN), 3 (L/min)
    re.compile(rf'{AMOUNT}[ \t|]*[%°\u030a]'),  # 75 %RH, 15˚처럼 뒤에 무엇이 붙어도 단위인 기호
    re.compile(rf'{AMOUNT}(?:[ \t]*(?:{KOREAN}|볼트)|[ \t|]+(?:{KOREAN})[ \t]*(?:\||$))', re.M),  # '2 | 인치 렌치'의 2는 순서다
    re.compile(rf'{AMOUNT}[ \t|]*{ENGLISH}(?![A-Za-z0-9])'),
    re.compile(rf'{AMOUNT}[ \t]*[A-Za-z가-힣]{{1,7}}/(?:(?:min|sec|s|h)(?![A-Za-z0-9])|(?:분|초|시간)(?![가-힣])|(?:분|초|시간)[로를을에이가은는])'),  # 3 rev/min, 3 줄/초
]
FRONT = re.compile(  # 단위나 기호가 앞에 오는 값: HRC 60, Ra ≤ 1.6, rpm | 1500, φ10. 한 글자 단위(A 3 용지)는 보지 않는다
    r'(?:(?<![A-Za-z0-9_-])(?:HR[A-Z]|HBW?|H[Vv]|HS|(?:[Ss]hore|SHORE)[ \t]*[AD]?|R(?:a|z|y|q|t|max)|pH|(?i:rpm|psi|[mk]pa)|hPa|m?bar|N[·.*-]?m|k?gf(?:[·.*-]?c?m)?|[kM]N|[kMG]?Hz|dB|[kmμ][VAW]|k?lx|[mk]g|m[Ll]|ppm|[A-Za-z]+/(?:min|sec|s|h)'
    r'|[μcmk]m[23]?(?![0-9]))|쇼어[ \t]*[AD]?|[섭화]씨|영하|°[CF]|[φΦØø⌀∅])'
    rf'(?:[ \t|:=≤≥<>)\]]+[-±]?)?{NUMBER}(?![.,]?\d|[ \t]*(?:번(?!갈)|호(?!환|스)|차(?!이|단)|쪽|층|장(?!비|치|착|시)|개(?!방|폐)|명(?!령)|대(?!신|략|비)|단계))')
INCH = re.compile(rf'{AMOUNT}(?:/\d+)?["”]')  # 1/2", 30"
QUOTED = re.compile(r'(?<!\d)["“][^"”\n]*["”]')  # 스위치 "1"의 따옴표는 인치가 아니다
NAMED_NUMBER = re.compile(rf'(?<![가-힣A-Za-z])(?:그림|표|도면|단계|번호|(?i:no|ch)\.?)[ \t]*{NUMBER}(?=[ \t]*(?:[(\[]|볼트))|[×*/][ \t]*{NUMBER}(?=[ \t]*볼트)')  # 그림 5(A), M8×20 볼트


def extra(text):
    """MEASURE가 못 보는 표기의 수치. text는 readable을 거친 글."""
    rest = NAMED_NUMBER.sub(' ', CODE.sub(' ', text))
    found = [re.sub(r'[)\]]', '', match[0]) for match in FRONT.finditer(text)]  # '경도(HRC) 60'은 'HRC 60'으로 적는다
    found += [match[0] for match in (*INCH.finditer(QUOTED.sub(' ', text)), *(match for pattern in EXTRA for match in pattern.finditer(rest)))]
    return [' '.join(one.replace('|', ' ').split()) for one in found]


def measures(step):
    """그림에서 읽은 단계에 적힌 수치의 모양 목록. 숫자 뒤에 단위로 보이는 글자가 있으면 모르는 단위라도 수치로 본다.

    확인 항목의 문구(manuals.py)와 게시 점검(courses.py)이 함께 쓴다. 단계 번호, 수량, M8 같은 이름의 숫자는 수치가 아니다.
    """
    text = re.sub('[①-⑳]', ' ', f"{text_of(step)}\n{step['quote']}")
    found = [shown for (_, unit), shown in values(text).items() if unit not in OPTIONAL]
    text = readable(text)
    rest = CODE.sub(' ', VALUE.sub(lambda match: ' ; ' if match[2] else match[0], text))
    more = [' '.join(match[0].replace('|', ' ').split()) for pattern in (MEASURE, MEASURE_HEADER) for match in pattern.finditer(rest)]
    return list(dict.fromkeys(found + more + extra(text)))


def text_of(step, skip=()):
    return '\n'.join(step[name] for name in FIELDS if name not in skip)


def not_in(found, known):
    """found 가운데 known에 없는 값. 단위가 있으면 숫자와 단위가 붙어 있어야 같은 값이다."""
    numbers = {number for number, _ in known}
    return [key for key in found if key not in known and
            (key[0] not in numbers if not key[1] else key[1] != COUNT or (key[0], '') not in known)]


def by_value(text):
    """{(숫자, 단위): 붙어 있는 이상·이하 모음}, {몇 차: 값 모음}, {단위: 값이 나온 차례}"""
    bounds, turns, order = {}, {}, {}
    for key, shown, bound, turn in found_in(readable(text)):
        if key[1]:
            bounds.setdefault(key, set()).update([bound] if bound else [])
            order.setdefault(key[1], []).append((key[0], shown))
            if turn:
                turns.setdefault((turn, key[1]), {})[key[0]] = shown
    return bounds, turns, order


def in_order(mine, known):
    """mine의 값이 known에 나온 차례대로인가."""
    first = [number for number in dict.fromkeys(known) if number in mine]
    return list(dict.fromkeys(mine)) == first and (len(mine) != len(known) or mine == known)


def moved(step, text, sources, common):
    """값은 모두 원문에 있지만 붙은 자리가 바뀐 것: 순서, 몇 차, 이상·이하. sources 가운데 하나와 같으면 바뀐 것이 아니다."""
    mine, known, shown = by_value(text), [by_value(source) for source in sources], values(text)
    result = []
    for key, words in mine[0].items():
        found = [one[0][key] for one in known if key in one[0]]
        if key in common and found and words not in found:
            old = ', '.join(sorted(found[0])) or '없음'
            result.append((f"{shown[key]} {', '.join(sorted(words))}".strip(), f'이상·이하 표시가 원문과 달라요. 원문: {old}'))
    swapped = set()
    for (turn, unit), found in mine[1].items():
        source = {number: text for one in known for number, text in one[1].get((turn, unit), {}).items()}
        if source and not found.keys() <= source.keys() and all((number, unit) in common for number in found):
            swapped.add(unit)
            result.append((f"{turn}차 {', '.join(found.values())}", f"원문은 {turn}차가 {', '.join(source.values())}이에요."))
    for unit, found in by_value(step['detail'])[2].items():
        if unit in swapped or unit == COUNT or not all((number, unit) in common for number, _ in found):
            continue
        a = [number for number, _ in found]
        # 표의 머리글에만 단위가 있으면 차례를 알 수 없다
        orders = [b for b in ([number for number, _ in one[2].get(unit, [])] for one in known) if set(a) <= set(b)]
        if orders and not any(in_order(a, b) for b in orders):
            result.append((' → '.join(text for _, text in found), '값이 나오는 순서가 원문과 달라요.'))
    return result


def turned(text, source):
    """원문의 말이 반대말로 바뀐 것: [(글에 적힌 말, 원문의 말)]"""
    text, source = tidy(text), tidy(source)
    result = []
    for pair in OPPOSITES:
        for word, other in (pair, pair[::-1]):
            here, there = word.search(text), other.search(source)
            if here and there and not word.search(source):
                result.append((here[0], there[0]))
    return result


def reversed_not(text, source):
    """'하지 않는다'가 생기거나 없어진 것. 말을 바꿔 적은 '금지'가 있으면 있고 없음만 본다."""
    mine, known = ({stem[-2:] for stem in NOT.findall(tidy(one))} for one in (text, source))
    if BAN.search(text) or BAN.search(source):
        return [] if bool(mine or BAN.search(text)) == bool(known or BAN.search(source)) else ['하지 않는다·금지']
    return [f'{stem}지 않는다' for stem in sorted(mine ^ known)]


def strange_names(step, source):
    """원문 근거에 없는 부품과 공구. 수량은 값으로 따로 견준다."""
    source = flat(tidy(source))
    lines = [('부품', step['part']), ('공구', step['tool']), *NAMED.findall(tidy(step['detail']))]
    for name, text in lines:
        words = re.split(r'[\s,/|()]+', VALUE.sub(lambda m: m[0] if m[1][0].isalpha() else ' ', tidy(text)))
        if any(flat(word) not in source for word in words if not word.endswith(':')):  # '연결:' 같은 칸 이름은 견주지 않는다
            yield f'{name}: {" ".join(text.split())}', f'원문 근거에 없는 {name}이에요.' if name == '부품' else f'원문 근거에 없는 {name}예요.'


def unlike_source(step, parts):
    """제목(title)과 주의사항(caution) 가운데 원문에서 온 그대로가 아닌 것: 관리자가 적었거나 판독을 고쳤다."""
    quote, title, caution = flat(step['quote']), flat(step['title']), step['caution'].strip()
    same = {'title': title in quote or flat(parts.title).startswith(title),
            'caution': flat(caution) == flat(parts.caution) or all(flat(line) in quote for line in SENTENCE.split(caution))}
    return [name for name in same if not same[name]]


def differences(step, parts=None):
    """단계의 내용이 원문 근거와 다른 곳: [(화면에 보일 값, 안내)]. 관리자가 사유를 적고 확정해야 승인된다.

    parts는 원문 근거를 제목·내용·주의사항으로 나눈 것이다(llm.source_of). 표의 내용은 "머리글: 값"으로 적고 제목은 위쪽 행에서 올 수도 있어,
    원문 근거의 글만으로는 고친 것인지 알 수 없다. 제목과 주의사항은 원문에서 온 그대로면 견주지 않는다. parts가 없으면 원문 근거와만 견준다.
    """
    quote, caution = step['quote'], step['caution'].strip()
    own = text = text_of(step)
    origin, needed, sources = quote, quote, [quote]
    other_caution = any(flat(line) not in flat(quote) for line in SENTENCE.split(caution))
    if parts:
        unlike = unlike_source(step, parts)
        own = text_of(step, [name for name in ('title', 'caution') if name not in unlike])
        # 내용에도 있거나 위쪽 행에서 온 제목은 뺀다. 고칠 수 없는 제목에 남은 '하지 않는다'가 내용에서 빠진 것을 가린다
        title = flat(step['title'])
        text = text_of(step, [] if 'title' in unlike or title in flat(quote) and title not in flat(parts.detail) else ['title'])
        origin, needed, sources = f'{quote}\n{parts.detail}', parts.detail, [quote, parts.detail]
        other_caution = 'caution' in unlike
    mine, source = values(own), values(origin)
    wrong = not_in(mine, source)
    wrong = [key for key in wrong if key[1] or not any(number == key[0] and unit for number, unit in wrong)]  # '토크(N·m): 40'의 40과 40 N·m은 한 값이다
    result = [(mine[key], '원문 근거에 없는 값이에요.') for key in wrong]
    numbers = {number for number, _ in mine}
    changed = {kind(unit) for _, unit in wrong}  # 같은 단위의 값을 바꿨다고 이미 알렸으면 또 알리지 않는다
    result += [(shown + ONLY_SOURCE, '원문에 있는 값이 정리한 내용에서 빠졌어요.')
               for key, shown in values(needed).items() if key[1] not in OPTIONAL and key not in mine and kind(key[1]) not in changed
               and not (key[1] == '토크' and key[0] in numbers)]
    result += moved(step, own, sources, mine.keys() & source.keys())
    result += strange_names(step, origin)
    turns = turned(text, origin)
    result += [(f'"{here}"', f'원문에는 "{there}"라고 적혀 있어요. 뜻이 뒤집히지 않았는지 확인해 주세요.') for here, there in turns]
    warned = len(result)
    if other_caution:
        result.append((f'주의사항: {caution}', '원문 근거에 그대로 없는 주의사항이에요.'))
    elif not caution:
        result += [(f'주의사항: {line.strip()}{ONLY_SOURCE}', '원문의 주의사항이 정리한 내용에서 빠졌어요.')
                   for line in WARNING.findall(normalize('NFKC', quote)) if flat(line) not in flat(text)]
    if len(result) == warned:  # 주의사항이 다르다고 이미 알렸으면 같은 문장을 또 알리지 않는다
        result += [(f'"{words}"', '원문과 한쪽에만 있는 말이에요. 뜻이 뒤집히지 않았는지 확인해 주세요.')
                   for words in reversed_not(text, origin)]
    return list(dict.fromkeys(result))


def wrong_answers(questions, steps):
    """승인한 단계와 값이 다른 퀴즈: [(문제 번호, 단계 번호, 다른 값들)]. 원문이 아니라 관리자가 승인한 값이 기준이다."""
    texts = {step['no']: values(text_of(step, skip=('title',))) for step in steps}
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


def doubled_answers(questions, steps):
    """정답과 같은 값의 보기가 또 있는 문제: [(문제 번호, 같은 값의 보기들)]. 맞는 답이 둘 이상이면 문제가 틀린 것이다.
    승인한 단계에 있는 값(단위가 붙은 값)이 보기에 둘 이상 있어도 같다."""
    texts = {step['no']: values(text_of(step, skip=('title',))) for step in steps}
    result = []
    for number, one in enumerate(questions, 1):
        answer = one['choices'][one['correct']]
        known = texts.get(one['step'], {})
        same = [label for place, label in enumerate(one['choices']) if place != one['correct'] and same_value(label, answer)]
        approved = [label for label in one['choices']
                    if (found := values(PLACE.sub('', label))) and all(key[1] for key in found) and not not_in(found, known)]
        if same or len(approved) >= 2:
            result.append((number, list(dict.fromkeys(same + [label for label in approved if label != answer]))))
    return result


NAME_FIELDS = ('part', 'tool', 'spec', 'condition', 'direction')


def exact_value(answer, step):
    """정답이 단계의 한 칸 값(공구·부품·규격·조건·방향, 쉼표로 나눈 하나)과 똑같은지. 같으면 사람이 따로 볼 필요가 없다."""
    mine = flat(answer)
    return bool(mine) and any(flat(item) == mine for key in NAME_FIELDS
                              for item in re.split(r'[,/;\n]', str(step.get(key) or '')) if item.strip())


# ---- 문제 글의 낱말(검토 4번) ----
# 공구·부품 이름을 목록으로만 거르면 목록에 없는 이름(예: '스크레이퍼')은 못 잡는다. 그래서 문제 글의 한글 낱말을
# 조사·어미를 떼고 단계 글(원문 근거 포함)에서 찾고, 못 찾은 낱말이 있으면 관리자가 확인하게 한다(버리지 않는다).
# 품사 분석기 없이 하는 일이라 뜻이 같은 다른 말(체결/조임)도 못 찾은 말로 나온다. 그때는 관리자가 '확인함'을 누르면 된다.
ASKING = set('''무엇 무엇인가 무엇인가요 무엇일까 얼마 얼마나 몇 몇개 어느 어떤 어떻게 언제 어디 무슨 왜 다음 중 것 때 경우 이때 그때
    공구 부품 규격 조건 방향 주의 주의사항 단계 작업 값 토크 순서 사용 시간 이유 방법 정답 내용 설명 확인 기준 수치 단위 크기 개수 횟수
    올바른 옳은 맞는 알맞은 틀린 바른 정확한 적절한 필요한 정해진 적힌 나온 쓰는 사용하는 해야 하는 할 하나요 합니까 하면 먼저 가장 처음 마지막
    위해 위한 동안 전 후 뒤 다음에 전에 후에 뒤에 각 모든 두 세 네 한 이 그 저 아래 위 보기 문제 매뉴얼 원문 경고 위험
    최소 최대 적어도 반드시 꼭 항상 기간 길이 거리 정도'''.split())
ENDINGS = ('입니까', '습니까', '합니까', '인가요', '하나요', '할까요', '하려면', '나요', '니까', '까요', '는가', '려면', '으면', '어야', '아야',
           '려야', '여야', '해야', '하기', '하는', '하고', '하여', '해서', '하면', '되는', '되면', '할', '한', '기', '에서', '으로', '에게', '까지', '부터', '처럼', '보다', '이나', '이란', '과', '와', '은', '는', '이', '가', '을',
           '를', '에', '로', '의', '도', '만', '요')
HANGUL_WORD = re.compile(r'[가-힣]+')


def jamo(text):
    """한글을 자모로 푼 글(받침 비교용). 한글이 아닌 글자는 그대로."""
    out = []
    for char in text:
        code = ord(char) - 0xAC00
        if 0 <= code < 11172:
            out += [chr(0x1100 + code // 588), chr(0x1161 + code % 588 // 28)] + ([chr(0x11A7 + code % 28)] if code % 28 else [])
        else:
            out.append(char)
    return ''.join(out)


def stem(word):
    """낱말 끝의 조사·어미를 두 번까지 뗀다('나사를' → '나사', '기다리나요' → '기다리')."""
    for _ in range(2):
        cut = next((end for end in ENDINGS if word.endswith(end) and len(word) - len(end) >= 1), None)
        if not cut:
            break
        word = word[:-len(cut)]
    return word


def unknown_words(prompt, step):
    """문제 글의 한글 낱말 가운데 단계 글과 원문 근거에서 찾지 못한 것(관리자 확인 필요). 묻는 말(ASKING)과 한 글자 낱말은 견주지 않는다.
    마지막 글자의 받침은 빼고 견준다('조일'은 '조인다', '멈출'은 '멈춘다'에서 찾는다)."""
    source = jamo(flat(tidy('\n'.join(str(step.get(name) or '') for name in (*FIELDS, 'quote')))))
    found = []
    for word in HANGUL_WORD.findall(tidy(prompt)):
        base = stem(word)
        if len(base) < 2 or word in ASKING or base in ASKING:
            continue
        letters = jamo(base)
        if letters[-1] >= '\u11a8':  # 끝 받침
            letters = letters[:-1]
        if letters not in source:
            found.append(base)
    return list(dict.fromkeys(found))


def prompt_words(questions, steps):
    """{문제 번호: 문제 글에서 원문에 없는 낱말}. 없는 문제는 빠진다."""
    by_no = {step['no']: step for step in steps}
    result = {}
    for number, one in enumerate(questions, 1):
        words = unknown_words(one['prompt'], by_no[one['step']]) if one['step'] in by_no else []
        if words:
            result[number] = words
    return result


def written_answers(questions, steps=None):
    """관리자가 직접 확인해야 하는 문제의 번호: 정답이 글이라 값으로 견줄 수 없거나, 문제 글에 원문에서 찾지 못한 낱말이 있다.
    steps를 주면 정답이 그 단계의 한 칸 값과 똑같은 문제는 정답 때문에는 넣지 않는다(자동 통과)."""
    by_no = {step['no']: step for step in steps or []}
    strange = prompt_words(questions, steps or [])
    return [number for number, one in enumerate(questions, 1)
            if number in strange or (not values(PLACE.sub('', one['choices'][one['correct']]))
                                     and not (one['step'] in by_no and exact_value(one['choices'][one['correct']], by_no[one['step']])))]
