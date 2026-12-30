"""규격 칸과 공구 칸에 들어갈 값을 원문으로 정한다. 모델 없이 정하므로 같은 글은 늘 같은 결과가 나온다.

- 이름표가 붙은 값("공구: 토크 렌치")은 원문에서 바로 읽는다. 모델 값보다 우선한다.
- 이름표가 없는 값은 모델이 고른다. 규격이나 공구가 아닌 것이 문장으로 분명하면 빼고, 확실하지 않으면 두고 확인을 요청한다.
"""
import re

from ai.llm.pdf_labels import (
    CODE, FIELD_NAMES, NOT_IN_USE, OTHER_MEASURE, TOOL_NOUN, UNIT_NOTE, heading_name, is_labeled, label_value, read_label, read_labels,
)
from ai.llm.pdf_parts import TORQUE_UNIT, _groups, _said, is_caution, marker
from ai.llm.pdf_retrieval import NUMBERED_STEP, SENTENCE_END, VALUE_UNIT, _compact

# ---- 이름표 ----
_OPEN = r"(?:^[ \t]*(?:[-–—•·*※▶►■□○●◦]+[ \t]*)?[\[(（［【<〔〈]?[ \t]*|[,;/|(（\[〔〈][ \t]*|[.。][ \t]+|[ \t]{2,})"
LABEL = re.compile(_OPEN + "(?:" + "|".join(f"(?P<{name}>{words})" for name, words in FIELD_NAMES.items())
                   + rf"){UNIT_NOTE}[ \t]*(?:[\])）］】>〕〉][ \t]*[:：]?|[:：])[ \t]*", re.I)
COLUMNS = {"공구": "tool", "규격": "spec"}
# 쓰지 말라고 적은 공구. "미사용 공구: 임팩트 렌치"
UNUSED_TOOL = re.compile(rf"^\s*(?:\S+\s+)?[가-힣]*(?:{NOT_IN_USE})\s*(?:공구|도구)\s*(?:[:：]|\s)")


def is_label_row(text):
    """작업 없이 이름표와 값만 적힌 행인가. 번호가 붙은 행은 작업의 시작이다."""
    if NUMBERED_STEP.match(text) or is_caution(text):
        return False
    label = LABEL.match(text)
    return bool(is_labeled(text) or (label and label.start() == 0))


def owns_label(text):
    """이 행이 공구나 규격 이름표로 시작하는가."""
    return is_label_row(text) and bool(LABEL.match(text) or read_label(text) and read_label(text)[0] in COLUMNS)


def _cells(row):
    """"공구 | 토크 렌치"처럼 이름 칸과 값 칸이 번갈아 적힌 표의 행."""
    cells = [cell.strip() for cell in row.split("|")]
    for name_cell, value in zip(cells[::2], cells[1::2]):
        name = COLUMNS.get(heading_name(name_cell.rstrip(" :：")))
        if name and not heading_name(value):
            yield name, value


def labeled_values(rows, skip=()):
    """이 단계의 행에 이름표로 적힌 값 {칸: [값, ...]}. 같은 값은 한 번만, 원문 순서대로 넣는다.

    skip: 주의사항 묶음에 든 행(0부터). 빈칸, "없음", "-"는 값이 아니다.
    """
    found = {}
    for first, last, _ in _groups(rows, skip):
        if first in skip or is_caution(rows[first]):
            continue
        text = " ".join(rows[first:last + 1])
        text = marker(text)[2] if NUMBERED_STEP.match(text) else text
        pairs = list(_cells(text)) if "|" in text else []
        if not pairs:
            pairs = [(label.lastgroup, label_value(text[label.end():])) for label in LABEL.finditer(text)]
            # 콜론 없이 "공구명  니퍼"로 적은 이름표
            pairs += [(COLUMNS[field], value) for field, _, value in read_labels(text) if field in COLUMNS and not any(COLUMNS[field] == name for name, _ in pairs)]
        for name, value in pairs:
            if _said(value) and _compact(value) not in {_compact(known) for known in found.get(name, ())}:
                found.setdefault(name, []).append(value)
    return found


# "드라이버를 쓰지 않고", "망치 없이". "렌치를 쓰지 않으면 안 된다"는 쓰라는 말이다.
WITHOUT = re.compile(r"(?<!\S)(?:\S{1,20}(?:(?<=[와과나,])|\s(?:및|또는))\s+(?:\S{0,20}[^\s로고를을]\s+)?){0,3}\S{1,30}?(?:(?:을|를|은|는|도)?\s+(?:절대(?:로)?\s+)?(?:(?:사용|이용)(?:을|은|이)?\s*(?:금지|불가(?!피)|(?:하지|해서는|하면)\s*(?:않|말|마|못|안))"
                     r"|(?:쓰지|써서는|쓰면)\s*(?:않|말|마|못|안))(?!으면|고는|고서는)|\s+(?:없이|대신))")


def without_unused(rows):
    """쓰지 않는다고 적은 공구를 뺀 원문."""
    return " ".join(WITHOUT.sub(" ", " ".join(" ".join(row for row in rows if not UNUSED_TOOL.match(row)).split())).split())


# ---- 이름표가 없는 값 ----
# 조사는 물건의 이름에 붙지 않는다. "축 끝에", "턱까지", "커버를"은 문장에서 잘라 낸 말이다.
PLACE_TAIL = re.compile(r"[가-힣A-Za-z0-9)](?:에서|에|까지|부터|마다|처럼|보다|쪽으로|을|를)$")
CLAUSE_TAIL = re.compile(r"[가-힣](?:다|하고|하며|하여|해서|한\s*(?:뒤|후|다음)|도록|면서|시오|세요)[.。]?$")
# 물건을 고르는 값이 아니라 꾸미기만 하는 말. 우리말 관형사와 "낡은", "가열한" 같은 꼴은 상태를 말한다.
STATE_ONLY = re.compile(r"(?:새|새로운|헌|옛|각|각각|모든|전체|기존|나머지|이|그|저|해당|같은|다른|여러|양|[가-힣]+(?:은|는|던|한|된|진|친))")
# 공구가 아니라 부품에 하는 일. "끼운다", "설치한다"처럼 공구에도 쓰는 말은 넣지 않는다.
PART_WORK = (r"(?:덮|씌우|씌운|조이|조인|조여|조립|체결|풀어|풀고|푼다|푼\s|분리|떼어|떼고|뗀|빼|뺀|교체|교환|갈아|닫|닦|열고|연다|열어|청소|세척|주입|채우|채운|도포"
             r"|윤활|칠하|칠한|버리|버린)")
# "중형", "이중식"처럼 품번 없이도 물건을 고르는 말
KIND = re.compile(r"(?:형|식|급|종|호|용|제|등급|사이즈|인치|밀리|규격)$")
CHOOSES = r"(?:고르|고른|골라|선택|선정|사용|이용|쓴|쓰|써)"
_BETWEEN = r"(?:(?!\S*(?:을|를|고|며|여|서|어|아|려|워|한|된)\s)\S+\s+){0,3}?"


# ---- 문장 속의 공구 ----
SENTENCES = re.compile(r"(?<=[가-힣][.。])\s+")
# 도구로 쓰는 것이 아니라 그 자리로 옮기거나, 그것으로 바꾸거나, 그렇게 적혀 있다는 말
NOT_USED = re.compile(r"\s*(?:\S+\s+)?(?:교체|교환|바꾸|바꾼|바꿔|보내|보낸|옮기|옮긴|이동|연결|넘어|들어가|흐르|가는|오는|나가|이어지|통하|향하"
                      r"|(?:표시|표기|기재|인쇄|각인|명명)(?:된|되어|돼)|적힌|적혀|쓰인|쓰여|새겨진|부르|부른|불리|불린)")
FORBIDDEN_USE = re.compile(r"지\s*(?:않|말|마|못)|금지|불가")
STOPS = re.compile(r"(?!(?:곧은|와이어|에어|기어|타이어|도어)$)(?:.*(?:을|를|은|는|에|마다|까지|부터|처럼|보다|에서|의|고|며|서|로|한|된|던|뒤|후|다음|때|[.,:;)]|개|번"
                   r"|지|게|히|내|아|어|여|려|워|해|켜|펴|면|록|채|씩)|직접|다시|모두|새|헌|기존|같은|없이|대신)$")
# 도구 이름이지만 기계의 부품일 때도 많아 문장만 보고 채우지 않는다. 재는 말과 함께 쓴 압력계는 도구다.
OFTEN_PARTS = re.compile(r"(?:펌프|핸들|클램프|히터|받침대|온도계|압력계|(?<!멀티)미터|리프트|크레인|호이스트|거울|자석|프레스|타이머|대차|비트|테스터기?건)$")
METER = re.compile(r"(?!(?:기|설|한|통|합|세|경|관|단|체|생태|중|외|회|집|연|위|시)계$)[가-힣]{1,}계$")
MEASURES_WITH = re.compile(r"(?:^|\s)(?:재(?:고|며|어|서|거나|기|는|면|본|\s)|잰|잴|재[.。]?$|측정|계측)")
READS_WITH = re.compile(r"확인|점검|검사|읽")
# 하는 일까지 맞아야 도구인 물건
WITH_WORK = (
    (re.compile(r"(?:패드|천|수건|타월|종이)$"), re.compile(r"문지|문질|닦|갈아|연마|다듬|광을")),
    (re.compile(r"(?:매직|(?<![가-힣])연필|금긋기)$"), re.compile(r"표시|표기|적는|적고|긋|그어|그린|쓴다|칠")),
)
# "서보 드라이버"처럼 신호를 받는 전기 장치
DEVICE = re.compile(r"(?:서보|모터|스테핑|스텝|스테퍼|인버터|LED|엘이디|게이트|디스플레이|밸브|솔레노이드|릴레이|라인|버스|통신|축|구동)\s*(?:용\s*)?(?:드라이버|[Dd]river)$|콘솔$", re.I)
SENDS = re.compile(r"보내|보낸|전송|송신|인가|전달|입력한|입력하|공급")
PLUGS = re.compile(r"꽂|끼우|끼운|끼워|삽입|넣|밀어|결선")
COUNTS = re.compile(r"(?:한|두|세|네|다섯|여섯|여러|몇|양|각|\d+)$")


def _used_as_tool(name, before, after):
    """"이름 + 로/으로"가 도구로 쓴다는 말인가. before는 바로 앞 낱말, after는 뒤의 글."""
    if NOT_USED.match(after) or DEVICE.search(f"{before} {name}"):
        return False
    clause = re.split(r"(?<=[고며])\s", after)[0]
    if FORBIDDEN_USE.search(clause):
        return False
    noun = name.split()[-1]
    if noun in ("줄", "건") and COUNTS.search(name[:-1].strip() or before):
        return False  # 한 줄로, 세 건으로
    if noun == "줄" and re.search(r"묶|매단|매달|늘어놓|세운|세우", clause):
        return False
    if re.search(r"드라이버$", noun) and SENDS.search(clause):
        return False
    return not (re.search(r"소켓$", noun) and PLUGS.search(clause) and not re.search(r"\d\s*(?:mm|㎜|인치)", f"{before} {name}"))


def _is_tool(name, before, after):
    """문장에서 도구로 쓴 이름인가. 이름만으로 모르면 하는 일까지 본다."""
    clause = re.split(r"(?<=[고며])\s", after)[0]
    if METER.search(name) and (MEASURES_WITH.search(clause) or READS_WITH.search(clause) and not OFTEN_PARTS.search(name)):
        return True
    if any(noun.search(name) and work.search(clause) for noun, work in WITH_WORK):
        return True
    whole = name if name != "건" and TOOL_NOUN.search(name) else f"{before} {name}"
    return bool(TOOL_NOUN.search(whole)) and not OFTEN_PARTS.search(name) and not (name.endswith("건") and not re.search(r"\S\s?건$", whole))


NOTED_TOOL = re.compile(r"(?:^|(?:다|것|시오|세요|하라)[.。]?)\s*[(（\[]([^()（）\[\]:：]{2,40})[)）\]][.。]?$")


def used_tools(rows):
    """이름표 없이 "스패너로 조인다"처럼 쓰임이 분명한 공구. 원문 순서대로 준다."""
    found = []
    for sentence in SENTENCES.split(" ".join(rows)):
        if is_caution(sentence) or LABEL.search(sentence):
            sentence = "" if is_caution(sentence) else sentence[:LABEL.search(sentence).start()]
        words = sentence.split()
        for index, word in enumerate(words):
            used = re.fullmatch(r"(.+?)(?:으로|로)[,]?", word)
            after = " ".join(words[index + 1:])
            if not used:
                used = re.fullmatch(r"(.+?)(?:을|를)", word) if re.match(r"사용|이용|써서|대고\s", after) else None
            before = words[index - 1] if index else ""
            if not used or not _is_tool(used[1], before, after) or not _used_as_tool(used[1], before, after):
                continue
            name, place = [used[1]], index - 1
            while place >= 0 and len(name) < 3:
                pair = re.fullmatch(r"(.+?)(?:와|과|나|이나)", words[place])
                if pair and not TOOL_NOUN.search(pair[1]) or not pair and STOPS.fullmatch(words[place]) or marker(words[place] + " 가")[1]:
                    break
                name.insert(0, words[place])
                place -= 1
            name = " ".join(name)
            if _compact(name) not in {_compact(known) for known in found}:
                found.append(name)
        if note := NOTED_TOOL.search(sentence):
            found += [name for name in map(str.strip, re.split(r"[,/]", note[1])) if TOOL_NOUN.search(name) and not OFTEN_PARTS.search(name)
                      and not re.search(NOT_IN_USE, name) and _compact(name) not in {_compact(known) for known in found}]
    return found


def _misused(value, plain):
    """원문에서 도구가 아닌 뜻으로만 쓴 이름인가: 한 줄로, 서보 드라이버로 신호를 보낸다."""
    if DEVICE.search(value):
        return True
    found = [(plain[:match.start()].split()[-1:] or [""], SENTENCES.split(plain[match.end():])[0])
             for match in re.finditer(r"(?<![가-힣A-Za-z0-9])" + re.escape(value) + r"(?:으로|로)\s+", plain)]
    others = len(re.findall(r"(?<![가-힣A-Za-z0-9])" + re.escape(value), plain))
    return bool(found) and len(found) == others and not any(_used_as_tool(value, before[0], after) for before, after in found)


# "볼트 M10", "M12x40 육각 볼트"의 나사 호칭. "M8A"의 M8처럼 일부만 떼지 않는다.
_THREAD = r"M\d+(?:\.\d+)?(?:\s?[x×X]\s?\d+(?:\.\d+)?)*[A-Z]?(?![A-Za-z0-9]|\.\d|-[A-Za-z0-9])"
FASTENER_SIZE = re.compile(rf"(?:볼트|너트|나사|와셔)\s*(?P<after>{_THREAD})|(?<![A-Za-z0-9-])(?P<before>{_THREAD})\s*(?:[가-힣]{{1,4}}\s*)?(?:볼트|너트|나사|와셔)")


def _forbidden(plain, end):
    """이 자리에 적힌 물건을 쓰지 말라는 말이 이어지는가. "M8x20은 사용 금지이므로"."""
    clause = re.split(r"(?:므로|니까?|고|며|지만)\s|[,.。]\s", plain[end:] + " ")[0]
    return bool(re.match(r"\S*(?:\s*(?:볼트|너트|나사|와셔))?(?:은|는|을|를|이|가)?\s*(?:절대\s*)?(?:사용|쓰|혼용|체결)\S*\s*(?:금지|불가|않|말|못|마)", clause)
                or re.search(r"(?:사용|혼용)\s*(?:금지|불가)", clause))


# "5 A에서 10 A로 바꾼다", "M8 볼트를 M10으로 교체한다"의 앞뒤 값과 "5 mm에서 10 mm 사이"의 두 끝
_VALUE = r"(?<![A-Za-z0-9.-])[A-Za-zØΦφ]{0,5}-?\d(?:[A-Za-z0-9.,×/-]*[A-Za-z0-9])?(?:\s?[A-Za-zΩ℃°%㎜㎝]{1,5}(?![A-Za-z]))?"
_CHANGES = r"\s+(?:(?!\S*[고며]\s)\S+\s+){0,6}?(?:교체|교환|변경|바꾸|바꾼|바꿔|바뀌|바뀐|갈아|올리|올린|높이|높인|낮추|낮춘|늘리|늘린|줄이|줄인)(?!지\s*(?:않|말|마))"
CHANGE = re.compile(rf"(?P<old>{_VALUE})(?P<kind>(?:\s?[가-힣]+?){{0,2}}?)(?P<how>에서|을|를)\s+(?:(?:빼|풀|떼|떼어\s?내|분리하|제거하)고\s+)?(?P<new>(?:(?!에서\s|[을를고]\s)(?:[^.。|]|\.(?=\d))){{1,30}}?)(?:으로|로),?(?={_CHANGES})")
RANGE = re.compile(rf"(?P<both>(?P<old>{_VALUE})(?:에서|부터)\s+(?P<new>{_VALUE}))\s*(?:사이|까지|범위|이내)")


def _changed(value, plain):
    """바꾸기 전 값이면 바꾼 뒤의 값, 범위의 한쪽 끝이면 범위 전체. (값, 확인이 필요한가)"""
    def holds(part):
        return bool(re.search(r"(?<![A-Za-z0-9.])" + re.escape(part) + r"(?![A-Za-z0-9]|\.\d)", value))

    for found in RANGE.finditer(plain):
        if value in (found["old"], found["new"]):
            return found["both"], False
    changes = list(CHANGE.finditer(plain))
    for found in changes:
        old, new, kind = found["old"], found["new"].strip(), found["kind"].strip()
        if not holds(old) or not re.search(r"(?<![A-Za-z0-9])" + re.escape(value), plain[:found.end()]):
            continue
        size = re.fullmatch(rf"({_VALUE})\s*([가-힣]*)", new)
        if size and (not size[2] or size[2] == kind):
            whole = bool(kind and size[2] and kind in value)
            return new if whole else size[1], len(changes) > 1
        if found["how"] == "에서":
            return value, True  # 바꾼 뒤의 값을 하나로 정하지 못했다.
    return value, False


def fastener_size(rows):
    """이름표 없이 볼트나 너트 옆에 적힌 나사 호칭. 하나뿐일 때만 준다. 바꾸는 작업이면 바꾼 뒤의 호칭이다."""
    sentences = [sentence for sentence in SENTENCES.split(" ".join(rows)) if not is_caution(sentence)]
    found = {_changed(match["after"] or match["before"], sentence)[0] for sentence in sentences for match in FASTENER_SIZE.finditer(sentence)
             if not _forbidden(sentence, match.end("after") if match["after"] else match.end("before"))}
    return found.pop() if len(found) == 1 else ""


FASTENER = re.compile(r"(?:볼트|너트|나사|와셔|오링|O[- ]?링)$|^M\d+(?:\s*[x×]\s*\d+)?$", re.I)
# "K-4 긴 받침을 끼운다"의 K-4. 끼우거나 바꾸는 물건 앞에 적힌 번호만 본다.
PART_CODE = re.compile(r"(?<![A-Za-z0-9-])(?!M\d)[A-Z]{1,5}-?\d[A-Z0-9.-]*(?![A-Za-z0-9])")
_NAMES_PLACE = (r"(?:(?!\S*(?:을|를|에|에서|로|의|와|과)\s)\S+\s+)?\S*(?:(?:도면|(?:회로|배치|배선|조립)도|구역|구간|지점|(?<!스)위치|자리|라인|창고|작업대|공정|그림|사진|항목|절차서?|문서|지침서?|화면|알람)"
                r"(?:을|를|에|에서|으로|로|의|은|는|이|가|과|와)?|(?:선반|칸|버튼|스위치|단자|채널|표)(?:에|에서|으로|로|의))(?:\s|[,.]|$)")  # 스위치와 단자는 갈아 끼우는 부품일 때도 있다.
# 스위치나 호이스트를 올리는 것은 물건을 놓는 일이 아니라 움직이는 일이다.
_MOVED = r"(?:스위치|버튼|레버|손잡이|핸들|차단기|밸브|호이스트|크레인|리프트|문|도어|셔터|브레이크|모터|펌프|시동)"
_FITTED = re.compile(r"(?:\s+(?!\S*(?:에|에서|로|의|와|과|을|를)\s)[가-힣]+){0,3}?(?:\s+[가-힣]+)?(?:(?<!" + ")(?<!".join(_MOVED[3:-1].split("|")) + r")(?:을|를)\s+(?:\S+\s+){0,3}?"
                     r"(?:두르|두른|둘러|감(?:는|아|은|고|싸|싼)|걸(?!레|림|리)|건다|거는|세우|세운|세워|덮|댄다|대(?:고|어|는)\b|받치|받친|받쳐|올리|올린|올려|놓|둔다|깔|깐다|매단|매달|채우|채운|채워)"
                     r"|(?:을|를)\s+(?:\S+\s+){0,3}?(?:끼우|끼운|끼워|넣|꽂|삽입|설치|조립|장착|체결|부착|붙이|붙인|붙여|교체|교환|바꾸|바꾼|바꿔|갈아|고정|씌우|씌운|씌워|얹|조이|조인|조여))")


def _names_place(plain, end):
    """이 자리의 번호가 물건이 아니라 도면, 구역, 단자의 이름인가: "K-4 도면", "A-1 구역으로"."""
    return bool(re.match(rf"\s*{_NAMES_PLACE}", plain[end:]))


def part_code(rows):
    """문장에서 끼우거나 바꾸는 물건 앞에 적힌 부품 번호. 번호가 하나뿐일 때만 준다."""
    sentences = [sentence for sentence in SENTENCES.split(" ".join(rows)) if not is_caution(sentence)]
    codes = [(match[0], sentence, match.end()) for sentence in sentences for match in PART_CODE.finditer(sentence) if not _names_place(sentence, match.end())]
    if len({code for code, _, _ in codes}) != 1:
        return ""
    return next((code for code, sentence, end in codes if _FITTED.match(sentence[end:]) and not _forbidden(sentence, end)), "")


# ---- 토크 ----
_TORQUE = re.compile(
    rf"(?:(?:(?:체결|조임)\s*)?토크\s*[:：]?\s*)?(?:약\s*)?\d+(?:[.,]\d+)?(?:\s*(?:{TORQUE_UNIT}))?(?:\s*[~∼〜±–-]\s*\d+(?:[.,]\d+)?)?"
    rf"\s*(?:{TORQUE_UNIT})(?![A-Za-z])(?:\s*(?:이상|이하|미만|초과))?(?:\s*(?:으로|로))?", re.I)


def without_torque(value):
    """규격 칸에서 토크를 뺀 값과, 규격과 섞여 있어 확인이 필요한가. "M12 70 N·m"는 M12만 남긴다."""
    if not _TORQUE.search(value):
        return value, False
    rest = [part.strip(" ,;/|()（）") for part in _TORQUE.split(value)]
    rest = [part for part in rest if re.search(r"\w", part)]
    if not rest:
        return "", False
    # 토크가 가운데 있으면 양쪽을 이을 수 없다. 규격이 지워지지 않게 그대로 두고 확인하게 한다.
    return (rest[0], False) if len(rest) == 1 else (value, True)


def _followed(value, plain, tail):
    return re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(value) + tail, plain)


def without_fasteners(value):
    """공구 값에서 볼트, 너트, 나사, 와셔, 오링과 "M8"을 뺀다. 끼우는 물건이지 공구가 아니다. "너트 드라이버"는 공구다."""
    items = re.split(r"(\s*[,|]\s*)", value)
    if not any(map(FASTENER.search, items[::2])):
        return value
    return ", ".join(item for item in items[::2] if item and not FASTENER.search(item))


def _worked_on(value, plain):
    """"커버를 덮고"의 커버처럼 작업을 받는 부품인가."""
    return _followed(value, plain, rf"(?:을|를)\s+{_BETWEEN}{PART_WORK}")


def _is_fragment(value):
    return bool(PLACE_TAIL.search(value) or CLAUSE_TAIL.search(value) or SENTENCE_END.search(value) or STATE_ONLY.fullmatch(value))


# 문장 속의 호칭 하나: M12x40, P-22A, SUS304
DESIGNATION = re.compile(r"(?<![A-Za-z0-9-])(?:M\d+(?:\.\d+)?(?:\s?[x×]\s?\d+(?:\.\d+)?)*|[A-Z]{1,5}-?\d[A-Z0-9.-]*[A-Z0-9])(?![A-Za-z0-9])")
PARTICLE = re.compile(r"[가-힣A-Za-z0-9)℃%](?:을|를|에|에서|은|는|으로|고|며)\s")
RO_TAIL = re.compile(r"(?:아래|위|이하|이상|미만|[가-힣]*[쪽향]|[^가-힣])(?:으로|로)$|으로$")


# "M8 x 4개"의 " x 4". 크기가 아니라 개수다.
PIECES = re.compile(r"\s?[x×]\s?\d+(?=\s*(?:개|본|장|매|조|세트|곳|군데))")


def _whole(value, plain):
    """원문의 "M6×16"에서 "M6"만 옮긴 값은 원문에 적힌 대로 되돌린다. (값, 확인이 필요한가)"""
    found = {match[0] for match in DESIGNATION.finditer(PIECES.sub("", plain))}
    longer = {one for one in found if re.match(re.escape(value) + r"(?!\d)", one)}
    if value in found or not longer or not re.search(r"\d", value):
        return value, False
    return (longer.pop(), False) if len(longer) == 1 else (value, True)


def trim(name, value, plain):
    """모델이 단계 번호나 이름표, 문장째 옮긴 값을 다듬는다. 원문에 이어져 있는 글만 남긴다. (값, 확인이 필요한가)"""
    if NUMBERED_STEP.match(value):
        value = marker(value)[2]
    if label := read_label(value):
        if COLUMNS.get(label[0]) == name or name == "part" and label[0] in ("부품", "부품번호"):
            value = label[2]
        elif name in COLUMNS.values():
            return "", False  # 규격 칸의 "절단 길이 300 mm"
    if name == "tool":
        value = without_fasteners(value)
        words = value.split()
        if not re.search(r"[,|/]", value) and TOOL_NOUN.search(value):  # "나사마다 페인트 마커"
            value = " ".join(words[max((place for place, word in enumerate(words[:-1], 1) if PLACE_TAIL.search(word)), default=0):])
    if name == "spec" and OTHER_MEASURE.match(value):
        return "", False
    if name == "spec" and (CLAUSE_TAIL.search(value) or RO_TAIL.search(value)):
        bare = re.sub(r"(?:으로|로)$", "", value)
        if not CLAUSE_TAIL.search(value) and not PARTICLE.search(value) and not re.search(r"(?:아래|위|쪽|방향)$", bare):
            return _changed(bare, plain)  # "10 mm 이하로"
        found = set(DESIGNATION.findall(value))
        if len(found) == 1:
            return found.pop(), bool(CLAUSE_TAIL.search(value))
    if name != "spec":
        return value, False
    value, unsure = _whole(value, plain)
    changed, ask = _changed(value, plain)
    return changed, unsure or ask


# "두 개씩", "4개씩". 숫자만 적은 "8개"는 순서나 크기일 수 있어 두고 묻는다.
COUNTED = re.compile(r"(?:(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|몇|여러)\s*(?:개|장|매|쌍|벌|곳|군데|자루|줄|세트|번|바퀴)(?:\s*씩)?|\d+\s*(?:개|장|매|쌍|벌|세트|EA|ea)\s*씩)")


def judge_spec(value, plain, part=""):
    """"yes"(그대로 둔다), "ask"(두고 확인을 요청한다), "no"(뺀다)"""
    places = [match.end() for match in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(value) + r"(?![A-Za-z0-9])", plain)]
    if places and all(_forbidden(plain, place) for place in places):
        return "no"
    if places and PART_CODE.fullmatch(value) and all(_names_place(plain, place) for place in places):
        return "no"  # "K-4 도면을 본다"
    if COUNTED.fullmatch(value) or re.search(r"[가-힣][게히]$", value) and not re.search(r"[A-Za-z\d]", value):
        return "no"  # 두 개씩, 느슨하게, 천천히
    if CODE.search(value):
        # 규격이 든 말은 지우지 않는다. 문장째 옮긴 것이면 확인하게 한다.
        return "ask" if CLAUSE_TAIL.search(value) or PLACE_TAIL.search(value) or RO_TAIL.search(value) else "yes"
    if re.search(r"\d", value) and not CLAUSE_TAIL.search(value):
        return "ask"  # 8개, 10분, 2번 단자. 수량이나 순서일 수 있다.
    if _is_fragment(value) or (part and _compact(value) == _compact(part)) or _followed(value, plain, r"(?:에|에서|까지|부터)\s") \
            or _worked_on(value, plain):
        return "no"
    if KIND.search(value):
        return "ask"
    # 숫자도 품번도 없는 말이 도구 이름이거나, "새 개스킷"처럼 꾸민 물건이거나, "개스킷을 끼운다"처럼 일을 받는 물건이면 규격이 아니다.
    if TOOL_NOUN.search(value) or STATE_ONLY.fullmatch(value.split()[0]) or _followed(value, plain, rf"(?:을|를)\s+(?!\S*{CHOOSES})"):
        return "no"
    return "ask"


NO_TOOL = re.compile(r"(?:맨|양|한|두|오른|왼)?\s?손(?:가락|바닥)?|(?:수|손)\s?작업|육안|맨눈|눈")


def judge_tool(value, plain, part=""):
    if NO_TOOL.fullmatch(value) or _misused(value, plain):
        return "no"
    used = _followed(value, plain, r"(?:으로|로)[,\s]") or _followed(value, plain, r"(?:을|를)\s+(?:사용|이용|써서|쓴)")
    if TOOL_NOUN.search(value):
        return "ask" if OFTEN_PARTS.search(value) and not used else "yes"  # "그릇을 받침대에 올린다"의 받침대
    if _is_fragment(value) or re.fullmatch(rf"{VALUE_UNIT.pattern}", value, re.I):
        return "no"
    if used:
        return "ask" if part and _compact(value) == _compact(part) else "yes"
    if (part and _compact(value) == _compact(part)) or _worked_on(value, plain):
        return "no"
    return "ask"


JUDGES = {"spec": judge_spec, "tool": judge_tool}
