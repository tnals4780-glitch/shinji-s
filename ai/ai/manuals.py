"""PDF 분석 결과를 wisync.manuals에 저장하고, 저장한 문서 하나에만 질문하는 연동 모듈.

서버가 불러 쓰는 함수: analyze_manual, get_manual, ask_manual. 사용법은 ai/README.md 참고.
- account_id는 서버가 로그인 세션에서 확인한 값이어야 한다. 요청 본문의 값을 넘기면 안 된다.
- connect는 `with connect() as db:`로 쓰는 psycopg 3 연결 생성 함수다(row_factory=dict_row).
  블록이 끝나면 커밋되므로, 모델을 부르는 동안에는 열린 트랜잭션이 없다.
"""
import io
import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

from ai.llm.local import LocalModelError
from ai.llm.pdf_retrieval import (
    INTERVAL_LABEL, LABELED_FIELD, MAX_STEPS_PER_BATCH, NUMBERED_STEP, OUTLINE_FIELDS, STEP_PROMPT, TITLE_NUMBER,
    _query_plan, _readable_row,
    answer_pdf_question_pages, describe_citation, prepare_pdf_step_input, read_page_text,
)

# 모델 문맥(num_ctx 4096)에 지시문과 함께 들어가도록 한 번에 보내는 원문을 제한한다.
BATCH_LINES = 16
BATCH_CHARS = 1000
# 내용 확인·직접 수정 화면(front-end review.js, edit.js)이 읽고 되돌려 보내는 칸의 길이
TITLE_LIMIT = 180
FIELD_LIMITS = {name: 500 if name == "caution" else 300 for name, _ in OUTLINE_FIELDS}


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


def _read_sections(path):
    """쪽마다 {locator, text}. 글이 없는 쪽도 남긴다."""
    import pdfplumber  # 재조회만 할 때는 필요 없으므로 PDF를 읽을 때 불러온다.

    try:
        data = path.read_bytes()
    except OSError:
        raise ManualError("source_missing") from None
    sections, warnings = [], []
    try:
        with pdfplumber.open(io.BytesIO(data)) as document:
            for number, page in enumerate(document.pages, 1):
                section, notes = read_page_text(page, number)
                sections.append(section)
                warnings += notes
                page.close()
    except Exception as exc:  # 손상된 PDF는 pdfminer 안에서 여러 종류의 오류를 낸다.
        raise ManualError("unreadable", "password" if "Password" in repr(exc) else type(exc).__name__) from exc
    if not any(section["text"] for section in sections):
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


def _run_steps(client, lines):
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

    result = client.run(STEP_PROMPT, {"lines": lines}, Recorded)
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
        if not value:
            issues.append("주기 값을 원문에서 확인하세요.")
            continue
        value = " ".join(value.split())
        interval = " ".join(interval.split())
        if facts["spec"] in (interval, value):
            facts["spec"] = ""
        if facts["condition"] in ("", interval, value):
            facts["condition"] = interval
        else:
            issues.append("적용 조건이 여러 개입니다. 본문의 주기를 함께 확인하세요.")


def _outline_step(facts, given, rows, locator):
    """화면이 읽고 되돌려 보내는 단계 형식. 원문에 없는 값은 빼고 issues에 남긴다."""
    quote = "\n".join(rows)  # 묶음 크기 때문에 화면의 detail 한도(1,600자)를 넘지 않는다.
    plain = " ".join(quote.split())
    facts, given = ({name: " ".join(value.split()) for name, value in (item or PdfFacts()).model_dump().items()}
                    for item in (facts, given))
    issues = []
    _normalize_intervals(rows, facts, issues)
    if given["title"] and given["title"] not in plain:
        issues.append("단계 제목을 원문과 대조하세요.")
    title = facts["title"] if facts["title"] in plain else ""
    title = title or TITLE_NUMBER.sub("", rows[0]).strip() or rows[0]
    if len(title) > TITLE_LIMIT:
        title = title[:TITLE_LIMIT].rstrip()
        issues.append(f"단계 제목이 {TITLE_LIMIT}자를 넘어 줄였습니다. 원문을 확인하세요.")
    step = {"title": title, "detail": quote, "locator": locator, "quote": quote}
    for name, label in OUTLINE_FIELDS:
        value = facts[name] if facts[name] and _in_source(facts[name], plain) else ""
        if not value and (facts[name] or (given[name] and not _in_source(given[name], plain))):
            issues.append(f"{label} 항목의 근거가 없어 값을 제외했습니다.")
        if len(value) > FIELD_LIMITS[name]:
            value = ""
            issues.append(f"{label} 항목이 {FIELD_LIMITS[name]}자를 넘어 비어 있습니다. 원문을 확인하세요.")
        step[name] = value
    return {**step, "ordered": False, "issues": issues}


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
    if prepared["lines"] and not used:
        warnings.append(f"{locator} {prepared['lines'][0]['id']}행부터 작업 단계를 확인할 수 없습니다.")
    return warnings


def _analyze(sections, client):
    outline, warnings, expected = [], [], 1
    for section in sections:
        locator, rows = section["locator"], []
        for number, text in enumerate(section["text"].splitlines(), 1):
            if _readable_row(text):
                rows.append({"id": number, "text": text})
            else:
                warnings.append(f"{locator} {number}행: 분석할 수 없는 행을 제외했습니다.")
        for lines in _batches(rows):
            texts = {row["id"]: row["text"] for row in lines}
            prepared, _ = prepare_pdf_step_input({"lines": lines})
            steps, answers = _run_steps(client, lines)
            used = set()
            for item in steps:
                span = range(item.first, item.last + 1)
                if not span or any(row not in texts or row in used for row in span):
                    warnings.append(f"{locator} {item.first}행: 행 범위가 맞지 않는 단계를 제외했습니다.")
                    continue
                used.update(span)
                step = _outline_step(item.facts, answers.get(item.first), [texts[row] for row in span], locator)
                if item.first in prepared["numbered_line_ids"]:
                    number = int(re.search(r"\d{1,3}", texts[item.first])[0])
                    step["ordered"] = number == expected
                    if not step["ordered"]:
                        step["issues"].append("단계 번호가 연속적이지 않습니다.")
                    expected = number + 1
                else:
                    step["issues"].append("작업 순서가 명확한지 확인하세요.")
                outline.append(step)
            warnings += _uncovered(prepared, used, locator)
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

    sections, warnings = _read_sections(path)
    try:
        outline, notes = _analyze(sections, client)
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
    sections, _ = _read_sections(path)
    citations, omitted, start = [], [], 0
    try:
        while start is not None:
            result = answer_pdf_question_pages(sections, question, _CheckedClient(client), start,
                                               outline=manual.outline)
            citations += [describe_citation(source) for source in result["citations"]]
            omitted, start = result["omitted"], result["next_batch"]
    except LocalModelError as exc:
        raise _model_error(exc) from None
    return ManualAnswer("answered" if citations else "no_evidence",
                        "\n".join(citation["quote"] for citation in citations),
                        sorted({citation["page"] for citation in citations}), citations, omitted)
