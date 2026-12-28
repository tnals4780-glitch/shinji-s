"""한 번의 PDF 분석에만 쓰는 원문 검색과 누락·불일치 검수."""
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from unicodedata import normalize

from pydantic import BaseModel, Field

from ai.llm.local import LocalModelError
from ai.llm.pdf_parts import (
    EMPTY_MEASURE, MEASURED, SKIP, TORQUE_UNIT, heading_name, is_blank, is_caution, is_header, read_layout,
)
from ai.llm.pdf_retrieval import (
    NUMBERED_STEP, TITLE_NUMBER, UNIT_ONLY, _check_context, _query_terms, _readable_row,
)

REVIEW_PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "pdf_review.md"
LABEL = re.compile(r"^([^:：|]{1,18})[:：]\s*(.*)$")
NUMBER = r"[-+]?\d+(?:[.,]\d+)?"
INLINE = re.compile(
    rf"(?<![a-z0-9.,])(?:(?P<torque>{NUMBER}\s*{TORQUE_UNIT})|(?P<length>{NUMBER}\s*(?:mm|cm))"
    rf"|(?P<spec>M\d+(?:[.]\d+)?(?:[x×]\d+(?:[.]\d+)?)?)"
    rf"|(?P<bare>{NUMBER})(?=\s*(?:으?로\s*조인|으?로\s*체결)))(?![a-z0-9])", re.I)
INLINE_FIELD = re.compile(
    r"(?<![A-Za-z가-힣])(?P<label>규격|토크|공구|품번|부품\s*번호|길이|교체\s*주기|주기|수량)"
    r"\s*[:：]\s*(?P<value>[_＿□]+|\(\s*\)|미기재|미입력|미정|TBD)?(?=\s*(?:[,;)|]|$))", re.I)
ITEMIZED = {"규격", "수량", "단위", "부품번호"}  # 공정표에서 자재마다 따로 적는 칸


def _normalized(value):
    # 소수점과 부호는 유지한다. 숫자 뒤의 0과 토크 단위의 표기 차이만 무시한다.
    text = re.sub(r"\s+", "", normalize("NFKC", value))
    text = re.sub(r"(?<=\d)\.\d+", lambda m: m[0].rstrip("0").rstrip("."), text)
    return re.sub(r"(?<=\d)n[·⋅.*/-]?m$", "Nm", text, flags=re.I)


@dataclass
class Evidence:
    field: str
    value: str
    at: str
    text: str
    step: dict | None
    missing: str = ""
    unit: str = ""
    kind: str = "내용"  # 제목·주의사항·내용. 제목과 주의사항은 고칠 수 없다.

    def record(self):
        return {"at": self.at, "kind": self.kind, "text": self.text, "value": self.value, "missing": self.missing}

    def citation(self):
        unit = f" (단위 {self.unit})" if self.unit else ""
        return f"{self.at} 「{self.value}」{unit}" + (f" ({self.kind})" if self.kind != "내용" else "")


def _explicit(label, value, unit=""):
    field = heading_name(label)
    value = value.strip()
    if not field or "".join(value.split()).casefold() in SKIP:
        return
    heading_unit = re.search(r"[(（\[]([^()（）\[\]]+)[)）\]]", label)
    if heading_unit and field in MEASURED:
        unit = heading_unit[1]
    if is_blank(value):
        yield field, value, field, ""
    elif field in MEASURED and re.fullmatch(NUMBER, value):
        yield field, value, "" if unit else field + " 단위", unit
    else:
        yield field, value, "", ""


def _inline(text):
    # 'M8과 M10', '10~15 mm' 같은 나열이나 범위를 한 쪽의 단일 기준으로 쓰지 않는다.
    grouped = defaultdict(list)
    for match in INLINE_FIELD.finditer(text):
        field = heading_name(match["label"])
        yield field, match["value"] or "", field, ""
    for match in EMPTY_MEASURE.finditer(text):
        field = "토크" if re.fullmatch(TORQUE_UNIT, match[2], re.I) else "길이"
        yield field, match[0], field, ""
    for match in INLINE.finditer(text):
        if re.search(r"[\d.]\s*[~∼±–-]\s*$", text[:match.start()]):
            continue
        field = {"spec": "규격", "length": "길이", "torque": "토크", "bare": "토크"}[match.lastgroup]
        missing = "토크 단위" if match.lastgroup == "bare" else ""
        grouped[field].append((field, match[0], missing, ""))
    for matches in grouped.values():
        if len(matches) == 1:
            yield matches[0]


def _kind(step, line, value):
    """값이 고칠 수 없는 제목이나 주의사항에만 적혀 있는가."""
    if step is None:
        return "주의사항" if is_caution(line) else "내용"
    written = "".join((value or line).split())
    return next((kind for kind, key in (("내용", "detail"), ("주의사항", "caution"), ("제목", "title"))
                 if written in "".join(step[key].split())), "내용")


def _form_evidence(block, locator, step):
    """공정표의 칸. 공정명과 품명을 함께 적어 같은 공정의 같은 부품끼리만 비교하게 한다."""
    names = dict.fromkeys(value for _, label, value in block.cells if "".join(label.split()) in ("품명", "부품", "부품명"))
    scope = f"공정명: {block.parts.title}\n" + (f"품명: {', '.join(names)}\n" if names else "")
    found = defaultdict(list)
    for number, label, value in block.cells:
        if heading_name(label):
            found[label].append((number, value))
    for label, cells in found.items():
        if heading_name(label) in ITEMIZED and len(cells) > 1:
            continue
        value = " | ".join(value for _, value in cells)
        for field, value, missing, unit in _explicit(label, value):
            yield Evidence(field, value, f"{locator} {cells[0][0]}행", f"{scope}{label}: {value}", step, missing, unit)


def _observations(section, owners):
    locator = section["locator"]
    merged = {tuple(cell) for cell in section.get("merged_cells", [])}
    lines = section["text"].splitlines()
    headers, forms = [], set()
    for block in read_layout(section).blocks:
        if block.cells:
            forms.update(block.rows)
            yield from _form_evidence(block, locator, owners.get((locator, block.first)))
    for number, line in enumerate(lines, 1):
        if number in forms or not _readable_row(line):
            continue
        step = owners.get((locator, number))
        at = f"{locator} {number}행"
        context = step["quote"] if step else line
        if "|" in line:
            cells = [cell.strip() for cell in line.split("|")]
            if is_header(line):
                headers = cells
                continue
            if len(cells) == len(headers):
                unit = next((v for h, v in zip(headers, cells) if heading_name(h) == "단위"), "")
                for column, (label, cell) in enumerate(zip(headers, cells), 1):
                    if (number, column) in merged:
                        continue
                    for field, value, missing, suffix in _explicit(label, cell, unit):
                        yield Evidence(field, value, at, " | ".join(headers) + "\n" + line, step, missing, suffix,
                                       _kind(step, line, value))
                continue
        label = LABEL.match(line.strip())
        if label and heading_name(label[1]):
            value = label[2]
            if number < len(lines) and step and owners.get((locator, number + 1)) is step:
                following = lines[number].strip()
                if not value and _readable_row(following) and not (LABEL.match(following) or NUMBERED_STEP.match(following)):
                    value = following
                    at = f"{locator} {number + 1}행"
                elif re.fullmatch(NUMBER, value) and UNIT_ONLY.fullmatch(following):
                    value += " " + following
            fields = _explicit(label[1], value)
        else:
            fields = _inline(line)
        for field, value, missing, unit in fields:
            yield Evidence(field, value, at, context, step, missing, unit, _kind(step, line, value))


class ReviewSelection(BaseModel, extra="forbid"):
    conflicts: list[int] = Field(max_length=6)
    references: list[int] = Field(max_length=6)


QUALIFIERS = [
    re.compile(r"(전면|후면|측면|정면|뒷면)"),
    re.compile(r"(좌측|우측|왼쪽|오른쪽)"),
    re.compile(r"(상부|하부|상단|하단)"),
    re.compile(r"([A-Za-z0-9]+)\s*호기"),
    re.compile(r"^(?:적용\s*)?조건\s*[:：]\s*(.+)$", re.M),
    re.compile(r"^공정명\s*[:：]\s*(.+)$", re.M),
    re.compile(r"^(?:품명|부품명?)\s*[:：]\s*(.+)$", re.M),
]


def _scope(entry):
    qualifiers = [set(pattern.findall(entry.text)) for pattern in QUALIFIERS]
    if entry.field == "방향":
        qualifiers = qualifiers[3:]
    if entry.field != "규격":
        qualifiers.append(set(re.findall(r"(?<![A-Za-z0-9])M\d+(?![A-Za-z0-9])", entry.text)))
    return qualifiers


def _pairs(entries):
    """같은 항목의 원문을 역색인하고 작업 대상과 조건의 희소 낱말이 겹치는 순으로 검색한다."""
    index = defaultdict(list)
    queries, scopes, values = [], [], []
    for i, entry in enumerate(entries):
        plain = TITLE_NUMBER.sub("", entry.text)
        if entry.value:
            plain = plain.replace(entry.value, " ")
        terms = {term for term in _query_terms(plain) if len(term) > 1 and not heading_name(term)
                 and not term[0].isdigit() and term not in {"작업명", "작업내용", "번호", "순번", "체결", "조인다", "체결한다"}}
        queries.append(terms)
        scopes.append(_scope(entry))
        values.append(_normalized(entry.value + entry.unit))
        for term in terms:
            index[entry.field, term].append(i)
    seen = set()
    for i, entry in enumerate(entries):
        scores = defaultdict(float)
        for term in sorted(queries[i]):
            hits = index[entry.field, term]
            weight = math.log(1 + len(entries) / len(hits))
            for j in hits:
                other = entries[j]
                if i == j or other.missing or (j, i) in seen:
                    continue
                if not entry.missing and values[i] == values[j]:
                    continue
                scores[j] += weight
        count = 0
        for j in sorted(scores, key=scores.get, reverse=True):
            if any(a and b and a.isdisjoint(b) for a, b in zip(scopes[i], scopes[j])):
                continue
            seen.add((i, j))
            yield entry, entries[j]
            count += 1
            if count == 3:
                break


def _batches(pairs):
    batch, size = [], 0
    for left, right in pairs:
        length = len(left.text) + len(right.text)
        if batch and (len(batch) == 6 or size + length > 2000):
            yield batch
            batch, size = [], 0
        batch.append((left, right))
        size += length
    if batch:
        yield batch


def _report(step, message, warnings):
    target = step["issues"] if step is not None and len(step["issues"]) < 50 else warnings
    if message not in target:
        target.append(message)


def review_pdf(sections, owners, client):
    """원문에서 뽑은 두 근거의 관계만 모델에 묻고, 값·위치·검수 문구는 서버에서 만든다."""
    entries = [entry for section in sections for entry in _observations(section, owners)]
    warnings, references = [], defaultdict(dict)
    for batch in _batches(_pairs(entries)):
        pairs = [{"id": i, "field": a.field, "left": a.record(), "right": b.record()}
                 for i, (a, b) in enumerate(batch, 1)]
        try:
            result = client.run(REVIEW_PROMPT, {"pairs": pairs}, ReviewSelection)
            _check_context(client)
        except LocalModelError:
            warnings.append(f"{batch[0][0].at}부터 관련 원문 비교를 완료하지 못했습니다.")
            continue
        for i, (left, right) in enumerate(batch, 1):
            if left.missing:
                if i in result.references:
                    candidates = references[left.at, left.field]
                    candidates.setdefault(_normalized(right.value + right.unit), right)
            elif i in result.conflicts:
                message = f"AI 검수: 값이 다름 · {left.field} · {left.citation()} ↔ {right.citation()}"
                # 고칠 수 있는 내용 쪽 단계에 알린다.
                editable = next((entry.step for entry in (left, right) if entry.step and entry.kind == "내용"), None)
                _report(editable or left.step or right.step, message, warnings)
    for entry in entries:
        if entry.missing:
            message = f"AI 검수: 값이 없음 · {entry.missing} · {entry.at}"
            if entry.value:
                message += f" 「{entry.value}」"
            for related in references[entry.at, entry.field].values():
                message += f" · 참고 {related.citation()}"
            _report(entry.step, message, warnings)
    return warnings
