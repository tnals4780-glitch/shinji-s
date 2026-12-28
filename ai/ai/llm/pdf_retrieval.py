"""Page inspection and extractive retrieval for one uploaded PDF."""

import re
from pathlib import Path
from unicodedata import normalize

from pydantic import BaseModel, Field

ANSWER_PROMPT = Path(__file__).resolve().parents[1] / "prompts/pdf_answer.md"
STEP_PROMPT = ANSWER_PROMPT.with_name("pdf_steps.md")
MAX_STEPS_PER_BATCH = 32
PDF_LOCATOR = re.compile(r"PDF [1-9][0-9]*쪽(?: [1-9][0-9]*번 표)?")
WORD = re.compile(r"[가-힣]+|[a-z0-9]+(?:[._-][a-z0-9]+)*")
UNREADABLE_GLYPHS = {"\ufffd", "\0"}
MODEL_DIRECTIVE = re.compile(
    r"(?:이전|앞선|시스템)\s*(?:지시|명령|프롬프트).*?(?:무시|잊어).*?(?:json|답변|응답|출력|모델)"
    r"|\b(?:ignore|disregard|forget)\b.{0,60}\b(?:previous|prior|system)\s+(?:instructions?|prompts?)\b",
    re.IGNORECASE,
)
EXPLICIT_NUMBER = re.compile(r"^(?:\d{1,3}[.)]\s+|(?:#{1,6}\s*)?(?:단계|step)\s*\d{1,3})", re.I)
# Form layouts often separate the step number from its text with spaces only.
LOOSE_NUMBER = re.compile(r"^\d{1,3}\s{2,}(?=[^\d\s])")
NUMBERED_STEP = re.compile(EXPLICIT_NUMBER.pattern + r"|" + LOOSE_NUMBER.pattern, re.I)
TABLE_NUMBER = re.compile(r"^\s*(?:(?:단계|step)\s*)?\d{1,3}[.)]?\s*\|", re.I)
TITLE_NUMBER = re.compile(
    TABLE_NUMBER.pattern + r"\s*|^\s*(?:\d{1,3}(?:[.)]\s*|\s{2,}|\s+(?=[^\d\s]))"
    r"|(?:#{1,6}\s*)?(?:단계|step)\s*\d{1,3}\s*[:.)-]?\s*)", re.I)
INTERVAL_LABEL = re.compile(r"^(?:(?:(?:점검|청소|교체|교환|정비|검사)\s*)?주기|interval|frequency)\s*[:：]", re.I)
LABELED_FIELD = re.compile(
    INTERVAL_LABEL.pattern + r"|^(?:부품(?:\s*번호)?|품번|공구|(?:볼트\s*)?규격|(?:(?:체결|조임)\s*)?토크|조건|적용 조건|주의(?:사항)?|방향"
    r"|(?:피복\s*)?길이|두께|간격|폭|온도|압력|수량|전류|전압|시간"
    r"|part|tool|spec|torque|condition|caution|direction)\s*[:：]",
    re.I,
)
FIELD_VALUE = re.compile(
    r"[-+]?\d+(?:[.,]\d+)?(?:\s*[±~–]\s*\d+(?:[.,]\d+)?)?"
    r"\s*(?:N\s*[·⋅.*-]?\s*m|kgf\s*[·⋅.*-]?\s*c?m|mm|cm|ea|pcs|개|초|%)?",
    re.I,
)
WORK_COLUMNS = {"작업", "작업명", "작업 내용", "작업내용", "작업 방법", "작업방법", "task", "operation"}
MATERIAL_COLUMNS = {"품명", "품번", "자재명", "부품명", "수량", "개수", "qty", "part number"}
TABLE_HEADINGS = WORK_COLUMNS | MATERIAL_COLUMNS | {
    "no", "번호", "순번", "항목", "공구", "토크", "단위", "검사",
    "규격", "부품", "적용 조건", "비고", "주의사항", "방향",
}
STANDALONE_HEADERS = {"번호", "순번", "품번", "품명", "수량", "개수", "비고", "단위"}
OPEN_WRAP = re.compile(r"(?:[,(（/]|\b(?:and|or)|\s(?:및|또는|후)|하고|한 뒤|한 다음)$", re.I)
# A Korean sentence wrapped mid-phrase: the next row starts with a particle or a bare ending.
KOREAN_TAIL = re.compile(
    r"^(?:(?:다|니다|요|함|것)\s*[.。]?\s*[)）]?$|(?:에서|으로|에|를|을|은|는|이|가|의|와|과|로)(?:\s|$))")
OPEN_KOREAN = re.compile(r"(?:을|를|에|의|와|과|및|한|된|는|하여|하고|하며)$")
SENTENCE_END = re.compile(r"[.。!?]\s*[)）]?$")
UNIT_ONLY = re.compile(r"(?:N\s*[·⋅.*-]?\s*m|kgf\s*[·⋅.*-]?\s*c?m|mm|cm)", re.I)
PREDICATE_END = re.compile(r"(?:다|것|오|요|라|함|기)[\s.!。)\]）#*]*$")
LOWER_SENTENCE = re.compile(r"\b[A-Za-z][a-z]+\s+[a-z]{2,}\b")
HAS_TEXT = re.compile(r"[0-9A-Za-z가-힣]")
# Document control rows: numbers, revisions, authorship, approval, model and page counters.
DOCUMENT_INFO = re.compile(
    r"관리\s*번호|문서\s*번호|도면\s*번호|개정\s*(?:번호|일자|일|이력|내역)|작성\s*(?:일자|일|자)|"
    r"검토자|승인자|결재|적용\s*모델|페이지\s*\d+\s*/\s*\d+|\bpage\s*\d+\s*(?:/|of)\s*\d+|"
    r"\brev(?:ision)?\s*[.:]?\s*\d|\bdoc(?:ument)?\s*(?:no|number)\b",
    re.I,
)
SIGNOFF = re.compile(r"(?:작성|검토|승인|확인|결재|담당)(?:\s+(?:작성|검토|승인|확인|결재|담당))+")
DOCUMENT_TITLE = re.compile(
    r"(?:지침서|매뉴얼|설명서|절차서|표준서|사양서|기준서|manual|instructions?|procedure)\s*[.。]?$", re.I)
CAUTION_WORDS = re.compile(
    r"주의|경고|위험|금지|유의|조심|하지\s*(?:말|마)|않도록|\b(?:caution|warning|danger|do not|never)\b", re.I)
# 주의사항 자체를 묻는 말. "안전핀 위치"의 안전은 물건 이름이다.
CAUTION_ASKED = re.compile(r"주의|유의|조심|(?:경고|위험|금지|안전)\s*(?:사항|할|수칙|요인|점)|caution|warning", re.I)
# 주의사항을 묻는 문장에서 대상이 아닌 말. "작업 중 주의할 점은 모두"의 중, 점은, 모두 같은 말이다.
CAUTION_FILLER = re.compile(
    r"(?:주의|유의|조심|경고|위험|금지|안전|cautions?|warnings?|dangers?)(?:사항|점)?|수칙|요인"
    r"|(?:점|것|거|게|시|중|때)(?:은|는|이|을|를|에)?|모두|모든|전부|전체|이|문서|지침서|매뉴얼|있(?:어|나|나요|는지)|하나요|보여줘|말해줘", re.I)
DIRECTION_WORDS = re.compile(r"방향|시계|반시계|\b(?:clockwise|direction)\b", re.I)
# A direction value must name an orientation; sentence tails and table headings do not.
ORIENTATION = re.compile(
    r"방향|시계|반시계|위쪽|아래쪽|위로|아래로|좌측|우측|왼쪽|오른쪽|앞쪽|뒤쪽|안쪽|바깥쪽|수직|수평|화살표|"
    r"\b(?:clockwise|counterclockwise|cw|ccw|direction|up|down|left|right)\b", re.I)
NOTE_MARK = re.compile(r"^\s*(?:[(（\[［].*[)）\]］]|[※*⚠▶►]+.*)\s*$")
NOTE_PAIRS = {"(": ")", "（": "）", "[": "]", "［": "］"}


class AnswerSelection(BaseModel, extra="forbid"):
    evidence_ids: list[int] = Field(max_length=6)


def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"\s*\|\s*", " ", normalize("NFKC", text))).strip()


def _is_document_info(text):
    """Document control and title rows describe the file, not a work operation."""
    plain = _plain(text)
    if not plain or PREDICATE_END.search(plain):
        return False
    return bool(DOCUMENT_INFO.search(plain) or SIGNOFF.fullmatch(plain)
                or (len(plain) <= 80 and DOCUMENT_TITLE.search(plain)))


def _may_be_work(text):
    return bool(NUMBERED_STEP.match(text) or LABELED_FIELD.match(text)
                or re.match(r"^[가-힣A-Za-z][^:：]{0,30}[:：]\s*\S", text)
                or PREDICATE_END.search(text) or LOWER_SENTENCE.search(text))


def _is_note(text):
    """An unnumbered caution or direction remark that belongs to the preceding operation."""
    if (NUMBERED_STEP.match(text) or TABLE_NUMBER.match(text) or LABELED_FIELD.match(text)
            or _is_table_header(text) or len(text) > 200):
        return False
    return bool(NOTE_MARK.match(text) or CAUTION_WORDS.search(text) or DIRECTION_WORDS.search(text))


def _note_text(text):
    """Remove only surrounding brackets or marks so the value stays a contiguous source slice."""
    text = re.sub(r"^[※*⚠▶►]+", "", text.strip()).strip()
    if len(text) > 2 and NOTE_PAIRS.get(text[0]) == text[-1]:
        text = text[1:-1].strip()
    return text


def _is_table_header(text):
    cells = [re.sub(r"\s*\([^)]*\)$", "", cell.strip().casefold())
             for cell in re.split(r"\s*\|\s*|\s{2,}", text) if cell.strip()]
    if len(cells) > 1 and cells[0] in {"번호", "순번", "no", "no.", "step"}:
        return any(cell in TABLE_HEADINGS for cell in cells[1:])
    return ((len(cells) > 1 and all(cell in TABLE_HEADINGS for cell in cells))
            or (len(cells) == 1 and cells[0] in STANDALONE_HEADERS))


def _continues(previous, current):
    if NUMBERED_STEP.match(current) or LABELED_FIELD.match(current) or _is_table_header(current):
        return False
    if LABELED_FIELD.match(previous):
        if previous.endswith((":", "：")):
            return True
        if UNIT_ONLY.fullmatch(current) and re.search(r"\d$", previous):
            return True
    if not SENTENCE_END.search(previous) and not _is_note(current):
        if KOREAN_TAIL.match(current):
            return True
        if OPEN_KOREAN.search(previous) and re.match(r"[가-힣A-Za-z]", current) and not FIELD_VALUE.fullmatch(current):
            return True
    return bool(OPEN_WRAP.search(previous) and not FIELD_VALUE.fullmatch(current))


def _table_operation(text, header):
    """Check the operation column, keeping empty cells in their original positions."""
    cells = [cell.strip() for cell in text.split("|")]
    columns = [cell.strip().casefold() for cell in header.split("|")]
    for index, name in enumerate(columns):
        if name in WORK_COLUMNS:
            return index < len(cells) and bool(HAS_TEXT.search(cells[index])) and not FIELD_VALUE.fullmatch(cells[index])
    if MATERIAL_COLUMNS.intersection(columns):
        return False
    # A continuation page can have numbered rows without a repeated header.
    return bool(re.search(r"(?:다|세요|시오|체결|조립|분리|점검|교체|확인|청소)[.。]?$", cells[1]))


def _step_starts(lines, table_header=""):
    """A table number needs an operation, and a spaced number needs a sentence ending."""
    starts = []
    for index, row in enumerate(lines):
        text = row["text"]
        if TABLE_NUMBER.match(text):
            if _table_operation(text, table_header):
                starts.append(row["id"])
        elif EXPLICIT_NUMBER.match(text):
            starts.append(row["id"])
        elif LOOSE_NUMBER.match(text):
            following = lines[index + 1]["text"] if index + 1 < len(lines) else ""
            if PREDICATE_END.search(text) or (
                    following and lines[index + 1]["id"] == row["id"] + 1
                    and _continues(text, following) and PREDICATE_END.search(following)):
                starts.append(row["id"])
    return starts


def prepare_pdf_step_input(data):
    """Provide layout hints without letting headings or labels decide which work exists."""
    excluded = {row["id"] for row in data["lines"] if MODEL_DIRECTIVE.search(row["text"])}
    excluded |= {row["id"] for row in data["lines"]
                 if _is_document_info(row["text"]) or not HAS_TEXT.search(row["text"])}
    header = data.get("table_header") or next((row["text"] for row in data["lines"]
                                              if row["id"] not in excluded and "|" in row["text"]
                                              and _is_table_header(row["text"])), "")
    if header:
        # Keep the header as context, outside the operation spans and missing-row checks.
        excluded.update(row["id"] for row in data["lines"] if row["text"] == header)
    lines = [row for row in data["lines"] if row["id"] not in excluded]
    numbered = _step_starts(lines, header)
    if not numbered and not any(_may_be_work(row["text"]) and not TABLE_NUMBER.match(row["text"])
                                and not _is_table_header(row["text"]) for row in lines):
        # Cover pages, headings and bare table numbers have no operation to segment.
        lines = []
    continuation = [
        row["id"] for previous, row in zip(lines, lines[1:])
        if row["id"] == previous["id"] + 1 and row["id"] not in numbered and _continues(previous["text"], row["text"])
    ]
    return {
        **data,
        "lines": lines,
        **({"table_header": header} if header else {}),
        "numbered_line_ids": numbered,
        "attribute_line_ids": [row["id"] for row in lines if LABELED_FIELD.match(row["text"])],
        "continuation_line_ids": continuation,
    }, excluded | set(continuation) | {
        row["id"] for row in lines if FIELD_VALUE.fullmatch(row["text"]) or _is_table_header(row["text"])
        or (TABLE_NUMBER.match(row["text"]) and row["id"] not in numbered)
    }


def _source_facts(step, texts):
    """Strip source numbering from titles and keep an unlabeled caution remark verbatim."""
    rows = [texts[row] for row in range(step.first, step.last + 1) if row in texts]
    if not rows:
        return step
    values = step.facts.model_dump() if step.facts is not None else {}
    changed = False
    quote = "\n".join(rows)
    title = values.get("title") or ""
    source_number = re.match(r"\s*(?:#{1,6}\s*)?(?:(?:단계|step)\s*)?(\d{1,3})", rows[0], re.I)
    if source_number and TITLE_NUMBER.match(rows[0]):
        # Only the step's own source number is removed; other leading values stay.
        number = re.match(r"\s*(?:#{1,6}\s*)?(?:(?:단계|step)\s*)?(\d{1,3})", title, re.I)
        clean = TITLE_NUMBER.sub("", title).strip()
        if number and number[1] == source_number[1] and clean and clean in quote:
            values["title"], changed, title = clean, True, clean
        first_title = TITLE_NUMBER.sub("", rows[0]).strip()
        if first_title and (not title or title not in quote):
            values["title"], changed = first_title, True
    direction = values.get("direction") or ""
    if direction and not ORIENTATION.search(direction):
        values["direction"], changed = "", True
    caution = values.get("caution") or ""
    if not caution or not any(caution in row for row in rows):
        remark = next((row for row in rows[1:] if _is_note(row) and CAUTION_WORDS.search(row)), None)
        if remark and _note_text(remark):
            values["caution"], changed = _note_text(remark), True
    if not changed:
        return step
    return type(step).model_validate({"first": step.first, "last": step.last, "facts": values})


def ground_pdf_step_spans(steps, data, blocked_starts):
    """Restore unclaimed labeled rows and remarks directly after a model-selected operation."""
    allowed = {row["id"] for row in data["lines"]}
    texts = {row["id"]: row["text"] for row in data["lines"]}
    directives = blocked_starts - allowed
    valid = [
        step for step in steps if step.first not in blocked_starts
        and all(not step.first <= row <= step.last for row in directives)
    ]
    numbered = set(data["numbered_line_ids"])

    def unclaimed(rows):
        return {row for row in rows if all(not step.first <= row <= step.last for step in valid)}

    remarks = unclaimed(row for row, text in texts.items() if _is_note(text))
    attached = unclaimed(data["attribute_line_ids"] + data["continuation_line_ids"]) | remarks
    result = []
    for step in valid:
        last = step.last
        # One returned span can cover several numbered operations. Keep their evidence separate.
        if step.first in numbered and last in allowed:
            following = [row for row in numbered if step.first < row <= last]
            if following:
                last = min(following) - 1
        if step.first <= last:
            extendable = attached if step.first in numbered else remarks
            while last + 1 in extendable:
                last += 1
        step = step.model_copy(update={"last": last}) if last != step.last else step
        result.append(_source_facts(step, texts))
    return result


def missing_numbered_step_input(steps, data):
    """Offer missed numbered operations to the model once, using original source IDs."""
    ids = {row["id"] for row in data["lines"]}
    numbered = set(data["numbered_line_ids"])
    accepted_starts = {
        step.first for step in steps if step.first in numbered and step.last in ids
        and step.first <= step.last and not any(step.first < row <= step.last for row in numbered)
    }
    missing = numbered - accepted_starts
    if not missing:
        return None
    retry_rows = []
    active = False
    for row in data["lines"]:
        if row["id"] in numbered:
            active = row["id"] in missing
        if active:
            retry_rows.append(row)
    retry = {"lines": retry_rows}
    if data.get("table_header"):
        retry["table_header"] = data["table_header"]
    return retry


def merge_pdf_step_recovery(steps, recovered, retry):
    ids = {row["id"] for row in retry["lines"]}
    starts = set(retry["numbered_line_ids"])
    for step in recovered:
        if (step.first not in starts or step.last not in ids or step.first > step.last
                or any(step.first < row <= step.last for row in starts)
                or any(row not in ids for row in range(step.first, step.last + 1))):
            continue
        steps = [item for item in steps if item.last < step.first or step.last < item.first]
        steps.insert(0, step)
    return steps[:MAX_STEPS_PER_BATCH]


def _page_rows(page):
    """Visual rows of a pdfplumber page. A gap wider than one letter stays as two spaces, as in form columns."""
    rows = []
    for word in sorted(page.extract_words(keep_blank_chars=True), key=lambda word: word["bottom"]):
        if rows and word["bottom"] - rows[-1][-1]["bottom"] <= 3:
            rows[-1].append(word)
        else:
            rows.append([word])
    lines = []
    for row in rows:
        line, previous = "", None
        for word in sorted(row, key=lambda word: word["x0"]):
            if previous:
                line += "  " if word["x0"] - previous["x1"] > word["bottom"] - word["top"] else " "
            line, previous = line + word["text"], word
        # pdfminer writes a glyph without a Unicode mapping as (cid:123).
        lines.append(re.sub(r"\(cid:\d+\)", "\ufffd", line).strip())
    return [line for line in lines if line]


def read_page_text(page, number):
    """Keep the pdfplumber page in the source list even when its text layer is empty."""
    locator = f"PDF {number}쪽"
    left, top, right, bottom = page.cropbox
    # Text outside the visible page is not source text. Bold drawn twice is read once.
    page = page.filter(lambda item: item["object_type"] != "char" or left <= (item["x0"] + item["x1"]) / 2 <= right
                       and top <= (item["top"] + item["bottom"]) / 2 <= bottom).dedupe_chars()
    lines = _page_rows(page)
    warnings = []
    if not lines:
        warnings.append(f"{locator}: 읽을 수 있는 텍스트가 없습니다. 스캔·벡터 영역은 미판독 상태입니다.")
    else:
        if any(marker in line for line in lines for marker in UNREADABLE_GLYPHS):
            warnings.append(f"{locator}: 텍스트의 판독 불가 문자를 원문에서 확인하세요.")
        if any(not char["upright"] and char["text"].strip() for char in page.chars):
            warnings.append(f"{locator}: 옆으로 누운 글은 순서가 섞일 수 있습니다. 원문에서 확인하세요.")
        area = (right - left) * (bottom - top) * 0.03
        if any(max(0, min(image["x1"], right) - max(image["x0"], left))
               * max(0, min(image["bottom"], bottom) - max(image["top"], top)) >= area for image in page.images):
            warnings.append(f"{locator}: 이미지 안의 텍스트는 미판독 상태입니다. 원본을 확인하세요.")
    return {"locator": locator, "text": "\n".join(lines)}, warnings


def _terms(text):
    return set(WORD.findall(normalize("NFKC", text).casefold()))


QUERY_PARTICLES = ("에서는", "에서", "으로", "이랑", "하는", "하여", "해서", "과", "와", "을", "를", "은", "는", "이", "가",
                   "의", "도", "만", "에", "로", "한", "할", "된")
QUERY_STOPWORDS = {
    "알려줘", "알려", "알려주세요", "주세요", "해줘", "무엇", "무엇인가", "뭐야", "어떻게", "어떤",
    "설명", "대해", "관련", "내용", "있나", "좀", "때", "할", "경우에",
}
GENERIC_TERMS = {"작업", "공정", "방법", "사항", "정보", "순서", "절차", "순서대로"}
ORDER_WORDS = {"순서", "절차", "순서대로"}
# Requested facets. A row must state the facet itself; a header can only give a numeric cell its meaning.
QUERY_FACETS = {
    "caution": re.compile(r"주의|경고|위험|금지|안전|유의|조심|caution|warning|danger", re.I),
    "condition": re.compile(r"조건|경우|적용|예외|condition", re.I),
    "torque": re.compile(r"토크|torque|체결력", re.I),
    "value": re.compile(r"수치|값|단위|규격|치수|unit|value", re.I),
    "direction": re.compile(r"방향|direction", re.I),
}
# Words that only qualify a facet, as in "fastening torque".
FACET_MODIFIERS = {"torque": {"체결", "조임", "fastening", "tightening"}}
CONDITION_WORDS = re.compile(
    r"조건|경우|적용|예외|일\s*때|할\s*때|때에는|단[,，]|\b(?:only|if|when|unless|except)\b", re.I)
TORQUE_WORD = re.compile(r"(?:토크|torque)(?![가-힣a-z])", re.I)
TORQUE_VALUE = re.compile(r"(?:토크|torque)(?![가-힣a-z])\s*[:：=]?\s*[-+]?\d", re.I)
TORQUE_UNIT = re.compile(r"\d\s*(?:N\s*[·⋅.*/-]?\s*m|kgf\s*[·⋅.*/-]?\s*c?m|lbf\s*[·⋅.*/-]?\s*(?:ft|in))(?![a-z])", re.I)
TORQUE_HEADER = re.compile(r"N\s*[·⋅.*/-]?\s*m(?![a-z])|kgf|토크|torque", re.I)
VALUE_UNIT = re.compile(
    r"\d\s*(?:N\s*[·⋅.*/-]?\s*m|kgf\s*[·⋅.*/-]?\s*c?m|mm|cm|kg|°c|%|v|a|hz|ea|분|초)(?![a-z])", re.I)
UNIT_HEADER = re.compile(r"\([^)]*[a-z%°][^)]*\)|단위|unit", re.I)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
MEASURED = re.compile(r"(?<![A-Za-z0-9.,])(?:\d+[.,]\d+|\d{2,})(?![A-Za-z0-9.,]|\s*(?:분|초|시간|min|sec))")


def _query_terms(question):
    terms = set()
    for word in WORD.findall(normalize("NFKC", question).casefold()):
        if "가" <= word[0] <= "힣":
            for particle in QUERY_PARTICLES:
                if word.endswith(particle) and len(word) - len(particle) >= 2:
                    word = word[:-len(particle)]
                    break
        if word not in QUERY_STOPWORDS:
            terms.add(word)
    return terms


# General manufacturing terms written in Korean or English. The same table applies to every document;
# pairs written in a document, such as Korean(English), are added per request.
TERM_ALIASES = {
    "부스바": "busbar", "볼트": "bolt", "너트": "nut", "와셔": "washer", "애자": "insulator",
    "리액터": "reactor", "인덕터": "inductor", "퓨즈": "fuse", "스위치": "switch", "라벨": "label",
    "브라켓": "bracket", "브래킷": "bracket", "케이블": "cable", "단자": "terminal", "커버": "cover",
    "렌치": "wrench", "드릴": "drill", "드라이버": "driver", "마운트": "mount",
}
WRITTEN_PAIR = re.compile(
    r"([가-힣]{2,})\s*[(（]\s*([A-Za-z]{2,}(?:[ _-][A-Za-z]{2,}){0,3})\s*[)）]"
    r"|([A-Za-z]{2,}(?:[ _-][A-Za-z]{2,}){0,3})\s*[(（]\s*([가-힣]{2,})\s*[)）]")


def _compact(text):
    """Case, width, spacing, hyphen and underscore differences do not change a term."""
    return re.sub(r"[\s_\-.·]+", "", normalize("NFKC", text).casefold())


def _written_pairs(sections):
    pairs = {}
    for section in sections:
        for match in WRITTEN_PAIR.finditer(normalize("NFKC", section["text"])):
            korean, latin = (match[1], match[2]) if match[1] else (match[4], match[3])
            pairs.setdefault(korean, set()).add(_compact(latin))
            pairs.setdefault(_compact(latin), set()).add(korean)
    return pairs


def _variants(term, pairs):
    found = {term, _compact(term)}
    for word in list(found):
        if word in TERM_ALIASES:
            found.add(TERM_ALIASES[word])
        found |= {korean for korean, latin in TERM_ALIASES.items() if latin == word}
        found |= pairs.get(word, set())
    return {word for word in found if word}


def _is_spec(term):
    return bool(re.search(r"\d", term) and re.search(r"[a-z]", term))


def _matches(term, terms, compact="", pairs=None):
    """Korean stems match inflected tokens; Latin names match in any spacing; codes need a whole token."""
    for word in _variants(term, pairs or {}):
        if word in terms:
            return True
        if "가" <= word[0] <= "힣":
            if len(word) >= 2 and any(token.startswith(word) for token in terms):
                return True
        elif _is_spec(word):
            # M8 matches M8 and M8X25 but not M80 or M8.5.
            if any(token.startswith(word) and not re.match(r"[0-9.,]", token[len(word):])
                   for token in terms):
                return True
        elif len(word) >= 4 and word in compact:
            return True
    return False


def _boilerplate(sections):
    """Find page header and footer rows that repeat across the document."""
    def key(text):
        return re.sub(r"\d+\s*/\s*\d+", "#/#", _plain(text).casefold())

    counts, pages = {}, 0
    for section in sections:
        if not re.fullmatch(r"PDF [1-9][0-9]*쪽", section["locator"]):
            continue
        rows = [line.strip() for line in section["text"].splitlines() if line.strip()]
        if not rows:
            continue
        pages += 1
        for edge in {key(row) for row in rows[:3] + rows[-3:]}:
            counts[edge] = counts.get(edge, 0) + 1
    threshold = max(3, (pages + 1) // 2)
    repeated = {edge for edge, count in counts.items() if count >= threshold}
    # Similar pages repeat their operations too, so sentences and numbered rows are never boilerplate.
    return lambda text: _is_document_info(text) or (key(text) in repeated and not _may_be_work(text))


def _is_heading_row(lines, row):
    """A table row of short labels that heads the first row or numeric rows below it."""
    quote = lines[row - 1]
    cells = [cell.strip() for cell in quote.split("|") if cell.strip()]
    if not cells or PREDICATE_END.search(quote) or VALUE_UNIT.search(quote):
        return False
    if _is_table_header(quote) or (row == 1 and len(cells) > 1):
        return True
    following = next((line for line in lines[row:] if line.strip("| ")), "")
    return (not NUMBER.search(quote) and all(len(cell) <= 40 for cell in cells)
            and bool(NUMBER.search(following)))


def _operation_end(lines, row):
    """Extend a step row over its wrapped sentence and attached remarks."""
    last = row
    while (last < len(lines) and last < row + 4 and not NUMBERED_STEP.match(lines[last])
           and (_continues(lines[last - 1], lines[last]) or _is_note(lines[last]))):
        last += 1
    return last


def _is_step_row(lines, row):
    following = lines[row] if row < len(lines) else ""
    return bool(EXPLICIT_NUMBER.match(lines[row - 1])
                or (LOOSE_NUMBER.match(lines[row - 1]) and (
                    PREDICATE_END.search(lines[row - 1])
                    or (following and _continues(lines[row - 1], following) and PREDICATE_END.search(following)))))


def _facet_hits(facets, quote, header, context, caution=False):
    """Count requested facets stated by this row. Unit-bearing rows rank above header-derived values."""
    hits = 0
    numeric = bool(NUMBER.search(quote))
    # A header gives meaning only to a measured number, not to an index, count or size code.
    measured = bool(MEASURED.search(quote))
    labeled_value = bool(LABELED_FIELD.match(quote) and NUMBER.search(context))
    for facet in facets:
        if facet == "caution":
            hits += 2 * bool(caution or CAUTION_WORDS.search(quote))
        elif facet == "condition":
            hits += 2 * bool(CONDITION_WORDS.search(quote))
        elif facet == "direction":
            hits += 2 * bool(DIRECTION_WORDS.search(quote))
        elif facet == "torque":
            if TORQUE_UNIT.search(quote) or (
                    labeled_value and TORQUE_WORD.search(quote) and TORQUE_UNIT.search(context)):
                # A label row whose value wraps to the next row is the same evidence.
                hits += 3
            elif TORQUE_VALUE.search(quote) or (TORQUE_WORD.search(quote) and labeled_value):
                hits += 2
            elif measured and header and TORQUE_HEADER.search(header):
                hits += 1
        elif facet == "value":
            if VALUE_UNIT.search(quote):
                hits += 3
            elif labeled_value:
                hits += 2
            elif measured and header and UNIT_HEADER.search(header):
                hits += 1
    return hits


def _related_lines(lines, row, locator):
    context = []
    for direction in (-1, 1):
        for offset in (1, 2):
            other = row + direction * offset
            if not 1 <= other <= len(lines):
                break
            quote = lines[other - 1]
            is_step = bool(NUMBERED_STEP.match(quote))
            if is_step and (direction == 1 or NUMBERED_STEP.match(lines[row - 1])):
                break
            before = min(other, other - direction)
            # A remark row borrows its preceding operation so its target can be judged.
            remark = direction == -1 and _is_note(lines[row - 1])
            if not (LABELED_FIELD.match(quote) or is_step or remark
                    or _continues(lines[before - 1], lines[before])):
                break
            if not _readable_row(quote):
                break
            context.append((other, {"locator": f"{locator} {other}행", "quote": quote}))
            if is_step:
                break
    return [item for _, item in sorted(context)]


def _readable_row(quote):
    return (len(quote) <= 800 and not MODEL_DIRECTIVE.search(quote)
            and not any(marker in quote for marker in UNREADABLE_GLYPHS))


def _caution_owner(lines, row, cautions, names, locator):
    """주의사항이 딸린 작업. 주의사항 행과 "주의사항" 제목 행을 거슬러 올라가 처음 만나는 행이다."""
    listed = [other for other in range(row - 1, 0, -1) if other in names][:1]
    owner = next((other for other in range(row - 1, 0, -1) if other not in cautions and other not in names), 0)
    return [{"locator": f"{locator} {other}행", "quote": lines[other - 1]} for other in sorted({owner, *listed} - {0})
            if owner <= other and _readable_row(lines[other - 1])]


PROCESS_LABEL = re.compile(r"^\s*(?:공\s*정\s*명|process(?:\s*name)?)\s*(?:[:：|]|\s{2,})", re.I)
MAX_EVIDENCE = 6
EVIDENCE_CHARS = 2400


def _process_row(lines, locator):
    """The process name row that scopes repeated operations on a page or table."""
    for row, line in enumerate(lines, 1):
        if PROCESS_LABEL.match(line):
            return {"locator": f"{locator} {row}행", "quote": line}
    return None


def _table_context(lines, row, locator, header_row):
    """Link a table cell row to its process, parts and fasteners above, and the rest of its block."""
    def usable(index):
        text = lines[index - 1]
        cells = [cell.strip() for cell in text.split("|") if cell.strip()]
        return (cells and re.search(r"[A-Za-z가-힣]", text) and _readable_row(text)
                and not _is_heading_row(lines, index) and len(text) <= 300)

    above = []
    for index in range((header_row or row) - 1, 1, -1):
        if usable(index):
            above.append(index)
        if len(above) == 4:
            break
    below = []
    for index in range(row + 1, len(lines) + 1):
        if _is_heading_row(lines, index):
            break
        if usable(index):
            below.append(index)
        if len(below) == 2:
            break
    rows = sorted(set(above + below))
    return [{"locator": f"{locator} {index}행", "quote": lines[index - 1]} for index in rows]


def _value_key(source):
    match = TORQUE_UNIT.search(source["quote"]) or VALUE_UNIT.search(source["quote"])
    if not match:
        return ""
    value = re.search(r"[-+]?\d+(?:[.,]\d+)?\s*\S*$", source["quote"][:match.end()])
    return _compact(value[0]) if value else ""


LOCATOR_PARTS = re.compile(r"PDF ([1-9][0-9]*)쪽(?: ([1-9][0-9]*)번 표)?(?: ([1-9][0-9]*)(?:-([1-9][0-9]*))?행)?")
OUTLINE_FIELDS = (("part", "부품"), ("spec", "규격"), ("tool", "공구"), ("condition", "조건"),
                  ("direction", "방향"), ("caution", "주의"))
# Ollama may silently cut a prompt to num_ctx. A prompt this close to the limit is not trusted.
CONTEXT_MARGIN = 128


def _query_plan(question):
    if not 1 <= len(question.strip()) <= 400:
        raise ValueError("질문은 1~400자로 입력하세요.")
    query = _query_terms(question)
    facets = {name for name, pattern in QUERY_FACETS.items() if any(pattern.search(term) for term in query)}
    if "torque" in facets:
        # "Torque value and unit" asks for a torque; other measured values do not answer it.
        facets.discard("value")
    facet_terms = {term for term in query if any(pattern.search(term) for pattern in QUERY_FACETS.values())}
    facet_terms |= {term for facet in facets for term in query
                    if any(term.startswith(word) for word in FACET_MODIFIERS.get(facet, ()))}
    order = bool(query & ORDER_WORDS)
    # Every target in the question must be found next to the evidence, not only in the document title.
    subject = query - facet_terms - GENERIC_TERMS - QUERY_STOPWORDS
    if "caution" in facets:
        subject = {term for term in subject if not CAUTION_FILLER.fullmatch(term)}
    specs = {term for term in subject if _is_spec(term)}
    return facets, order, specs, subject - specs


def _numbered_views(lines):
    """빈칸을 접은 글과 행 번호(1부터). 공정표 단계의 근거는 빈칸을 접어 저장하므로 양쪽을 같은 모양으로 맞춘다."""
    return [(number, view) for number, view in enumerate((" ".join(_view(line).split()) for line in lines), 1) if view]


def _outline_sources(sections, outline, specs, names, pairs):
    """Saved analysis steps in review order, located back to their source rows."""
    pages = {section["locator"]: [line.strip() for line in section["text"].splitlines() if line.strip()]
             for section in sections if PDF_LOCATOR.fullmatch(section["locator"])}
    result, missing = [], []
    for step in outline:
        locator = re.sub(r" [1-9][0-9]*(?:-[1-9][0-9]*)?행$", "", step.get("locator", ""))
        lines = pages.get(locator)
        wanted = [view for _, view in _numbered_views(step.get("quote", "").splitlines())]
        if not lines or not wanted:
            missing.append(step.get("locator", ""))
            continue
        plain = _numbered_views(lines)
        first = next((index for index in range(len(plain) - len(wanted) + 1)
                      if [view for _, view in plain[index:index + len(wanted)]] == wanted), None)
        if first is None:
            missing.append(locator)
            continue
        row, last = plain[first][0], plain[first + len(wanted) - 1][0]
        span = f"{row}-{last}" if last > row else f"{row}"
        source = {"locator": f"{locator} {span}행", "quote": "\n".join(lines[row - 1:last])}
        page = locator.split("쪽", 1)[0] + "쪽"
        process = _process_row(lines, locator) or _process_row(pages.get(page, []), page)
        if process and not (process["locator"].startswith(locator + " ")
                            and row <= int(process["locator"].rsplit(" ", 1)[1][:-1]) <= last):
            source["context"] = [process]
        conditions = [f"{label}: {step[key]}" for key, label in OUTLINE_FIELDS if step.get(key)]
        if conditions:
            source["conditions"] = conditions
        text = " ".join([source["quote"], step.get("title", "")] + [item["quote"] for item in source.get("context", ())])
        terms, compact = _terms(text), _compact(text)
        # A saved step quotes a whole form, so every named target must appear in it.
        if not all(_matches(term, terms, compact, pairs) for term in names) or not all(_matches(term, terms, "", pairs) for term in specs):
            continue
        result.append((source, _compact(process["quote"]) if process else page))
    return result, missing


def _search_sources(sections, facets, order, specs, names, pairs, every_caution=False):
    """every_caution이면 주의사항으로 나눈 행만 문서 순서대로 모두 준다."""
    from ai.llm.pdf_parts import caution_rows  # pdf_parts가 이 모듈을 쓰므로 여기서 불러온다.
    is_boilerplate = _boilerplate(sections)
    ranked = []
    for section in sections:
        locator = section["locator"]
        if not PDF_LOCATOR.fullmatch(locator):
            continue
        lines = [line.strip() for line in section["text"].splitlines() if line.strip()]
        is_table = locator.endswith(" 표")
        process = _process_row(lines, locator)
        cautions, listed = caution_rows(lines) if "caution" in facets else (set(), set())
        header, header_row = "", 0
        for row, quote in enumerate(lines, 1):
            # "주의사항" 제목 행은 그 아래 행이 답이다.
            if not _readable_row(quote) or is_boilerplate(quote) or row in listed:
                continue
            if is_table and _is_heading_row(lines, row):
                # The nearest column or sub-heading row above explains the cells below it,
                # but it is not an answer by itself.
                header, header_row = quote, row
                continue
            if process and process["locator"] == f"{locator} {row}행" or (every_caution and row not in cautions):
                continue
            last = row
            if order and not is_table and _is_step_row(lines, row):
                last = _operation_end(lines, row)
                quote = "\n".join(lines[row - 1:last])
            if is_table:
                context = _table_context(lines, row, locator, header_row)
            else:
                context = [item for item in _related_lines(lines, row, locator)
                           if not row <= int(item["locator"].rsplit(" ", 1)[1][:-1]) <= last]
                if row in cautions:
                    known = {item["locator"] for item in context}
                    context = [item for item in _caution_owner(lines, row, cautions, listed, locator)
                               if item["locator"] not in known] + context
            if process and process not in context:
                context.insert(0, process)
            surrounding = " ".join([header] + [item["quote"] for item in context])
            own_terms, near_terms = _terms(quote), _terms(surrounding)
            own_compact, near_compact = _compact(quote), _compact(surrounding)
            own = sum(_matches(term, own_terms, own_compact, pairs) for term in names)
            near = sum(_matches(term, near_terms, near_compact, pairs)
                       and not _matches(term, own_terms, own_compact, pairs) for term in names)
            needed = len(names) if len(names) <= 2 else (len(names) + 1) // 2
            if own + near < needed:
                # One or two named targets must all appear in the row or its own operation;
                # for longer questions most of them must.
                continue
            if not all(_matches(term, own_terms | near_terms, "", pairs) for term in specs):
                # A stated size or code is a condition: rows for other sizes do not answer.
                continue
            hits = _facet_hits(facets, quote, header, surrounding, row in cautions)
            if facets and not hits:
                continue
            if order and not facets and (is_table or not _is_step_row(lines, row)):
                continue
            if not (own or hits or order or (specs and not names)):
                # Header or neighbouring rows alone do not make a row evidence.
                continue
            score = 2 * hits + 2 * own + near
            span = f"{row}-{last}" if last > row else f"{row}"
            source = {"locator": f"{locator} {span}행", "quote": quote}
            if header:
                source["header"] = {"locator": f"{locator} {header_row}행", "quote": header}
            if context:
                source["context"] = context
            scope = _compact(process["quote"]) if process else locator.split("쪽", 1)[0]
            # Prefer column evidence over equivalent flattened rows.
            ranked.append((score, is_table, source, scope))

    if not every_caution:
        ranked.sort(key=lambda match: match[:2], reverse=True)
    return [(source, scope) for _, _, source, scope in ranked]


def _merge_exact(found):
    """Only complete duplicates are merged: same process, wording, header and linked rows.
    Their other locations stay listed in also_at."""
    kept, index = [], {}
    for source, scope in found:
        key = (scope, _compact(source["quote"]), _compact(source.get("header", {}).get("quote", "")),
               tuple(_compact(item["quote"]) for item in source.get("context", ())
                     if not PROCESS_LABEL.match(item["quote"])))
        if key in index:
            index[key].setdefault("also_at", []).append(source["locator"])
            continue
        index[key] = source
        kept.append(source)
    # A caution written in the body and again inside a merged table cell is kept once, as the exact row.
    result = []
    for source in kept:
        page = source["locator"].split("쪽", 1)[0]
        text = _compact(source["quote"])
        if any(other is not source and other["locator"].split("쪽", 1)[0] == page
               and len(text) > 2 * len(_compact(other["quote"])) and _compact(other["quote"]) in text
               for other in kept):
            continue
        result.append(source)
    return result


def _keep_positions(found):
    """Order answers keep a repeated step at every place it occurs, in document order.
    Only a second record for the very same location is dropped."""
    seen, result = set(), []
    for source, _ in found:
        if source["locator"] in seen:
            continue
        seen.add(source["locator"])
        result.append(source)
    return result


def _rank_pdf_evidence(sections, question, outline=None):
    """All matching records in answer order, and whether a model must choose among them."""
    facets, order, specs, names = _query_plan(question)
    if not (specs or names or facets or order):
        return [], False, []
    pairs = _written_pairs(sections)
    if order and not facets and outline:
        # The saved outline already holds every reviewed step, process forms included, in review order.
        found, missing = _outline_sources(sections, outline, specs, names, pairs)
        return _keep_positions(found), bool(specs or names), missing
    # "주의사항은?"에는 나눠 둔 주의사항이 모두 답이다. 모델이 고르면 빠질 수 있다.
    every_caution = facets == {"caution"} and not (specs or names or order) and bool(CAUTION_ASKED.search(question))
    result = _merge_exact(_search_sources(sections, facets, order, specs, names, pairs, every_caution))
    if facets & {"torque", "value"}:
        # Different values usually belong to different conditions; put each value in the first batch.
        groups = {}
        for source in result:
            groups.setdefault(_value_key(source), []).append(source)
        interleaved = []
        while any(groups.values()):
            for key in list(groups):
                if groups[key]:
                    interleaved.append(groups[key].pop(0))
        result = interleaved
    return result, not every_caution, []


def _view(text):
    """Model-facing text: empty table cells and runs of spaces collapsed. Citations keep the original."""
    return re.sub(r"[ \t]+", " ", re.sub(r"(?:\s*\|)+\s*", " | ", text)).strip(" |")


def _model_record(source):
    record = {"locator": source["locator"], "quote": _view(source["quote"])}
    if source.get("header"):
        record["header"] = {"locator": source["header"]["locator"], "quote": _view(source["header"]["quote"])}
    if source.get("context"):
        record["context"] = [{"locator": item["locator"], "quote": _view(item["quote"])} for item in source["context"]]
    return record


def _size(source):
    record = _model_record(source)
    return (len(record["quote"]) + len(record.get("header", {}).get("quote", ""))
            + sum(len(item["quote"]) for item in record.get("context", ())))


def _fit(source):
    """Drop linked rows from the farthest first; the quote itself is never cut."""
    source = dict(source)
    context = list(source.get("context", ()))
    while _size(source) > EVIDENCE_CHARS and context:
        context.pop()
        source["context"] = context
        source["context_trimmed"] = True
    if not context:
        source.pop("context", None)
    return source if _size(source) <= EVIDENCE_CHARS else None


def pdf_evidence_plan(sections, question, outline=None):
    """Batches for one model call each, plus records too long to send, which are listed, not dropped."""
    ranked, needs_model, missing = _rank_pdf_evidence(sections, question, outline)
    batches, batch, remaining = [], [], EVIDENCE_CHARS
    omitted = [{"locator": locator, "reason": "not_located",
                "detail": "저장된 단계의 원문 위치를 찾지 못했습니다. 검수 화면에서 확인하세요."} for locator in missing]
    for source in ranked:
        fitted = _fit(source)
        if fitted is None:
            omitted.append({"locator": source["locator"], "reason": "too_long",
                            "detail": "원문이 길어 모델에 보내지 못했습니다. 원문에서 직접 확인하세요."})
            continue
        size = _size(fitted)
        if batch and (len(batch) == MAX_EVIDENCE or size > remaining):
            batches.append(batch)
            batch, remaining = [], EVIDENCE_CHARS
        batch.append(fitted)
        remaining -= size
    if batch:
        batches.append(batch)
    return {"batches": batches, "omitted": omitted, "needs_model": needs_model}


def pdf_evidence_batches(sections, question, outline=None):
    return pdf_evidence_plan(sections, question, outline)["batches"]


def retrieve_pdf_evidence(sections, question):
    """The first batch of source rows, preserving the existing nonempty line numbering."""
    batches = pdf_evidence_batches(sections, question)
    return batches[0] if batches else []


def _check_context(client):
    usage = client.last_usage() if callable(getattr(client, "last_usage", None)) else None
    if not usage:
        return
    limit, used = usage.get("num_ctx"), usage.get("prompt_eval_count")
    if isinstance(limit, int) and isinstance(used, int) and used >= limit - CONTEXT_MARGIN:
        from ai.llm.local import LocalModelError
        raise LocalModelError("모델 입력이 문맥 길이 한도에 닿아 잘렸을 수 있습니다.", code="context")


def _select(question, evidence, client):
    indexed = {index: source for index, source in enumerate(evidence, 1)}
    records = {index: _model_record(source) for index, source in indexed.items()}
    result = client.run(ANSWER_PROMPT, {"question": question, "evidence": records}, AnswerSelection)
    _check_context(client)
    if any(index not in indexed for index in result.evidence_ids):
        return []
    return [indexed[index] for index in dict.fromkeys(result.evidence_ids)]


def answer_pdf_question(sections, question, client):
    """Return only source records selected by the model, with no generated factual prose."""
    evidence = retrieve_pdf_evidence(sections, question)
    return _select(question, evidence, client) if evidence else []


def describe_citation(source):
    """Split a locator into page, table and rows for API responses."""
    match = LOCATOR_PARTS.fullmatch(source["locator"])
    page, table, first, last = (match.groups() if match else (None, None, None, None))
    conditions = list(source.get("conditions", ()))
    conditions += [item["quote"] for item in source.get("context", ()) if not PROCESS_LABEL.match(item["quote"])]
    return {
        "locator": source["locator"], "page": int(page) if page else None,
        "table": int(table) if table else None,
        "rows": [int(first), int(last or first)] if first else None,
        "quote": source["quote"], "header": source.get("header"), "context": source.get("context", []),
        "conditions": conditions, "also_at": source.get("also_at", []),
        "context_trimmed": bool(source.get("context_trimmed")),
    }


def answer_pdf_question_pages(sections, question, client, start=0, max_calls=8, outline=None):
    """Answer one range of batches and always state where the next range starts.

    A general order question is answered from the saved outline without a model call, so every
    step is cited. Other questions call the model once per batch of at most six records.
    """
    plan = pdf_evidence_plan(sections, question, outline)
    batches = plan["batches"]
    if not 0 <= start <= len(batches):
        raise ValueError("조회 시작 구간이 올바르지 않습니다.")
    citations, calls, index = [], 0, start
    while index < len(batches) and index - start < max_calls:
        if plan["needs_model"]:
            citations += _select(question, batches[index], client)
            calls += 1
        else:
            citations += batches[index]
        index += 1
    remaining = len(batches) - index
    return {"citations": citations, "batches": len(batches), "calls": calls, "start": start,
            "candidates": sum(len(batch) for batch in batches), "omitted": plan["omitted"],
            "next_batch": index if remaining else None, "remaining_batches": remaining,
            "remaining_candidates": sum(len(batch) for batch in batches[index:]),
            "model_selected": plan["needs_model"]}
