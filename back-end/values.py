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
    text = re.sub(r'(?<=[a-z])\s*[·⋅.*/-]\s*(?=c?m(?![a-z]))', '', text)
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
    """제목(title)과 주의사항(caution) 가운데 원문에서 온 그대로가 아닌 것. 고칠 수 없게 하기 전에 고친 매뉴얼에만 있다."""
    quote, title, caution = flat(step['quote']), flat(step['title']), step['caution'].strip()
    same = {'title': title in quote or flat(parts.title).startswith(title),
            'caution': flat(caution) == flat(parts.caution) or all(flat(line) in quote for line in SENTENCE.split(caution))}
    return [name for name in same if not same[name]]


def differences(step, parts):
    """단계의 내용이 원문 근거와 다른 곳: [(화면에 보일 값, 안내)]. 관리자가 사유를 적고 확정해야 승인된다.

    parts는 원문 근거를 제목·내용·주의사항으로 나눈 것이다(manuals.source_parts). 표의 내용은 "머리글: 값"으로 적고 제목은 위쪽 행에서
    올 수도 있어, 원문 근거의 글만으로는 고친 것인지 알 수 없다. 제목과 주의사항은 원문에서 온 그대로면 견주지 않는다.
    """
    quote, caution = step['quote'], step['caution'].strip()
    origin = f'{quote}\n{parts.detail}'
    unlike = unlike_source(step, parts)
    own = text_of(step, [name for name in ('title', 'caution') if name not in unlike])
    text = text_of(step, [] if 'title' in unlike or flat(step['title']) in flat(quote) else ['title'])
    mine, source = values(own), values(origin)
    wrong = not_in(mine, source)
    result = [(mine[key], '원문 근거에 없는 값이에요.') for key in wrong]
    numbers = {number for number, _ in mine}
    changed = {kind(unit) for _, unit in wrong}  # 같은 단위의 값을 바꿨다고 이미 알렸으면 또 알리지 않는다
    result += [(shown + ONLY_SOURCE, '원문에 있는 값이 정리한 내용에서 빠졌어요.')
               for key, shown in values(parts.detail).items() if key[1] not in OPTIONAL and key not in mine and kind(key[1]) not in changed
               and not (key[1] == '토크' and key[0] in numbers)]
    result += moved(step, own, [quote, parts.detail], mine.keys() & source.keys())
    result += strange_names(step, origin)
    turns = turned(text, origin)
    result += [(f'"{here}"', f'원문에는 "{there}"라고 적혀 있어요. 뜻이 뒤집히지 않았는지 확인해 주세요.') for here, there in turns]
    warned = len(result)
    if 'caution' in unlike:
        result.append((f'주의사항: {caution}', '원문 근거에 그대로 없는 주의사항이에요.'))
    elif not caution:
        result += [(f'주의사항: {line.strip()}{ONLY_SOURCE}', '원문의 주의사항이 정리한 내용에서 빠졌어요.')
                   for line in WARNING.findall(normalize('NFKC', quote)) if flat(line) not in flat(text)]
    if len(result) == warned:  # 주의사항이 다르다고 이미 알렸으면 같은 문장을 또 알리지 않는다
        result += [(f'"{words}"', '원문과 한쪽에만 있는 말이에요. 뜻이 뒤집히지 않았는지 확인해 주세요.')
                   for words in reversed_not(text, quote)]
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


def written_answers(questions):
    """정답이 글이라 값으로 견줄 수 없는 문제의 번호. 관리자가 직접 확인해야 한다."""
    return [number for number, one in enumerate(questions, 1)
            if not values(PLACE.sub('', one['choices'][one['correct']]))]
