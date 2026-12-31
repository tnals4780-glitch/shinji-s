"""PDF 분석 결과를 wisync.manuals에 저장하고, 저장한 문서 하나에만 질문하는 연동 모듈.

서버가 불러 쓰는 함수: analyze_manual, get_manual, ask_manual. 사용법은 ai/README.md 참고.
- account_id는 서버가 로그인 세션에서 확인한 값이어야 한다. 요청 본문의 값을 넘기면 안 된다.
- connect는 `with connect() as db:`로 쓰는 psycopg 3 연결 생성 함수다(row_factory=dict_row).
  블록이 끝나면 커밋되므로, 모델을 부르는 동안에는 열린 트랜잭션이 없다.
"""
import copy
import io
import json
import logging
import os
import re
from dataclasses import dataclass, field, replace
from datetime import date
from itertools import takewhile
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

from ai.llm.local import LocalModelError
from ai.llm.pdf_fields import JUDGES, fastener_size, is_label_row, labeled_values, owns_label, part_code, trim, used_tools, without_torque, without_unused
from ai.llm.pdf_labels import WORK_NAME, heading_name, is_labeled, read_label
from ai.llm.pdf_parts import (
    DEPTH, GENERIC_TITLE, SENTENCE, Block, _column_kind, _mark, _said, _wraps, carried_tables, contents_rows, heading_text, in_letters, is_blank, is_caution, item_rows, listed_things, parts_of, read_layout, mixed_spec, sentence_starts, split_rows, table_facts,
    table_header, title_rows, told_sections, unknown_columns,
)
from ai.llm.pdf_review import review_pdf
from ai.llm.pdf_retrieval import (
    ACTION_NOUN, FIELD_VALUE, INTERVAL_LABEL, LOOSE_MARK, MAX_STEPS_PER_BATCH, NUMBERED_STEP, OUTLINE_FIELDS, STEP_PROMPT, TOLD,
    _compact, _query_plan, is_plain_operation, listed_rows, tells_work, _contents_rows,
    answer_pdf_question_pages, describe_citation, prepare_pdf_step_input, read_page_text, tells_doing,
)
from ai.llm.pdf_tables import NOT_WORK, rows_at_top, rows_over_tables, work_cell
from ai.llm.pdf_vision import IMAGE_LOCATOR_SUFFIX, IMAGE_REVIEW_ISSUE, has_artwork, read_image_section

# 모델 문맥(num_ctx 4096)에 지시문과 함께 들어가도록 한 번에 보내는 원문을 제한한다.
BATCH_LINES = 16
BATCH_CHARS = 1000
# 실패한 묶음 하나에 더 쓰는 요청 수. 반으로 나눈 두 조각과, 그 가운데 실패한 조각을 다시 나눈 두 조각까지다.
BATCH_RETRIES = 4
# 한 묶음에서 서버 쪽 실패(시간 초과, HTTP 5xx)가 이만큼 이어지면 그 묶음의 남은 조각은 부르지 않는다.
BATCH_SERVER_FAILURES = 2
# 응답을 한 번도 받지 못한 묶음이 이만큼 이어지면 문서 분석을 멈춘다.
STOP_AFTER_BATCHES = 3
# 아직 한 묶음도 읽지 못했는데 처음부터 이만큼 실패하면 문서가 아니라 모델 문제로 보고 멈춘다.
STOP_AFTER_FIRST_FAILURES = 10
AFTER_UNREAD = "바로 앞 원문을 AI가 읽지 못했습니다. 빠진 작업이 있는지, 이 단계가 앞 작업에 이어지는 내용인지 원문에서 확인하세요."
REVIEW_UNFINISHED = "값 비교를 끝내지 못했습니다. 규격과 수치를 원문과 직접 견줘 주세요."
UNLINKED = "작업에 연결되지 않은 기술 항목을 확인하세요."
BEFORE_UNREAD = "바로 뒤 원문을 AI가 읽지 못했습니다. 이 단계에 빠진 내용이나 다음 작업이 있는지 원문에서 확인하세요."
DIVIDED = "번호를 보고 나눈 단계입니다. 작업이 맞는지 원문에서 확인하세요."
SPLIT = "문장을 보고 나눈 단계입니다. 앞 단계와 한 작업인지 원문에서 확인하세요."
# 쪽마다 한 줄로 알린다.
UNKNOWN_COLUMN = "열은 규격이나 공구로 읽지 않았습니다. 원문을 확인하세요."
LEFT_NUMBERED = "번호가 있는 원문이 단계에서 누락됐습니다."
LEFT = "어느 단계에도 포함되지 않은 원문을 확인하세요."
NO_STEPS = "작업 단계를 확인할 수 없습니다."
CONTENTS = "목차로 보고 단계로 만들지 않았습니다. 작업이 들어 있는지 원문에서 확인하세요."
# 내용 확인·직접 수정 화면(front-end review.js, edit.js)이 읽고 되돌려 보내는 칸의 길이
TITLE_LIMIT = 180
VALUES_JOIN = " | "  # 한 단계에 이름표가 여러 번 나온 값 사이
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


def _batches(rows, numbered=(), listed=(), titles=()):
    def starts(row):
        return row["id"] in numbered or row["id"] not in listed and bool(NUMBERED_STEP.match(row["text"]))

    batch = []
    for row in rows:
        while batch and (len(batch) == BATCH_LINES
                         or sum(len(item["text"]) for item in batch) + len(row["text"]) > BATCH_CHARS):
            # 마지막 단계가 다음 행으로 이어질 수 있으면 그 단계부터 다음 묶음으로 넘긴다.
            cut = len(batch)
            if not starts(row):
                cut = next((index for index in range(cut - 1, 0, -1) if starts(batch[index])), cut)
            while cut > 1 and batch[cut - 1]["id"] in titles:
                cut -= 1  # 제목은 아래 작업과 함께 보낸다.
            yield batch[:cut]
            batch = batch[cut:]
        batch.append(row)
    if batch:
        yield batch


def _run_steps(client, data):
    """검증된 단계와, 모델이 처음 준 값. client.run은 원문에 없는 제목과 값을 알리지 않고 고치므로 따로 받아 둔다.

    모델이 여러 번호를 한 범위로 답해 나눈 단계는 처음 준 값이 어느 단계의 것인지 알 수 없어 나눈 뒤의 값을 쓴다.
    """
    answers, ends = {}, {}

    def settle(steps):
        steps = sorted(steps, key=lambda step: step.first)
        for step in steps:
            if any(step.first < other.first <= ends.get(step.first, 0) for other in steps):
                answers[step.first] = step.facts
        return steps

    class Recorded(PdfSteps, title="PdfSteps"):
        @model_validator(mode="after")
        def record(self):
            first = {}
            for step in self.steps:
                first.setdefault(step.first, step.facts)
                ends[step.first] = max(step.last, ends.get(step.first, 0))
            answers.update(first)
            return self

    try:
        result = client.run(STEP_PROMPT, data, Recorded)
    except LocalModelError as exc:
        if exc.partial:
            first, missing = exc.partial
            exc.partial = settle(first.steps), answers, set(missing)
        raise
    return settle(result.steps), answers


def _cut_before(steps, missing):
    """읽지 못한 행 앞까지만 남긴 단계."""
    kept = []
    for step in steps:
        last = next((row - 1 for row in range(step.first, step.last + 1) if row in missing), step.last)
        if last >= step.first:
            kept.append(step.model_copy(update={"last": last}))
    return kept


def _failure_kind(code):
    """stop: 다시 불러도 소용없음, server: 시간이 지나면 풀릴 수 있음, input: 이 입력에서만 난 실패라 나눠서 다시 부름."""
    if code == "timeout" or code in ("http_408", "http_429") or code.startswith("http_5"):
        return "server"
    if code in ("connection", "missing_model", "input"):
        return "stop"
    # 400·413·422는 입력 때문일 수 있다. 404(모델 없음)를 비롯한 나머지는 설정 문제다.
    return "stop" if code.startswith("http_") and code not in ("http_400", "http_413", "http_422") else "input"


def _halves(rows, numbered):
    """가운데에서 가까운 곳에서 둘로 나눈다. 번호 단계나 이어지는 문장의 중간은 자르지 않고, 나눌 곳이 없으면 그대로 둔다."""
    if any(row["id"] in numbered for row in rows):
        cuts = [index for index in range(1, len(rows)) if rows[index]["id"] in numbered]
    else:
        cuts = [index for index in range(1, len(rows)) if not (
            _wraps(rows[index - 1]["text"], rows[index]["text"]) or is_labeled(rows[index]["text"])
            or FIELD_VALUE.fullmatch(rows[index]["text"]) or is_caution(rows[index]["text"]))]
    if not cuts:
        return [rows]
    cut = min(cuts, key=lambda index: abs(2 * index - len(rows)))
    return [rows[:cut], rows[cut:]]


class _StepReader:
    """묶음마다 모델을 부르고, 실패한 부분만 나눠 다시 부른다. 문서 하나에 하나씩 만든다."""

    def __init__(self, client):
        self.client = client
        self.read = False  # 모델이 한 묶음이라도 읽었는가
        self.error = None  # 끝내 읽지 못한 부분이 있을 때 처음 난 실패
        self.silent = 0  # 응답을 한 번도 받지 못하고 이어진 묶음 수
        self.failed = 0  # 한 부분도 읽지 못한 묶음 수

    def batch(self, data, prepared):
        """([(보낸 행 번호, 단계, 모델이 처음 준 값)], 끝내 읽지 못한 행 번호)"""
        ids = {row["id"] for row in data["lines"]}
        if not prepared["lines"]:  # 작업으로 볼 행이 없으면 모델에 보내지 않는다.
            return [(ids, *_run_steps(self.client, data))], set()
        numbered = set(prepared["numbered_line_ids"])
        header = {"table_header": prepared["table_header"]} if prepared.get("table_header") else {}
        found, unread, errors, tries, failures, answered = [], set(), [], 0, 0, False
        waiting = [(data["lines"], True)]  # (행, 나눌 곳이 없으면 그대로 한 번 더 부를 것인가)
        while waiting and tries <= BATCH_RETRIES and failures < BATCH_SERVER_FAILURES:
            rows, again = waiting.pop(0)
            request = {"lines": rows, "numbered_line_ids": [row["id"] for row in rows if row["id"] in numbered], **header} if tries else data
            if not prepare_pdf_step_input(request)[0]["lines"]:
                continue  # 나누고 보니 작업이 없는 조각이다. 빠진 행은 _uncovered가 묶음 전체를 보고 알린다.
            tries += 1
            try:
                found.append(({row["id"] for row in rows}, *_run_steps(self.client, request)))
                failures, answered = 0, True
                continue
            except LocalModelError as exc:
                kind = _failure_kind(exc.code)
                if kind == "stop":
                    raise
                errors.append(exc)
            if errors[-1].partial:  # 첫 응답은 쓰고, 다시 물은 행만 실패로 본다.
                steps, answers, missing = errors[-1].partial
                found.append(({row["id"] for row in rows} - missing, _cut_before(steps, missing), answers))
                rows, again, failures, answered = [row for row in rows if row["id"] in missing], True, 0, True
            failures = failures + 1 if kind == "server" else 0
            answered |= kind != "server"
            parts = _halves(rows, numbered)
            if len(parts) > 1 or again:
                waiting += [(part, False) for part in parts]
            else:
                unread.update(row["id"] for row in rows)
        unread.update(row["id"] for rows, _ in waiting for row in rows)
        self.read |= bool(found)
        self.failed += not found
        self.silent = 0 if answered else self.silent + 1
        if self.silent >= STOP_AFTER_BATCHES:
            raise errors[-1]
        if unread:
            self.error = self.error or errors[0]
        if not self.read and self.failed >= STOP_AFTER_FIRST_FAILURES:
            raise self.error
        return found, unread & {row["id"] for row in prepared["lines"]}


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
            if not (NUMBERED_STEP.match(following) or is_labeled(following)):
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


def _outline_step(facts, given, rows, locator, *, above=(), columns=(), mark="", **known):
    """모델이 고른 행으로 만든 단계. 원문에 없는 값은 빼고 issues에 남긴다.

    columns: 작업표의 열에서 읽어 더 따질 필요가 없는 칸. mark: "A-3"처럼 이 단계의 번호로 본 머리표. known은 split_rows에 넘길 값이다.
    """
    quote = "\n".join([*above, *rows])
    plain, used_plain, own = " ".join(quote.split()), without_unused([*above, *rows]), " ".join(mark.split())

    def clean(item):
        fields = (item or PdfFacts()).model_dump()
        for name, raw in fields.items():
            value = re.sub(rf"^{re.escape(own)}(?:\s|$)", "", " ".join(raw.split())) if own else " ".join(raw.split())
            fields[name] = value if re.search(r"\w", value) and not is_blank(value) else ""
        return fields

    facts, given, issues = clean(facts), clean(given), []
    rest, _, size = facts["spec"].rpartition(",")
    if size and facts["tool"] and not {"spec", "tool"}.intersection(columns) and f"{size.strip()} {facts['tool']}" in used_plain:
        facts["spec"], facts["tool"] = rest.strip(), f"{size.strip()} {facts['tool']}"  # "(M10, 17 mm 스패너)"를 "M10, 17 mm"와 "스패너"로 가른 답
    _normalize_intervals(rows, facts, issues)
    parts = split_rows(rows, hint=facts["caution"], **known)
    labeled = labeled_values(rows, known.get("warned", ()))
    # 이름표가 없어도 "스패너로 조인다"의 공구나 "볼트 M10"의 호칭처럼 분명한 값은 원문에서 읽는다. 표는 공구 칸을 따른다.
    work = [] if any("|" in row for row in rows) else [row for row in [rows[0].removeprefix(mark), *rows[1:]] if not is_label_row(row)]
    clear = {"tool": VALUES_JOIN.join(used_tools(work)), "spec": fastener_size(work)}
    for name, label in OUTLINE_FIELDS:
        if written := name not in columns and labeled.get(name):
            # 이름표가 붙은 값은 모델 값보다 우선한다. 여러 개면 원문 순서대로 모두 남긴다(공정표의 공구 칸과 같은 모양).
            if name == "spec":  # "M8x20 (체결 토크 25 N·m)"는 M8x20만 남긴다.
                plain_specs = [without_torque(item)[0] for item in written]
                written = [item for item in dict.fromkeys(plain_specs) if item]
                if not all(plain_specs):
                    issues.append("규격 이름표에 토크가 적혀 있어 규격 칸에 넣지 않았습니다. 원문에서 규격을 확인하세요.")
            facts[name] = VALUES_JOIN.join(written)
            if name == "spec" and len(written) > 1:
                issues.append(f"규격이 {len(written)}개 적혀 있습니다. 각각 어디에 쓰는 규격인지 원문에서 확인하세요.")
            continue
        value = facts[name] if facts[name] and (name in columns or _in_source(facts[name], plain)) else ""
        if value and name == "tool" and name not in columns and not (_in_source(value, used_plain) and (
                re.search(r"(?<![가-힣])" + re.escape(value), used_plain) or not re.search(r"(?<![가-힣])" + re.escape(value), plain))):
            value = facts[name] = given[name] = ""  # "미사용 공구: 임팩트 렌치", "망치를 쓰지 말고 고무망치로"
        if name == "spec" and name in columns and VALUES_JOIN in value:
            issues.append(f"규격이 {value.count(VALUES_JOIN) + 1}개 적혀 있습니다. 각각 어디에 쓰는 규격인지 원문에서 확인하세요.")
        if name != "caution" and not value and (facts[name] or (given[name] and not _in_source(given[name], plain))):
            if not clear.get(name):
                issues.append(f"{label} 항목의 근거가 없어 값을 제외했습니다.")
        value = "" if value and _repeats_caution(value, parts.caution) else value
        if value and name in JUDGES and name not in columns and len(value) <= FIELD_LIMIT:
            value, cut = trim(name, value, plain)
            mixed = False
            if name == "spec":
                value, mixed = without_torque(value)
            verdict = "no" if not value or not re.search(r"\w", value) else "ask" if cut or mixed else JUDGES[name](value, plain, facts["part"])
            if verdict != "yes" and clear[name]:
                value, verdict = clear[name], "yes"
            if verdict == "ask":
                issues.append(f"{label} 칸의 「{value[:40]}」 값이 {label}인지 원문에서 확인하세요.")
            value = "" if verdict == "no" else value
        elif not value and name not in columns:
            value = clear.get(name, "")
        if name == "spec" and not value and name not in columns:
            value = part_code(work)
        facts[name] = value
    return _step(parts, facts, quote, locator, issues)


def _uncovered(prepared, used, locator, unread, skip=()):
    """작업으로 보이는 행 가운데 어느 단계에도 들어가지 않은 것. 표지·제목만 있으면 prepared["lines"]가 비어 있다.

    unread: 모델이 읽지 못한 행. _unread_notes가 쪽 단위로 따로 알린다. skip: 작업이 아닌 번호 행. _section_steps가 알린다.
    """
    warnings, lines = [], [row for row in prepared["lines"] if row["id"] not in unread and row["id"] not in skip]
    for row in lines:
        if row["id"] in used:
            continue
        if row["id"] in prepared["numbered_line_ids"]:
            warnings.append(f"{locator} {row['id']}행: {LEFT_NUMBERED}")
        elif row["id"] in prepared["attribute_line_ids"]:
            warnings.append(f"{locator} {row['id']}행: {UNLINKED}")
        else:
            warnings.append(f"{locator} {row['id']}행: {LEFT}")
    if lines and not used.intersection(row["id"] for row in prepared["lines"]):
        warnings.append(f"{locator} {lines[0]['id']}행부터 {NO_STEPS}")
    return warnings


def _unread_notes(places):
    """[(위치, 읽지 못한 행 번호)]를 쪽마다 한 줄로 묶는다."""
    pages = {}
    for locator, rows in places:
        page, mark, inside = locator.partition("쪽")
        ranges = []
        for row in sorted(rows):
            if ranges and ranges[-1][1] == row - 1:
                ranges[-1][1] = row
            else:
                ranges.append([row, row])
        text = ", ".join(str(first) if first == last else f"{first}~{last}" for first, last in ranges)
        pages.setdefault(page + mark, []).append(f"{inside.strip()} {text}행".strip())
    return [f"{page} {', '.join(parts)}: AI가 읽지 못했습니다. 이 부분의 작업과 주의사항이 빠져 있으니 원문을 보고 추가하세요."
            for page, parts in pages.items()]


@dataclass
class _Span:
    """한 단계로 묶을 원문 행 번호와 모델이 준 값. warned는 주의사항 묶음에서 온 행이다."""
    rows: list
    facts: PdfFacts | None = None
    given: PdfFacts | None = None
    numbered: bool = False
    divided: bool = False  # 모델이 여러 번호를 한 단계로 답해 번호대로 나눈 것
    warned: set = field(default_factory=set)
    split: bool = False  # 번호 없는 작업 문장마다 나눠 새로 생긴 것
    table: object = None  # 모델 없이 읽은 작업표


class _Numbers:
    """단계 번호가 이어지는지 본다. 제목 아래의 세부 번호는 제목마다 1부터 다시 센다."""

    def __init__(self):
        self.last, self.latest = {}, 0  # 번호 모양(위 단계부터) → 마지막 번호, 방금 지난 단계의 번호
        self.closed = {}  # 새 제목이 나와 끝난 안쪽 번호. "⑶ / 3.2 본체 분리 / ⑷"처럼 제목을 넘어 이어 세는 문서도 있다.
        self.lost = False  # 읽지 못한 부분 다음의 첫 단계를 아직 만나지 않았는가

    def follows(self, text, *, heading=False):
        style, number, _ = in_letters(_mark(text), self.last.get("A.", 0))
        number = number or int((re.search(r"\d{1,3}", text) or [0])[0])
        styles = list(self.last)
        for deeper in styles[styles.index(style) + 1:] if style in self.last else [kept for kept in styles if DEPTH.get(kept, 4) > DEPTH.get(style, 4)]:
            self.closed[deeper] = self.last.pop(deeper)
        # 3장부터 시작하는 문서의 첫 제목은 앞 번호가 없다. 틀린 번호가 아니다.
        follows = not number or heading and not self.last and not self.closed or number in (self.last.get(style, 0) + 1, self.latest + 1) or style not in self.last and number == self.closed.get(style, 0) + 1
        if heading and "표" in self.last:
            self.closed["표"] = self.last.pop("표")  # 새 제목 아래의 표는 1부터 다시 세거나 앞 표에 이어 센다.
        self.last[style], self.latest = number, 0 if heading else number
        return follows

    def lose(self):
        """읽지 못한 부분을 지났다. 그 사이에 번호가 몇까지 갔는지 모르므로 앞의 번호와 잇지 않는다."""
        self.last, self.latest, self.closed, self.lost = {}, 0, {}, True


def _together(first, second):
    """두 범위를 한 단계로 묶을 때의 값. 서로 다르면 어느 쪽이 맞는지 알 수 없어 비운다."""
    if first is None or second is None:
        return first or second
    pairs = {name: (getattr(first, name), getattr(second, name)) for name in PdfFacts.model_fields}
    return PdfFacts(**{name: a or b if not (a and b) or a == b else "" for name, (a, b) in pairs.items()})


def _is_title_row(text):
    return "|" not in text and bool(heading_text(_mark(text)[2]))


def _is_page_title(text):
    """첫 번호 위에 적힌 이름뿐인 행: "정비대 | 모터 교체"."""
    # "왼쪽은 앞에서 본 방향 기준"처럼 조사가 있어도 하는 일이 없으면 제목 옆에 적은 말이다.
    return all(heading_text(cell) or not (SENTENCE.search(cell) or WORK_NAME.search(cell.strip()) or is_labeled(cell) or is_caution(cell))
               for cell in re.split(r"[|｜]", text) if cell.strip())


def _tidy(spans, layout, texts, used, numbered, listed=()):
    """제목만 고른 범위는 아래 내용과, 주의사항만 고른 범위는 바로 앞 작업과 한 단계로 묶는다."""
    result = []
    for span in sorted(spans, key=lambda span: span.rows[0]):
        above, title = span.rows[0] - 1, layout.titles.get(span.rows[0])
        if title and above in texts and above not in used and heading_text(_mark(texts[above])[2]) == title:
            span.rows.insert(0, above)  # 모델이 빠뜨린 제목 행
            span.numbered |= above in numbered
            used.add(above)
        last = result[-1] if result else None
        if span.rows[0] in listed:  # 작업 문장 아래에 딸린 목록
            if last and last.rows[-1] + 1 == span.rows[0]:
                last.rows += span.rows
            else:
                used.difference_update(span.rows)
            continue
        if last and not span.numbered and last.rows[-1] + 1 == span.rows[0] and not is_label_row(texts[last.rows[0]]):
            # 모델이 "공구: …" 행부터 새 단계로 잡았으면 그 행은 바로 앞 작업의 것이다.
            # 이름표가 작업보다 먼저 나오는 문서(앞 단계도 이름표로 시작)에서는 옮기지 않는다.
            moved = list(takewhile(lambda row: is_label_row(texts[row]), span.rows))
            last.rows += moved
            span.rows = span.rows[len(moved):]
            if not span.rows:
                last.facts, last.given = _together(last.facts, span.facts), _together(last.given, span.given)
                continue
        rows = [texts[row] for row in span.rows]
        if last and not span.numbered and last.rows[-1] + 1 == span.rows[0] and (
                not split_rows(rows).detail
                or (len(last.rows) == 1 and _is_title_row(texts[last.rows[0]]) and not _is_title_row(rows[0]))):
            last.rows += span.rows
            last.facts, last.given = _together(last.facts, span.facts), _together(last.given, span.given)
        else:
            result.append(span)
    return result


def _by_sentence(span, texts):
    """번호 없는 작업 문장을 모델이 한 단계로 묶었으면 문장마다 나눈다. 번호가 붙은 작업에 딸린 문장은 나누지 않는다."""
    above = span.rows[0] - 1
    while above in texts and not _mark(texts[above])[1]:
        if _is_title_row(texts[above]):
            above = 0
        above -= 1
    starts = [] if span.numbered or above in texts else sentence_starts([texts[row] for row in span.rows])
    if not starts:
        return [span]
    parts = [span.rows[start:end] for start, end in zip(starts, [*starts[1:], len(span.rows)])]
    plain = [" ".join(" ".join(texts[row] for row in rows).split()) for rows in parts]

    def mine(facts, place):
        """값은 그 값이 적힌 한 단계에만 넣는다."""
        if facts is None:
            return None
        values = {name: " ".join(value.split()) for name, value in facts.model_dump().items()}
        return PdfFacts(**{name: value if value and [value in text for text in plain].count(True) == 1 and value in plain[place] else ""
                           for name, value in values.items()})

    return [_Span(rows, mine(span.facts, place), mine(span.given, place), split=place > 0,
                  warned={row for row in span.warned if row in rows}) for place, rows in enumerate(parts)]


def _work_spans(layout, header, locator, reader, skip=()):
    """모델이 고른 작업 범위, 경고, 읽지 못한 행, 아래 작업의 제목 행. 따로 정한 제목·주의사항 행과 읽을 수 없는 행은 보내지 않았으므로 범위가 그 앞에서 끝난다."""
    withheld = {*layout.headings, *layout.skipped, *(row for block in layout.blocks for row in block.rows),
                *(row for table in layout.tables for row in table.rows), *skip}
    whole = {"table_header": header} if header else {}
    marked = set(prepare_pdf_step_input({"lines": layout.rows, **whole})[0]["numbered_line_ids"])  # 묶음에서 잘려도 같은 번호로 보게 쪽 전체에서 정한다.
    listed = listed_rows(layout.rows)
    texts = {row["id"]: row["text"] for row in layout.rows}
    # 제목 행은 모델이 앞뒤를 알게 함께 보내지만, 모델이 작업이라고 답해도 단계로 두지 않는다.
    titles, between = title_rows(layout.rows, marked)
    titles = {row: name for row, name in {**layout.table_titles, **titles}.items() if row not in skip}
    entries = _contents_rows(layout.rows)
    spans, sent, used, numbered, warnings, unread = [], [], set(titles), set(), [], set()
    for lines in _batches(layout.rows, marked, listed, titles):
        data = {"lines": lines, "numbered_line_ids": [row["id"] for row in lines if row["id"] in marked], **whole}
        prepared, _ = prepare_pdf_step_input(data)
        sent.append(prepared)
        numbered.update(prepared["numbered_line_ids"])
        found, failed = reader.batch(data, prepared)
        unread |= failed
        for ids, steps, answers in found:
            for item in steps:
                if item.first in skip or len(entries) > 1 and entries.issuperset(range(item.first, item.last + 1)):
                    continue
                first = next((row for row in range(item.first, item.last + 1) if row not in titles and row not in between and row not in skip), None)
                if first is None:
                    continue
                rows = list(takewhile(lambda row: row not in withheld and row not in titles and row not in between, range(first, item.last + 1)))
                if not rows or any(row not in ids or row in used for row in rows):
                    warnings.append(f"{locator} {item.first}행: 행 범위가 맞지 않는 단계를 제외했습니다.")
                    continue
                used.update(rows)
                # 모델이 제목부터 답했으면 그 답은 첫 세부 작업의 것이다.
                answered = next((row for row in [first, *takewhile(lambda row: row in titles or row in between, range(first - 1, 0, -1))] if row in answers), None)
                spans.append(_Span(rows, item.facts, answers.get(answered), first in numbered, divided=first in numbered and answered is None))
    # 모델이 빠뜨린 주의사항은 경고로만 남기지 않고 단계에 넣는다.
    for row in [row["id"] for prepared in sent for row in prepared["lines"]]:
        if row not in used | unread and "|" not in texts[row] and is_caution(texts[row]):
            span = _Span([row], numbered=row in numbered)
            while row + 1 in texts and row + 1 not in used | numbered | unread and _wraps(texts[row], texts[row + 1], True):
                row += 1
                span.rows.append(row)
            used.update(span.rows)
            spans.append(span)
    # 번호 없는 작업 바로 뒤에서 모델이 빠뜨린 공구·규격 행과, 작업 문장에 딸린 목록도 그 작업에 넣는다.
    ends = {span.rows[-1]: span for span in spans}
    for row in sorted(ends):
        span = ends[row]
        while row + 1 in texts and row + 1 not in used | unread | withheld and (
                row + 1 in listed or owns_label(texts[row + 1]) and not is_label_row(texts[span.rows[0]])):
            row += 1
            span.rows.append(row)
            used.add(row)
    # "8. 자리를 정돈한다."에 딸린 8.1~8.2만 한 단계로 답하고 8번을 빠뜨렸으면 그 단계의 첫 행으로 넣는다.
    for span in spans:
        above = span.rows[0] - 1
        if not span.numbered and above in numbered - used - unread and TOLD.search(texts[above]) and _mark(texts[span.rows[0]])[1]:
            span.rows.insert(0, above)
            span.numbered = True
            used.add(above)
    # 절 제목 바로 아래의 독립 작업 문장은 모델이 생략해도 원문으로 남긴다.
    section_titles = titles.keys() | layout.headings.keys()
    section_titles.update(row for row, text in texts.items() if DEPTH.get(_mark(text)[0], 0) > 1 and _is_title_row(text))
    excluded = used | unread | withheld | entries | set(between)
    for prepared in sent:
        for line in prepared["lines"]:
            row, source = line["id"], line["text"]
            if (row not in excluded and row not in numbered and row - 1 in section_titles
                    and "|" not in source and not is_caution(source) and tells_doing(source)):
                spans.append(_Span([row]))
                used.add(row)
                excluded.add(row)
    spans = _tidy(spans, layout, texts, used, numbered, listed)
    # 첫 번호 위의 쪽 제목만 고른 범위는 작업이 아니다. 단계로 두지 않고 포함되지 않은 원문으로 알린다.
    top = list(takewhile(lambda span: not span.numbered and span.rows[-1] < min(numbered, default=0) and all(_is_page_title(texts[row]) for row in span.rows), spans))
    spans = spans[len(top):]
    used.difference_update(row for span in top for row in span.rows)
    for row in sorted(titles, reverse=True):
        work = next(place for place in range(row + 1, row + len(texts) + 1) if place not in between and place not in skip)
        if work not in used | unread and row not in layout.table_titles:
            used.discard(row)  # 딸린 작업이 단계가 되지 않았으면 제목도 함께 알린다.
    unread -= used  # 제목 행은 아래 단계에 들어갔을 수 있다.
    kept = []
    for span in spans:
        # 읽지 못한 행 바로 다음의 주의사항은 딸린 작업을 알 수 없다. 혼자 단계로 두지 않고 읽지 못한 부분에 넣는다.
        if not span.numbered and span.rows[0] - 1 in unread and not split_rows([texts[row] for row in span.rows]).detail:
            unread.update(span.rows)
        else:
            kept += _by_sentence(span, texts)
    for prepared in sent:
        warnings += _uncovered(prepared, used, locator, unread, {*skip, *entries})
    return kept, warnings, unread, titles


def _loose_cells(row, step):
    """표의 행에서 순번도 작업 문장도 아니고 어느 칸에도 넣지 못한 값."""
    placed = {_compact(step[name]) for name in ("title", "part", "tool", "spec", "condition", "direction")}
    return [cell.strip() for cell in row.split("|")[1:] if cell.strip() and not work_cell(cell) and not is_caution(cell) and _compact(cell) not in placed]


def _section_steps(section, reader, numbers, contents=(), carried=None):
    """한 쪽이나 표의 [(원문 행 번호, 단계)], 경고, 읽지 못한 행 번호."""
    locator, layout = section["locator"], read_layout(section, carried)
    texts, header = dict(enumerate(section["text"].splitlines(), 1)), table_header(section)
    warnings = [f"{locator} {number}행: 분석할 수 없는 행을 제외했습니다." for number in layout.skipped]
    # 목차, 설명만 있는 절, 이름과 값만 적힌 번호 행, 부품표의 제목은 작업이 아니다. 모델이 작업이라고 답해도 단계로 두지 않고 안내로 남긴다.
    rows = [row for row in layout.rows if row["id"] not in contents]
    items, told = item_rows(rows, listed_rows(rows)) | listed_things(rows), told_sections(rows)
    skip = {*contents, *items, *told, *layout.list_titles}
    layout = replace(layout, rows=rows,
                     **{name: {row: title for row, title in getattr(layout, name).items() if row not in skip} for name in ("headings", "titles")})
    for row in sorted(skip.difference(contents)):
        warnings.append(f"{locator} {row}행: " + (LEFT_NUMBERED if _mark(texts[row])[1] else LEFT
                                                 if row in told else UNLINKED))
    items, notes, unread, titles = _work_spans(layout, header, locator, reader, skip)
    layout.headings.update(titles)
    # 목차는 행마다 알리지 않는다. 진짜 누락 안내가 묻힌다.
    entries = sorted({*contents, *_contents_rows(layout.rows)}.difference(*(span.rows for span in items)))
    if entries:
        warnings.append(f"{locator} {entries[0]}{f'~{entries[-1]}' if len(entries) > 1 else ''}행: {CONTENTS}")
    header_rows = [row["text"].split("|") for row in layout.rows if "|" in row["text"] and row["text"].count("|") == header.count("|")] if header else []
    if unknown := unknown_columns(header.split("|"), header_rows):
        warnings.append(f"{locator}: {', '.join(unknown)} {UNKNOWN_COLUMN}")
    for table in layout.tables:
        items += [_Span(list(rows), table=table) for rows in table.steps]
        warnings += [f"{locator} {row}행: {LEFT}" for row in table.left]
        place = locator if locator.endswith("표") else f"{locator} {table.rows[0]}~{table.rows[-1]}행"
        if table.said and not table.steps:
            warnings.append(f"{place}: {NOT_WORK}")
        elif table.steps and (unknown := unknown_columns(table.names, [table.aligned(texts[row]) or () for rows in table.steps for row in rows], table.kinds)):
            warnings.append(f"{place}: {', '.join(unknown)} {UNKNOWN_COLUMN}")
    for block in layout.blocks:
        owner = next((span for span in items if block.joins and isinstance(span, _Span) and span.rows[-1] == block.first - 1), None)
        if owner:
            owner.rows += block.rows
            owner.warned.update(block.rows)
        elif block.joins and block.first - 1 in unread:
            unread.update(block.rows)  # 딸린 작업을 읽지 못한 주의사항
        else:
            items.append(block)
    for row in sorted(layout.headings, reverse=True):
        if row + 1 in unread:
            unread.add(row)  # 읽지 못한 작업의 제목
    # 단계로 두지 않은 번호 행도 번호는 센다. 다음 번호에 틀린 표시가 붙지 않게 한다.
    result, headings, lost = [], sorted({*layout.headings, *(row for row in skip.difference(contents) if _mark(texts[row])[1])}), sorted(unread)
    for item in sorted(items, key=lambda item: item.rows[0]):
        first, broken = item.rows[0], False
        if lost and lost[0] < first:
            lost = [row for row in lost if row > first]
            numbers.lose()
        while headings and headings[0] < first:
            row = headings.pop(0)
            broken |= not numbers.follows(texts[row], heading=True) and row in layout.headings
        if isinstance(item, Block):
            step = _step(item.parts, item.facts, item.quote, locator, [AFTER_UNREAD] if numbers.lost else [])
            numbers.lost = False
            result.append((item.rows, {**step, "ordered": True}))
            continue
        rows, facts, given, columns = [texts[row] for row in item.rows], item.facts, item.given, ()
        if item.table:
            cells = item.table.facts(rows)
            facts, columns = PdfFacts(**cells), tuple(cells)
            given = facts
        elif header and "|" in rows[0]:
            cells = table_facts(header, rows[0])
            if cells is not None:
                facts, columns = PdfFacts(**cells), tuple(cells)
                given = facts
        # 바로 위의 제목 행은 첫 세부 작업의 근거에 함께 남긴다. "작업 순서"처럼 이름으로 쓰지 않은 행은 뺀다.
        above = list(takewhile(lambda row: row in layout.headings, range(first - 1, 0, -1)))[::-1]
        while above and not layout.headings[above[0]]:
            above.pop(0)
        tag = LOOSE_MARK.match(rows[0]) if item.numbered and not _mark(rows[0])[0] else None
        step = _outline_step(facts, given, rows, locator, above=[texts[row] for row in above], columns=columns, mark=tag[0] if tag else "",
                             title=layout.titles.get(first, ""), header=header, table=item.table,
                             warned={index for index, row in enumerate(item.rows) if row in item.warned})
        if step["spec"] and columns and mixed_spec(item.table.names if item.table else header.split("|")):
            step["issues"].append(f"규격 칸의 「{step['spec'][:40]}」 값이 규격인지 원문에서 확인하세요.")
        unsure = item.table.aligned(rows[0]) is None if item.table else "|" in rows[0] and rows[0].count("|") < header.count("|")
        if unsure and (loose := _loose_cells(rows[0], step)):
            step["issues"].append(f"표의 빈칸 때문에 「{loose[0][:40]}」의 열을 알 수 없습니다. 규격과 공구를 원문에서 확인하세요.")
        shared = dict.fromkeys((name, text) for row in item.rows for start, name, text in section.get("merged_above", {}).get(row, ())
                               if start not in item.rows and _said(text) and (heading_name(name) or _column_kind(name) == "caution" or is_caution(text)))
        step["issues"] += [f"{name} 「{text[:40]}」 칸이 앞 단계와 합쳐져 있습니다. 이 단계에도 해당하는지 원문에서 확인하세요." for name, text in shared]
        after_unread, numbers.lost = numbers.lost, False
        restarts = locator.endswith("표") and not result and _mark(rows[0])[1] == 1  # 표마다 번호를 새로 센다.
        if item.table:
            sign = item.table.index_of(rows[0])
            # 순번이 숫자면 앞 단계의 번호와 잇는다. 10, 20, 30으로 적은 표와 순번이 글자이거나 없는 표는 적힌 차례대로다.
            tens = sign.isdecimal() and int(sign) % 10 == 0 and all(
                index.isdecimal() and int(index) % 10 == 0 for index in (item.table.index_of(texts[each[0]]) for each in item.table.steps))
            step["ordered"] = not sign.isdecimal() or tens or numbers.follows(rows[0]) or restarts or after_unread
            if not step["ordered"]:
                step["issues"].append("단계 번호가 연속적이지 않습니다.")
        elif item.numbered:
            step["ordered"] = (numbers.follows(rows[0]) or restarts) and not broken and not after_unread
            if not step["ordered"] and not after_unread:
                step["issues"].append("단계 번호가 연속적이지 않습니다.")
        elif step["detail"] and not after_unread:
            step["issues"].append("작업 순서가 명확한지 확인하세요.")
        elif not step["detail"]:
            step["ordered"] = True  # 주의사항에는 작업 순서가 없다.
        # 이름만 있는 번호는 목차나 목록일 수 있다. 쪽 전체에 문장도 이름표도 없으면 "점검"처럼 끝나도 묻는다.
        # 표의 칸에 작업 문장이 있으면 묻지 않는다.
        if item.divided and len(item.rows) == 1 and not (is_plain_operation(rows[0]) and any(map(tells_work, texts.values()))
                                                         or "|" in rows[0] and any(map(work_cell, rows[0].split("|")))):
            step["issues"].append(DIVIDED)
        if item.split:
            step["issues"].append(SPLIT)
        if after_unread:
            step["issues"].append(AFTER_UNREAD)
        if item.rows[-1] + 1 in unread:
            step["issues"].append(BEFORE_UNREAD)
        result.append(([*above, *item.rows], step))
    if lost:
        numbers.lose()
    else:
        for row in headings:
            numbers.follows(texts[row], heading=True)
    warnings += notes
    covered = {row for rows, _ in result for row in rows} | unread
    for note in warnings:
        place = re.match(r" (\d+)(?:~(\d+))?행", note[len(locator):]) if note.startswith(locator) else None
        if place:
            covered.update(range(int(place[1]), int(place[2] or place[1]) + 1))
    if not locator.endswith("표") or f"{locator}: {NOT_WORK}" not in warnings:
        for row, source in texts.items():
            if row not in covered and row not in layout.headings and any(
                    tells_doing(cell.strip()) and not is_caution(cell.strip()) or work_cell(cell) and
                    re.search(r"[가-힣][을를]\s+.+(?:것|함)[.。]?\s*$", cell) for cell in source.split("|")):
                warnings.append(f"{locator} {row}행: {LEFT}")
    return result, warnings, unread


def _is_generic(text):
    """ "2. 작업 순서"처럼 아래에 작업이 있다는 것만 알리는 행."""
    return bool(GENERIC_TITLE.fullmatch(_mark(text)[2].strip(" :：[]<>")))


def _without_titles(sections, owners, warnings, pdf):
    """쪽 제목과 "2. 작업 순서"를 빠진 작업으로 알린 줄을 정리한 경고. 단계는 바꾸지 않는다. 쪽의 글에만 쓰고 표와 이미지 판독에는 쓰지 않는다.

    - 쪽 제목: 쪽의 첫 행이고 번호나 숫자가 없는 이름이다. 글의 모양은 "커버 분리"와 같을 수 있어 자리로 가린다. 그 쪽에서 작업을 찾았고 "2. 작업 순서" 아래도 찾았을 때만 어느 쪽인지 한 줄로 모아 알린다.
    - "2. 작업 순서": 바로 아래에서나 같은 쪽의 이미지 판독에서 작업을 찾았을 때만 뺀다. 못 찾았으면 그 아래가 빠진 것이다.
    pdf: 원본의 바이트. 위에 표나 큰 그림이 있는 행은 쪽 제목으로 보지 않는다. 없으면 글의 차례만 본다.
    """
    works = {place for place, step in owners.items() if step["detail"] and not all(map(_is_generic, step["quote"].splitlines()))}
    pictured = {locator.removesuffix(IMAGE_LOCATOR_SUFFIX) for locator, _ in works if locator.endswith(IMAGE_LOCATOR_SUFFIX)}
    worked = {locator.partition("쪽")[0] + "쪽" for locator, _ in works}
    mixed = {locator.partition("쪽")[0] + "쪽" for locator in (section["locator"] for section in sections) if not locator.endswith("쪽")}  # 표나 이미지 판독도 있는 쪽
    pages = {section["locator"]: section["text"].splitlines() for section in sections if section["locator"].endswith("쪽")}
    number_of = lambda locator: int(re.search(r"\d+", locator)[0])
    tops, gone, empty, told = {}, set(), set(), set(warnings)
    for locator, lines in pages.items():
        for row, text in enumerate(lines, 1):
            if not _is_generic(text):
                continue
            below = next((place for place in range(row + 1, len(lines) + 1) if (step := owners.get((locator, place))) is None or step["detail"]), 0)
            if locator in pictured or (locator, below) in works:
                gone |= {f"{locator} {row}행: {LEFT}", f"{locator} {row}행: {LEFT_NUMBERED}"}
            else:
                empty.add(locator)  # 모델이 이 행을 단계로 골라 따로 알리지 않는 때도 있으므로 쪽 제목도 그대로 알린다.
        # 문서번호처럼 전부터 알리지 않는 행은 세지 않는다.
        shown = prepare_pdf_step_input({"lines": [{"id": row, "text": text} for row, text in enumerate(lines, 1)]})[0]["lines"]
        if locator in worked - empty and shown and f"{locator} {shown[0]['id']}행: {LEFT}" in told:
            top = shown[0]["text"]
            if heading_text(top) and not re.search(r"\d", top) and not _mark(top)[1] and not _is_generic(top):
                tops[locator] = shown[0]["id"]
    if pdf and (unsure := tops.keys() & mixed):
        clear = rows_at_top(pdf, {number_of(locator): [line.strip() for line in pages[locator]] for locator in unsure})
        tops = {locator: row for locator, row in tops.items() if locator not in unsure or row in clear.get(number_of(locator), ())}
    gone |= {f"{locator} {row}행: {LEFT}" for locator, row in tops.items()}
    kept = [note for note in warnings if note not in gone]
    # 남은 줄이 제목뿐이었고 그림에서 작업을 찾았으면 글에 작업이 없는 것이 맞다.
    left = {found[1] for note in kept if (found := re.match(r"(PDF \d+쪽) \d+(?:~\d+)?행: ", note))}
    kept = [note for note in kept if not ((found := re.fullmatch(rf"(PDF \d+쪽) \d+행부터 {NO_STEPS}", note)) and found[1] in pictured - left)]
    return kept + ([f"쪽 제목으로 보고 단계에 넣지 않은 글이 있는 쪽: {_page_ranges(map(number_of, tops))}. 작업이 적혀 있는지 원문에서 확인해 주세요."] if tops else [])


def _page_ranges(numbers):
    """1, 2, 3, 7 → "1~3, 7쪽". 서버의 page_ranges와 같은 모양이다."""
    groups = []
    for number in sorted(numbers):
        if groups and groups[-1][1] == number - 1:
            groups[-1][1] = number
        else:
            groups.append([number, number])
    return ", ".join(str(first) if first == last else f"{first}~{last}" for first, last in groups) + "쪽"


_NAMED_NUMBER = re.compile(r"\W*[^|:：]{1,40}?\s*[:：]\s*(?=[^|:：]*\d)[^|:：]{1,40}")


def _is_value_list(step):
    """이름과 수치만 늘어놓은 단계인가: "시공 기준 / 버팀대 간격: 900 mm / 슬럼프: 150 mm"

    번호나 작업 이름이 있거나 공구, 토크, 방향을 적은 것은 작업이다. 주의사항("경고: 잔류 전압 400 V")과,
    앞뒤 원문을 읽지 못했다고 표시한 단계는 빼면 그 글과 표시를 잃으므로 그대로 둔다.
    """
    if step["caution"] or {AFTER_UNREAD, BEFORE_UNREAD} & set(step["issues"]):
        return False
    rows = step["quote"].splitlines()
    name = heading_text(rows[0])
    if name and (_mark(rows[0])[1] or WORK_NAME.search(name) or ACTION_NOUN.search(name)):
        return False
    values = rows[1:] if name else rows
    return bool(values) and all(_NAMED_NUMBER.fullmatch(row) and not _mark(row)[1] and not SENTENCE.search(row)
                                and (read_label(row) or ("",))[0] not in ("토크", "방향", "공구") for row in values)


def analyze_sections(sections, client, pdf=None):
    """Build reviewable steps from extracted PDF sections without opening a database.

    pdf: 원본 파일의 바이트. 따로 넘어온 표의 자리를 보아, 표 위의 번호 제목이 단계가 되지 않게 한다. 없으면 그 제목은 단계로 남는다.
    """
    from ai.llm.pdf_grid import folded, spread, unsure
    stored, unclear = {section["locator"]: section["text"].splitlines() for section in sections if section.get("grid")}, unsure(sections)
    sections = [spread(section) for section in sections]
    if pdf:
        over = rows_over_tables(pdf, sections)
        sections = [{**section, "over_tables": over.get(section["locator"], {})} for section in sections]
    outline, warnings, owners, unread, quoted = [], [], {}, [], []
    numbers, text_pages, reader = _Numbers(), set(), _StepReader(client)
    contents, carried = contents_rows(sections), carried_tables(sections)
    for section in sections:
        locator = section["locator"]
        image_section = locator.endswith(IMAGE_LOCATOR_SUFFIX)
        page = locator.split("쪽", 1)[0]
        text_numbers = copy.deepcopy(numbers)
        steps, notes, lost = _section_steps(section, reader, numbers, contents.get(locator, ()), carried[locator])
        warnings += notes
        if lost:
            unread.append((locator, lost))
            if not image_section:
                text_pages.add(page)
        for rows, step in steps:
            if image_section:
                step["issues"].append(IMAGE_REVIEW_ISSUE)
                step["holds"] = {IMAGE_REVIEW_ISSUE: '이미지 판독 결과는 원본 확인이 필요합니다.'}
            else:
                text_pages.add(page)
            outline.append(step)
            owners.update({(locator, row): step for row in rows})
            if locator in stored:
                quoted.append((step, [stored[locator][row - 1] for row in rows]))
        # 그림 설명은 본문 번호에 영향을 주지 않는다. 스캔만 있는 쪽은 앞쪽의 번호를 잇는다.
        if image_section and page in text_pages:
            numbers = text_numbers
    # 모델이 하나도 읽지 못했으면 규칙으로 찾은 주의사항만 남는다. 공정표는 모델 없이 읽은 온전한 단계이므로 남긴다.
    if reader.error and (not outline or not (reader.read or any(
            block.cells for section in sections for block in read_layout(section).blocks) or any(
            table.steps for section in sections for table in read_layout(section).tables))):
        raise reader.error
    if numbers.lost and BEFORE_UNREAD not in outline[-1]["issues"]:
        outline[-1]["issues"].append(BEFORE_UNREAD)  # 문서의 끝부분을 읽지 못했다.
    warnings = _unread_notes(unread) + warnings
    lists = [step for step in outline if _is_value_list(step)]
    if len(lists) * 2 < len(outline):  # 값만 적은 단계가 대부분인 문서는 작업을 그렇게 적은 것이다.
        for step in lists:
            rows = sorted(row for (_, row), owner in owners.items() if owner is step)
            warnings.append(f"{step['locator']} {rows[0]}{f'~{rows[-1]}' if len(rows) > 1 else ''}행: {UNLINKED}")
        gone = set(map(id, lists))
        outline = [step for step in outline if id(step) not in gone]
        owners = {place: step for place, step in owners.items() if id(step) not in gone}
    warnings = _without_titles(sections, owners, warnings, pdf)
    if outline:
        try:
            warnings.extend(review_pdf(sections, owners, client))
        except LocalModelError:
            raise
        except Exception:  # 오래 걸려 읽은 단계까지 잃지 않게 한다.
            logging.exception("값 비교가 뜻밖의 오류로 멈췄습니다.")
            warnings.append(REVIEW_UNFINISHED)
    for step, rows in quoted:
        step["quote"] = folded(rows)
    table_notes = [section["table_note"] for section in sections if section.get("table_note")]
    return outline, table_notes + unclear + warnings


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
    places, carried = {section["locator"]: section for section in sections}, carried_tables(sections)
    citations, omitted, start = [], [], 0
    try:
        while start is not None:
            result = answer_pdf_question_pages(sections, question, _CheckedClient(client), start,
                                               outline=manual.outline)
            for source in result["citations"]:
                place = source["locator"].rsplit(" ", 1)[0]
                parts = parts_of(places[place], source["quote"], carried=carried[place])
                citations.append({**describe_citation(source), "title": parts.title, "detail": parts.detail, "caution": parts.caution})
            omitted, start = result["omitted"], result["next_batch"]
    except LocalModelError as exc:
        raise _model_error(exc) from None
    return ManualAnswer("answered" if citations else "no_evidence",
                        "\n".join(citation["quote"] for citation in citations),
                        sorted({citation["page"] for citation in citations}), citations, omitted)
