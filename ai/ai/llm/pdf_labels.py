"""이름표와 열 이름, 도구 이름, 하는 일의 이름을 읽는 규칙. 본문, 표, 값 비교가 모두 여기 것을 쓴다."""
import re
from functools import lru_cache

TORQUE_UNIT = r"(?:N\s*[·⋅.*/-]?\s*m|kgf\s*[·⋅.*/-]?\s*c?m|lbf\s*[·⋅.*/-]?\s*(?:ft|in))"
FIELDS = {
    "규격", "볼트규격", "품번", "부품번호", "부품", "공구", "방향", "수량", "단위",
    "토크", "체결토크", "조임토크", "길이", "피복길이", "폭", "간격", "두께", "깊이",
    "온도", "압력", "전압", "전류", "시간", "주기", "교체주기", "점검주기", "청소주기", "교환주기", "정비주기", "검사주기",
}
ALIASES = {"체결토크": "토크", "조임토크": "토크", "볼트규격": "규격", "품번": "부품번호", "torque": "토크",
           "bolttorque": "토크", "spec": "규격", "tool": "공구", "direction": "방향", "targettime": "시간",
           "표시구": "공구", "마킹도구": "공구"}

# ---- 공구와 규격의 이름 ----
# "공구 보관함", "사용 금지 공구", "다음 공구", "공구 번호", "규격 적합 여부"는 아니다.
_JOIN = r"[ \t]*(?:/|·|,|및|와|과)[ \t]*"
NOT_IN_USE = "금지|불가|다음|이전|보관|반납|미사용|제외|않는|불량|파손|분실|폐기|대여"
_GAUGE = r"치공구|필기구|측정구|계측기|측정기|계측[ \t]*기기|측정[ \t]*(?:기기|기구)"
_SIZE = "규격|사양|치수|호칭|형식"
FIELD_NAMES = {
    "tool": rf"(?:(?:(?![가-힣]{{0,6}}(?:{NOT_IN_USE}))[가-힣A-Za-z]{{1,8}}[ \t]*)?(?:공구|도구)|{_GAUGE})"
            rf"(?:{_JOIN}(?:장비|기구|도구|공구|{_GAUGE}))?(?:[ \t]*(?:명칭|명|이름|종류|규격|사양))?"
            r"|(?:(?!(?:시간|기간|근무|수명|납기|계약|보증|작업)[ \t]*연장)[가-힣]{1,8}[ \t]*)?연장"
            rf"|(?:장비|기구){_JOIN}(?:공구|도구)|(?:required[ \t]+)?tools?",
    # "공구 규격"은 공구에 대한 말이고, "관련 규격"과 "시험 규격"은 물건의 크기가 아니라 표준의 이름이다.
    "spec": rf"(?:(?![가-힣]{{0,6}}(?:{NOT_IN_USE}|공구|도구|관련|인증|시험|국제|포장))[가-힣A-Za-z]{{1,8}}[ \t]*)?(?:{_SIZE})"
            rf"(?:{_JOIN}(?:{_SIZE}|크기))?|크기{_JOIN}(?:{_SIZE})|spec(?:ification)?s?",
}
INTERVAL_LABEL = re.compile(r"^(?:(?:(?:점검|청소|교체|교환|정비|검사)\s*)?주기|interval|frequency)\s*[:：]", re.I)
LABELED_FIELD = re.compile(
    INTERVAL_LABEL.pattern + rf"|^(?:{FIELD_NAMES['tool']}|{FIELD_NAMES['spec']})\s*[:：]"
    r"|^(?:부품(?:\s*번호)?|품번|(?:[가-힣]{1,6}\s*)?(?:공구|도구|규격)|(?:(?:체결|조임)\s*)?토크|조건|적용 조건|주의(?:사항)?|방향"
    r"|(?:피복\s*)?길이|두께|간격|폭|온도|압력|수량|전류|전압|시간"
    r"|part|tool|spec|torque|condition|caution|direction)\s*[:：]",
    re.I,
)

# ---- 도구, 품번, 하는 일의 이름 ----
TOOL_NOUN = re.compile(
    r"(?:(?:^|\s)(?:정|끌|줄|톱|칼|솔|붓|자|잭|탭|건|펜)"
    # 돌리고 끼우는 것
    r"|렌치|스패너|몽키|라쳇|래칫|드라이버|드릴|임팩트|복스(?:알)?|소켓|비트|연장대|핸들|핸드\s?피스|리머|다이스|탭\s?홀더"
    # 잡고 빼고 누르는 것
    r"|펜치|니퍼|플라이어|롱노즈|첼라|집게|핀셋|겸자|바이스|클램프|풀러|탈착기|압착기|압입기|프레스|리벳터|리베터|지그|자석봉|자석"
    # 치고 젖히는 것
    r"|망치|장도리|해머|맬릿|펀치|송곳|지렛대|쇠지레|빠루|타이어\s?레버"
    # 자르고 갈고 벗기는 것
    r"|가위|커터|절단기|실톱|쇠톱|전공칼|스트리퍼|탈피기|그라인더|샌더|스크레이퍼|면취기|디버링기|사포|숫돌|연마석|홀쏘"
    # 닦고 쓸고 바르는 것
    r"|브러시|브러쉬|[가-힣](?<!콘)솔|페인트붓|빗자루|먼지떨이|밀대|걸레|헝겊|수세미|스펀지|면봉|와이퍼|청소기|헤라|주걱|스크래퍼|클리너|리무버"
    r"|급유기|주유기|주입기|주사기|스포이트|오일러|분무기|깔때기"
    r"|(?:히트|에어|글루|그리스|구리스|오일|스프레이|실리콘|실런트|코킹|핫멜트|타정|리벳|네일|도장|용접|공기|열풍|세척|납땜)\s?건"
    # 재는 것
    r"|줄자|곧은자|(?:직각|강철|철|곡|접이|삼각)자|눈금자|게이지|캘리퍼스?|노기스|마이크로미터|미터|인디케이터|테스터기?|측정기|검전기|검사기|검지기|탐지기|수준기|분도기|각도기"
    r"|수평계|각도계|온도계|압력계|저울|타이머|스톱워치|오실로스코프|컴퍼스|디바이더"
    # 비추고 보는 것
    r"|손전등|플래시|랜턴|헤드램프|(?:작업|점검|검사|탐조|투광|휴대)등|확대경|돋보기|루페|내시경|거울"
    # 표시하는 것
    r"|(?:유성|수성|네임|형광|볼|마킹|사인)펜|마커|분필|석필|초크|금긋기\s?바늘"
    # 데우고 드는 것
    r"|건조기|가열기|용접기|토치|인두기?|히터|리프트|호이스트|크레인|체인\s?블록|레버\s?블록|슬링|대차|펌프|받침대|사다리"
    r"|[Ww]rench|[Dd]river|[Ss]panner|[Gg]auge|[Hh]ammer|[Pp]liers|[Pp]uller|[Dd]rill|[Mm]eter|[Cc]utter|[Bb]rush|[Tt]weezers|[Rr]atchet|[Ss]ocket)$")
# 품번, 호칭, 치수, 정격처럼 물건을 고르는 표시: M10, P-22A, 6204, 1/2, 3-5, Φ8, SUS, 6 mm²
CODE = re.compile(
    r"[A-Za-zΦφØ⌀#]{1,12}[ -]?\d|\d[ -]?(?:(?!(?:ea|EA|pcs|PCS|set|SET)\b)[A-Za-z]|[㎜㎝㎟㎡℃°%\"″])"
    r"|\d[ ]?[x×*/-][ ]?\d|(?<![\d.])\d{3,}(?![\d.])(?!\s*(?:개|회|번|초|분|시간))|(?<![A-Za-z])[A-Z]{2,}(?![a-z])"
    r"|(?<![A-Za-z가-힣])[A-Z](?:형|급|종|타입)")
# "전동기", "소음"처럼 물건이나 양의 이름인 "~기", "~음"은 하는 일이 아니다.
WORK_NAME = re.compile(
    r"(?:체결|조립|분해|분리|점검|교체|교환|확인|청소|세척|조정|조절|제거|장착|탈거|탈착|설치|연결|고정|삽입|차단|투입|주입|급유|측정|계측|검사|시험|운전|가동"
    r"|정지|복귀|작업|처리|도포|절단|용접|압착|압입|가열|예열|냉각|건조|배출|배수|기록|기입|표시|정리|포장|이동|운반|준비|해체|부착|취부|결선|배선|보충|충전|윤활"
    r"|도장|연마|연삭|가공|천공|태핑|납땜|적재|보정|교정|설정|대기|유지|경화|탈지|회수|리셋|선정|선택|관리|변경"
    r"|(?:조이|끼우|빼|뽑|넣|풀|열|닫|걸|떼|붙이|맞추|돌리|누르|당기|밀|채우|비우|바르|닦|자르|깎|뚫|감|묶|놓|옮기|재|보|하|갈|씌우|덮|잠그|벗기|켜|끄)기"
    r"|조임|죔|풀림|끼움|채움|비움|닦음|잠금|누름|당김|돌림|맞춤|붙임|씌움|뽑음|뺌|넣음|바름)$")


# 묶어 적은 열 이름 "부품번호/치수", "모델(규격)"의 조각
_SPEC_SIDE = re.compile(rf"(?:{_SIZE}|크기|모델|형번|등급|정격|부품[ \t]*번호|품번|부품[ \t]*코드)[ \t]*(?:명|번호)?")
_NAME_SIDE = re.compile(r"(?:부품|자재|품|제품|재료)?[ \t]*(?:명칭|명|이름|목)|부품|자재|재질|재료|수량|개수")


def _joined_names(label):
    """묶어 적은 이름의 조각. 단위를 적은 괄호("규격(mm)")는 이름이 아니다. 하나뿐이면 빈 목록."""
    names = [name.strip() for name in re.split(r"[/·,(（\[\])）]|(?<=[가-힣])[ \t]*(?:및|와|과)[ \t]+", label) if name.strip()]
    names = [name for name in names if re.search("[가-힣]", name)]
    return names if len(names) > 1 else []


def is_mixed_spec(label):
    """규격이 부품 이름이나 수량과 한 열에 섞여 있는가: "부품명·규격"."""
    names = _joined_names(label)
    sizes = [bool(_SPEC_SIDE.fullmatch(name)) for name in names]
    return any(sizes) and not all(sizes) and all(size or _NAME_SIDE.fullmatch(name) for size, name in zip(sizes, names))


def heading_name(label):
    """열이나 이름표의 이름이 가리키는 항목. "사용 공구", "공구 및 장비"는 공구이고 "규격/사양"은 규격이다."""
    words = re.split(r"[(（\[]", label.strip(" -–—•·*※▶►■□○●◦"))[0].split()
    name = "".join(words).casefold()
    joined = _joined_names(label)
    if joined and all(map(_SPEC_SIDE.fullmatch, joined)) and not all(re.fullmatch(r"부품\s*번호|품번", part) for part in joined):
        return "규격"
    if name in ALIASES or name in FIELDS:
        return ALIASES.get(name, name)
    if re.fullmatch(r"(?:[가-힣]{1,12})?번수", name):
        return "규격"
    plain = name if all(len(word) == 1 for word in words) else " ".join(words)  # "사 용 공 구"
    return next((field for key, field in (("tool", "공구"), ("spec", "규격")) if re.fullmatch(FIELD_NAMES[key], plain, re.I)), "")


# ---- 이름표 행 ----
MEASURES = ("토크", "길이", "두께", "간격", "깊이", "온도", "압력", "전압", "전류", "시간", "주기", "수량", "폭")
_MODIFIED = re.compile(rf"(?![가-힣]{{0,6}}(?:{NOT_IN_USE}))(?P<word>[가-힣A-Za-z]{{1,8}})(?:\s*(?P<long>{'|'.join(MEASURES[:-1])})|\s+(?P<short>폭))")
# heading_name이 아는 항목은 아니지만 규격도 아닌 양
OTHER_MEASURE = re.compile(r"(?:[가-힣]{1,8}\s*)?(?:차이|공차|오차|편차|유격|틈새|처짐|속도|회전수|횟수)\s*[:：]?\s*[-+±약]?\s*\d")
_START_NUMBER = re.compile(r"\s*(?:\d{1,3}[.)]|(?:단계|step)\s*\d|[①-⑳⑴-⒇])", re.I)
_BULLET = re.compile(r"^\s*[-–—•·*※▶►■□○●◦]+\s*")
_ENDS_SENTENCE = re.compile(r"(?:다|것|시오|세요|하라|한다|함|됨)\s*[.。!]?$")
_NUMBER = r"[-+±]?\d+(?:[.,]\d+)*"
_ANY_UNIT = r"(?:[A-Za-zΩΩμµ℃℉°%㎜㎝㎟㎏㎫㎪][A-Za-zΩΩμµ℃℉°%²³/·⋅.\s]{0,8}|시간|초|분|일|주|개월|년|회|개|매|장|본|도|인치|미터)"
_PLAIN_HEADERS = re.compile(r"(?:작업명?|작업\s*내용|비고|품명|부품명|번호|순번|항목|내용|단위|수량|주의사항|이름|값|기준)")
_NOT_A_TOOL = re.compile(r"(?:목록|상자|보관|보관함|함|번호|관리|대장|점검표|명세|현황)$")
_BLANK = re.compile(r"[_＿…□]+|\(\s*\)")
OPENERS = {"(": ")", "（": "）", "[": "]", "［": "］", "〔": "〕", "〈": "〉"}
_KNOWN = (r"(?:(?:볼트|사용|필요|작업|특수|부품|지정|전용)[ \t]*)?(?:부품(?:[ \t]*번호)?|품번|품명|공구|도구|규격|(?:(?:체결|조임)[ \t]*)?토크|(?:적용[ \t]*)?조건|주의(?:사항)?"
          r"|방향|수량|길이|두께|간격|온도|압력|전압|전류|시간|(?:[가-힣]{2}[ \t]*)?주기|비고|tool|spec|part|torque|condition|caution)")
UNIT_NOTE = r"(?:[ \t]*[(（\[][^()（）\[\]]{1,12}[)）\]])?"  # 규격(mm):
# 값은 다음 이름표, 닫는 괄호, 문장 끝에서 끝난다.
VALUE_END = re.compile(rf"[ \t]*(?:[,;/|][ \t]*(?=[가-힣A-Za-z][가-힣A-Za-z \t]{{0,11}}[:：])|[ \t]+(?={_KNOWN}{UNIT_NOTE}[ \t]*[:：])"
                       r"|[.。][ \t]+(?=[가-힣(（])|\|)", re.I)


def label_value(text):
    """이름표 뒤의 글에서 그 이름표의 값만."""
    depth, end = [], len(text)
    for index, char in enumerate(text):
        if char in OPENERS:
            depth.append(OPENERS[char])
        elif char in OPENERS.values():
            if not depth or depth.pop() != char:  # "(공구: 토크 렌치)"의 닫는 괄호
                end = index
                break
    text = text[:end]
    cut = VALUE_END.search(text)
    text = " ".join((text[:cut.start()] if cut else text).split())
    return re.sub(r"(?<=[^\s.])[.。]$", "", text).rstrip(" ,;/|")


def _field_of(name):
    """이름표의 항목. 앞에 꾸미는 말이 하나 붙을 수 있다: 절단 길이, 건조 시간."""
    if field := heading_name(name):
        return field
    found = _MODIFIED.fullmatch(" ".join(re.split(r"[(（\[]", name)[0].split()))
    if not found or len(found["word"]) > 1 and found["word"][-1] in "을를와과의":
        return ""
    measure = found["long"] or found["short"]
    return ALIASES.get(measure, measure)


def _fits(field, value, wide):
    """콜론이 없을 때, 이 글이 그 항목의 값인가. wide는 칸 사이가 벌어진 행이다."""
    words = value.split()
    if not words or _ENDS_SENTENCE.search(value) or len(value) > 60:
        return False
    if _BLANK.fullmatch(value):
        return wide
    if any(WORK_NAME.search(word.strip(".,()")) for word in (words[-1:] if wide else words)):
        return False
    if all(_field_of(part) or _PLAIN_HEADERS.fullmatch(part) for part in re.split(r"\s{2,}", value)):
        return False  # "규격  수량  단위"는 표의 머리글이다.
    if field in MEASURES:
        if field == "주기":
            return bool(re.match(r"매|\d|[일주월년]\s*\d", value))
        unit = TORQUE_UNIT if field == "토크" else _ANY_UNIT
        return bool(re.fullmatch(rf"(?:약\s*)?{_NUMBER}(?:\s*{unit})?(?:\s*[~∼～–±-]\s*{_NUMBER})?\s*{unit}{'?' if wide else ''}"
                                 r"(?:\s*(?:이상|이하|미만|초과|이내))?(?:\s*[(（][^()（）]*[)）])?", value, re.I))
    if field in ("규격", "부품번호"):
        return bool(CODE.search(value)) or wide
    if field == "공구":
        plain = re.sub(r"\s*\d+\s*(?:개|EA|자루|대|세트)$", "", value, flags=re.I)
        return bool(TOOL_NOUN.search(plain)) or wide and not _NOT_A_TOOL.search(plain)
    if field == "방향":
        return bool(re.search(r"방향|시계|[위아안바][래깥]?쪽|[좌우상하]측|수직|수평", value))
    return wide and field == "부품"


@lru_cache(maxsize=4096)
def read_labels(text):
    """행에 적힌 이름표 모두 ((항목, 적힌 이름, 값), ...). 이름표로 시작하지 않는 행이면 비어 있다."""
    if "|" in text or _START_NUMBER.match(text):
        return ()
    body = _BULLET.sub("", text).strip()
    boxed = re.match(r"[\[(（［【<〔〈]\s*([^\[\]()（）［］【】<>〔〕〈〉:：]{1,20}?)\s*[\])）］】>〕〉]\s*[:：]?\s*(.+)$", body)
    if boxed and (field := _field_of(boxed[1])):
        return ((field, boxed[1], label_value(boxed[2])),)
    if body[:1] in OPENERS and body[-1:] == OPENERS[body[0]]:
        body = body[1:-1].strip()
    if (colon := re.match(r"([^:：]{1,24}?)\s*[:：]\s*(.*)$", body, re.S)) and (field := _field_of(colon[1])) and not re.search(r"\s{2,}", colon[1]):
        gap = next((gap for gap in re.finditer(r"\s{2,}", colon[2]) if read_labels(colon[2][gap.end():])), None)
        value = colon[2][:gap.start()] if gap else colon[2]
        return ((field, colon[1], label_value(value)), *(read_labels(colon[2][gap.end():]) if gap else ()))
    words = list(re.finditer(r"\S+", body))
    for count in (3, 2, 1):
        if len(words) <= count or re.search(r"\s{2,}", body[:words[count - 1].end()]):
            continue
        name, rest = body[:words[count - 1].end()], body[words[count - 1].end():]
        if not (field := _field_of(name)):
            continue
        wide, rest = bool(re.match(r"\s{2,}", rest)), rest.strip()
        gap = next((gap for gap in re.finditer(r"\s{2,}", rest) if read_labels(rest[gap.end():])), None)
        value = (rest[:gap.start()] if gap else rest).strip()
        if _fits(field, value, wide):
            return ((field, name, " ".join(value.split())), *(read_labels(rest[gap.end():]) if gap else ()))
    return ()


def read_label(text):
    """이름표 행이면 (항목, 적힌 이름, 값), 아니면 None. 콜론이 없어도 된다."""
    return next(iter(read_labels(text)), None)


def is_labeled(text):
    return bool(LABELED_FIELD.match(text) or read_labels(text))
