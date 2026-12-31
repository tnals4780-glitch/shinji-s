"""원문을 제목·주의사항·내용으로 나눈다. 모델 없이 정하므로 같은 글은 늘 같게 나뉜다.

제목과 주의사항은 원문 글자를 그대로 둔다. 사람이 고칠 수 있는 것은 내용뿐이다(back-end reviews.py, 화면 edit.js).
- 본문: 문장과 괄호 단위로 나눈다. 번호 붙은 제목 행은 그 아래 세부 작업의 제목이 된다.
- 작업표: 작업명 열은 제목, 주의사항 열은 주의사항, 나머지 열은 "머리글: 값"으로 내용이 된다.
- 공정표(공정명 칸이 있는 양식): 한 장이 한 단계다. 모델을 부르지 않는다.
"""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import accumulate

from ai.llm.pdf_labels import TORQUE_UNIT, WORK_NAME, heading_name, is_labeled, is_mixed_spec, read_label
from ai.llm.pdf_retrieval import (
    ACTION_NOUN, DIGIT_TEXT, DOCUMENT_SECTION, FIELD_VALUE, KOREAN_ORDER, LOOSE_MARK, MODEL_DIRECTIVE, NUMBERED_STEP, SENTENCE_END, TABLE_HEADINGS, TABLE_NUMBER,
    TOLD, UNREADABLE_GLYPHS, VALUE_UNIT, WORK_COLUMNS, _compact, _continues, _is_document_info, _is_table_header,
    _mark_of, _numbered_views, _other_mark, _readable_row, _view, is_item, is_note_row, is_plain_operation, loose_number, prepare_pdf_step_input, tells_doing,
)

# ---- 표의 머리글과 빈칸 ----
MEASURED = {"토크", "길이", "피복길이", "폭", "간격", "두께", "깊이", "온도", "압력", "전압", "전류", "시간"}  # 단위가 있어야 하는 값
BLANK = re.compile(r"(?:[_＿…□]+|[.]{3,}|미기재|미입력|공란|미정|TBD|\(\s*\))?", re.I)
EMPTY_MEASURE = re.compile(rf"([_＿□]+|\(\s*\))\s*({TORQUE_UNIT}|mm|cm)(?![a-z])", re.I)
SKIP = {"-", "–", "—", "해당없음", "없음", "n/a", "[판독불가]", "[병합]"}
TITLE_COLUMNS = {"작업명", "공정명", "단계명", "작업항목"}
INDEX_COLUMNS = {"no", "no.", "번호", "순번", "순서", "step", "단계"}
COLUMN_FIELDS = {"규격": "spec", "부품": "part", "품명": "part", "부품명": "part", "공구": "tool",
                 "조건": "condition", "적용조건": "condition", "방향": "direction"}

# ---- 주의사항 ----
_WARN = r"(?:주의|유의|금지|경고|위험)\s*(?:사항|요인|할\s*점|점)|안전\s*(?:수칙|사항)"
CAUTION_HEADING = re.compile(
    rf"(?:[가-힣A-Za-z]{{1,12}}\s+){{0,4}}(?:안전\s*)?(?:{_WARN})|주의|경고|위험|금지|cautions?|warnings?|dangers?", re.I)
_NAME = rf"(?:(?:[가-힣A-Za-z]{{1,12}}\s+){{0,4}}(?:안전\s*)?(?:{_WARN})|주의|유의|경고|위험|금지|안전|cautions?|warnings?|dangers?)"
CAUTION_LABEL = re.compile(
    rf"^\s*(?:[※*⚠▶►●■◆•·-]+\s*)?(?:[(（\[［【<〔〈]\s*{_NAME}\s*[)）\]］】>〕〉:：]|{_NAME}\s*(?:[:：]|[!！](?=\s|$)))\s*", re.I)
WIDE_CAUTION = re.compile(r"^\s*(?:(?:주의|유의|경고|위험)(?:\s?사항)?|안전\s?수칙)\s{2,}(?!사항)(?=\S)")  # 콜론 없이 칸을 띄운 이름표
CAREFUL = re.compile(
    r"(?<!부)(?:주의|유의|조심)(?:가|를)?\s*(?:(?:해야|하여야)\s*(?:한다|합니다|함|할\s*것)|할\s*것|한다|합니다|하세요|하십시오|하시오"
    r"|하라|바람|바랍니다|요망|요함|필요(?:하다|합니다|함)?)?$")
PROHIBITED = re.compile(
    r"(?P<verb>[가-힣]+지)\s*(?:않(?:는다|습니다|을\s*것|음|아야\s*(?:한다|합니다|함|할\s*것))|말\s*것|말아야\s*(?:한다|합니다|함)"
    r"|말라|마라|마세요|마십시오|마시오|말아\s*(?:주세요|주십시오))$")
KEPT_FROM = re.compile(
    r"[가-힣]지\s*않도록\s*(?:한다|합니다|하세요|하십시오|하시오|할\s*것|함|해야\s*(?:한다|합니다)|(?:주의|유의|조심)[가-힣\s]*)$")
FORBIDDEN = re.compile(
    r"(?:금지|엄금)(?:한다|합니다|할\s*것|함|임|됨|된다|됩니다|입니다)?$|(?:서는|면|절대)\s*안\s*(?:된다|됩니다|됨|돼요|돼)$"
    r"|(?:사용|혼용|접근|출입|접촉|개봉|분해)\s*불가(?:하다|합니다|함)?$")
RISK = re.compile(
    r"(?:위험|우려|염려)(?:성)?(?:이|가)?\s*(?:있(?:다|음|습니다)|하다|합니다|함|크다|큼|높다|높음)$"
    r"|(?:감전|화상|부상|폭발|화재|추락|협착|끼임|질식|중독|사망|상해|사고|파손|손상|고장|누전)[^.]{0,20}수\s*(?:도\s*)?있(?:다|음|습니다)$")
DOCUMENT_NOTICE = re.compile(r"무단|복제|복사|전재|배포|유출|대외비|저작권|copyright|confidential", re.I)  # 작업이 아니라 문서에 대한 금지
FOREIGN = re.compile(r"^(?:do\s+not|don'?t|never|avoid|be\s+careful|beware)\b|\b(?:must|shall|should)\s+not\b", re.I)
# "표시등이 켜지지 않는다"는 상태를 적은 말이다. 하지 말라는 말이 아니다.
STATE_VERB = re.compile(
    r"(?:되|켜지|꺼지|빠지|떨어지|벌어지|벗겨지|깨지|넘어지|끊어지|풀어지|[가-힣]해지|움직이|보이|끼이|쌓이|섞이|꺾이|풀리|걸리|흔들리|열리"
    r"|닫히|막히|눌리|밀리|나|새|생기|같|맞|있|남|작동하|동작하|일치하|발생하|통하|흐르|들어가|들어오|나오|돌아가|돌)지$")
LIMIT_VERB = re.compile(r"(?:넘|초과하|벗어나|미달하)지$")
# 작업 지시와 금지가 한 문장에 있으면 내용으로 둔다. 작업 값을 고칠 수 있어야 하기 때문이다.
WORK_CLAUSE = re.compile(
    r"(?:체결|조립|연결|장착|설치|분리|교체|교환|고정|삽입|부착|취부|투입|주입|도포|측정)(?:하고|하며|한\s*(?:뒤|후|다음))|조이(?:고|며)|조인\s*(?:뒤|후|다음)")
VALUED = re.compile(rf"{VALUE_UNIT.pattern}|(?<![A-Za-z0-9])M\d", re.I)
EMPHASIS = re.compile(
    r"주의|경고|위험|금지|유의|조심|반드시|절대|말\s*것|않도록|마십시오|마세요|손상|파손|감전|화상|부상|폭발|화재|추락|끼임|협착|안전")
# 규칙으로 잡지 못한 주의 문장은 모델이 고른 것 가운데 이런 말이 있는 문장만 받는다.
HINTED = re.compile(rf"{EMPHASIS.pattern}|보호구|보안경|장갑|마스크|착용|누전|과열|고온|고압|환기|접지")

# ---- 제목과 문장 ----
MARKERS = tuple((style, re.compile(r"\s*" + pattern, re.I)) for style, pattern in (
    ("단계", r"(?:#{1,6}\s*)?(?:단계|step)\s*(\d{1,3})\s*[:.)\]-]?\s*"),
    ("표", r"(\d{1,3})[.)]?\s*\|\s*"),
    ("1.1.1", r"\d{1,2}(?:[.-]\d{1,2})+[.-](\d{1,2})[.)]?\s+(?=[^\d\s]|" + DIGIT_TEXT + ")"),
    ("1.1", r"\d{1,2}[.-](\d{1,2})[.)]?\s+(?=[^\d\s]|" + DIGIT_TEXT + ")"),
    ("1.", r"(\d{1,3})\.(?:\s+|(?=[가-힣A-Za-z(\[]))"),
    ("1)", r"(\d{1,3})\)\s*"),
    ("(1)", r"[(（](\d{1,3})[)）]\s*"),
    ("①", r"([①-⑳])\s*"),
    ("1", r"(\d{1,3})\s{2,}(?=[^\d\s])"),
    ("⑴", r"((?-i:[⑴-⒇⒈-⒛❶-❿➀-➉⓵-⓾㉠-㉭㈀-㈍ⓐ-ⓩ⒜-⒵ⅰ-ⅻ]))\s*"),
    ("[1]", r"[\[［【<〔〈](\d{1,3})[\]］】>〕〉]\s*(?=\D)"),
    ("가-1", r"[\[(（［【<〔〈]?(?:[가-힣]{1,2}|(?<=[\[(（［【<〔〈])\d{1,2})[-–](\d{1,2})[\])）］】>〕〉]?[.)]?\s+(?=[가-힣A-Za-z])"),
    ("가.", r"([가나다라마바사아자차카타파하])[.)]\s+"),
    ("Ⅰ", r"((?-i:[Ⅰ-Ⅻ]|(?:I{1,3}|IV|VI{0,3}|IX|XI{0,2})(?=[.)]\s)))[.)]?\s*"),  # "II. 조립"처럼 영문자로 적은 로마 숫자도 같다.
    ("A.", r"([A-Z])[.)]\s+"),
    ("#", r"#{1,6}\s+()"),
    ("■", r"[■□◆◇▣◎★●○▶►]\s*()"),
    ("[]", r"()(?=[\[［【<〔〈].{2,40}[\]］】>〕〉]\s*$)"),
    ("-", r"[-–—•·*]\s+()"),
))
ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII")
GENERIC_TITLE = re.compile(r"(?:(?:세부|상세|주요|기본)\s*)?(?:작업|공정)?\s*(?:순서|방법|절차|내용|단계|요령|공정|작업)(?:\s*(?:및|·|/)\s*(?:순서|방법|절차|내용))?")
SENTENCE = re.compile(  # 분전함, 제어함 같은 이름과 "날마다"는 문장이 아니다.
    r"(?:(?<!마)다|것|시오|세요|하라|(?:있|없|않)음|[가-힣]{2}(?<!분전)(?<!배전)(?<!제어)(?<!보관)(?<!수납)(?<!공구)함|됨)[\s.!?。)\]）]*$")
OPEN_CLAUSE = re.compile(r"[가-힣](?:을|를|하고|하여|해서|에서|으로|한\s*(?:뒤|후|다음))\s")
OPEN_ROW = re.compile(
    r"[가-힣](?:이|가|은|는|을|를|에|의|와|과|로|서|도|만|며|고|면|여|게|록|때|후|뒤|및|한|된|할|인|거나)$")
CAVEAT = r"(?:주의|금지|위험|경고|조심|유의|말\s*것|않)"
BOUNDARY = re.compile(
    r"(?<=[가-힣][.!?。])(?:\s+|(?=[(（\[※⚠]))"
    r"|(?<=[.!?。][)）\]］])\s*(?=[^\s.,;)）\]］])"
    r"|(?<=[a-z]{2}[.!?])\s+(?=[A-Z(])"
    rf"|(?<=[다것오요함음])\s*(?=[(（][^()（）]*{CAVEAT}[^()（）]*[)）])"
    r"|\s+(?=[※⚠])|\s*\|\s*")
BRACKETED = re.compile(r"\s*(?:\([^()]*\)|（[^（）]*）|\[[^\[\]]*\])\s*")
TITLE_GAP = re.compile(r"(.{2,30}?)(\s*[:：]\s*|\s{2,}|\s[-–—]\s)(?=\S)")
CAUTION_ROWS = 1200  # 주의사항 묶음 한 단계의 글자 수. 화면과 RAG 근거 길이 안에 들어가게 한다.

# ---- 공정표 ----
PROCESS_NAME = re.compile(r"(?:공\s*정\s*명|process(?:\s*name)?)\s*[:：]?", re.I)
ONE_PROCESS = re.compile(r"(?!(?:전|후|앞|뒤|이전|다음|선행|후행|적용|대상|해당|관련|세부|주요|담당|작업)\s*공정).+공정")  # "조립 공정", "1공정". "적용 공정"은 이름표다
FORM_LABEL = re.compile(
    r"자재|심볼|품\s*명|품\s*번|부품|규\s*격|사양|수\s*량|위\s*치|사진|그림|토크|torque|time|시간|공수|tool|공구|장비|note|비고"
    r"|특이\s*사항|주의|안전|^no\.?$|번호|순번|작\s*업\s*(?:방\s*법|내\s*용|순\s*서|명)|검사|확인|방향|조건", re.I)
RECORD_LABEL = re.compile(r"품\s*명|품\s*번|부품|규\s*격|사양|수\s*량", re.I)
TOOL_NAME = re.compile(r"렌치|드라이버|드릴|스패너|펜치|니퍼|플라이어|소켓|게이지")
PICTURE = re.compile(r"사진|그림|도면|photo|image|picture", re.I)
LABEL_ONLY = re.compile(rf"(?:{FORM_LABEL.pattern}|사용|연결|고정|체결|소요|및|bolt|target|[/·().:\s])+", re.I)
INDEX = re.compile(r"\d{1,3}(?:\s+\d{1,3})*")
NAME_LABEL = re.compile(r"(?:tool|공구|장비|note|비고|(?:특이|유의|주의|안전|참고|기타|전달)(?:\s*(?:사항|수칙))?|품명|부품명?|자재)(?:란|s)?$", re.I)  # 이름이나 알릴 말을 적는 칸
NOTE_LABEL = re.compile(r"(?:비고|참고|notes?)(?:란|\s*사항)?", re.I)  # 다른 공정의 이름을 적기도 하는 칸
AMOUNT_LABEL = re.compile(r"토크|torque|time|시간|공수|수량|개수|횟수|규격|사양", re.I)  # 숫자가 값인 칸
NAME_WIDTH = 20  # pt. 이름 두 글자가 들어갈 너비
UNIT = re.compile(r"[A-Za-z℃°%Ωμ·⋅./²³\s]{1,8}|초|분|시간|개|회|매|장|본|식|조|인|명", re.I)
QUANTITY = re.compile(r"\d+(?:[.,]\d+)?\s*(?:EA|개|SET|PCS|조|식)?", re.I)


@dataclass(frozen=True)
class Parts:
    title: str
    detail: str  # 내용
    caution: str  # 주의사항


@dataclass(frozen=True)
class Block:
    """모델을 부르지 않고 정한 묶음: 공정표 한 장 또는 주의사항 묶음."""
    first: int
    last: int
    quote: str
    parts: Parts
    facts: dict = field(default_factory=dict)
    cells: tuple = ()  # 공정표의 (행 번호, 머리글, 값). 토크처럼 단위가 있는 칸이 비었으면 값이 빈 글자다
    joins: bool = False  # 바로 앞 단계에 딸린 주의사항

    @property
    def rows(self):
        return range(self.first, self.last + 1)


@dataclass(frozen=True)
class Layout:
    rows: list  # 모델에 보낼 행 {id, text}
    skipped: list  # 읽을 수 없어 뺀 행 번호
    blocks: list
    headings: dict  # 아래 세부 작업의 제목이 된 행 번호 → 제목. 모델에 보내지 않는다.
    titles: dict  # 행 번호 → 그 행이 속한 제목
    tables: list = field(default_factory=list)  # 모델을 부르지 않고 읽은 표(pdf_tables.Table)
    last_table: object = None  # 다음 쪽으로 이어질 수 있는 마지막 표
    table_titles: dict = field(default_factory=dict)  # 작업표의 제목인 번호 행 → 제목. 모델에는 보내지만 단계로 두지 않는다.
    list_titles: frozenset = frozenset()  # "2. 준비할 자재"처럼 작업이 아닌 표의 제목인 행 번호


# ---- 표 읽기 ----
def join_values(values):
    """한 칸에 넣을 값 여러 개. 원문 순서대로 잇고 같은 값은 한 번만 넣는다."""
    return " | ".join({_compact(value): value for value in reversed(values)}[key] for key in dict.fromkeys(map(_compact, values)))


def is_blank(value):
    return bool(BLANK.fullmatch(value) or EMPTY_MEASURE.fullmatch(value))


def is_header(text):
    if "|" not in text or TABLE_NUMBER.match(text) or NUMBERED_STEP.match(text):
        return False
    cells = [cell.strip() for cell in text.split("|") if cell.strip()]
    named = [bool(heading_name(cell)) for cell in cells]
    return _is_table_header(text) or sum(named) >= 2 or len(cells) > 1 and any(named) and all(
        known or _column_kind(cell) or cell.casefold() in TABLE_HEADINGS for known, cell in zip(named, cells))


def _column_kind(label):
    name = "".join(re.split(r"[(（\[]", label)[0].split()).casefold()
    if name in INDEX_COLUMNS:
        return "index"
    if name in TITLE_COLUMNS:
        return "title"
    if CAUTION_HEADING.fullmatch(name):
        return "caution"
    return "work" if label.strip().casefold() in WORK_COLUMNS or name in {column.replace(" ", "") for column in WORK_COLUMNS} else ""


@lru_cache(4096)
def _said(value):
    return not is_blank(value) and _compact(value) not in {_compact(word) for word in SKIP} and bool(re.search(r"\w", value))


def _column_fields(labels):
    """열마다 채울 칸. "부품명·규격"처럼 이름과 섞인 열은 규격 열이 따로 없을 때만 규격으로 읽는다."""
    names = [COLUMN_FIELDS.get(heading_name(label) or "".join(label.split()).casefold()) for label in labels]
    return [name or ("spec" if "spec" not in names and is_mixed_spec(label) else None) for name, label in zip(names, labels)]


def mixed_spec(labels):
    """규격 칸을 이름과 섞인 열에서 읽었는가. 값에 이름이 들어 있을 수 있어 확인을 요청한다."""
    return any(name == "spec" and is_mixed_spec(label) for name, label in zip(_column_fields(labels), labels))


def column_values(labels, rows):
    """표의 행들에서 열 이름으로 아는 칸의 값. 같은 칸으로 읽는 값은 원문 순서대로 잇는다."""
    values = defaultdict(list)
    for cells in rows:
        for name, cell in zip(_column_fields(labels), cells):
            if name and _said(cell):
                values[name].append(cell)
    return {name: join_values(items) for name, items in values.items()}


# 칸으로 옮기지는 않지만 뜻을 아는 열
PLAIN_COLUMN = re.compile(r"(?:기준|판정|결과|확인|검사|점검|구분|담당|담당자|작업자|인원|사진|그림|도면|위치|재질|수량|개수|서명|날짜|일자|비고|참고|메모|설명|내용|요령|방법|목적|공정|차례|^순)(?:사항|란|값)?$")


def unknown_columns(labels, rows, kinds=()):
    """작업표에서 값이 있는데 뜻을 몰라 어느 칸에도 넣지 못한 열의 이름. kinds는 칸의 글을 보고 정한 열의 쓰임이다."""
    kinds = kinds or [_column_kind(label) for label in labels]
    if not {"title", "work"}.intersection(kinds):
        return []
    fields = _column_fields(labels)
    return [f"「{label.strip()}」" for place, label in enumerate(labels) if label.strip() and not (
        fields[place] or heading_name(label) or kinds[place] or _column_kind(label) or label.strip().casefold() in TABLE_HEADINGS or PLAIN_COLUMN.search("".join(re.split(r"[(（\[]", label)[0].split())))
        and any(len(cells) > place and _said(cells[place]) and cells[place].strip() != label.strip() for cells in rows)]


def table_facts(header, row):
    """같은 행에 수치가 여럿이면 모델의 열 추측 대신 실제 열 위치로 정한다. 작업표가 아니면 None."""
    columns, cells = header.split("|"), [cell.strip() for cell in row.split("|")]
    kinds = [_column_kind(column) for column in columns]
    if len(columns) != len(cells) or not {"title", "work"}.intersection(kinds):
        return None
    return column_values(columns, [cells])


def _split_table(header, rows, table=None):
    """작업표의 행을 열 이름으로 나눈다. 열을 알 수 없으면 None."""
    columns = [column.strip() for column in header.split("|")]
    kinds = list(table.kinds) if table else [_column_kind(column) for column in columns]
    if not {"title", "work"}.intersection(kinds):
        return None
    titled, title, said, lines, cautions = "title" in kinds, "", {}, [], []
    for row in rows:
        cells = [cell.strip() for cell in row.split("|")]
        if table:
            named = table.read(row)
        elif len(cells) == len(columns):
            named = zip(columns, kinds, cells)
        elif row != rows[0]:
            named = [("", "", cell) for cell in cells]  # 단계 아래에 붙은 "비고 | 신품 사용"
        else:
            return None
        for label, kind, cell in named:
            if kind == "index" or is_blank(cell):
                continue
            if kind == "caution":
                cautions += [cell] if _said(cell) else []
                continue
            text, warned = _split_cell(cell)
            cautions += warned
            if not text:
                title = title or (cell if kind in ("title", "work") else "")
            elif kind == "title" and not title:
                title = text
            else:
                if kind == "work" and not titled:
                    title = title or _first_sentence(text)
                elif kind == "work" or label and SENTENCE.search(text):
                    said.setdefault(kind, _first_sentence(text))
                lines.append(f"{label}: {text}" if label else text)
    if not title and "" in map(str.strip, rows[0].split("|")):  # 작업명 칸을 아래로 합친 행은 작업 문장이 제목이다
        title = said.get("work") or next(iter(said.values()), "")
    if not title:
        return None
    return Parts(_clean(title), "\n".join(lines) or ("" if cautions else title), "\n".join(cautions))


# ---- 본문 나누기 ----
def marker(text):
    """(번호 모양, 번호, 나머지 글). 12.5 N·m처럼 값으로 시작하는 행은 번호가 아니다."""
    if re.match(r"\s*[-+±]?\d+[.,]\d+\s*(?:N\s*[·⋅.*/-]?\s*m|[a-z]{1,3}\b|°|℃|%|(?:개|회|초|분)(?:간|씩|마다|을|를|에|로)?(?![가-힣]))", text, re.I):  # "3.2 분리"는 번호다.
        return "", 0, text.strip()
    for style, pattern in MARKERS:
        found = pattern.match(text)
        if found and found.end() < len(text):
            sign = found[1]
            number = (_other_mark(text)[2] if style == "⑴" else int(sign) if sign.isdecimal() else ord(sign) - ord("①") + 1 if style == "①"
                      else KOREAN_ORDER.index(sign) + 1 if style == "가." else ROMAN.index(sign) + 1 if sign in ROMAN else ord(sign) - ord("Ⅰ") + 1 if style == "Ⅰ"
                      else ord(sign.upper()) - ord("A") + 1 if sign else 0)
            return style, number, text[found.end():].strip()
    return "", 0, text.strip()


def _mark(text):
    """행의 번호와 글. 표의 행은 빈칸을 접고 본다."""
    return marker(_view(text) if "|" in text else text)


def in_letters(mark, last):
    """"A.", "B."로 센 목록의 "H." 다음에 온 "I."는 로마 숫자 1이 아니라 아홉째 글자다. last: 앞의 영문자 번호"""
    style, number, body = mark
    return ("A.", last + 1, body) if style == "Ⅰ" and {1: 9, 5: 22, 10: 24}.get(number) == last + 1 else mark


def _marks(texts):
    """이어진 행들의 번호와 글."""
    found, last = [], 0
    for text in texts:
        found.append(in_letters(_mark(text), last))
        last = found[-1][1] if found[-1][0] == "A." else last
    return found


def _clean(text):
    return " ".join(text.split())


def is_caution(text):
    """주의 표시가 있거나 금지·주의·위험을 알리며 끝나는 글인가. 문장 가운데의 "않으면"이나 "경고등"은 아니다."""
    plain = _clean(_mark(text)[2])
    if DOCUMENT_NOTICE.search(plain):
        return False
    if WIDE_CAUTION.match(text) and _said(text[WIDE_CAUTION.match(text).end():]) and not _is_table_header(text):
        return True
    label = CAUTION_LABEL.match(plain)
    if label:
        return _said(plain[label.end():].strip(" )）]］】>〕〉"))
    sign = text.lstrip()[:1]
    if "⚠" in (sign, plain[:1]) or ("※" in (sign, plain[:1]) or sign == "*") and EMPHASIS.search(plain):
        return True
    body = plain.strip(" ()（）[]［］※*.!?。")
    if re.search(r"[가-힣]되[\s,]", body) or (VALUED.search(body) and WORK_CLAUSE.search(body)):
        return False
    banned = PROHIBITED.search(body)
    if banned:
        said_not = "않" in banned[0]
        return not (said_not and STATE_VERB.search(banned["verb"])) and not (LIMIT_VERB.search(banned["verb"]) and re.search(r"\d", body))
    if KEPT_FROM.search(body):
        return not re.search(r"\d[^가-힣]*[을를]?\s*(?:넘|초과하|벗어나)지", body)
    return bool(CAREFUL.search(body) or FORBIDDEN.search(body) or RISK.search(body) or FOREIGN.search(body))


def is_caution_heading(text):
    """"※ 주의사항", "3. 안전 수칙"처럼 아래에 주의사항이 이어지는 이름뿐인 행."""
    body = _mark(text)[2].strip(" ※⚠*:：!！()（）[]［］【】<>〔〕〈〉")
    return bool(CAUTION_HEADING.fullmatch(body))


def heading_text(text):
    """짧은 명사구면 제목으로 볼 글, 문장·라벨·값이면 빈 글자."""
    body = _clean(text).rstrip(":： ")
    if len(body) > 2 and body[0] in "[［【<〔〈" and body[-1] in "]］】>〕〉":
        body = body[1:-1].strip()
    if (not 2 <= len(body) <= 40 or re.search(r"[|:：]", body) or not re.search(r"[가-힣A-Za-z]{2}", body)
            or SENTENCE.search(body) or (len(body) >= 15 and OPEN_ROW.search(body)) or OPEN_CLAUSE.search(body)
            or is_labeled(text) or FIELD_VALUE.fullmatch(body) or _is_document_info(body)
            or is_caution(body) or CAUTION_HEADING.fullmatch(body)):
        return ""
    return body


def _wraps(previous, current, warned=False):
    """앞 행의 문장이 다음 행으로 이어지는가. warned는 주의 표시로 시작한 문장."""
    if re.match(r"(?:니)?다\s*[.。)）]", current) and not SENTENCE_END.search(previous) and marker(previous)[0] != "가.":
        return True  # "조립한" 다음 행의 "다. (방향 주의할 것.)"
    if ("|" in previous or "|" in current or marker(current)[0] or is_labeled(current)
            or CAUTION_LABEL.match(current) or current.lstrip()[:1] in ("(", "（", "[", "※", "⚠")):
        return False
    if _continues(previous, current):
        return True
    if SENTENCE_END.search(previous) or SENTENCE.search(previous):
        return False
    own = marker(previous)[2]
    label = CAUTION_LABEL.match(own)
    if label and label.end() == len(own):
        return True  # "주의:"만 있는 행
    if warned and len(previous) >= 18 and not (CAREFUL.search(own) or FORBIDDEN.search(own) or RISK.search(own)):
        return True
    if is_labeled(previous):
        return False
    return (len(previous) >= 15 and bool(OPEN_ROW.search(previous))) or bool(
        OPEN_CLAUSE.search(previous) and SENTENCE.search(current))


def _groups(rows, warned=()):
    """다음 행으로 이어진 문장을 묶은 [첫 행, 끝 행, 주의 표시로 시작하는가]. 행은 0부터 센다. warned는 주의사항 묶음에 든 행."""
    groups = []
    for index, row in enumerate(rows):
        if groups and index not in warned and _wraps(rows[index - 1], row, groups[-1][2]):
            groups[-1][1] = index
        else:
            mark = _mark(row)[2]
            groups.append([index, index, bool(CAUTION_LABEL.match(mark) or WIDE_CAUTION.match(row) or mark[:1] in ("※", "⚠"))])
    return groups


def _pieces(rows, warned=()):
    """원문을 빈틈없이 나눈 [시작, 끝, 주의사항인가]."""
    text, starts, pieces = "\n".join(rows), [0, *accumulate(len(row) + 1 for row in rows)], []
    for first, last, opened in _groups(rows, warned):
        start, end = starts[first], min(starts[last + 1], len(text))
        group = text[start:end]
        # 표시로 시작한 주의사항은 그 행이 끝날 때까지 한 덩어리다. "주의: 전원을 끈다. 장갑을 낀다."
        if first in warned or (opened and "|" not in group and is_caution(group)):
            pieces.append([start, end, True])
            continue
        cuts = [start, *(start + match.end() for match in BOUNDARY.finditer(group)), end]
        gap = TITLE_GAP.match(marker(group)[2]) if not pieces and marker(group)[0] else None
        if gap and heading_text(gap[1]) and SENTENCE.search(marker(group)[2][gap.end():]) and not is_labeled(marker(group)[2]):
            cuts.append(start + group.index(marker(group)[2]) + gap.end())  # "1. 볼트 체결: M8 볼트를 조인다."
        cuts = sorted({cut for cut in cuts if start <= cut <= end})
        for left, right in zip(cuts, cuts[1:]):
            bracket = BRACKETED.match(text, left, right)
            if bracket and bracket.end() < right and is_caution(bracket[0]):
                pieces += [[left, bracket.end(), True], [bracket.end(), right, is_caution(text[bracket.end():right])]]
            elif text[left:right].strip(" |\n"):
                pieces.append([left, right, is_caution(text[left:right])])
            elif pieces:
                pieces[-1][1] = right
    return text, pieces


def _joined(text, pieces):
    """이어진 조각은 원문 그대로 두고, 떨어진 조각만 잇는다."""
    runs = []
    for left, right, _ in pieces:
        if runs and runs[-1][1] == left:
            runs[-1][1] = right
        else:
            runs.append([left, right])
    result, end = "", 0
    for left, right in runs:
        part = text[left:right].strip(" |\n")
        if part:
            start = text.index(part, left)
            gap = text[end:start]
            result += ("" if not result else "\n" if "\n" in gap else " | " if "|" in gap else " ") + part
            end = start + len(part)
    return result


def _split_cell(cell):
    """표 한 칸을 (내용, [주의사항])으로."""
    text, pieces = _pieces([cell])
    return _joined(text, [piece for piece in pieces if not piece[2]]), [
        text[left:right].strip() for left, right, warned in pieces if warned]


def _first_sentence(text):
    text, pieces = _pieces([text])
    return text[pieces[0][0]:pieces[0][1]].strip() if pieces else text


def _divided(rows, hint="", warned=(), known=()):
    """(이어 붙인 원문, [시작, 끝, 주의사항인가])"""
    text, pieces = _pieces(rows, warned)
    hint, known = _compact(hint), [_compact(line) for line in known]
    for place, piece in enumerate([piece for piece in pieces if not piece[2]]):
        written = text[piece[0]:piece[1]].strip(" |\n")
        plain = _compact(written)
        picked = place and hint and len(plain) >= 4 and (plain in hint or hint in plain)
        piece[2] = bool(picked and HINTED.search(written) and not VALUED.search(written)) or any(
            plain == line or (len(plain) >= 4 and plain in line) for line in known)
    return text, pieces


def split_cautions(text, hint=""):
    """(내용, 주의사항). 나눠 저장하지 않은 예전 문서의 내용에서 주의사항만 떼어 낸다."""
    text, pieces = _divided([row for row in text.splitlines() if row.strip()], hint)
    return tuple(_joined(text, [piece for piece in pieces if piece[2] is warned]) for warned in (False, True))


def split_rows(rows, *, title="", header="", hint="", warned=(), known=(), table=None):
    """한 단계의 원문 행을 나눈다.

    title: 위에 있는 제목 행의 글(자기 행에 제목이 있으면 그것을 쓴다), header: 작업표의 머리글 행, warned: 주의사항 묶음에 든 행(0부터),
    hint: 모델이 고른 주의사항. 규칙이 놓친 문장을 찾는 데만 쓰고, 글은 늘 원문에서 가져온다. known: 이미 주의사항으로 저장한 글.
    """
    if table:
        parts = _split_table("", rows, table)
        if parts:
            return parts
    if header and any("|" in row for row in rows):
        parts = _split_table(header, [row for row in rows if "|" in row])
        if parts:
            return parts
    rows = [" | ".join(filter(None, map(str.strip, row.split("|")))) if "|" in row else row for row in rows]  # 되살린 빈칸은 화면에 보이지 않게 뺀다
    text, pieces = _divided(rows, hint, warned, known)
    content = [piece for piece in pieces if not piece[2]]
    lead = content or pieces or [[0, len(text), False]]
    left, right, _ = next((piece for piece in lead if re.search(r"[가-힣A-Za-z]{2}", text[piece[0]:piece[1]])), lead[0])
    own = _mark(text[left:right].strip(" |\n"))[2]
    if len(content) > 1 and "|" not in text and heading_text(own):  # 제목만 적힌 행은 내용에서 뺀다.
        title, content = heading_text(own), content[1:]
    title = title or own
    return Parts(_clean(title) or _clean(text), _joined(text, content), _joined(text, [piece for piece in pieces if piece[2]]))


# ---- 쪽이나 표 하나의 짜임 ----
def read_layout(section, carried=None):
    """모델에 보낼 행을 고르고, 모델 없이 정할 수 있는 제목·주의사항 묶음·공정표를 찾는다.

    carried: 앞 쪽의 마지막 표. 머리글 없이 이어진 표의 열 이름을 여기서 가져온다.
    section["grid"]: 서버가 넘긴 표의 칸 자리(_grid).
    section["over_tables"]: 따로 넘어온 표의 바로 위 행 번호(rows_over_tables). 같은 글 안의 표는 여기서 찾는다.
    """
    from ai.llm.pdf_tables import read_tables  # pdf_tables가 이 모듈을 쓰므로 여기서 불러온다.
    lines = section["text"].splitlines()
    blocks = _forms(section, lines)
    if blocks and section.get("locator", "").endswith(" 이미지 판독"):
        from ai.llm.pdf_scan_tables import read_process_pairs
        blocks = read_process_pairs(lines, blocks)
    taken = {row for block in blocks for row in range(block.first, block.last + 1)}
    skipped = [number for number, text in enumerate(lines, 1) if (number not in taken and not _readable_row(text))
               or (number in taken and not _usable(text))]
    tables, last, over = read_tables(section, {*taken, *skipped}, carried)
    taken.update(row for table in tables for row in table.rows)
    rows = [(number, text) for number, text in enumerate(lines, 1) if number not in taken and number not in skipped]
    headings, titles = _titles(rows)
    over.update(section.get("over_tables", {}))
    named = _table_titles(rows, over)
    listed = frozenset(number for number, text in rows if over.get(number) is False and number not in named and _name_row(text) and not _names_work(marker(text)[2]))
    for block in _caution_blocks(rows, {**headings, **named}):
        blocks.append(block)
        taken.update(range(block.first, block.last + 1))
    blocks.sort(key=lambda block: block.first)
    return Layout([{"id": number, "text": text} for number, text in rows if number not in taken and number not in headings],
                  skipped, blocks, headings, titles, tables, last, named, listed)


def carried_tables(sections):
    """{위치: 그 앞의 마지막 표}. 표와 표 사이의 본문은 건너뛴다."""
    from ai.llm.pdf_grid import spread
    result, last = {}, None
    for section in map(spread, sections):
        result[section["locator"]] = last
        last = read_layout(section, last).last_table or (last if not section["locator"].endswith("표") else None)
    return result


def _usable(text):
    return not MODEL_DIRECTIVE.search(text) and not UNREADABLE_GLYPHS & set(text)


def _titles(rows):
    """세부 번호가 딸린 제목 행과, 행마다 속한 제목. "작업 순서"처럼 뜻이 없는 제목은 이름으로 쓰지 않는다."""
    marks = _marks(text for _, text in rows)
    names = [heading_text(body) if style not in ("", "-", "표") and not is_item(rows[index][1]) else "" for index, (style, _, body) in enumerate(marks)]
    generic = [bool(GENERIC_TITLE.fullmatch(_clean(body).strip(" :：[]<>"))) and "|" not in rows[index][1].strip(" |")
               for index, (_, _, body) in enumerate(marks)]
    above = [False] * len(rows)  # 세부 번호(1), 2)…)가 바로 딸린 제목
    for index in range(len(rows) - 2, -1, -1):
        if not (names[index] or generic[index]) or rows[index + 1][0] != rows[index][0] + 1:
            continue
        style, number, _ = marks[index + 1]
        # "① 전원 차단 / ② 물 빼기 / 1. 볼트를 푼다."의 ②는 1번의 제목이 아니라 앞 목록의 끝이다.
        if DEPTH.get(marks[index][0], 4) == 4 and DEPTH.get(style, 4) == 1 and index and marks[index - 1][0] == marks[index][0]:
            continue
        beside = number > 1 and DEPTH.get(style, 4) <= DEPTH.get(marks[index][0], 4)  # "3. 통로 확보" 다음의 "Ⅱ. 벨트 교체"는 3번에 딸리지 않는다.
        below = style != marks[index][0] and (above[index + 1] and not beside or (number == 1 and NUMBERED_STEP.match(rows[index + 1][1])))
        above[index] = bool(below)
    headings, titles, stack = {}, {}, []
    for index, (number, _) in enumerate(rows):
        style, _, _ = marks[index]
        if style and any(kept == style for kept, _ in stack):
            stack = stack[:next(place for place, (kept, _) in enumerate(stack) if kept == style)]
        following = index + 1 < len(rows) and rows[index + 1][0] == number + 1 and marks[index + 1][0] != style
        if above[index]:
            stack.append((style, "" if generic[index] else names[index]))
            headings[number] = "" if generic[index] else names[index]
            continue
        titles[number] = next((name for _, name in reversed(stack) if name), "")
        # 번호 없는 문장이 딸린 제목은 모델이 한 단계로 묶는다. 나눠서 돌려줄 때만 이 이름을 쓴다.
        below = rows[index + 1][1] if following else ""
        place = index + 1
        while place < len(rows) and rows[place][0] == number + place - index and is_note_row(rows[place][1]) and not is_caution(rows[place][1]):
            place += 1
        if index + 1 < place < len(rows) and marks[place][1] and marks[place][0] != style and rows[place][0] == number + place - index:
            below = rows[place][1]  # 제목과 세부 번호 사이에 낀 "교체 주기: 1년마다"
        if names[index] and below and not (is_labeled(below) or FIELD_VALUE.fullmatch(below) or is_caution(below)):
            stack.append((style, names[index]))
    return headings, {number: name for number, name in titles.items() if name}


def _names_work(name):
    name = name.rstrip(" .:：")
    return bool(ACTION_NOUN.search(name) or WORK_NAME.search(name))


def _table_titles(rows, over):
    """작업표 바로 위의 이름뿐인 번호 행 {행 번호: 제목}. "3.1 배선 작업"은 작업이 아니라 표의 제목이고, 그 위의 "3. 조립"도 제목이다.

    over: {표 바로 위 행의 번호: 작업표인가}
    """
    found, inner, top = {}, 0, None  # inner, top: 바로 아래에서 찾은 제목의 깊이와 그 행 번호
    for number, text in reversed(rows):
        depth = DEPTH.get(marker(text)[0], 4)
        if _name_row(text) and (over.get(number) or number + 1 == top and depth < inner):
            name = heading_text(marker(text)[2])
            found[number], inner, top = "" if GENERIC_TITLE.fullmatch(name) else name, depth, number
        elif number + 1 == top and is_note_row(text):
            top = number  # "3. 조립"과 "3.1 배선 작업" 사이의 "필요 공구: 렌치"
    return found


def _caution_blocks(rows, headings):
    """"주의사항" 아래에 이어진 행. 새 제목이나 작업 번호가 나오면 끝난다."""
    blocks, index = [], 0
    while index < len(rows):
        number, text = rows[index]
        if not is_caution_heading(text):
            index += 1
            continue
        style, start, inner = _mark(text)[0], index, None
        index += 1
        while index < len(rows) and rows[index][0] == rows[index - 1][0] + 1:
            row, view = rows[index], _view(rows[index][1])
            item, count, body = _mark(row[1])
            wrapped = inner is not None and not item and _wraps(rows[index - 1][1], row[1], True)
            following = _mark(rows[index + 1][1]) if index + 1 < len(rows) else ("", 0, "")
            numbered = item not in ("", "-", "■")
            if (is_caution_heading(row[1]) or row[0] in headings or (item and item == style) or view.count("|") > 1
                    or _is_table_header(row[1]) or _is_document_info(view)
                    or (is_labeled(body) and not is_caution(body))
                    or (numbered and inner is not None and (inner[0] != item or count != inner[1] + 1))
                    or (not item and following[1] == 1 and heading_text(body))
                    or (item and item != "-" and heading_text(body) and following[0] != item and (inner or ("",))[0] != item)
                    or (not item and inner is not None and not wrapped and not HINTED.search(view) and not is_caution(view))):
                break
            if item or inner is None:
                inner = (item, count)
            index += 1
        items = rows[start + 1:index]
        # 번호 목록은 작업 순서일 수 있다. 주의하라는 말이 하나도 없으면 주의사항으로 묶지 않는다.
        if not any(re.search(r"\w", text) for _, text in items) or (NUMBERED_STEP.match(items[0][1]) and not any(HINTED.search(text) or is_caution(text) for _, text in items)):
            index = start + 1
            continue
        blocks += _caution_steps(rows, start, index)
    return blocks


def _caution_steps(rows, start, end):
    """묶음을 단계로 만든다. 번호가 이어지는 두 작업 사이에 있으면 앞 단계에 딸린 주의사항이다."""
    title = _clean(_mark(rows[start][1])[2]).strip(" ※⚠*:：!！()（）[]［］【】<>〔〕〈〉")
    before = next((_mark(text) for _, text in reversed(rows[:start]) if NUMBERED_STEP.match(text)), None)
    after = _mark(rows[end][1]) if end < len(rows) else None
    joins = bool(start and rows[start - 1][0] == rows[start][0] - 1 and marker(rows[start][1])[0] not in ("1.", "1)", "단계")
                 and before and after and after[:2] == (before[0], before[1] + 1)
                 and sum(len(text) for _, text in rows[start:end]) <= CAUTION_ROWS)
    blocks, chunk, size = [], [], 0
    for number, text in rows[start + 1:end]:
        if chunk and size + len(text) > CAUTION_ROWS:
            blocks.append(chunk)
            chunk, size = [], 0
        chunk.append((number, text))
        size += len(text)
    blocks.append(chunk)
    result = []
    for place, chunk in enumerate(blocks):
        quoted = [rows[start], *chunk] if place == 0 else chunk
        result.append(Block(quoted[0][0], chunk[-1][0], "\n".join(text for _, text in quoted),
                            Parts(title, "", "\n".join(_view(text) if "|" in text else text.strip() for _, text in chunk)), joins=joins))
    return result


# ---- 작업이 아닌 번호 행 ----
# 번호 모양의 깊이. 여기 없는 1), (1), ①, [1]은 가장 안쪽이다. "⑶ 물 빼기" 다음의 "4. 조립"은 ⑶에 딸린 번호가 아니다.
DEPTH = {**dict.fromkeys(("단계", "1.", "표", "1", "가.", "A.", "Ⅰ", "#", "■", "[]"), 1), "1.1": 2, "가-1": 2, "1.1.1": 3}


def title_rows(lines, numbered):
    """더 안쪽 번호의 작업이 이어지는 이름뿐인 행 {행 번호: 제목}과, 제목과 작업 사이에 낀 이름표 행. 단계가 아니라 아래 단계의 제목이다.

    numbered: 작업의 시작으로 본 번호 행. "3. 펌프를 뗀다."처럼 문장으로 끝나는 행은 그 자체가 작업일 수 있어 넣지 않는다.
    "작업 인원: 2명" 같은 이름표와 설명만 있는 절은 건너뛰고 본다.
    """
    marks, numbered, told = _marks(row["text"] for row in lines), set(numbered), told_sections(lines)
    opened, outer = [], []  # 행마다 그 행이 딸린 위 번호의 모양
    for style, _, _ in marks:
        opened = opened[:opened.index(style)] if style in opened else [kept for kept in opened if DEPTH.get(kept, 4) <= DEPTH.get(style, 4) or not style]
        outer.append(tuple(opened))
        opened = [*opened, style] if style else opened
    found, between = {}, set()
    for index in range(len(lines) - 2, -1, -1):
        row, style = lines[index], marks[index][0]
        if style in ("", "-", "표") or "|" in row["text"]:
            continue
        name = marks[index][2].strip()
        name = name if re.fullmatch("[가-힣]", name) else heading_text(name)  # "2. 틀"처럼 한 글자인 제목도 있다.
        if not name or is_item(row["text"]):
            continue
        place, notes = index + 1, []
        while place < len(lines) and lines[place]["id"] == row["id"] + place - index and not is_caution(lines[place]["text"]) and (
                lines[place]["id"] in told or is_note_row(lines[place]["text"])
                or notes and not marks[place][0] and _continues(lines[place - 1]["text"], lines[place]["text"])):
            notes += [] if lines[place]["id"] in told else [lines[place]["id"]]
            place += 1
        if place == len(lines) or lines[place]["id"] != row["id"] + place - index:
            continue
        following, (below, number, _) = lines[place], marks[place]
        if not below and following["id"] in numbered and (loose := LOOSE_MARK.match(following["text"])):
            below, number = "A-1", loose_number(loose)
        depth, deeper = DEPTH.get(style, 4), DEPTH.get(below, 4)
        # "⑵ 물 빼기" 다음의 "1. 조립"은 ⑵에 딸린 번호가 아니다. "5-2 기름 갈기" 다음의 "1."은 새로 시작한 번호다.
        if not number or below == style or below in outer[index] and (number > 1 or depth == 4):
            continue
        works = following["id"] in found or following["id"] in numbered and not is_item(following["text"]) and (
            TOLD.search(following["text"]) or is_plain_operation(following["text"]))
        inside = deeper > depth or number == 1 and not (depth == 4 and deeper == 1)
        if style in ("1.", "1.1") and below in ("1.1", "1.1.1"):  # "3."에 딸린 것은 "3.1"이다.
            inside = re.match(r"\s*" + re.escape(re.match(r"\s*([\d.-]*\d)", row["text"])[1]) + r"[.-]\d", following["text"])
        if works and inside:
            found[row["id"]] = "" if GENERIC_TITLE.fullmatch(name) else name
            between.update(notes)
    return found, between


# "적용 범위" 아래에서 문서를 설명하는 말. "소형 펌프에 적용한다"는 작업이 아니다.
DESCRIBES = re.compile(r"(?:적용|설명|규정|정의|기술|포함|대상으로|사용)(?:한|된|하였|했|합니|됩니)다[.。]?$|(?:다룬|정한|따른|담는|담았|쓴|쓰인)다[.。]?$")


def told_sections(lines):
    """설명만 있는 절의 행. "1.1 적용 범위 / 이 문서는 소형 펌프에 쓴다."에는 작업이 없다. 이름이 하는 일("커버 분리")이면 넣지 않는다."""
    found = set()
    for index, row in enumerate(lines):
        if not _name_row(row["text"]):
            continue
        name = _mark(row["text"])[2].rstrip(" .:：")
        document = bool(DOCUMENT_SECTION.fullmatch(name))
        below = []
        for previous, following in zip(lines[index:], lines[index + 1:]):
            if following["id"] != previous["id"] + 1 or _mark(following["text"])[0]:
                break
            below.append(following)
        rows = [line["text"] for line in below]
        told = [" ".join(rows[first:last + 1]) for first, last, _ in _groups(rows)]
        if (document or below and not (ACTION_NOUN.search(name) or WORK_NAME.search(name))) and all(
                TOLD.search(text) and "|" not in text and not is_labeled(text) and not is_caution(text)
                and (not tells_doing(text) or document and DESCRIBES.search(text)) for text in told):
            found.update(line["id"] for line in [row, *below])
    return found


LIST_NAME = re.compile(r"(?:공구|도구|장비|자재|재료|부품|소모품|보호구|준비물)(?:\s*(?:목록|명세|일람|표))?$")


def listed_things(lines):
    """"2. 필요한 공구 / - 스패너 / - 토크 렌치"처럼 물건의 이름만 늘어놓은 절의 행. 할 일이 하나라도 있으면 넣지 않는다."""
    found = set()
    for index, row in enumerate(lines):
        if not (named := _name_row(row["text"])) or not LIST_NAME.search(marker(row["text"])[2].rstrip(" .:：")):
            continue
        below = []
        for previous, following in zip(lines[index:], lines[index + 1:]):
            if following["id"] != previous["id"] + 1 or _mark(following["text"])[0] == named[0]:
                break
            below.append(following)
        if below and not any(TOLD.search(line["text"]) or SENTENCE.search(line["text"]) or _names_work(line["text"]) or is_caution(line["text"]) for line in below):
            found.update(line["id"] for line in [row, *below])
    return found


def _name_row(text):
    """이름만 적힌 번호 행이면 (번호 모양, 번호). "|"가 있는 표의 행은 아니다."""
    style, number, body = marker(text)
    named = "|" not in text and number and (heading_text(body) or is_caution_heading(text)) and not is_item(text)
    return (style, number) if named else None


def _name_key(text):
    return _compact(marker(text)[2].strip(" :：()（）[]［］【】<>"))


def contents_rows(sections):
    """"목차"라는 글자가 없는 목차의 행 {위치: {행 번호}}.

    이름뿐인 번호 행이 이어지고, 그 이름이 뒤쪽에서 내용이 딸린 제목으로 다시 나오면 목차다.
    하는 일의 이름("커버 분리")은 하나라도 다시 나오지 않으면 작업 목록일 수 있어 목차로 보지 않는다. 문서의 장 이름("목적")이 섞여 있으면 목차가 분명하다.
    """
    rows = [(section["locator"], number, text.strip()) for section in sections if not section["locator"].endswith("표")
            for number, text in enumerate(section["text"].splitlines(), 1) if text.strip()]
    names = [_name_row(text) for _, _, text in rows]
    runs = []
    for index, name in enumerate(names):
        if not name:
            continue
        last = runs[-1][-1] if runs else None
        if last == index - 1 and rows[last][0] == rows[index][0] and not (names[last][0] == name[0] and name[1] <= names[last][1]):
            runs[-1].append(index)
        else:
            runs.append([index])
    keys = [_name_key(text) for _, _, text in rows]
    result = defaultdict(set)
    for run in runs:
        if len(run) < 2:
            continue
        again = {keys[index] for index in range(run[-1] + 1, len(rows)) if keys[index] in {keys[row] for row in run} and _has_content(rows, names, index)}
        bodies = {keys[row]: marker(rows[row][2])[2].rstrip(" .:：") for row in run}
        chapters = any(DOCUMENT_SECTION.fullmatch(body) or CAUTION_HEADING.fullmatch(body) for body in bodies.values())
        work = {key for key, body in bodies.items() if ACTION_NOUN.search(body) or WORK_NAME.search(body)}
        if again and (chapters or work <= again):
            for row in run:
                result[rows[row][0]].add(rows[row][1])
    return result


def _has_content(rows, names, index):
    """이 행이 제목이고 아래에 작업이나 설명이 딸려 있는가. 공구·규격 이름표만 딸린 행은 작업 자체다."""
    style = marker(rows[index][2])[0]
    listed = bool(index and names[index] and names[index - 1] and names[index - 1][0] == style and rows[index - 1][0] == rows[index][0])
    for place in range(index + 1, len(rows)):
        text, (deeper, number, _) = rows[place][2], marker(rows[place][2])
        if rows[place][0] != rows[index][0] and listed:
            return False  # 쪽 끝에서 끝난 목록의 마지막 행이다.
        if is_labeled(text):
            continue
        if number:
            return deeper != style and number == 1
        if "|" in text or SENTENCE.search(text) or is_caution(text):
            return not listed
        if heading_text(text):
            return False
    return False


def item_rows(lines, listed):
    """이름과 값만 있는 번호 행과 거기에 딸린 이름표·이어지는 행. 아래에 작업 문장이나 공구·토크가 딸려 있으면 작업이다."""
    found = set()
    for index, row in enumerate(lines):
        if row["id"] in listed or not is_item(row["text"]):
            continue
        below = []
        for previous, following in zip(lines[index:], lines[index + 1:]):
            if following["id"] != previous["id"] + 1 or _mark_of(following["text"]) or "|" in following["text"] or heading_text(following["text"]):
                break
            below.append(following)
        if any((TOLD.search(line["text"]) and tells_doing(line["text"]) and not is_caution(line["text"]))
               or (read_label(line["text"]) or ("",))[0] in ("토크", "방향", "공구") for line in below):
            continue
        found.add(row["id"])
        for previous, line in zip([row, *below], below):
            if not (is_labeled(line["text"]) or FIELD_VALUE.fullmatch(line["text"]) or _continues(previous["text"], line["text"])):
                break
            found.add(line["id"])
    return found


# ---- 번호 없는 작업 문장 ----
SENTENCE_GAP = re.compile(r"(?<=[가-힣][.。])\s+")
ADDS_TO_ABOVE = re.compile(r"(?:단\s*[,，]|다만|또는|즉[\s,])")


def sentence_starts(rows):
    """번호 없는 행들을 작업 문장마다 나눌 자리(0부터). 나누지 않을 글이면 빈 목록.

    이름표, 주의사항, 설명, 이어지는 행은 위 문장에 붙고, 제목 행은 아래 문장에 붙는다. 문장이 행 가운데서 시작하면 문단이므로 나누지 않는다.
    """
    if any("|" in row or marker(row)[1] for row in rows):
        return []
    starts, labels_first, pending, labels = [], [], None, None
    for first, last, _ in _groups(rows):
        text = " ".join(rows[first:last + 1])
        if is_labeled(text):
            labels, pending = first if labels is None else labels, None
            continue
        if is_caution(text) or starts and re.fullmatch(r"\([^()]*\)|（[^（）]*）", text.strip()):  # "(좌우 같은 방법)"은 위 문장에 붙는다.
            continue
        sentences = SENTENCE_GAP.split(marker(text)[2])
        works = [bool(SENTENCE.search(part)) and not is_caution(part) and not is_labeled(part.strip("()（） "))
                 and (tells_doing(part) if TOLD.search(part) else not re.search(r"(?:음|됨)[.。]?$", part)) for part in sentences]
        if any(works[1:]):
            return []
        if works[0] and not ADDS_TO_ABOVE.match(sentences[0]):
            labels_first.append(labels if labels is not None else None)
            starts.append(first if pending is None else pending)
            pending = labels = None
        elif not SENTENCE.search(text) and (heading_text(text) or OPEN_CLAUSE.search(text)):
            pending = first if pending is None else pending
    if len(starts) < 2:
        return []
    if all(place is not None for place in labels_first):  # 이름표가 늘 작업보다 먼저 나오는 문서
        starts = [min(start, place) for start, place in zip(starts, labels_first)]
    return [0, *starts[1:]]


# ---- 공정표 ----
@dataclass(frozen=True)
class _Label:
    text: str
    start: int
    end: int
    record: bool  # 품명·규격·수량처럼 한 행이 한 자재인 표
    single: bool  # "고정 및 체결 자재."처럼 아래 행 전체의 이름


def _label_text(text):
    """"작 업 방 법"처럼 띄어 쓴 머리글을 붙인다."""
    text = re.sub(r"(?<![가-힣])[가-힣](?:\s+[가-힣](?![가-힣]))+", lambda found: re.sub(r"\s+", "", found[0]), _clean(text))
    return text.rstrip(".:： ")


def _grid(section, lines):
    """서버가 넘긴 표의 칸 자리(back-end/pdf.py의 grid_of): (줄마다 열 하나에 기호 하나, {열: 너비}). 없거나 글과 어긋나면 비어 있다.

    # 글이 있는 칸의 시작, > 왼쪽 칸이 이어진 자리, ^ 윗줄의 칸이 이어진 자리, . 빈칸
    """
    *grid, widths = (section.get("grid") or "").split("\n")
    counts = [sum(bool(cell.strip()) for cell in line.split("|")) for line in lines]
    return (grid, dict(enumerate(map(int, widths.split()), 1))) if grid and [marks.count("#") for marks in grid] == counts else ([], {})


def _table_rows(section, lines, grid):
    """행마다 (행 번호, [(첫 열, 끝 열, 글)], 이 행이 차지한 열). 병합된 자리는 앞 칸의 너비로 셈한다."""
    if grid:
        for number, (line, marks) in enumerate(zip(lines, grid), 1):
            starts = [found.span() for found in re.finditer("#>*", marks)]
            texts = filter(None, map(str.strip, line.split("|")))
            yield (number, [(start + 1, end, text) for (start, end), text in zip(starts, texts)],
                   {column for column, mark in enumerate(marks, 1) if mark != "^"})
        return
    merged = {tuple(cell) for cell in section.get("merged_cells", ())}
    down = {tuple(cell) for cell in section.get("merged_down", ())}  # 윗행에서 이어진 칸
    for number, line in enumerate(lines, 1):
        cells, covered = [], set()
        for column, text in enumerate(line.split("|"), 1):
            if (number, column) in down:
                continue
            covered.add(column)
            if (number, column) in merged and cells and cells[-1][1] == column - 1:
                cells[-1][1] = column
            else:
                cells.append([column, column, text.strip()])
        yield number, [tuple(cell) for cell in cells if cell[2]], covered


def _is_label(text):
    return (len(text) <= 24 and bool(FORM_LABEL.search(_label_text(text))) and not TOOL_NAME.search(text)
            and not re.search(r"\d", text) and not SENTENCE.search(text))


def _is_label_row(cells):
    known = sum(_is_label(text) for _, _, text in cells)
    plain = all(len(text) <= 24 and not re.search(r"\d", text) and not SENTENCE.search(text) for _, _, text in cells)
    return plain and known * 2 >= len(cells)


def _process_title(cells):
    """공정명 칸의 값과 같은 행의 나머지 칸. 열 이름으로 쓴 "공정명"은 양식이 아니다."""
    if not cells:
        return "", []
    text = cells[0][2]
    if PROCESS_NAME.fullmatch(text):
        return ("", []) if len(cells) < 2 or LABEL_ONLY.fullmatch(cells[1][2]) else (cells[1][2], cells[2:])
    named = PROCESS_NAME.match(text)
    return (text[named.end():].strip(), cells[1:]) if named and re.search(r"[:：]\s*$", named[0]) else ("", [])


def names_columns(rows):
    """첫 줄이 "공정명 | 작업 시간 | 작업내용 | 공구"처럼 열 이름을 적은 줄인가. 그러면 양식이 아니라 보통 표다.

    셋째 칸부터 모두 이름이고(두 칸뿐이면 둘째 칸이 이름이고), 바로 아랫줄에서 공정명과 같은 자리에 공정의 이름이 적혀 있어야 한다. rows: _table_rows의 행들
    """
    from ai.llm.pdf_grid import named  # pdf_grid와 pdf_tables가 이 모듈을 쓰므로 여기서 불러온다.
    from ai.llm.pdf_tables import _named_work

    def column(text):
        return (named(text) or _is_label(text)) and not ONE_PROCESS.fullmatch(text)

    (start, end, _), *others = rows[0][1]
    below = next((cells for _, cells, covered in rows[1:] if cells and start in covered), None)  # 공정명이 두 줄 높이면 그다음 줄부터다
    if not others or not below or below[0][:2] != (start, end) or INDEX.fullmatch(below[0][2]) or not all(column(text) for *_, text in others[1:] or others):
        return False
    name, work = below[0][2], _named_work(below[0][2])
    titled = _named_work(others[0][2]) and not GENERIC_TITLE.fullmatch(others[0][2])  # "볼트 체결"처럼 양식의 제목일 수 있는 말
    return (work or not titled) and (work and not titled or not column(name))


def _forms(section, lines):
    """공정명이 있는 양식의 단계들. 한 표를 읽으며 여러 번 묻고 검토 화면을 열 때마다 다시 읽으므로 기억해 둔다."""
    if "merged_above" in section or not any(PROCESS_NAME.match(line.strip(" |")) for line in lines):  # 빈칸을 되살린 표(spread)는 양식이 아니다
        return []
    return list(_read_forms(tuple(lines), section.get("grid") or "", *(tuple(map(tuple, section.get(name, ()))) for name in ("merged_cells", "merged_down"))))


@lru_cache(1000)
def _read_forms(lines, grid, merged_cells, merged_down):
    section = {"grid": grid, "merged_cells": merged_cells, "merged_down": merged_down}
    grid, widths = _grid(section, lines)
    # 칸 자리를 알면 "공정명: 덮개 조립"처럼 글이 한 칸에만 있어도 표의 행이다.
    table = {number for number, line in enumerate(lines, 1) if "|" in line} if not grid else range(1, len(lines) + 1)
    rows = list(_table_rows(section, lines, grid))
    starts = [index for index, (number, cells, _) in enumerate(rows) if number in table and _process_title(cells)[0] and not names_columns(rows[index:])]
    if grid:
        starts = _form_starts(rows, lines, starts)
    forms = [_form(rows[start:end], lines, widths) for start, end in zip(starts, [*starts[1:], len(rows)])]
    return tuple(form for form in forms if form)


def _form_starts(rows, lines, found):
    """공정명이 적힌 행(found) 가운데 양식이 시작하는 행. 비고 칸에 적힌 "공정명: 포장"만 값으로 둔다. 두 단계가 하나로 합쳐지는 것이 더 나쁘므로 애매하면 새 단계다."""
    starts = []
    for index, end in zip(found, [*found[1:], len(rows)]):
        (start, last, text), *beside = rows[index][1]
        header = next((cell for _, cells, _ in reversed(rows[:index]) if _is_label_row(cells) for cell in cells if cell[0] <= start <= cell[1]), None)
        begins = not starts or bool(PROCESS_NAME.fullmatch(text)) or not header or not NOTE_LABEL.fullmatch(_label_text(header[2]))
        if not begins and (not beside or _is_label_row(beside)):  # 같은 줄에 다른 값이 있으면 값을 적은 줄이다
            title = rows[starts[-1]][1][0]
            if start == title[0]:  # 양식의 맨 왼쪽 열이 비고다. 비고와 너비가 다르거나 앞 공정명과 같은 모양이면 새 단계다.
                begins = header[:2] != (start, last) or title[:2] == (start, last) and not PROCESS_NAME.fullmatch(title[2])
            else:  # 아래에 그 열부터 머리글 줄과 값이 있으면 새 단계다.
                below = [cells for number, cells, _ in rows[index + 1:end + 1] if cells and not _is_document_info(_view(lines[number - 1]))]
                first = next((place for place, cells in enumerate(below) if cells[0][0] == start and _is_label_row(cells)), len(below))
                begins = any(cell[0] == start for cells in below[first + 1:] if not _is_label_row(cells) for cell in cells)
        if begins:
            starts.append(index)
    return starts


def _form(rows, lines, widths):
    """공정명부터 다음 공정명 앞까지를 한 단계로 읽는다. 값마다 가장 넓게 겹치는 위쪽 머리글을 붙인다. widths: {열: 너비}. 칸 자리를 모르면 비어 있다."""
    title, extra = _process_title(rows[0][1])
    above, headers = {}, 0

    def wide(start, end):
        return sum(widths.get(column, 1) for column in range(start, end + 1))

    def put(cells, covered):
        record, single = any(RECORD_LABEL.search(text) for _, _, text in cells), len(cells) == 1
        # 사진 칸의 이름은 옆 칸의 머리글을 지우지 않는다.
        keep = single and bool(PICTURE.search(cells[0][2]))
        for column in () if keep else covered:
            above.pop(column, None)
        for start, end, text in cells:
            label = _Label(_label_text(text), start, end, record and not single, single and not keep)
            counts.pop(label, None)
            for column in range(start, end + 1):
                above.setdefault(column, label) if keep else above.__setitem__(column, label)

    def label_of(start, end, text):
        found = Counter()
        for column in range(start, end + 1):
            if column in above:
                found[above[column]] += wide(column, column)
        whole = [label for label in found if start <= label.start and label.end <= end]
        if len(whole) > 2:  # 여러 칸을 다 덮는 넓은 칸. 문장이면 맨 왼쪽 머리글의 값이고, 짧은 글은 사진 위의 글자다.
            return whole[0] if SENTENCE.search(text) else None
        # 머리글 여러 개에 걸쳐 합친 칸은 왼쪽 머리글의 값이다. 앞 머리글에 조금 걸친 것은 선이 어긋난 것이다.
        if whole and whole[0] is next(label for label in found if label in whole or found[label] >= NAME_WIDTH):
            return whole[0]
        if found:
            return max(found, key=lambda label: (found[label], -label.start))
        return next((above[column] for column in range(start - 1, 0, -1) if column in above), None)

    def beside_of(cells, place, label):
        """같은 머리글의 바로 옆 칸에 적힌 글"""
        return cells[place + 1][2] if place + 1 < len(cells) and label_of(*cells[place + 1]) is label else ""

    def is_first(cells, place, label):
        return not place or label_of(*cells[place - 1]) is not label

    def is_index(cells, place, label):
        """이름이나 값 앞에 적은 순번인가. 숫자만으로는 값이 되지 않는 공구와 비고 말고는, 바로 옆 칸에 값이 적혀 있을 때만 순번으로 보고 뺀다."""
        start, end, text = cells[place]
        beside, last = beside_of(cells, place, label), counts.get(label)
        if _column_kind(label.text) == "index":
            return True
        if not widths:
            return (label, start) in places or not label.single and (bool(beside) or label.end > end)
        if label.single:
            return False
        if NAME_LABEL.search(label.text) or _column_kind(label.text) == "work":  # 이름이나 글을 적는 칸
            return bool(beside) or wide(end + 1, label.end) >= NAME_WIDTH and (text == "1" or last is not None or heading_name(label.text) == "공구")
        # 숫자가 값일 수 있는 칸. 2 | EA는 값이고, 순번은 같은 머리글의 맨 앞에 하나뿐이다.
        if not beside or UNIT.fullmatch(beside) or not is_first(cells, place, label):
            return False
        if last is not None and (int(text.split()[0]) in (1, last + 1) or not INDEX.fullmatch(beside)):
            return True
        if text != "1":
            return False
        if INDEX.fullmatch(beside):  # 토크의 1 | 35는 순번과 값이다. 범위라면 이렇게 벌어지지 않는다. 시간의 1 | 30은 1분 30초일 수 있다.
            return beside.isdigit() and int(beside) >= 5 and bool(re.search("토크|torque", label.text, re.I))
        return bool(re.search(r"\d", beside)) or not AMOUNT_LABEL.search(label.text)

    def count(below):
        """머리글 아래로 1, 2, 3…이 이어지고 옆에 값을 적은 줄이 있으면 순번을 적은 머리글이다. 단위 없이 "1 | 7", "2 | 43"으로 적어도 순번이다."""
        firsts = defaultdict(list)
        for _, cells, _ in below if widths else ():
            if cells and _is_label_row(cells):
                break
            for place, (start, end, text) in enumerate(cells):
                label = label_of(start, end, text)
                if label and not label.single and is_first(cells, place, label) and wide(end + 1, label.end) >= NAME_WIDTH:
                    firsts[label].append((text, beside_of(cells, place, label)))
        for label, found in firsts.items():
            if (len(found) > 1 and [text for text, _ in found] == [str(number) for number in range(1, len(found) + 1)]
                    and any(beside for _, beside in found) and not any(UNIT.fullmatch(beside) for _, beside in found)):  # 1 | EA와 2 | EA는 수량이다
                counts[label] = 0

    # counts: {순번을 적은 머리글: 마지막 순번}, places: 칸 자리를 모르는 표에서 순번이 있던 (머리글, 열)
    lines_out, slots, cautions, read, counts, places, begins, measures = [], {}, [], [], {}, set(), [], {}
    if extra and _is_label_row(extra):
        put(extra, set())
        headers += 1
        count(rows[1:])
    for index, (number, cells, covered) in enumerate(rows[1:], 2):
        if not cells or not _usable(lines[number - 1]) or _is_document_info(_view(lines[number - 1])):
            continue
        if _is_label_row(cells):
            put(cells, covered)
            headers += 1
            count(rows[index:])
            measures.update({label: number for label in above.values() if heading_name(label.text) in MEASURED and label not in measures})
            continue
        lead = label_of(*cells[0]) if widths else None
        begins.append((cells[0][0] if widths else 0, bool(TABLE_NUMBER.match(_view(lines[number - 1])))
                       and not (lead and (NAME_LABEL.search(lead.text) or AMOUNT_LABEL.search(lead.text)))))
        record = []
        for place, (start, end, text) in enumerate(cells):
            label = label_of(start, end, text)
            if label and INDEX.fullmatch(text):
                index, written = is_index(cells, place, label), int(text.split()[-1])
                if index or written == counts.get(label, written) + 1:  # 옆이 비어 값으로 남기는 번호도 차례는 센다
                    counts[label] = written
                if index:
                    places.add((label, start))
                    continue  # 칸 안의 순번. 빈 양식 줄에는 순번만 있다.
            read.append((number, label.text if label else "", text))
            measures.pop(label, None)
            if label and _column_kind(label.text) == "caution":
                cautions += [text] if _said(text) else []
                continue
            said, warned = _split_cell(text)
            cautions += warned
            if not said:
                continue
            if label is None:
                lines_out.append([said])
            elif label.record:
                record.append(f"{label.text}: {said}")
            elif label in slots:
                items = slots[label]
                if label.single and QUANTITY.fullmatch(said):
                    items[-1] += f" {said}"  # "M6 와셔 | 2EA"
                else:
                    items.append(said)
            else:
                slots[label] = [f"{label.text}: {said}"]
                lines_out.append(slots[label])
        if record:
            lines_out.append(record)
    # 번호마다 작업이 있는 보통의 작업표는 행마다 한 단계로 둔다. 첫 열의 작업 번호만 센다. 첫 열의 토크가 아래로 합쳐진 줄은 공구의 순번으로 시작한다.
    numbered = sum(number for column, number in begins if column == min(begins)[0])
    if not headers or not (lines_out or cautions) or (headers == 1 and numbered > 1):
        return None
    read += [(number, label.text, "") for label, number in measures.items()]
    first, last = rows[0][0], max(number for number, cells, _ in rows if cells)
    facts = {}
    for name in ("spec", "part"):
        found = {text for _, label, text in read if COLUMN_FIELDS.get(heading_name(label) or "".join(label.split())) == name and _said(text)}
        if len(found) == 1:
            facts[name] = found.pop()
    if tools := [" | ".join(items)[len(label.text) + 2:] for label, items in slots.items() if heading_name(label.text) == "공구"]:
        facts["tool"] = join_values(tools)
    return Block(first, last, "\n".join(filter(None, (_view(line) for line in lines[first - 1:last]))),
                 Parts(_clean(title), "\n".join(" | ".join(items) for items in lines_out), "\n".join(cautions)), facts, tuple(read))


# ---- 저장한 뒤 다시 나누기 ----
def table_header(section):
    return next((text for text in section["text"].splitlines() if is_header(text)), "")


def caution_rows(lines, grid=""):
    """주의사항이 적힌 행 번호(1부터)와, 아래에 주의사항이 딸린 제목 행 번호. grid: 표의 칸 자리(_grid)"""
    blocks = [block for block in read_layout({"text": "\n".join(lines), "grid": grid}).blocks if block.parts.caution and not block.parts.detail]
    listed = {row for block in blocks for row in block.rows}
    names = {row for row in listed if is_caution_heading(lines[row - 1])}
    return (listed - names) | {row for row, text in enumerate(lines, 1) if row not in listed
                               and any(is_caution(cell) for cell in text.split("|"))}, names


def whole_sentences(section, first, last):
    """first~last행(1부터)의 원문. 앞뒤 행에 이어진 문장은 끝까지 넣는다. 가운데서 끊으면 제목이나 주의사항이 잘린다."""
    lines = section["text"].splitlines()
    groups = _groups(lines)
    start = next(start for start, end, _ in groups if end >= first - 1)
    end = next(end for _, end, _ in groups if end >= last - 1)
    return "\n".join(lines[start:end + 1])


def parts_of(section, quote, cautions="", carried=None):
    """원문 근거(quote)를 분석할 때와 같은 규칙으로 다시 나눈다. 단계를 더하거나 근거를 바꿀 때 쓴다.

    cautions: 이 위치에서 이미 주의사항으로 저장한 글. 근거에 있으면 규칙이 몰라보는 문장이어도 주의사항으로 둔다.
    carried: carried_tables(sections)[위치]. 앞 쪽에서 이어진 표의 열 이름을 안다.
    """
    from ai.llm.pdf_grid import spread
    lines, section, spaced = section["text"].splitlines(), spread(section), bool(section.get("grid"))  # lines: 저장된 글의 줄. 줄 번호는 되살린 글과 같다
    layout, plain = read_layout(section, carried), _compact(quote.replace("|", ""))
    known = [line for line in cautions.splitlines() if _compact(line) and _compact(line.replace("|", "")) in plain]
    for block in layout.blocks:
        if _compact("".join(lines[block.first - 1:block.last]).replace("|", "")) == plain:
            return block.parts
    # 공정표의 근거는 빈칸을 접어 저장하므로 양쪽을 같은 모양으로 맞춰 자리를 찾는다.
    rows = [row for row in quote.splitlines() if _view(row)] or [quote]
    views, written = [_clean(_view(row)) for row in rows], _numbered_views(lines)
    place = next((index for index in range(len(written) - len(views) + 1)
                  if [text for _, text in written[index:index + len(views)]] == views), None)
    numbers = [number for number, _ in written[place:place + len(views)]] if place is not None else [0] * len(rows)
    if place is not None and spaced:  # 저장한 근거에는 빈칸이 없으므로 빈칸을 되살린 원문의 행을 쓴다
        spread_lines = section["text"].splitlines()
        rows = [spread_lines[number - 1] for number in numbers]
    # 주의사항 묶음이나 공정표의 일부만 고른 근거
    inside = next((block for block in layout.blocks if block.first <= numbers[0] and numbers[-1] <= block.last), None)
    if inside and not inside.parts.detail:
        items = [row for row in rows if not is_caution_heading(row)] or rows
        return Parts(inside.parts.title, "", "\n".join(_view(row) if "|" in row else row.strip() for row in items))
    if inside and inside.cells:
        return split_rows([_view(row) for row in rows], title=inside.parts.title, known=known)
    while len(rows) > 1 and numbers[0] in layout.headings:
        rows, numbers = rows[1:], numbers[1:]
    warned = {index for index, number in enumerate(numbers) for block in layout.blocks
              if block.joins and block.first <= number <= block.last}
    table = next((table for table in layout.tables if table.steps and numbers[0] in table.rows), None)
    return split_rows(rows, title=layout.titles.get(numbers[0], ""), header=table_header(section), warned=warned, known=known, table=table)
