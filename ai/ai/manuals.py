"""PDF 분석 결과를 wisync.manuals에 저장하고, 저장한 문서 하나에만 질문하는 연동 모듈.

서버가 불러 쓰는 함수: analyze_manual, get_manual, ask_manual. 사용법은 ai/README.md 참고.
- account_id는 서버가 로그인 세션에서 확인한 값이어야 한다. 요청 본문의 값을 넘기면 안 된다.
- connect는 `with connect() as db:`로 쓰는 psycopg 3 연결 생성 함수다(row_factory=dict_row).
  블록이 끝나면 커밋되므로, 모델을 부르는 동안에는 열린 트랜잭션이 없다.
"""
import copy
import io
import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from itertools import takewhile
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

from ai.llm.local import LocalModelError
from ai.llm.pdf_parts import (
    Block, _mark, _wraps, heading_text, is_blank, is_caution, parts_of, read_layout, split_rows, table_facts, table_header,
)
from ai.llm.pdf_review import review_pdf
from ai.llm.pdf_retrieval import (
    INTERVAL_LABEL, LABELED_FIELD, MAX_STEPS_PER_BATCH, NUMBERED_STEP, OUTLINE_FIELDS, STEP_PROMPT, _compact, _query_plan,
    answer_pdf_question_pages, describe_citation, prepare_pdf_step_input, read_page_text,
)
from ai.llm.pdf_vision import IMAGE_LOCATOR_SUFFIX, IMAGE_REVIEW_ISSUE, has_artwork, read_image_section

# 모델 문맥(num_ctx 4096)에 지시문과 함께 들어가도록 한 번에 보내는 원문을 제한한다.
BATCH_LINES = 16
BATCH_CHARS = 1000
# 내용 확인·직접 수정 화면(front-end review.js, edit.js)이 읽고 되돌려 보내는 칸의 길이
TITLE_LIMIT = 180
FIELD_LIMIT = 300  # 주의사항은 원문 그대로 두어야 하므로 길이로 자르거나 비우지 않는다.


class ManualError(Exception):
    """code로 구분하는 실패. detail은 로그용 세부 값이며 원문이나 경로를 담지 않는다."""

    MESSAGES = {
        "not_found": "문서가 없거나 볼 권한이 없습니다.",
        "source_missing": "원문 파일을 찾을 수 없습니다.",
        "source_path": "원문 위치가 저장 폴더 안의 상대 경로가 아닙니다.",
        "source_in_use": "이미 등록된 원문 위치입니다.",
        "unreadable": "PDF에서 글을 읽을 수 없습니다.",
        "no_steps": "PDF에서 작업 단계를 찾지 못했습니다.",
        "model_unavailable": "모델에 연결하지 못했거나 시간이 초과됐습니다.",
        "model_response": "모델 응답 형식이 올바르지 않습니다.",
        "invalid_question": "질문은 1~400자로 입력하세요.",
    }

    def __init__(self, code, detail=None):
        super().__init__(self.MESSAGES[code])
        self.code = code
        self.detail = detail


class PdfFacts(BaseModel, extra="forbid"):
    title: str = ""
    part: str = ""
    tool: str = ""
    spec: str = ""
    condition: str = ""
    direction: str = ""
    caution: str = ""


class PdfStep(BaseModel, extra="forbid"):
    first: int = Field(ge=1, le=100_000)
    last: int = Field(ge=1, le=100_000)
    facts: PdfFacts | None


class PdfSteps(BaseModel, extra="forbid"):
    """prompts/pdf_steps.md가 요구하는 응답 형식."""
    steps: list[PdfStep] = Field(max_length=MAX_STEPS_PER_BATCH)


@dataclass(frozen=True)
class SavedManual:
    manual_id: int
    source_path: str
    outline: list
    status: str
    warnings: list = field(default_factory=list)  # 단계에 붙일 수 없는 문서 경고(manuals.error_message)


@dataclass(frozen=True)
class ManualAnswer:
    status: str  # "answered" 또는 "no_evidence"
    answer: str  # 원문 인용. 모델이 쓴 문장은 넣지 않는다.
    pages: list
    citations: list
    omitted: list  # 검색됐지만 모델에 보내지 못한 위치와 이유


class _CheckedClient:
    """보내지 않은 근거 번호를 고른 응답은 '근거 없음'이 아니라 형식 오류로 처리한다."""

    def __init__(self, client):
        self._client = client
        self.last_usage = getattr(client, "last_usage", None)

    def run(self, prompt, data, schema):
        result = self._client.run(prompt, data, schema)
        if any(index not in data["evidence"] for index in result.evidence_ids):
            raise LocalModelError("모델이 없는 근거 번호를 골랐습니다.", code="response")
        return result


def _model_error(exc):
    unavailable = exc.code in ("connection", "timeout", "missing_model") or exc.code.startswith("http_")
    return ManualError("model_unavailable" if unavailable else "model_response", exc.code)


def _is_id(value):
    return type(value) is int and 0 < value < 2 ** 63


def _revision_date(value):
    """None, date, 'YYYY-MM-DD'만 받는다. 시각이 붙은 datetime은 거부한다."""
    if value is None or type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError("revision_date: 날짜를 YYYY-MM-DD로 입력하세요.")


def _source_file(root, source_path):
    """저장 루트 아래의 실제 위치. '..', 절대 경로, 드라이브, 링크는 거부한다."""
    parts = source_path.replace("\\", "/").split("/") if isinstance(source_path, str) else []
    if (not parts or len(source_path) > 1024 or re.search(r"[:\x00-\x1f\x7f]", source_path)
            or any(part in ("", ".", "..") for part in parts)):
        raise ManualError("source_path")
    try:
        base = Path(root).resolve(strict=True)
        path = base.joinpath(*parts)
        resolved = path.resolve()
    except (OSError, RuntimeError):
        raise ManualError("source_path") from None
    # 링크나 정션을 지나면 실제 위치가 달라진다.
    if os.path.normcase(resolved) != os.path.normcase(path):
        raise ManualError("source_path")
    if not resolved.is_file():
        raise ManualError("source_missing")
    return resolved, resolved.relative_to(base).as_posix()


def _read_sections(path, client=None, *, allow_empty=False):
    """쪽마다 {locator, text}. 글이 없는 쪽도 남긴다."""
    import pdfplumber  # 재조회만 할 때는 필요 없으므로 PDF를 읽을 때 불러온다.

    try:
        data = path.read_bytes()
    except OSError:
        raise ManualError("source_missing") from None
    sections, warnings = [], []
    image_error = None
    try:
        with pdfplumber.open(io.BytesIO(data)) as document:
            for number, page in enumerate(document.pages, 1):
                section, notes = read_page_text(page, number)
                sections.append(section)
                if callable(getattr(client, 'run_image', None)) and has_artwork(page, bool(section['text'])):
                    try:
                        visual = read_image_section(client, data, number, section['text'])
                    except LocalModelError as exc:
                        image_error = exc
                        warnings.append(f"{section['locator']}: 이미지 판독에 실패했습니다. 원본을 확인하세요.")
                    else:
                        if visual['text']:
                            sections.append(visual)
                            notes = [note for note in notes if '미판독 상태' not in note]
                            warnings.append(f"{visual['locator']}: 이미지에서 읽은 글을 원본과 대조하세요.")
                warnings += notes
                page.close()
    except Exception as exc:  # 손상된 PDF는 pdfminer 안에서 여러 종류의 오류를 낸다.
        raise ManualError("unreadable", "password" if "Password" in repr(exc) else type(exc).__name__) from exc
    if not allow_empty and not any(section["text"] for section in sections):
        if image_error is not None:
            raise image_error
        raise ManualError("unreadable", "no_text")
    return sections, warnings


def _batches(rows):
    batch = []
    for row in rows:
        while batch and (len(batch) == BATCH_LINES
                         or sum(len(item["text"]) for item in batch) + len(row["text"]) > BATCH_CHARS):
            # 마지막 단계가 다음 행으로 이어질 수 있으면 그 단계부터 다음 묶음으로 넘긴다.
            cut = len(batch)
            if not NUMBERED_STEP.match(row["text"]):
                cut = next((index for index in range(cut - 1, 0, -1) if NUMBERED_STEP.match(batch[index]["text"])), cut)
            yield batch[:cut]
            batch = batch[cut:]
        batch.append(row)
    if batch:
        yield batch


def _run_steps(client, data):
    """검증된 단계와, 모델이 처음 준 값. client.run은 원문에 없는 제목과 값을 알리지 않고 고치므로 따로 받아 둔다."""
    answers = {}

    class Recorded(PdfSteps, title="PdfSteps"):
        @model_validator(mode="after")
        def record(self):
            first = {}
            for step in self.steps:
                first.setdefault(step.first, step.facts)
            answers.update(first)
            return self

    result = client.run(STEP_PROMPT, data, Recorded)
    return sorted(result.steps, key=lambda step: step.first), answers


def _in_source(value, plain):
    # M60 안의 M6, 12.5 안의 2.5처럼 잘린 값은 근거가 아니다.
    return re.search(r"(?<![A-Za-z0-9])(?<!\d[.,])" + re.escape(value) + r"(?![A-Za-z0-9]|[.,]\d)", plain)


def _normalize_intervals(rows, facts, issues):
    """주기 라벨과 값은 원문에서 읽고 규격과 구분한다."""
    for index, row in enumerate(rows):
        label = INTERVAL_LABEL.match(row)
        if not label:
            continue
        interval = row
        value = row[label.end():].strip()
        if not value and index + 1 < len(rows):
            following = rows[index + 1]
            if not (NUMBERED_STEP.match(following) or LABELED_FIELD.match(following)):
                value = following
                interval = f"{row} {following}"
        if is_blank(value):
            continue
        value = " ".join(value.split())
        interval = " ".join(interval.split())
        if facts["spec"] in (interval, value):
            facts["spec"] = ""
        if facts["condition"] in ("", interval, value):
            facts["condition"] = interval
        else:
            issues.append("적용 조건이 여러 개입니다. 본문의 주기를 함께 확인하세요.")


def _step(parts, facts, quote, locator, issues):
    """화면이 읽고 되돌려 보내는 단계 형식. 제목과 주의사항은 원문 글자 그대로다."""
    title = parts.title
    if len(title) > TITLE_LIMIT:
        title = title[:TITLE_LIMIT].rstrip()
        issues.insert(0, f"단계 제목이 {TITLE_LIMIT}자를 넘어 줄였습니다. 원문을 확인하세요.")
    step = {"title": title, "detail": parts.detail, "locator": locator, "quote": quote}
    for name, label in OUTLINE_FIELDS:
        value = parts.caution if name == "caution" else facts.get(name, "")
        if name != "caution" and len(value) > FIELD_LIMIT:
            value = ""
            issues.append(f"{label} 항목이 {FIELD_LIMIT}자를 넘어 비어 있습니다. 원문을 확인하세요.")
        step[name] = value
    return {**step, "ordered": False, "issues": issues}


def _repeats_caution(value, caution):
    """값이 주의사항 문장인가. 주의사항은 고칠 수 없으므로 조건·방향처럼 고칠 수 있는 칸에 되풀이하지 않는다."""
    mine = _compact(value)
    return is_caution(value) or any(mine in _compact(line) and len(mine) * 2 > len(_compact(line)) for line in caution.splitlines())


def _outline_step(facts, given, rows, locator, *, above=(), **known):
    """모델이 고른 행으로 만든 단계. 원문에 없는 값은 빼고 issues에 남긴다. known은 split_rows에 넘길 값이다."""
    quote = "\n".join([*above, *rows])
    plain = " ".join(quote.split())

    def clean(item):
        fields = (item or PdfFacts()).model_dump()
        for name, raw in fields.items():
            value = " ".join(raw.split())
            fields[name] = value if re.search(r"\w", value) and not is_blank(value) else ""
        return fields

    facts, given, issues = clean(facts), clean(given), []
    _normalize_intervals(rows, facts, issues)
    parts = split_rows(rows, hint=facts["caution"], **known)
    for name, label in OUTLINE_FIELDS:
        value = facts[name] if facts[name] and _in_source(facts[name], plain) else ""
        if name != "caution" and not value and (facts[name] or (given[name] and not _in_source(given[name], plain))):
            issues.append(f"{label} 항목의 근거가 없어 값을 제외했습니다.")
        facts[name] = "" if value and _repeats_caution(value, parts.caution) else value
    return _step(parts, facts, quote, locator, issues)


def _uncovered(prepared, used, locator):
    """작업으로 보이는 행 가운데 어느 단계에도 들어가지 않은 것. 표지·제목만 있으면 prepared["lines"]가 비어 있다."""
    warnings = []
    for row in prepared["lines"]:
        if row["id"] in used:
            continue
        if row["id"] in prepared["numbered_line_ids"]:
            warnings.append(f"{locator} {row['id']}행: 번호가 있는 원문이 단계에서 누락됐습니다.")
        elif row["id"] in prepared["attribute_line_ids"]:
            warnings.append(f"{locator} {row['id']}행: 작업에 연결되지 않은 기술 항목을 확인하세요.")
        else:
            warnings.append(f"{locator} {row['id']}행: 어느 단계에도 포함되지 않은 원문을 확인하세요.")
    if prepared["lines"] and not used.intersection(row["id"] for row in prepared["lines"]):
        warnings.append(f"{locator} {prepared['lines'][0]['id']}행부터 작업 단계를 확인할 수 없습니다.")
    return warnings


@dataclass
class _Span:
    """한 단계로 묶을 원문 행 번호와 모델이 준 값. warned는 주의사항 묶음에서 온 행이다."""
    rows: list
    facts: PdfFacts | None = None
    given: PdfFacts | None = None
    numbered: bool = False
    warned: set = field(default_factory=set)


class _Numbers:
    """단계 번호가 이어지는지 본다. 제목 아래의 세부 번호는 제목마다 1부터 다시 센다."""

    def __init__(self):
        self.last, self.latest = {}, 0  # 번호 모양(위 단계부터) → 마지막 번호, 방금 지난 단계의 번호

    def follows(self, text, *, heading=False):
        style, number, _ = _mark(text)
        number = number or int((re.search(r"\d{1,3}", text) or [0])[0])
        styles = list(self.last)
        for deeper in styles[styles.index(style) + 1:] if style in self.last else ():
            del self.last[deeper]
        follows = not number or number in (self.last.get(style, 0) + 1, self.latest + 1)
        self.last[style], self.latest = number, 0 if heading else number
        return follows


def _together(first, second):
    """두 범위를 한 단계로 묶을 때의 값. 서로 다르면 어느 쪽이 맞는지 알 수 없어 비운다."""
    if first is None or second is None:
        return first or second
    pairs = {name: (getattr(first, name), getattr(second, name)) for name in PdfFacts.model_fields}
    return PdfFacts(**{name: a or b if not (a and b) or a == b else "" for name, (a, b) in pairs.items()})


def _is_title_row(text):
    return "|" not in text and bool(heading_text(_mark(text)[2]))


def _tidy(spans, layout, texts, used, numbered):
    """제목만 고른 범위는 아래 내용과, 주의사항만 고른 범위는 바로 앞 작업과 한 단계로 묶는다."""
    result = []
    for span in sorted(spans, key=lambda span: span.rows[0]):
        above, title = span.rows[0] - 1, layout.titles.get(span.rows[0])
        if title and above in texts and above not in used and heading_text(_mark(texts[above])[2]) == title:
            span.rows.insert(0, above)  # 모델이 빠뜨린 제목 행
            span.numbered |= above in numbered
            used.add(above)
        last = result[-1] if result else None
        rows = [texts[row] for row in span.rows]
        if last and not span.numbered and last.rows[-1] + 1 == span.rows[0] and (
                not split_rows(rows).detail
                or (len(last.rows) == 1 and _is_title_row(texts[last.rows[0]]) and not _is_title_row(rows[0]))):
            last.rows += span.rows
            last.facts, last.given = _together(last.facts, span.facts), _together(last.given, span.given)
        else:
            result.append(span)
    return result


def _work_spans(layout, header, locator, client):
    """모델이 고른 작업 범위와 경고. 따로 정한 제목·주의사항 행은 보내지 않았으므로 범위가 그 앞에서 끝난다."""
    withheld = {*layout.headings, *(row for block in layout.blocks for row in block.rows)}
    texts = {row["id"]: row["text"] for row in layout.rows}
    spans, sent, used, numbered, warnings = [], [], set(), set(), []
    for lines in _batches(layout.rows):
        data = {"lines": lines, **({"table_header": header} if header else {})}
        prepared, _ = prepare_pdf_step_input(data)
        sent.append(prepared)
        numbered.update(prepared["numbered_line_ids"])
        steps, answers = _run_steps(client, data)
        ids = {row["id"] for row in lines}
        for item in steps:
            rows = list(takewhile(lambda row: row not in withheld, range(item.first, item.last + 1)))
            if not rows or any(row not in ids or row in used for row in rows):
                warnings.append(f"{locator} {item.first}행: 행 범위가 맞지 않는 단계를 제외했습니다.")
                continue
            used.update(rows)
            spans.append(_Span(rows, item.facts, answers.get(item.first), item.first in numbered))
    # 모델이 빠뜨린 주의사항은 경고로만 남기지 않고 단계에 넣는다.
    for row in [row["id"] for prepared in sent for row in prepared["lines"]]:
        if row not in used and "|" not in texts[row] and is_caution(texts[row]):
            span = _Span([row], numbered=row in numbered)
            while row + 1 in texts and row + 1 not in used | numbered and _wraps(texts[row], texts[row + 1], True):
                row += 1
                span.rows.append(row)
            used.update(span.rows)
            spans.append(span)
    spans = _tidy(spans, layout, texts, used, numbered)
    for prepared in sent:
        warnings += _uncovered(prepared, used, locator)
    return spans, warnings


def _section_steps(section, client, numbers):
    """한 쪽이나 표의 [(원문 행 번호, 단계)]와 경고."""
    locator, layout = section["locator"], read_layout(section)
    texts, header = dict(enumerate(section["text"].splitlines(), 1)), table_header(section)
    warnings = [f"{locator} {number}행: 분석할 수 없는 행을 제외했습니다." for number in layout.skipped]
    items, notes = _work_spans(layout, header, locator, client)
    for block in layout.blocks:
        owner = next((span for span in items if block.joins and span.rows[-1] == block.first - 1), None)
        if owner:
            owner.rows += block.rows
            owner.warned.update(block.rows)
        else:
            items.append(block)
    result, headings = [], sorted(layout.headings)
    for item in sorted(items, key=lambda item: item.rows[0]):
        first, broken = item.rows[0], False
        while headings and headings[0] < first:
            broken |= not numbers.follows(texts[headings.pop(0)], heading=True)
        if isinstance(item, Block):
            step = _step(item.parts, item.facts, item.quote, locator, [])
            result.append((item.rows, {**step, "ordered": True}))
            continue
        rows, facts, given = [texts[row] for row in item.rows], item.facts, item.given
        if header and "|" in rows[0]:
            cells = table_facts(header, rows[0])
            if cells is not None:
                facts = given = PdfFacts(**cells)
        # 바로 위의 제목 행은 첫 세부 작업의 근거에 함께 남긴다. "작업 순서"처럼 이름으로 쓰지 않은 행은 뺀다.
        above = list(takewhile(lambda row: row in layout.headings, range(first - 1, 0, -1)))[::-1]
        while above and not layout.headings[above[0]]:
            above.pop(0)
        step = _outline_step(facts, given, rows, locator, above=[texts[row] for row in above],
                             title=layout.titles.get(first, ""), header=header,
                             warned={index for index, row in enumerate(item.rows) if row in item.warned})
        if item.numbered:
            step["ordered"] = numbers.follows(rows[0]) and not broken
            if not step["ordered"]:
                step["issues"].append("단계 번호가 연속적이지 않습니다.")
        elif step["detail"]:
            step["issues"].append("작업 순서가 명확한지 확인하세요.")
        else:
            step["ordered"] = True  # 주의사항에는 작업 순서가 없다.
        result.append(([*above, *item.rows], step))
    return result, warnings + notes


def analyze_sections(sections, client):
    """Build reviewable steps from extracted PDF sections without opening a database."""
    outline, warnings, owners = [], [], {}
    numbers, text_pages = _Numbers(), set()
    for section in sections:
        locator = section["locator"]
        image_section = locator.endswith(IMAGE_LOCATOR_SUFFIX)
        page = locator.split("쪽", 1)[0]
        text_numbers = copy.deepcopy(numbers)
        steps, notes = _section_steps(section, client, numbers)
        warnings += notes
        for rows, step in steps:
            if image_section:
                step["issues"].append(IMAGE_REVIEW_ISSUE)
                step["holds"] = {IMAGE_REVIEW_ISSUE: '이미지 판독 결과는 원본 확인이 필요합니다.'}
            else:
                text_pages.add(page)
            outline.append(step)
            owners.update({(locator, row): step for row in rows})
        # 그림 설명은 본문 번호에 영향을 주지 않는다. 스캔만 있는 쪽은 앞쪽의 번호를 잇는다.
        if image_section and page in text_pages:
            numbers = text_numbers
    if outline:
        warnings.extend(review_pdf(sections, owners, client))
    return outline, warnings


def analyze_manual(connect, client, root, *, account_id, source_path, title, version_label,
                   revision_date=None, source_filename=None):
    """root 아래에 이미 저장된 PDF를 분석해 계정 소유의 문서 한 행으로 저장한다."""
    source_filename = source_filename or str(source_path).replace("\\", "/").rpartition("/")[2]
    # 모델을 오래 부른 뒤 DB 제약에 걸리지 않도록 먼저 본다(004의 CHECK와 같은 길이).
    for name, value, limit in (("title", title, 200), ("version_label", version_label, 40),
                               ("source_filename", source_filename, 255)):
        if not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value:
            raise ValueError(f"{name}: 1~{limit}자로 입력하세요.")
    revision_date = _revision_date(revision_date)
    if not _is_id(account_id):
        raise ManualError("not_found")
    with connect() as db:
        active = db.execute("""SELECT 1 AS ok FROM wisync.user_accounts
                               WHERE account_id = %s AND status = 'active'""", (account_id,)).fetchone()
    if not active:
        raise ManualError("not_found")
    path, source_path = _source_file(root, source_path)
    with connect() as db:
        used = db.execute("SELECT 1 AS ok FROM wisync.manuals WHERE source_path = %s", (source_path,)).fetchone()
    if used:
        raise ManualError("source_in_use")

    try:
        sections, warnings = _read_sections(path, client)
        outline, notes = analyze_sections(sections, client)
    except LocalModelError as exc:
        raise _model_error(exc) from None
    if not outline:
        raise ManualError("no_steps")
    warnings = list(dict.fromkeys(warnings + notes))
    status = "needs_review" if warnings or any(step.get("issues") for step in outline) else "draft"

    try:
        with connect() as db:
            # 분석하는 동안 정지된 계정이면 아무 행도 넣지 않는다.
            row = db.execute("""
                INSERT INTO wisync.manuals (owner_account_id, title, version_label, revision_date,
                                            source_path, source_filename, status, error_message, outline)
                SELECT a.account_id, %s, %s, %s::date, %s, %s, %s, %s, %s::jsonb
                FROM wisync.user_accounts a WHERE a.account_id = %s AND a.status = 'active'
                RETURNING manual_id""",
                (title, version_label, revision_date, source_path, source_filename, status, "\n".join(warnings) or None,
                 json.dumps(outline, ensure_ascii=False, allow_nan=False), account_id)).fetchone()
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "23505":  # 분석하는 동안 같은 원문이 먼저 저장됨
            raise ManualError("source_in_use") from None
        raise
    if not row:
        raise ManualError("not_found")
    return SavedManual(row["manual_id"], source_path, outline, status, warnings)


def get_manual(connect, *, account_id, manual_id):
    """본인 문서만 읽는다. 없는 문서, 남의 문서, 정지된 계정은 모두 같은 not_found다."""
    if not _is_id(account_id) or not _is_id(manual_id):
        raise ManualError("not_found")
    with connect() as db:
        row = db.execute("""
            SELECT m.manual_id, m.source_path, m.outline, m.status, m.error_message
            FROM wisync.manuals m JOIN wisync.user_accounts a ON a.account_id = m.owner_account_id
            WHERE m.manual_id = %s AND m.owner_account_id = %s AND a.status = 'active'""",
            (manual_id, account_id)).fetchone()
    if not row:
        raise ManualError("not_found")
    return SavedManual(row["manual_id"], row["source_path"], row["outline"], row["status"],
                       (row["error_message"] or "").splitlines())


def ask_manual(connect, client, root, *, account_id, manual_id, question):
    """이 문서의 원문과 outline에서만 근거를 찾는다. 답은 원문 인용이다."""
    manual = get_manual(connect, account_id=account_id, manual_id=manual_id)
    try:
        _query_plan(question)
        question.encode("utf-8")
    except ValueError:
        raise ManualError("invalid_question") from None
    path, _ = _source_file(root, manual.source_path)
    has_image_steps = any(step['locator'].endswith(IMAGE_LOCATOR_SUFFIX) for step in manual.outline)
    sections, _ = _read_sections(path, allow_empty=has_image_steps)
    places = {section["locator"]: section for section in sections}
    citations, omitted, start = [], [], 0
    try:
        while start is not None:
            result = answer_pdf_question_pages(sections, question, _CheckedClient(client), start,
                                               outline=manual.outline)
            for source in result["citations"]:
                parts = parts_of(places[source["locator"].rsplit(" ", 1)[0]], source["quote"])
                citations.append({**describe_citation(source), "title": parts.title, "detail": parts.detail, "caution": parts.caution})
            omitted, start = result["omitted"], result["next_batch"]
    except LocalModelError as exc:
        raise _model_error(exc) from None
    return ManualAnswer("answered" if citations else "no_evidence",
                        "\n".join(citation["quote"] for citation in citations),
                        sorted({citation["page"] for citation in citations}), citations, omitted)
