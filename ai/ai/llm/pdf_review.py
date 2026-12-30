"""한 번의 PDF 분석에만 쓰는 원문 검색과 누락·불일치 검수."""
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import cached_property
from itertools import groupby
from pathlib import Path
from typing import Literal
from unicodedata import normalize

from pydantic import BaseModel, Field

from ai.llm.local import LocalModelError
from ai.llm.pdf_labels import MEASURES, WORK_NAME
from ai.llm.pdf_parts import (
    EMPTY_MEASURE, MEASURED, SENTENCE, SKIP, TOOL_NAME, TORQUE_UNIT, heading_name, heading_text, is_blank, is_caution, is_header, marker,
    read_label, read_layout,
)
from ai.llm.pdf_retrieval import (
    ACTION_NOUN, NUMBERED_STEP, TITLE_NUMBER, UNIT_ONLY, _check_context, _query_terms, _readable_row, tells_doing, tells_work,
)

REVIEW_PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "pdf_review.md"
SAME_PART_PROMPT = REVIEW_PROMPT.with_name("pdf_same_part.md")
SAME_VALUE_PROMPT = REVIEW_PROMPT.with_name("pdf_same_value.md")
CONTEXT_PROMPT = REVIEW_PROMPT.with_name("pdf_context_review.md")
MACHINE_PROMPT = REVIEW_PROMPT.with_name("pdf_machine_titles.md")
LABEL = re.compile(r"^([^:：|]{1,18})[:：]\s*(.*)$")
NUMBER = r"[-+]?\d+(?:[.,]\d+)?"
INLINE = re.compile(
    rf"(?<![a-z0-9.,])(?:(?P<torque>{NUMBER}\s*{TORQUE_UNIT})|(?P<length>{NUMBER}\s*(?:mm|cm)(?!\s*/))"
    rf"|(?P<spec>(?<!모터)(?<!모터\s)(?<!전동기)(?<!전동기\s)M\d+(?:[.]\d+)?(?:[x×]\d+(?:[.]\d+)?)?(?!\s*(?:모터|전동기)))"
    rf"|(?P<bare>{NUMBER})(?=\s*(?:으?로\s*조인|으?로\s*체결)))(?![a-z0-9])", re.I)
INLINE_FIELD = re.compile(
    r"(?<![A-Za-z가-힣])(?P<label>규격|토크|공구|품번|부품\s*번호|길이|교체\s*주기|주기|수량)"
    r"\s*[:：]\s*(?P<value>[_＿□]+|\(\s*\)|미기재|미입력|미정|TBD)?(?=\s*(?:[,;)|]|$))", re.I)
ITEMIZED = {"규격", "수량", "단위", "부품번호"}  # 공정표에서 자재마다 따로 적는 칸
PART_COLUMNS = ("품명", "부품", "부품명")
BOLT = re.compile(r"볼트|나사|스크[류루]|(?<!서)비스|bolt|screw", re.I)
FASTENER = re.compile(rf"체결|{BOLT.pattern}|너트|와셔|nut|washer", re.I)
# M10, M10X30, M 10. "3 m 10개"의 m은 길이의 단위다
SCREW_SIZE = re.compile(r"(?<![A-Za-z0-9])(?:M-?|(?<!\d\s)M\s+)(\d+(?:\.\d+)?)(?=(?:LH|RH)?(?:\s*[x×*]\s*\d|(?![A-Za-z0-9])))", re.I)
NOT_FASTENED = re.compile(r"작\s*업|비고|note|특이|주의|안전", re.I)  # 체결 자재가 아니라 하는 일이나 알릴 말을 적는 칸


def _normalized(value):
    # 소수점과 부호는 유지한다. 숫자 뒤의 0과 토크 단위의 표기 차이만 무시한다.
    text = re.sub(r"\s+", "", normalize("NFKC", value))
    text = re.sub(r"(?<=\d)\.\d+", lambda m: m[0].rstrip("0").rstrip("."), text)
    text = re.sub(r"(?<=\d)[x×*](?=\d)", "×", text, flags=re.I)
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
    work: str = ""  # 이 값이 딸린 작업 한 문장
    chapter: str = ""  # 이 값이 적힌 장의 제목
    label: str = ""  # 적힌 값의 이름: "가압 유지 시간"
    sequence: str = ""
    reference: bool = False
    column: tuple = ()
    machines: frozenset = frozenset()  # 이 값이 딸린 기계의 이름
    screws: frozenset = frozenset()  # 공정표의 토크: 그 공정의 체결 자재에 적힌 나사 크기

    @cached_property
    def written(self):
        """견줄 때 쓰는 값의 모양"""
        return _normalized(self.value + self.unit)

    @cached_property
    def limits(self):
        return _allowed(self)

    @cached_property
    def sentence(self):
        """값이 적힌 문장이나 표의 행"""
        if "|" in self.text:
            return self.text.rpartition("\n")[2]
        return next((part for line in self.text.splitlines() for part in SENTENCES.split(_plain(line)) if self.value in part), _plain(self.work))

    @cached_property
    def after(self):
        """값 바로 뒤의 글"""
        return self.sentence.partition(self.value)[2]

    @cached_property
    def subject(self):
        """값을 뺀 문장이나 이름표. 표이면 그 값의 열 제목과 같은 행의 이름 칸이다."""
        parts = [self.sentence]
        if "|" in self.sentence:
            parts = [self.label, *(cell for cell in self.sentence.split("|") if self.value not in cell and _is_name_cell(cell))]
        return " | ".join(re.sub(rf"(?:{_MEASURED_VALUE.pattern})[가-힣]*", " ", part).strip() for part in parts)

    @cached_property
    def told(self):
        """값을 맞추라고 시키는 문장인가. 표와 이름표, 확인하는 문장은 아니다."""
        if "|" in self.text or _is_named_value(_plain(self.sentence)) or _CHECKS.search(self.sentence):
            return False
        return bool(tells_doing(self.sentence) or ACTION_NOUN.search(self.sentence.rstrip(" .。")))

    @cached_property
    def scope(self):
        return _scope(self)

    def record(self):
        return {"at": self.at, "kind": self.kind, "work": self.work, "text": self.text, "value": self.value, "missing": self.missing}

    def citation(self):
        unit = f" (단위 {self.unit})" if self.unit else ""
        return f"{self.at} 「{self.value}」{unit}" + (f" ({self.kind})" if self.kind != "내용" else "")


# ---- 앞말이 붙은 값의 이름 ----
MORE_MEASURES = {"외경", "내경", "편차", "처짐", "용량", "주입량", "유량"}
_JOINED = "|".join(name for name in {*MEASURES, *MORE_MEASURES} if len(name) > 1)
JOINED_MEASURE = re.compile(rf"(?<=[가-힣]{{2}})({_JOINED})(?=\s*(?:상한|하한|한계)?\s*$)")  # "건조시간"
LIMITS = {"상한": "최대", "하한": "최소", "한계": "최대"}
# 어느 값에나 붙어 값을 가르지 않는 앞말
PLAIN_MODIFIERS = {"최대", "최소", "허용", "설정", "기준", "표준", "권장", "정격", "적정", "규정", "정기", "체결", "조임", "목표"}


def _measure(label):
    """값의 이름이 가리키는 항목과 앞에 붙은 말. "가압 유지 시간"은 시간과 [가압, 유지], "가열 온도 상한"은 온도와 [가열, 최대]다."""
    words = JOINED_MEASURE.sub(r" \1", re.split(r"[(（\[]", label)[0]).split()
    after = [LIMITS[word] for word in words[-1:] if word in LIMITS]
    words = words[:len(words) - len(after)]
    for start in range(len(words)):
        name = "".join(words[start:])
        field = name if name in MORE_MEASURES else heading_name(name)
        if field in MEASURED or field in MORE_MEASURES or field.endswith("주기"):
            return field, words[:start] + after
    return "", after


def _is_value_header(line, below):
    """값의 이름을 적은 머리글인가. 바로 아래 칸에 숫자가 있어야 한다: "장치 | 가압 유지 시간" 아래의 "클램프 | 45초"."""
    names, cells = ([cell.strip() for cell in row.split("|")] for row in (line, below))
    return len(names) == len(cells) and not any(re.search(r"\d", re.split(r"[(（\[]", name)[0]) for name in names) and any(
        _measure(name)[0] and re.search(r"\d", cell) for name, cell in zip(names, cells))


def _explicit(label, value, unit="", *, field=""):
    field = field or heading_name(label)
    if not field and re.search(r"\d", value) and (measure := _measure(label)[0]):  # 앞말이 붙은 이름은 적힌 값만 견준다. 빈칸은 알리지 않는다.
        yield from (found for found in _explicit(label, value, unit, field=measure) if not found[2])
        return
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


# "최종 체결 토크 28 N·m", "정기 교환 주기: 운전 500시간". 콜론이 없으면 숫자와 단위로 끝나야 한다.
MEASURED_LINE = re.compile(
    rf"((?:[1-9]차\s*)?[가-힣A-Za-z][가-힣A-Za-z ]{{1,23}}?)\s*(?:[:：]\s*(?=\D{{0,8}}\d)"
    rf"|(?={NUMBER}[^가-힣|]{{0,14}}(?:이상|이하|이내|미만|초|분|시간|일|개월|년|회)?$))(\S.*)")


def _label(text):
    # 콜론 이름표는 기존의 빈칸과 단위 표기도 그대로 읽는다.
    match = LABEL.match(text.strip())
    if match and (field := heading_name(match[1])):
        return field, match[1], match[2]
    if found := read_label(text):
        return found
    match = MEASURED_LINE.fullmatch(text.strip())
    return (field, match[1], match[2]) if match and (field := _measure(match[1])[0]) else None


def _plain(line):
    """작업 번호를 뗀 글. "1.1 커버 볼트"에서 "1."만 떼면 "1 커버 볼트"가 된다."""
    return TITLE_NUMBER.sub("", re.sub(r"^\s*\d{1,3}(?:[.-]\d{1,3}){1,3}[.)]?\s+", "", line)).strip()


def _work(step, line="", nearby=()):
    """문장 안의 값에는 그 문장, 이름표의 값에는 가까운 작업 문장을 붙인다."""
    line = _plain(line)
    title = step["title"] if step else ""
    if line and (not title or _target(line)):
        return line
    for row in nearby:
        row = _plain(row)
        if row and "|" not in row and not is_caution(row) and not _label(row) and (
                FASTENS.search(row) or LOOSENS.search(row) or OBJECT.search(row)):
            return row
    return title or line


def _screw_sizes(cells):
    """공정표의 체결 자재에 적힌 나사 크기. "볼트 | M8"처럼 크기가 이름 옆 칸에 있어도 읽고, M 8과 M8.0은 M8로 본다. 공구, 비고, 작업 문장에 적힌 크기는 뺀다."""
    names, bolts, sizes = {}, set(), defaultdict(set)  # 행마다의 품명, 볼트가 적힌 행, 행마다의 크기
    for number, label, value in cells:
        if heading_name(label) in ("공구", "토크") or NOT_FASTENED.search(label) or SENTENCE.search(value):
            continue
        if "".join(label.split()) in PART_COLUMNS:
            names[number] = value
        written = f"{label} {names.get(number, '')} {value}"
        if BOLT.search(written):
            bolts.add(number)
        if FASTENER.search(written) and (found := SCREW_SIZE.findall(normalize("NFKC", value))):
            sizes[number].update(f"M{float(size):g}" for size in found)
    # 볼트의 크기를 읽지 못했으면 와셔의 크기만 보고 다른 볼트라고 하지 않는다.
    return frozenset().union(*sizes.values()) if not bolts or bolts & sizes.keys() else frozenset()


def _form_evidence(block, locator, step):
    """공정표의 칸. 공정명과 품명을 함께 적어 같은 공정의 같은 부품끼리만 비교하게 한다."""
    names = dict.fromkeys(value for _, label, value in block.cells if "".join(label.split()) in PART_COLUMNS)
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
            yield Evidence(field, value, f"{locator} {cells[0][0]}행", f"{scope}{label}: {value}", step, missing, unit,
                           work=" ".join([block.parts.title, *names]), label=label,
                           screws=_screw_sizes(block.cells) if field == "토크" else frozenset())


def _owned_rows(lines, numbers, owners, locator, step):
    for number in numbers:
        if owners.get((locator, number)) is not step:
            break
        yield lines[number - 1]


def _observations(section, owners):
    locator = section["locator"]
    merged = {tuple(cell) for cell in section.get("merged_cells", [])}
    lines = section["text"].splitlines()
    headers, forms, loose = [], set(), False
    for block in read_layout(section).blocks:
        if block.cells:
            forms.update(block.rows)
            yield from _form_evidence(block, locator, owners.get((locator, block.first)))
    # 열 이름을 몰라 칸의 글로 읽은 작업표도 알 수 있는 열은 비교한다.
    tables = {row: table for table in read_layout(section).tables for rows in table.steps for row in rows}
    for number, line in enumerate(lines, 1):
        if number in forms or not _readable_row(line):
            continue
        step = owners.get((locator, number))
        at = f"{locator} {number}행"
        context = step["quote"] if step else line
        if "|" in line:
            cells = [cell.strip() for cell in line.split("|")]
            if number in tables:
                headers, cells = list(tables[number].names), tables[number].aligned(line) or []
                if not cells or not any(headers):
                    continue
            elif is_header(line):
                headers, loose = cells, False
                continue
            elif number < len(lines) and not (number > 1 and "|" in lines[number - 2]) and _is_value_header(line, lines[number]):
                headers, loose = cells, True  # 이 표에서만 쓴다.
                continue
            if len(cells) == len(headers):
                unit = next((v for h, v in zip(headers, cells) if heading_name(h) == "단위"), "")
                work = _work(step) or " ".join([cell for name, cell in zip(headers, cells) if (heading_name(name) or _measure(name)[0]) in ("", "부품")
                                                and re.search(r"[가-힣]{2}|^[1-9]차$", cell)][:2])  # "커버 볼트 | 1차 | 20 N·m"
                for column, (label, cell) in enumerate(zip(headers, cells), 1):
                    if (number, column) in merged:
                        continue
                    for field, value, missing, suffix in _explicit(label, cell, unit):
                        yield Evidence(field, value, at, " | ".join(headers) + "\n" + line, step, missing, suffix,
                                       _kind(step, line, value), work, label=label)
                continue
        if loose:
            headers, loose = [], False
        label = _label(line)
        nearby = ()
        if label:
            field, written, value = label
            if step:
                previous = _owned_rows(lines, range(number - 1, 0, -1), owners, locator, step)
                following_rows = _owned_rows(lines, range(number + 1, len(lines) + 1), owners, locator, step)
                nearby = (*previous, *following_rows)
            if number < len(lines) and step and owners.get((locator, number + 1)) is step:
                following = lines[number].strip()
                if not value and _readable_row(following) and not (_label(following) or NUMBERED_STEP.match(following)):
                    value = following
                    at = f"{locator} {number + 1}행"
                elif re.fullmatch(NUMBER, value) and UNIT_ONLY.fullmatch(following):
                    value += " " + following
            fields = _explicit(written, value, field=field)
        else:
            fields = _inline(line)
        for field, value, missing, unit in fields:
            sentence = "" if label else next(
                (part for part in SENTENCES.split(line) if value and value in part), line)
            yield Evidence(field, value, at, context, step, missing, unit, _kind(step, line, value), _work(step, sentence, nearby),
                           label=label[1] if label else "")


# ---- 같은 작업인가 ----
SENTENCES = re.compile(r"(?<=[가-힣][.。])\s+")
FASTENS = re.compile(r"조이|조인|조여|조임|체결|밀어\s*넣|잠그|잠근|잠가|끼우|끼운|끼워|삽입|조립|장착|설치|부착|연결|덮(?!개)")
LOOSENS = re.compile(r"풀(?!러|리|림)|푼(?!넬)|풂|해체|분해|분리|떼|뗀|탈거|탈착|빼|뺀|뽑|제거|벗기|벗긴")
OBJECT = re.compile(r"(\S+)(?:을|를)(?=\s|$)")
CHECKED = re.compile(r"^(.*?\S)(?:이|가|은|는)\s+(?:\S+\s+){0,4}?\S*지(?:\s|$)")  # "커버 볼트가 잠겼는지 확인한다", "토크는 25 N·m를 넘지 않는다"
VALUE = re.compile(rf"(?<![A-Za-z0-9]){NUMBER}\s*(?:{TORQUE_UNIT}|mm|cm|°\s*C|[A-Za-z%]+)?(?:인지|으로|로|까지|를|을|만큼|이|가)?(?=\s|$)", re.I)
# 풀 때와 조일 때 다른 것이 당연한 항목. 규격이나 길이는 같은 물건이면 어느 때나 같아야 한다.
PER_ACTION = {"공구", "토크", "방향"}
SAME_WORDS = {"덮개": "커버", "뚜껑": "커버", "가스켓": "개스킷", "가스킷": "개스킷", "오링": "o링", "브라켓": "브래킷", "나사못": "나사",
              "전동기": "모터", "핸들": "손잡이", "스크루": "나사", "스크류": "나사", "축받이": "베어링", "마개": "플러그", "경첩": "힌지"}
RECORD_NUMBER = re.compile(r"(?:작업\s*)?기록\s*(?:제\s*)?\d+\s*번(?:의|에|을|과|와)?(?![가-힣])")
NOT_NAMES = re.compile(r"새|헌|기존|다시|모두|각각|전체|모든|양쪽|고정|체결|조임|풀림|상태|여부|사이|주의|경고|위험")


def _words(text):
    """검색할 낱말을 같은 말끼리 모은 것. "축받이"의 "이"는 조사가 아니다."""
    found = set()
    for word in _query_terms(re.sub(r"(?<=[가-힣])(?:에|에서)(?:는|도|만)(?![가-힣])", " ", text)):  # "겨울에는"
        whole = word + "이"
        found.add(SAME_WORDS.get(word) or SAME_WORDS.get(whole) or (whole if whole in SAME_WORDS.values() else word))
    return found


def _target(work):
    """작업 대상을 가리키는 낱말(적힌 순서). "커버 볼트 M10 8개를 조인다"와 "커버 볼트 체결"은 둘 다 [커버, 볼트]다.

    대상이 둘 이상이거나 찾지 못하면 비어 있다.
    """
    work = RECORD_NUMBER.sub(" ", work)
    work = re.sub(r"[(（\[][^()（）\[\]]*[)）\]]", " ", work)
    checked = CHECKED.match(work)
    work = VALUE.sub(" ", work)
    objects = OBJECT.findall(work)
    if checked:
        name = VALUE.sub(" ", checked[1])
    elif len(objects) > 1:
        return []
    elif objects:
        name = work[:OBJECT.search(work).end(1)]
    else:
        words = work.split()  # "커버 볼트 체결"의 마지막 낱말은 하는 일이고, 부품표의 "임펠러 너트"는 모두 이름이다.
        name = " ".join(words if heading_text(work) and not ACTION_NOUN.search(work.strip()) else words[:-1])
    return _name_words(name)


def _name_words(text):
    """글에 적힌 차례로 뽑은 이름말"""
    words = [_short_name(word, part) for part in re.sub(r"\S*\d\S*", " ", text).split() for word in sorted(_words(part))]
    return [word for word in words if not NOT_NAMES.fullmatch(word) and not heading_name(word)
            and (len(word) > 1 or word in "앞뒤위옆안밖좌우상하" or not _PLAIN_TERM.fullmatch(word))]


def _lacks(words, others):
    """others에 없는 낱말이 있는가. "전면덮개"와 "전면 덮개"처럼 붙여 쓴 것은 같은 말이다."""
    joined = "".join(others)
    return any(word not in joined and not any(other in word for other in others) for word in words)


def _different_work(one, other):
    """코드로 분명히 가를 수 있는 다른 작업인가. 조금이라도 같은 작업일 수 있으면 모델에 묻는다."""
    if one.field not in PER_ACTION:
        return False
    ways = [(bool(FASTENS.search(entry.work)), bool(LOOSENS.search(entry.work))) for entry in (one, other)]
    if sorted(ways) == [(False, True), (True, False)]:
        return True  # 푸는 일과 조이는 일
    if one.field == "공구" and one.work != other.work and not (_target(one.work) and _target(other.work)):
        return True  # 무엇에 쓰는지 하나로 정하지 못한 두 작업은 공구가 다른 것이 보통이다.
    # 공구는 달라도 모순이 아니다. 이름이 서로 다르고 물건의 종류(마지막 낱말)까지 다르면 다른 작업으로 본다: 커버 볼트와 단자함 커버
    return one.field == "공구" and _named_apart(one, other) and bool(
        _lacks(_target(one.work)[-1:], _target(other.work)[-1:]))


# 서로 다른 자리를 뜻하는 말
POSITION_PATTERNS = tuple(tuple(map(re.compile, axis)) for axis in (
    (r"전면|정면|앞면|앞쪽", r"후면|뒷면|뒤쪽", r"측면|옆면"),
    (r"좌측|왼쪽", r"우측|오른쪽"),
    (r"상부|상단|위쪽", r"하부|하단|아래쪽"),
    (r"안쪽|내측", r"바깥쪽|외측"),
    (r"흡입", r"토출"), (r"급수", r"배수"),
    (r"입력(?=\s*(?:축|측|단|쪽))", r"출력(?=\s*(?:축|측|단|쪽))"),
    (r"내륜", r"외륜"),
))


def _part_words(work):
    return _sided(_target(work))


def _sided(words):
    """자리를 뜻하는 말을 같은 모양으로 바꾼다: 앞쪽과 전면"""
    for index, axis in enumerate(POSITION_PATTERNS):
        for side, pattern in enumerate(axis):
            words = [pattern.sub(f"@{index}{side}", word) for word in words]
    return words


def _named_apart(one, other):
    """서로 상대에 없는 대상 이름이 있는가. "드레인 플러그"와 "주입구 플러그", "배유 플러그"와 "드레인 플러그"는 글자로 가를 수 없다."""
    mine, others = _part_words(one.work), _part_words(other.work)
    return bool(mine and others and _lacks(mine, others) and _lacks(others, mine))


# ---- 품번과 장 ----
# 설비와 부품을 가리키는 번호: 밸브 V1, 롤러(GR-15), 압착판 A, 1번 볼트. "30 A", "60 °C"는 단위이고 "2번 돌린다"는 횟수다.
TAG = re.compile(r"(?<![A-Za-z0-9-])(?:(?P<series>[A-Z]{1,3})-?(?P<number>\d{1,4})(?![A-Za-z0-9-]|\s*[x×*]\s*\d)"
                 r"|(?<!\d\s)(?<!°)(?<!°\s)(?P<letter>[A-Z])(?![A-Za-z0-9·⋅./-]))")
PART_NUMBER = re.compile(r"(?:품\s*번|부품\s*번호)\s*[:：]?\s*([A-Za-z0-9][A-Za-z0-9-]+)")


def _part_numbers(entry):
    """값이 딸린 부품의 품번. 표는 품번 열에서, 글은 "품번 B-12"에서 읽는다."""
    if entry.field == "부품번호":
        return set()  # 품번끼리 견줄 때는 다른 것이 곧 불일치다.
    names, _, row = entry.text.partition("\n")
    if "|" in names and "|" in row:
        return {cell.strip() for name, cell in zip(names.split("|"), row.split("|"))
                if heading_name(name) == "부품번호" and not is_blank(cell.strip())}
    return set(PART_NUMBER.findall(entry.text))


# 장의 때나 종류만 말하는 낱말. 이것뿐인 장("조립 뒤 확인", "부품 목록")은 기계를 가르지 않는다.
PLAIN_CHAPTER = re.compile(
    rf"(?:{WORK_NAME.pattern[:-1]}|제?\d+|제|장|절|차|일차|단계|재|미리|최종|일상|정기|월간|연간|매일|매주|시운전|마감|마무리|완료|준비물"
    r"|순서|방법|절차|요령|기준|사항|내용|개요|일반|기본|표준|조건|입력|사양|명판|지침|이력|주의|안전|부품|자재|공구|목록|규격|토크|부위"
    r"|표|전|후|뒤|앞|및|각|전체|본체|기타|부록|주요|세부|상세|필요|사용|항목|보수|정비)+")


def _other_machines(one, other):
    """서로 다른 기계의 값인가: 사출기 장의 문장과 표의 "건조기" 행. 한쪽 이름이 다른 쪽에 다 있으면("포장기"와 "포장기 이송부") 아니다."""
    return bool(one.machines - other.machines and other.machines - one.machines)


def _chapters(sections, owners):
    """{행의 위치: (그 행이 딸린 장의 제목, 그 가운데 표와 이름표가 딸린 제목)}. 쪽마다 되풀이되는 머리글은 장이 아니다.

    번호 없는 제목("토크표") 아래의 표는 그 위의 번호 있는 장("3. 분쇄기")의 것이 아니고, 번호 없는 장의 작업들 뒤에 온 표는 문서 전체의 표일 수 있다.
    """
    rows = [(section["locator"], number, line.strip())
            for section in sections for number, line in enumerate(section["text"].splitlines(), 1)]
    repeated = Counter(line for _, line in {(at, line) for at, _, line in rows})
    found, path, firsts, loose = {}, [], {}, ""
    for at, number, line in rows:
        style, order, body = marker(line)
        name = "" if "|" in line or repeated[line] > 1 else heading_text(body)
        step = owners.get((at, number))
        loose = "" if order else name or loose
        if order or name and step is None:
            styles = [kept for kept, _ in path]
            path = [*(path[:styles.index(style)] if style in styles else path), *([(style, name)] if name else [])]
        names, numbered = [name for _, name in path], [name for style, name in path if style]
        if step is not None and line:  # 제목 줄이 단계에 들어갔으면 단계의 첫 줄이 제목이다.
            first = firsts.setdefault(id(step), "" if "|" in line or tells_work(line) else body)
            names = names or [first] * bool(first)
        found[f"{at} {number}행"] = " > ".join(names), loose or " > ".join(numbered if "|" in line else names)
    return found


class MachineTitles(BaseModel, extra="forbid"):
    machines: list[int] = Field(max_length=20)


def _name_machines(entries, chapters, client):
    """장 제목 가운데 기계의 이름이 든 것을 모델에 한 번 묻고, 값마다 그 글과 장에 나온 기계의 이름을 적는다.

    표의 첫 칸에 적힌 품목이 든 제목은 묻기 전에 그 품목의 장으로 본다. 묻지 못하면 기계 제목이 없는 것으로 본다.
    """
    names = {title: frozenset(word for word in _words(title) if not PLAIN_CHAPTER.fullmatch(word))
             for paths in chapters.values() for path in paths for title in path.split(" > ")}
    titles = [title for title, words in names.items() if words and not _MEASURED_VALUE.search(title)]
    # 표 값의 글에는 머리줄도 있으므로 마지막 줄의 첫 칸을 읽는다. "온도"처럼 값의 종류를 말할 뿐인 이름은 품목이 아니다.
    firsts = dict.fromkeys(frozenset(_words(entry.text.rpartition("\n")[2].partition("|")[0])) for entry in entries if "|" in entry.text)
    goods = [words for words in firsts if not all(map(_is_item, words))]
    machines = {title: frozenset().union(*found) for title in titles if (found := [words for words in goods if words <= names[title]])}
    # "원두 볶기 기준" 아래에서 원두를 담기도 하는 문서처럼, 다른 장도 품목을 말하면 문서의 제목은 한 품목의 장이 아니다.
    # 품목의 이름뿐이고 다른 품목의 장이 딸리지 않은 "반죽기"는 문서의 제목이 아니라 첫 장이다.
    top = next(iter(chapters.values()), ("",))[0]
    others = {title for title, words in machines.items() if words != machines.get(top)}
    if top in machines and others and (names[top] - machines[top] or any(
            path.startswith(f"{top} > ") and others.intersection(path.split(" > ")) for paths in chapters.values() for path in paths)):
        del machines[top]
    for start in range(0, len(titles) if min(len(titles), len(entries)) > 1 else 0, 20):
        asked = dict(enumerate(titles[start:start + 20], 1))
        data = {"titles": [{"id": number, "title": title} for number, title in asked.items()]}
        try:
            found = client.run(MACHINE_PROMPT, data, MachineTitles)
        except LocalModelError:
            continue
        machines.update({asked[number]: names[asked[number]] for number in found.machines if number in asked})
    for entry in entries if machines else ():
        words = _words(f"{entry.label} {entry.sentence}")
        path = chapters[entry.at]["|" in entry.text or _is_named_value(_plain(entry.sentence))].split(" > ")
        entry.machines = frozenset().union(*(name for title, name in machines.items() if title in path or name <= words))


# ---- 같은 물건인지 묻기 ----
NAME_CHECKS = 60  # 문서 하나에서 이름과 때를 다시 묻는 횟수. 넘으면 묻지 않고 경고를 남긴다(한 번에 2초쯤).


class SamePart(BaseModel, extra="forbid"):
    """뜻을 먼저 적게 해야 모델이 이름의 차이를 가른다. 적은 뜻은 쓰지 않는다."""
    left_part: str = Field(max_length=80)
    right_part: str = Field(max_length=80)
    answer: Literal["same", "different"]


class SameValue(BaseModel, extra="forbid"):
    """칸의 차례가 중요하다. 두 글에서 낱말을 먼저 뽑고 나서 같은지 정한다."""
    left_object: str = Field(max_length=40)
    right_object: str = Field(max_length=40)
    object_same: bool
    left_item: str = Field(max_length=40)
    right_item: str = Field(max_length=40)
    item_same: bool
    left_when: str = Field(max_length=40)
    right_when: str = Field(max_length=40)
    when_same: bool


_PARTICLE = re.compile(r"(?<=[가-힣])(?:은|는|이|가|을|를|의|로|으로|까지|(?:에|에서)?(?:는|도|만)|에|에서)$")
# 어느 값에나 붙어 무엇의 값인지 가르지 않는 말
_COMMON = "확인|점검|측정|설정|기준|항목|조건|동안|다시|작업|경우|값"
_BOUNDS = "이상|이하|이내|미만|초과"
_PLAIN_NAME = re.compile(rf"(?:{_COMMON}|검사|없음|상태|시간|기간|시점|때|후|전|뒤|지시|하는|하고|할|한|된|인지|표|및|시)+|주기")
_PLAIN_TERM = re.compile(
    rf"(?:{_COMMON}|{_BOUNDS}|조정|조절|입력|지정|표준|규정|관리|유지|단계|사용|정도|구분|품명|내용|순번|번호)+(?:값|치|표)?|맞[추춘춰췄춤]\S*|인지|한다|\d\S*"
    r"|[로을를이가은는의도만인및와과후전뒤때약각수양량등것위중새그한두세네첫더간당씩총나다라마바사아자차카타파하개매회번호nm]")
_PLAIN_VERB = re.compile(
    r"(?:맞[추춘춰췄춤]|확인|점검|측정|검사|설정|조정|조절|입력|지정|유지|[잰재쟀]|[본봤]다|한다|했는지|한지|[된됐되]|둔다|둔|사용)\S*")


def _only_here(text, other):
    """text에만 있는 이름말. 어간이 같으면 같은 말로 본다: 추를·추가, 자른·절단"""
    def names(part):
        words = [word for word in re.findall(r"[가-힣]+|[A-Za-z]+\d*|\d+(?=호기|단|차|번)", part)
                 if not _PLAIN_NAME.fullmatch(word) and not _PLAIN_VERB.fullmatch(word)]
        return {_stem(_PARTICLE.sub("", word))[:5] for word in words if len(word) > 1 or not _PLAIN_TERM.fullmatch(word)}

    return names(text) - names(other)


def _noted(work):
    """이름 뒤 괄호에 함께 적은 다른 이름: "날개차 고정 너트(임펠러 너트)"."""
    return ["".join(_part_words(note)) for note in re.findall(r"[(（\[]([^()（）\[\]]+)[)）\]]", work)]


def _is_name_cell(cell):
    """표에서 이름이 적힌 칸인가. 값, 번호, "없음"은 이름이 아니다."""
    cell = cell.strip()
    return bool(re.search(r"[가-힣A-Za-z]", cell)) and not is_blank(cell) and cell != "없음" and not _MEASURED_VALUE.search(cell)


def _shown(entry):
    """값을 ○로 가린 글. 모델이 때나 항목으로 잘못 읽을 것은 보이지 않는다.

    표는 그 값의 열과 이름 칸만 보이고, 확인하는 문장은 "-는지"까지만 보인다: "틈이 ○인지 줄자로 잰다"의 줄자
    """
    names, _, row = entry.text.rpartition("\n")
    if "|" not in row:
        return re.sub(r"(○.*?[는은인한된른]지)\s.*", r"\1 확인한다.", entry.text.replace(entry.value, "○"))
    header, cells = ([cell.strip() for cell in line.split("|")] for line in (names, row))
    places = [index for index, cell in enumerate(cells) if entry.value in cell]
    if not places:
        return row.replace(entry.value, "○")  # 값이 여러 칸에 걸쳤다: "공구: 토크 렌치 | 소켓"
    place = entry.column[2] if entry.column and entry.column[2] in places else places[0]
    kept = [index for index, cell in enumerate(cells) if index == place or _is_name_cell(cell)]
    cells[place] = cells[place].replace(entry.value, "○")
    return "\n".join(" | ".join(line[index] for index in kept) for line in (header, cells) if len(line) == len(cells))


def _named(entry):
    """물건의 이름말. 장과 단계와 표의 제목은 이름이 아니다.

    문장은 값이 딸린 토막에서, 표는 그 행에서, 이름표는 이름표나 딸린 작업에서 뽑는다.
    """
    if "|" in entry.text:
        return [word for word in _target(entry.work) if word in _words(entry.text)]
    if not entry.label and entry.value in entry.sentence:
        start = entry.sentence.index(entry.value)
        return _name_words(_clause(entry.sentence, start, start + len(entry.value))[0])
    field, words = _measure(entry.label)
    named = [word for word in words if word not in PLAIN_MODIFIERS and not WORK_TURN.fullmatch(word) and not WORK_NAME.search(word)]
    return named if named and field in ("길이", "두께", "폭", "간격", "깊이", "토크") else _target(entry.work)


class _PartNames:
    """값이 다르다고 나온 쌍 가운데 대상 이름이 다른 것만 같은 물건인지 한 번 더 묻는다. 같은 이름은 다시 묻지 않는다."""

    def __init__(self, client, records):
        self.client, self.records, self.known = client, records, {}  # records: 표의 열 제목까지 읽은 기록

    def differ(self, one, other):
        numbers = _part_numbers(one), _part_numbers(other)
        if len(numbers[0]) == 1 and numbers[0] == numbers[1] or any(
                re.search(rf"(?<![A-Za-z0-9-]){re.escape(number)}(?![A-Za-z0-9-])", entry.work)
                for found, entry in ((numbers[0], other), (numbers[1], one)) for number in found if re.search(r"[A-Za-z]|\d{4}", number)):
            return False  # 이름이 달라도 품번이 같으면 같은 부품이다.
        names = [_named(entry) for entry in (one, other)]
        mine, others = ("".join(_sided(name)) for name in names)
        if (one.work == other.work and names[0] == names[1] or mine and mine == others
                or mine and mine in _noted(other.work) or others and others in _noted(one.work)):
            return False
        # 두 이름이 저마다 상대의 글에 다 있으면 같은 것을 다르게 적었을 뿐이다: "앵커를 벽 쪽 구멍에"와 "앵커 지름 / 벽 쪽 구멍"
        written = [self.records.get((entry.at, entry.value), entry) for entry in (one, other)]
        texts = [entry.text if "|" in entry.text else f"{entry.work} {entry.sentence}" for entry in written]
        stems = [{_stem(word) for word in _words(text)} | _stems(text) for text in texts]
        if all(names) and all({_stem(word) for word in name} <= found for name, found in zip(names, stems[::-1])):
            return False
        asked = [self._asked_name(name, entry) for name, entry in zip(names, (one, other))]
        if not all(asked):
            return False  # 이름이 아예 없으면 물을 것이 없다: "3단 | 50 N·m"
        data = dict(zip(("left", "right"), asked))
        return self._different(frozenset(asked), SAME_PART_PROMPT, data, SamePart, lambda found: found.answer == "different")

    @staticmethod
    def _asked_name(name, entry):
        """값이 섞이면 모델이 값의 차이를 물건의 차이로 본다. 이름만 묻고, 이름표가 딸린 작업의 대상을 하나로 정하지 못하면 작업의 글로 묻는다."""
        if not name and entry.label and "|" not in entry.text and not heading_text(entry.work):
            return " ".join(VALUE.sub(" ", entry.work).split())
        return " ".join(name)

    def unlike(self, one, other):
        """다른 물건이나 다른 때의 값인가. 두 글에 서로 없는 이름말이 양쪽에 다 남을 때만 묻는다: 저속과 고속, 청소와 교체"""
        around = [f"{entry.subject} {entry.work} {entry.chapter}" for entry in (one, other)]
        if not (_only_here(one.subject, around[1]) and _only_here(other.subject, around[0])):
            return False
        data = {}
        for side, entry in (("left", one), ("right", other)):
            text, work = _shown(entry), entry.work.replace(entry.value, "○")
            data[side] = {"text": text, **({"about": work} if work not in text else {})}

        def read(found):
            """한쪽의 답에만 있는 말이 양쪽에 다 남는가. 답에 적힌 말이 상대의 글에 있으면 차이가 아니다."""
            for part in ("object", "item", "when"):
                left, right = (getattr(found, f"{side}_{part}") for side in ("left", "right"))
                if one.field != "길이":  # 온도, 시간 같은 값의 종류는 차이가 아니다. 길이는 폭, 높이와 갈라야 한다.
                    left, right = left.replace(one.field, " "), right.replace(one.field, " ")
                if not getattr(found, f"{part}_same") and _only_here(left, f"{right} {around[1]}") and _only_here(right, f"{left} {around[0]}"):
                    return True
            return False

        return self._different(frozenset(map(str, data.values())), SAME_VALUE_PROMPT, data, SameValue, read)

    def _different(self, key, prompt, data, schema, read):
        if key not in self.known:
            if len(self.known) >= NAME_CHECKS:
                return False
            try:
                self.known[key] = read(self.client.run(prompt, data, schema))
            except LocalModelError:
                self.known[key] = False  # 확인하지 못했으면 경고를 남긴다.
        return self.known[key]


class ReviewSelection(BaseModel, extra="forbid"):
    conflicts: list[int] = Field(max_length=6)
    references: list[int] = Field(max_length=6)


# ---- 자리와 조건 ----
WORK_TURN = re.compile(r"(?<!\d)([1-9]차|최종)(?=로|\s*(?:체결|조임|조인다|토크)|$)|(가조임|본조임)")
# 번호로 가른 이름: 1호기, 2호 펌프, 3번 볼트, A라인, 2조, 1단, 1차, "가 호기". "3번 돌린다"는 횟수이고 "다 조인다"는 이름이 아니다.
NUMBERED = re.compile(
    r"(?<![A-Za-z0-9가-힣.,-])제?\s?(?:(?P<name>\d{1,3}|[A-Za-z가나다라마바사아자차카타파하])\s*(?P<kind>호기|호|라인|조)"
    r"|(?P<number>\d{1,3})\s*(?P<unit>단|차|번(?!\S*\s+(?:반복|\S*(?:다|고|며|서)[.。]?(?:\s|$)))))"
    r"(?=(?:의|은|는|이|가|을|를|에|와|과|로|으로|에서)?(?![가-힣A-Za-z0-9])|\s)(?!\s*기록)")
QUALIFIERS = (
    re.compile(r"^(?:적용\s*)?조건\s*[:：]\s*(.+)$", re.M),
    re.compile(r"^공정명\s*[:：]\s*(.+)$", re.M),
    re.compile(r"^(?:품명|부품명?)\s*[:：]\s*(.+)$", re.M),
)


# "40 N·m로 먼저 조인다"는 가조임이다. "먼저 볼트를 조인다"는 아니다.
_LIGHTLY = re.compile(r"(?:먼저|임시로|가볍게|살짝)\s+조[이인여]")


def _numbered(text):
    """번호로 가른 이름의 (종류, 번호): "2호기"는 (호, 2)"""
    return {((match["kind"] or match["unit"]).removesuffix("기"), (match["name"] or match["number"]).upper())
            for match in NUMBERED.finditer(RECORD_NUMBER.sub(" ", text))}


def _positions(work, field):
    # 방향 자체가 값인 경우 앞뒤·좌우·상하를 작업 대상의 자리로 해석하지 않는다.
    axes = POSITION_PATTERNS[3:] if field == "방향" else POSITION_PATTERNS
    return [{index for index, pattern in enumerate(axis) if pattern.search(work)} for axis in axes]


COLORS = {"백": r"백색|흰|하얀", "흑": r"흑색|검은|검정", "적": r"적색|빨간|빨강|붉은", "청": r"청색|파란|파랑|푸른", "녹": r"녹색|초록", "황": r"황색|노란|노랑",
          "회": r"회색", "갈": r"갈색", "주": r"주황|오렌지색"}


def _colors(entry):
    """작업 문장, 표의 행, 단계 제목 가운데 처음으로 색이 적힌 곳의 색. 흰색 전선과 빨간 전선은 길이가 달라도 모순이 아니다."""
    row = entry.text.partition("\n")[2] if "|" in entry.text else ""
    for text in (entry.work, row, entry.step["title"] if entry.step else ""):
        text = text.replace(entry.value, " ") if entry.value else text
        if found := {name for name, words in COLORS.items() if re.search(rf"(?<![가-힣])(?:{words})", text)}:
            return found
    return set()


def _scope(entry):
    """작업의 자리와 조건. 양쪽에 다 적힌 조건이 하나라도 겹치지 않으면 다른 작업이다."""
    work = entry.work.replace(entry.value, " ") if entry.value else entry.work
    numbers, modifiers = _part_numbers(entry), _measure(entry.label)[1]
    found = {
        **dict(enumerate(_positions(work, entry.field))),
        "차수": ({"".join(turn) for turn in WORK_TURN.findall(_LIGHTLY.sub("가조임", f"{entry.label} {work}"))} if entry.field in PER_ACTION
               else set(filter(WORK_TURN.fullmatch, modifiers))),
        # 건조 시간과 경화 시간
        "앞말": _words(" ".join(word for word in modifiers if word not in PLAIN_MODIFIERS and not WORK_TURN.fullmatch(word))),
        "품번": numbers,
        "색": _colors(entry),
        "크기": set(re.findall(r"(?<![A-Za-z0-9])M\d+(?![A-Za-z0-9])", entry.text)) if entry.field != "규격" else set(),
        "체결 자재": entry.screws,  # 공정명이 같아도 M10 볼트와 M8 볼트의 토크는 다른 것이 맞다.
        **{pattern.pattern: set(pattern.findall(f"{entry.chapter}\n{entry.text}")) for pattern in QUALIFIERS},
    }
    for match in TAG.finditer(" ".join([work, *sorted(numbers)])):  # 앞 글자가 같은 번호끼리: V1과 V2는 다르고, M8과 B-12는 알 수 없다.
        found.setdefault(("번호", match["series"] or match.lastgroup), set()).add(match["number"] or match[0])
    # 번호로 가른 이름은 그 글에 있으면 그것을, 없으면 딸린 작업이나 장의 것을 쓴다.
    for kind in ("호", "라인", "조", "단", "번", *(("차",) if entry.field != "규격" else ())):
        for text in (entry.subject, entry.work, entry.chapter):
            if numbers := {number for name, number in _numbered(text) if name == kind}:
                found["이름의 " + kind] = numbers
                break
    return {name: values for name, values in found.items() if values}


def _other_scope(one, other):
    return any(one.scope[name].isdisjoint(other.scope[name]) for name in one.scope.keys() & other.scope.keys())


# ---- 함께 쓰는 공구 ----
# 소켓과 비트는 렌치에 끼워 쓴다. 손에 쥐는 공구끼리, 끼우는 공구끼리만 견준다.
FITTINGS = (("소켓", re.compile(r"(?:소켓|비트)$")), ("연장대", re.compile(r"(?:연장대|연장봉|익스텐션)$")),
            ("어댑터", re.compile(r"(?:어댑터|아답터|아답타)$")))
HOLDS_FITTING = re.compile(r"(?<!육각)(?<!몽키)(?<!파이프)(?<!조합)(?<!별)(?<!l)(?<!옵셋)렌치$|핸들$|라쳇$|래칫$|드릴$|(?:전동|충전|임팩트|토크|에어)드라이버$")


def tool_items(value):
    """"19 mm 소켓, 토크 렌치"에 적힌 공구. 복스는 소켓과 같은 말이다."""
    items = re.split(r"\s*(?:[,;|+]|(?<!\d)[/·]|[/·](?!\d))\s*(?![^()（）]*[)）])|\s+(?:및|또는|그리고)\s+|(?<=[가-힣])(?:와|과)\s+", value)
    items = [re.sub(r"\s+\d+\s*(?:개|EA|세트|자루|대)$", "", item.strip(), flags=re.I) for item in items]
    plain = {re.sub(r"\s+", "", normalize("NFKC", item)).casefold() for item in items}
    return frozenset(re.sub(r"(?:소켓|복스)(?:렌치|알)?(?=$|\()", "소켓", item) for item in plain if item)


def _tools_disagree(mine, others):
    """두 공구 목록이 서로 다른가. 한쪽이 다른 쪽을 품거나, 끼워서 함께 쓰는 공구면 아니다."""
    def kinds(items):
        found = defaultdict(set)
        for item in items:
            name = re.sub(r"[(（].*$", "", item)
            found[next((kind for kind, pattern in FITTINGS if pattern.search(name)), "")].add(item)
        return found

    one, two = kinds(mine), kinds(others)
    if any(one[kind] and two[kind] and not (one[kind] <= two[kind] or two[kind] <= one[kind]) for kind in ("", *(kind for kind, _ in FITTINGS))):
        return True
    # "24 mm 소켓"과 "십자 드라이버"처럼 끼울 수 없는 공구면 견준다.
    return any(left["소켓"] and right[""] and not left[""] and not right["소켓"]
               and not any(HOLDS_FITTING.search(re.sub(r"[(（].*$", "", item)) for item in right[""]) for left, right in ((one, two), (two, one)))


# ---- 함께 성립하는 값 ----
_NOT = r"(?:(?![고며,.]).){0,12}(?:않|말|금지|안(?:된|됨|되))"  # "이상으로 조이지 않는다". "이상으로 조이고 안전핀을"은 아니다.
BELOW = re.compile(rf"(?:을|를)?(?:이하|미만){_NOT}")  # "이하로 내려가지 않는다"
AT_MOST = re.compile(rf"(?:을|를)?(?:이하|이내|미만|넘(?!게)|초과하지|초과금지|이상{_NOT})")
AT_LEAST = re.compile(r"(?:을|를)?이상")


def _allowed(entry):
    """값이 허용하는 범위 (아래, 위, 단위). "25 N·m를 넘지 않는다"는 25까지, "2~4 mm"는 그 사이다. 숫자로 읽을 수 없으면 None."""
    value = "".join(normalize("NFKC", entry.value + entry.unit).split())
    found = re.fullmatch(rf"(최대|최소)?({NUMBER})(?:([~∼–±-])({NUMBER}))?(\D*?)(이하|이내|미만|이상)?", value)
    if not found:
        return None
    low = high = float(found[2].replace(",", ""))
    if found[3]:
        other = float(found[4].replace(",", ""))
        low, high = (low - other, low + other) if found[3] == "±" else (low, other)
    written = re.search(rf"(?<![\d.,]){re.escape(''.join(entry.value.split()))}(.*)", "".join(entry.work.split()))
    after, named = (found[6] or "") + (written[1] if written else ""), {found[1], *_measure(entry.label)[1]}
    if "최대" in named or entry.field == "편차" or AT_MOST.match(after) and not BELOW.match(after):
        low = -math.inf
    elif "최소" in named or AT_LEAST.match(after) or BELOW.match(after):
        high = math.inf
    return low, high, _normalized("1" + found[5])


def _agree(one, other):
    """값이 같거나, 표기는 달라도 함께 성립하는가. 한계나 범위 안의 설정값, "M10"과 "M10×30"처럼 한쪽이 더 자세한 값."""
    if one.written == other.written:
        return True
    short, long = sorted((one.written.casefold(), other.written.casefold()), key=len)
    if short in long and re.search(r"\d", short) and re.search(
            rf"(?<![\d.,a-z+±-])(?<!\d년)(?<!\d개월)(?<!\d시간)(?<!\d분){re.escape(short)}(?![\da-z×]|[.,]\d)", long):
        return True  # "M10×35"와 "M10×35, 강도 등급 10.9", "500시간"과 "운전 500시간". "30분"과 "1시간 30분"은 아니다.
    if one.field == "규격":
        return bool(re.fullmatch(r"m\d+(?:\.\d+)?", short)) and long.startswith(short + "×")
    if not (one.limits and other.limits) or one.limits[2] != other.limits[2]:
        return False
    (low, high, _), (bottom, top, _) = one.limits, other.limits
    # 한쪽이 값 하나이거나 최소와 최대일 때만 겹치는지 본다. 상한끼리, 범위끼리 다르면 불일치다.
    return (low == high or bottom == top or {-math.inf, math.inf} <= {low, high, bottom, top}) and max(low, bottom) <= min(high, top)


# ---- 견줄 쌍 ----
def _other_rows(one, other):
    """한 표나 한 목록에 나란히 적힌 서로 다른 항목인가.

    한 표의 두 행은 이름이 같아도 다른 부품이고, 머리글이 같은 두 표는 같은 기계의 같은 이름만 견준다.
    한 목록의 두 이름표는 이름이 다르면 다른 항목이다: "비료 주는 주기: 2주"와 "물 주는 주기: 2일"
    """
    if one.label and other.label and "|" not in one.text + other.text:
        together = one.step is other.step and one.chapter == other.chapter and one.at.rpartition(" ")[0] == other.at.rpartition(" ")[0]
        return together and "".join(one.label.split()) != "".join(other.label.split())
    if one.step or other.step or "|" not in one.text or one.text.partition("\n")[0] != other.text.partition("\n")[0]:
        return False
    return one.at.rpartition(" ")[0] == other.at.rpartition(" ")[0] or _part_words(one.work) != _part_words(other.work)


def _pairs(entries, partners=None):
    """같은 항목의 원문을 역색인하고 작업 대상과 조건의 희소 낱말이 겹치는 순으로 검색한다."""
    index = defaultdict(list)
    queries = []
    for i, entry in enumerate(entries):
        # 표에서는 그 값의 열과 이름 칸만 센다. 다른 열의 제목이 겹친다고 같은 것은 아니다.
        in_row = "|" in entry.text and entry.value and entry.value in entry.sentence
        plain = TITLE_NUMBER.sub("", f"{_shown(entry) if in_row else entry.text}\n{entry.work}")
        if entry.value:
            plain = plain.replace(entry.value, " ")
        terms = {term for term in _words(plain) if len(term) > 1 and not heading_name(term) and not term[0].isdigit()
                 and term not in {"작업명", "작업내용", "번호", "순번", "체결", "조인다", "체결한다"}}
        terms |= {word for word in _content(plain) if len(word) == 1 and word >= "가" or word[0].isdigit()}
        queries.append(terms)
        for term in terms:
            index[entry.field, term].append(i)
    # 한 단계에 이름표나 열이 여럿이면 그 단계의 공구를 모두 모아 견준다.
    together = defaultdict(set)
    places = [id(entry.step) if entry.step else entry.at for entry in entries]
    for entry, place in zip(entries, places):
        if entry.field == "공구" and not entry.missing:
            together[place] |= tool_items(entry.value)
    tools = [frozenset(together[place]) for place in places]
    seen = set()
    for i, entry in enumerate(entries):
        scores = defaultdict(float)
        for term in sorted(queries[i]):
            hits = index[entry.field, term]
            weight = math.log(1 + len(entries) / len(hits))
            for j in hits:
                scores[j] += weight
        count = 0
        for j in sorted(scores, key=scores.get, reverse=True):
            other = entries[j]
            if i == j or other.missing or (j, i) in seen or _other_rows(entry, other) or _other_scope(entry, other):
                continue
            if not entry.missing and (_agree(entry, other) or entry.field == "공구" and not _tools_disagree(tools[i], tools[j])
                                      or _different_work(entry, other) or _incomparable(entry, other)
                                      or partners and partners.elsewhere(entry, other)):
                continue
            seen.add((i, j))
            yield entry, other
            count += 1
            if count == 3:
                break


def _batches(pairs, single=0):
    """여섯 쌍씩 묶는다. 처음 single쌍은 하나씩 묻는다."""
    batch, size = [], 0
    for number, (left, right) in enumerate(pairs):
        length = len(left.text) + len(right.text)
        if batch and (number <= single or len(batch) == 6 or size + length > 2000):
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


_UNIT_SCALES = {
    "m": ("length", "1"), "cm": ("length", ".01"), "mm": ("length", ".001"),
    "µm": ("length", ".000001"), "nm": ("length", ".000000001"),
    "V": ("voltage", "1"), "kV": ("voltage", "1000"), "mV": ("voltage", ".001"),
    "A": ("current", "1"), "mA": ("current", ".001"), "µA": ("current", ".000001"),
    "W": ("power", "1"), "kW": ("power", "1000"), "MW": ("power", "1000000"),
    "g": ("mass", ".001"), "kg": ("mass", "1"), "t": ("mass", "1000"),
    "Hz": ("frequency", "1"), "kHz": ("frequency", "1000"), "MHz": ("frequency", "1000000"),
    "m/s": ("speed", "60"), "m/min": ("speed", "1"), "km/h": ("speed", "50/3"),
    "s": ("time", "1"), "초": ("time", "1"), "분": ("time", "60"), "시간": ("time", "3600"),
}
_UNITS = sorted({*_UNIT_SCALES, "rpm", "bps", "lx", "Ah", "mAh", "dB(A)", "dB", "°C", "℃",
                 "°", "kPa", "MPa", "Pa", "MΩ", "Ω", "%p", "%", "ppm", "L/min", "mg/L", "dpi"}, key=lambda unit: (-len(unit), unit))
# 한글 단위 바로 뒤에 한글이 오면 토씨나 "간, 이상"일 때만 값이다: "3분간"은 값이고 "2.3 분리판", "3분의 1"은 아니다.
_KOREAN_UNIT_END = (r"(?:(?<![초분간일주월달년터])|(?![가-힣])|(?=[은는이가을를에로도만과와인간씩째]|으로|의(?!\s*\d)|마다|까지|부터|보다|짜리|"
                    rf"{_BOUNDS}|동안|후|뒤|전|정도|쯤))")
_QUANTITY = re.compile(
    rf"(?<![\w.,])(?P<grade>#)?(?P<number>[-+]?\d+(?:\.\d+)?)"
    r"(?:[ \t]*(?P<range>[~∼–±-])[ \t]*(?P<end>[-+]?\d+(?:\.\d+)?))?"
    rf"(?:[ \t]*(?P<unit>{'|'.join(map(re.escape, _UNITS))})(?![A-Za-z/]){_KOREAN_UNIT_END})?(?![\d]|[.,]\d)")
_ASSIGNED = re.compile(r"^\s*(?:[을를로이]|으로|에)\s*(?:입력|설정|지정|맞추|맞춘|놓|둔)")
_METRIC_HEADER = re.compile(
    r"값|기준|사양|정격|측정|한계|범위|속도|회전수|전력|전압|전류|주파수|용량|길이|온도|시간|질량|부호|주소|국번|각도|농도|해상도|번수|레벨|율")
_PROSE_LABEL = re.compile(r"([가-힣]{2,})(?:은|는|을|를)\s*$")
_TOOL_LABEL = re.compile(r"(?:때\s*쓰는\s*것|표시구|공구|도구)$")
_RUNNING_NUMBER = re.compile(r"^\s*\(?([1-9]\d{0,3})(?:[.)〉＞:](?!\d)|\s)")
_TEXT_REFERENCE = re.compile(r"본문\s*(?:의\s*)?(?:작업\s*)?(?:순번|번호)")
_REFERENCE_COLUMN = re.compile(r"(?:대조|참조|본문)\s*(?:순번|번호)")
_TOTAL = re.compile(r"합계|총\s*(?:량|질량|소비|전력|수량|무게)|전체\s*(?:소비|전력|수량)")
_BOUND = re.compile(r"이상|이하|미만|초과|이내|넘지|[~∼±–]")
_DIMENSION_FIELD = {"length": "길이", "voltage": "전압", "current": "전류", "power": "전력", "mass": "질량",
                    "frequency": "주파수", "speed": "속도", "time": "시간", "°C": "온도", "℃": "온도",
                    "#": "규격", "": "설정값"}


def _unit_per_time(unit, before):
    """"분당 15 m"의 단위는 m/min이다."""
    rate = re.search(r"(시간|분|초)당\s*(?:약\s*)?$", before)
    return unit + {"시간": "/h", "분": "/min", "초": "/s"}[rate[1]] if rate else unit


def _in_long_time(before, after):
    """"1시간 30분"의 한쪽인가. 한 값이라 나누어 읽지 않는다."""
    return bool(re.search(r"\d\s*(?:일|시간|분|초)\s*$", before) or re.match(r"\s*\d+(?:[.,]\d+)?\s*(?:일|시간|분|초)", after))


def _span(match):
    """적힌 수의 (아래, 위). "20 ± 2"는 (18, 22)이고, 하나만 적었으면 둘이 같다."""
    low = high = Fraction(match["number"].replace(",", ""))
    if match["range"]:
        end = Fraction(match["end"].replace(",", ""))
        low, high = (low - end, low + end) if match["range"] == "±" else sorted((low, end))
    return low, high


def _context_values(text, *, cell=False):
    """숫자·단위는 원문에서 고정한다. 단위 없는 숫자는 값 칸이나 설정 지시에서만 읽는다."""
    text = _unnumbered(text)
    for match in _QUANTITY.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        unit = match["unit"] or match["grade"] or ""
        if not (unit or cell or _ASSIGNED.search(after)) or unit in ("시간", "분", "초") and _in_long_time(before, after):
            continue
        if unit and (rated := _unit_per_time(unit, before)) != unit:
            if rated not in _UNIT_SCALES:
                continue
            unit = rated
        dimension, scale = _UNIT_SCALES.get(unit, ("°C" if unit == "℃" else unit, "1"))
        yield match[0].strip(), dimension, tuple(end * Fraction(scale) for end in _span(match))


def _context_entries(sections, owners):
    """표의 값과 본문의 설정값을 같은 원문 근거 형식으로 모은다."""
    chapter, referenced_page = "", ""
    reference_columns = set()
    for section in sections:
        locator = section["locator"]
        page = locator.partition("쪽")[0]
        if not locator.endswith("표") and _TEXT_REFERENCE.search(section["text"]):
            referenced_page = page
        rows = section["text"].splitlines()
        header, header_row = [], 0
        merged = {tuple(cell) for cell in section.get("merged_cells", [])}
        for index, row in enumerate(rows):
            if not _readable_row(row) or not row.strip():
                header = []
                continue
            at = f"{locator} {index + 1}행"
            step = owners.get((locator, index + 1))
            cells = [part.strip() for part in row.split("|")]
            if len(cells) > 1:
                next_row = rows[index + 1] if index + 1 < len(rows) else ""
                if (not header and next_row.count("|") == row.count("|")
                        and not any(_QUANTITY.search(cell) for cell in cells)
                        and any(_METRIC_HEADER.search(cell) or heading_name(cell) == "공구" for cell in cells)):
                    header = cells
                    header_row = index + 1
                    continue
                names = header if len(header) == len(cells) else [""] * len(cells)
                if locator.endswith("표") and referenced_page == page and _REFERENCE_COLUMN.fullmatch(names[0]):
                    reference_columns.add(names[0])
                for column, (name, cell) in enumerate(zip(names, cells)):
                    if (index + 1, column + 1) in merged:
                        continue
                    label = name or (cells[0] if len(cells) == 2 and column == 1 else "")
                    if not cell or not label or not (_METRIC_HEADER.search(label) or heading_name(label) == "공구"):
                        continue
                    values = list(_context_values(cell, cell=bool(_METRIC_HEADER.search(label))))
                    if heading_name(label) == "공구":
                        values = [(cell, "공구", tool_items(cell))]
                    for value, dimension, comparable in values:
                        field = _DIMENSION_FIELD.get(dimension, heading_name(label) or _measure(label)[0] or dimension)
                        mark = _RUNNING_NUMBER.match(cells[0])
                        evidence = Evidence(field, value, at, "\n".join(filter(None, (" | ".join(names) if header else "", row))),
                                            step, kind=_kind(step, row, value), work=row, chapter=chapter, label=label,
                                            sequence=mark[1] if mark else "",
                                            reference=locator.endswith("표") and (names[0] in reference_columns or
                                                referenced_page == page and bool(re.search(r"번호|순번", names[0]))),
                                            column=(locator, header_row, column) if header else ())
                        yield dimension, comparable, True, evidence
                continue
            header = []
            above = rows[index - 1].strip() if index else ""
            context = next((line for line in (above, chapter) if line and "|" not in line and _readable_row(line)), "")
            if index == 0 and not list(_context_values(row)):
                chapter = row
            if re.match(r"^\s*§|^\s*\d+(?:\.\d+)*[.)]?\s+[^.。]+$", row) and heading_text(_plain(row)):
                continue
            for sentence in SENTENCES.split(row):
                values = list(_context_values(_plain(sentence)))
                tool_label = ""
                if not values:
                    label, sep, value = re.sub(r"\s{2,}", ":", sentence.strip(), count=1).partition(":")
                    if sep and _TOOL_LABEL.search(label) and value.strip():
                        values = [(value.strip(), "공구", tool_items(value.strip()))]
                        tool_label = label
                for value, dimension, comparable in values:
                    field = _DIMENSION_FIELD.get(dimension, dimension)
                    label = _PROSE_LABEL.search(sentence.partition(value)[0])
                    mark = _RUNNING_NUMBER.match(sentence) or _RUNNING_NUMBER.match(context)
                    kind = _kind(step, row, value)
                    if kind == "주의사항" or is_caution(row):
                        continue  # 안전 조건의 비교는 항목과 범위를 해석하는 기존 경로에 맡긴다.
                    yield dimension, comparable, False, Evidence(field, value, at, sentence, step,
                                                                  kind=kind, work=context, chapter=chapter,
                                                                  label=tool_label or (label[1] if label else ""),
                                                                  sequence=mark[1] if mark else "")


def _within_range(value, other):
    """하나는 값이고 하나는 그 값을 품는 범위인가"""
    return isinstance(value, tuple) and any(low == high and bottom <= low <= top for (low, high), (bottom, top) in ((value, other), (other, value)))


def _context_pairs(sections, owners, records=None, partners=None):
    """records는 새로 읽은 기록이다. 같은 자리의 같은 값이면 그 기록을 준다. 여기서 읽은 work는 바로 윗줄이라 다른 작업일 수 있다."""
    def known(entry):
        return (records or {}).get((entry.at, entry.value)) or replace(entry, work=entry.sentence)

    by_dimension = defaultdict(list)
    body_marks = Counter(mark[1] for section in sections for row in section["text"].splitlines()
                         if "|" not in row and (mark := _RUNNING_NUMBER.match(row)) and tells_work(row))
    for dimension, comparable, table, entry in _context_entries(sections, owners):
        by_dimension[dimension].append((comparable, table, entry))
    for dimension, group in by_dimension.items():
        seen = set()
        by_sequence = Counter(entry.sequence for _, table, entry in group if not table and entry.sequence)
        terms, told, known_entries, items = [], [], [], []  # told: 장의 제목을 뺀 낱말
        for value, table, entry in group:
            words = _content(f"{entry.chapter} {entry.work} {entry.text}".replace(entry.value, " "))
            terms.append({word for word in words if not _is_item(word)})
            above = "" if heading_text(marker(entry.work)[2]) in entry.chapter.split(" > ") else entry.work  # 제목 바로 아래 줄의 work는 그 제목이다.
            told.append(_content(f"{above} {entry.text}".replace(entry.value, " ")))
            known_entries.append(known(entry))
            text = entry.text if table or not _is_named_value(entry.text) else f"{entry.work} {entry.text}"
            home = entry.column[:2] or (entry.at.rpartition(" ")[0],) if table else ()
            items.append((value, home, _stems(text.replace(entry.value, " ")), entry))
        settled = _settled(items)

        def shared(i, j):
            """겹친 낱말의 수. 두 장의 제목끼리만 겹치면 0이다."""
            common = terms[i] & terms[j]
            return len(common) if common & (told[i] | told[j]) else 0

        rows = [j for j, (_, table, _) in enumerate(group) if table]
        nearest = {(i, j) for i, (value, table, _) in enumerate(group) if not table  # 문장마다 표의 한 열에서 가장 많이 겹치는 행
                   for _, best in _best_rows((group[j][2].column or j, shared(i, j), j) for j in rows)
                   if not any(group[j][0] == value or _within_range(group[j][0], value) for j in best) for j in best}
        for i, (value, table, entry) in enumerate(group):
            candidates = []
            for j, (other_value, other_table, other) in enumerate(group):
                if (i == j or (j, i) in seen or value == other_value or _within_range(value, other_value) or entry.at == other.at
                        or table and other_table):
                    continue
                if not (table or other_table) and (dimension or not entry.label or entry.label != other.label):
                    continue
                if dimension == "공구" and (not _tools_disagree(value, other_value)
                        or not (entry.reference or other.reference or any(
                            re.search(r"때\s*쓰는\s*것$", item.label) for item in (entry, other)))):
                    continue
                if "|" not in entry.text and "|" not in other.text and entry.at.rpartition(" ")[0] == other.at.rpartition(" ")[0]:
                    continue
                overlap = shared(i, j)
                anchored = (table != other_table and entry.sequence and entry.sequence == other.sequence
                            and by_sequence[entry.sequence] == body_marks[entry.sequence] == 1
                            and (entry.reference or other.reference))
                if _incomparable(known_entries[i], known_entries[j]) or _told_together(known_entries[i], known_entries[j]):
                    continue
                if anchored:
                    candidates.append((overlap + 1000, j, other, True))
                    continue
                if entry.reference or other.reference:
                    continue
                if not overlap or table != other_table and ((j, i) if table else (i, j)) not in nearest:
                    continue
                if not _already_matched(items, settled, i, j) and not (partners and partners.elsewhere(entry, other)):
                    candidates.append((overlap, j, other, False))
            for _, j, other, anchored in sorted(candidates, key=lambda item: -item[0])[:3]:
                seen.add((i, j))
                if not anchored and records:
                    entry, other = (records.get((item.at, item.value), item) for item in (group[i][2], other))
                yield entry, other, anchored


def _warn_conflict(left, right, warnings):
    message = f"AI 검수: 값이 다름 · {left.field} · {left.citation()} ↔ {right.citation()}"
    editable = next((entry.step for entry in (left, right) if entry.step and entry.kind == "내용"), None)
    _report(editable or left.step or right.step, message, warnings)


_COMPONENT_TERMS = {"날개차": "임펠러", "받침": "베이스"}
_IDENTIFIER = re.compile(r"(?<![A-Za-z0-9-])[A-Z]{1,3}-?\d{1,4}(?![A-Za-z0-9-])")
_VERIFIER = re.compile(r"(?:\s+(?:시간|지속\s*시간|횟수)(?:을|를))?\s+(?:다시\s+)?(?:확인|점검|검사)(?:한|합니)다[.。]?$")


def _identifiers(entry):
    return {tag for tag in _IDENTIFIER.findall(entry.work + "\n" + entry.text)
            if not re.fullmatch(r"M\d+", tag) or entry.field != "규격"}


def _component(entry):
    terms = _target(entry.work)
    return [_COMPONENT_TERMS.get(term, term) for term in terms]


def _distinct_components(left, right):
    if left.field == "규격":
        fitted, fastened = (left, right) if re.search(r"압착|압입", left.work) else (right, left)
        if (re.search(r"압착|압입", fitted.work) and re.search(r"조이|조인|조임|체결", fastened.work)
                and re.fullmatch(r"[A-Z]+\d+-\d+", fitted.written, re.I)
                and re.fullmatch(r"M\d+(?:\.\d+)?", fastened.written, re.I)):
            return True  # 압착 부품의 형번과 체결부의 나사 호칭은 다른 속성이다.
    one, two = _target(left.work), _target(right.work)
    if left.field != "규격" or len(one) < 2 or len(two) != len(one) or one[1:] != two[1:]:
        return False
    short, long = sorted((one[0], two[0]), key=len)
    return long.startswith(short) and long[len(short):] in {"판", "대", "함"}


def _same_review_subject(left, right):
    """모델이 다르다고 답한 쌍의 이름을 다시 묻지 않아도 되는가. 경고를 낼 근거로는 쓰지 않는다."""
    one, two = _component(left), _component(right)
    if left.field == "규격" and len(one) > 1 and one == two and _target(left.work) != _target(right.work):
        return True
    left_ids, right_ids = _identifiers(left), _identifiers(right)
    if left_ids and left_ids == right_ids:
        subjects = [_words(entry.work + " " + entry.text.rpartition("\n")[2]) for entry in (left, right)]
        return len(subjects[0] & subjects[1]) >= 2
    if left.field == "시간":
        operations = [_VERIFIER.sub("", entry.work).rstrip(".。") for entry in (left, right)]
        shorter, longer = sorted(operations, key=len)
        return len(shorter.split()) >= 3 and longer.startswith(shorter.removesuffix("다"))
    return False


# 문장과 표를 견주는 _context_values가 읽지 않는 단위까지 더한 하나의 표: 단위 → (종류, 환산). 같은 종류끼리만 견준다.
_MEASURE_SCALES = {normalize("NFKC", unit): scale for unit, scale in _UNIT_SCALES.items()}
_MEASURE_SCALES.update({unit: (kind, scale) for kind, scales in {
    "온도": {"°C": "1"}, "각도": {"°": "1"},
    "압력": {"Pa": ".001", "kPa": "1", "MPa": "1000", "mbar": ".1", "bar": "100", "psi": "6.894757", "kgf/cm2": "98.0665", "kg/cm2": "98.0665",
           "Torr": ".133322", "mmHg": ".133322"},
    "부피": {"L": "1", "l": "1", "리터": "1", "mL": ".001", "ml": ".001", "cc": ".001", "m3": "1000"},
    "유량": {"L/min": "1", "l/min": "1", "LPM": "1", "mL/min": ".001", "L/h": "1/60", "m3/h": "50/3", "m3/min": "1000", "CMH": "50/3", "CMM": "1000"},
    "힘": {"N": "1", "kN": "1000", "kgf": "9.80665"}, "저항": {"mΩ": ".001", "Ω": "1", "kΩ": "1000", "MΩ": "1000000"},
    "speed": {"mm/s": ".06", "cm/s": ".6", "mm/min": ".001"}, "시간": {"일": "86400", "주": "604800", "주일": "604800"},
    "기간": {"개월": "1", "달": "1", "년": "12"}, "넓이": {"mm2": "1", "cm2": "100", "m2": "1000000"},
    "회전수": {"rpm": "1", "RPM": "1"}, "비율": {"%": "1"}, "조도": {"lx": "1"}, "소음": {"dB": "1", "dB(A)": "1"},
    "용량": {"mAh": ".001", "Ah": "1"}, "ppm": {"ppm": "1"}, "농도": {"mg/L": "1"}, "mass": {"mg": ".000001"}, "이송량": {"mm/rev": "1"},
    "전도도": {"mS/cm": "1", "dS/m": "1", "µS/cm": ".001", "μS/cm": ".001"}}.items() for unit, scale in scales.items()})
_UNIT_FORMS = "|".join(re.escape(form).replace("°C", r"°\s*C") for form in sorted(
    {*_MEASURE_SCALES, "℃", *_UNIT_SCALES, *"㎜㎝㎏㎎㎖ℓ㎾㎸㎃㏀㏁㎪㎫Ω㎟㎠㎡㎥",
     *(unit.replace("2", "²").replace("3", "³") for unit in _MEASURE_SCALES)}, key=lambda form: (-len(form), form)))
# "N"은 "N·m"의 앞부분이 아니고, "30 mm × 40 mm"는 한 값이 아니다.
_UNIT_END = r"(?![A-Za-z²³0-9(]|\s*[/·⋅*×x]\s*[A-Za-z0-9])" + _KOREAN_UNIT_END
_MEASURED_VALUE = re.compile(
    rf"(?<![\w.,~∼±×-])(?<!×\s)(?P<number>{NUMBER})(?:\s*(?:{_UNIT_FORMS})?\s*(?P<range>[~∼–±-])\s*(?P<end>{NUMBER}))?"
    rf"\s*(?P<unit>{_UNIT_FORMS}){_UNIT_END}"
    r"(?<!월\s\d일)(?<!월\s\d\d일)(?<!\d{4}년)(?<!\d{4}\s년)(?!초과|당\b|차\b|분기|형)")
# 줄 첫머리의 "2.1"은 바로 뒤가 토씨까지 갖춘 단위가 아니면 작업 번호다: "2.1 초기 압력", "2.1 V벨트", "1.2 주 펌프"
_WORK_NUMBER = re.compile(
    r"^\s*(?:[^\w\s(|]\s*)?(?:\(?\d{1,3}\)|\d{1,3}\.(?=\s)|[1-9]\d?(?:\.\d{1,2})+[.)]?(?=\s+[가-힣A-Za-z(\[])"
    rf"(?!\s+(?!일|주|달|년|개월)(?:{_UNIT_FORMS})(?:[^\s가-힣A-Za-z]|\s*$|\s*(?:{_BOUNDS}|동안|간격)"
    r"|(?:으?로|[을를이가은는에의도만]|까지|마다|간|씩|인지|보다)(?![가-힣]))))")
_LIMIT_TEXT = re.compile(rf"^\s*(?:를|을)?\s*(초과하지|넘지|{_BOUNDS}|안에|내에)")
_ONE_SIDED = {"최대": -1, "최고": -1, "상한": -1, "최소": 1, "최저": 1, "하한": 1}  # 이름이 한계를 뜻하는 값
# "80 ℃가 되면", "45 ℃ 아래로 떨어질 때까지"는 맞추는 값이 아니다.
_TRIGGER = re.compile(
    r"\s*(?:보다|(?:(?:[이가을를에]|까지|으?로|(?:아래|위)로|밑으로)\s*)?"
    r"(?:되|될|넘|이르|이를|도달|초과하|초과할|떨어|내려가|내려갈|올라가|올라갈|오르|오를|낮아지|낮아질|높아지|높아질)[가-힣]*(?:면|\s*때))")
# "12 mm 스패너", "10 mm 육각 렌치"
_TOOL_SIZE = re.compile(rf"\s*(?!(?:으?로|[을를이가의]|까지|만큼|간격으로)\s)(?:[가-힣]+\s)?\S*?({TOOL_NAME.pattern})")
_CHECKS = re.compile(r"확인|점검|검사|측정|기록|(?:본|잰|살핀|묻는|적는)다|[는인]지(?![가-힣])")
_RECORDED = re.compile(r"실측|측정\s*(?:값|치|결과)")
_REPLACEMENT = re.compile(r"(?<![가-힣])(?:새|신품|교체용|교체할)(?![가-힣])")
# 자모로 푼 풀이말의 끝: 기다린다·기다리는·기다렸는지, 넣는다·넣었는지
_INFLECTED = re.compile(normalize("NFD", "(?:는지|는다|다|은|는|고|며|면|지|기)$"))
_TENSE = re.compile("(?:\u110b[\u1161\u1165]\u11bb|\u11bb|\u11ab|\u11af|\u11b7)$")
# 토씨가 붙은 한 글자 이름: 추를, 휠이, "천으로"의 천으
_SHORT_NAME = re.compile(normalize("NFD", "^([ᄀ-ᄒ][ᅡ-ᅵ])(?:가|는|를|와)$|^([ᄀ-ᄒ][ᅡ-ᅵ][ᆨ-ᇂ])(?:이|은|을|과|으)$"))
_WITH_I = {"높이", "길이", "깊이", "넓이", "종이"}  # "이"가 토씨가 아닌 이름
# "건조한다"와 "건조시켰는지"는 건조, "주입량"은 주입
_VERB_END = re.compile(r"(?<=[가-힣]{2})(?:(?:하|한|할|했|합|해|시키|시킨|시킬|시킵|시켰|시켜)[가-힣]*|량)$")


@dataclass
class _Measured:
    """원문에서 읽은 값 하나와 그 값이 가리키는 것"""
    entry: Evidence
    interval: tuple
    bound: str  # 값 뒤의 "이하", "초과" 같은 말
    side: int  # 이름이 뜻하는 한계: 최대 -1, 최소 1, 없으면 0
    stems: set  # 이미 값이 맞은 짝을 찾을 때 견주는 낱말
    own: set  # 그 문장, 이름표, 표의 칸에 적힌 이름말의 어간
    around: set  # 제목까지 더한 이름말의 어간
    names: set  # own에서 온도, 시간처럼 값의 종류를 말하는 말을 뺀 것
    kinds: set  # around 가운데 값의 종류를 말할 뿐인 말
    heading: set | None  # 이름표에 딸린 제목의 이름말. 문장과 표는 None이다.
    column: tuple  # 표의 열. 문장과 이름표는 비어 있다.
    named: bool  # 이름표나 머리글로 이름을 적었는가
    doing: frozenset  # 값 바로 뒤 풀이말의 어간. "눌러 붙인다"는 둘이다.

    @cached_property
    def ends(self):
        """값에 적힌 숫자. "1초 안에"와 "1초"는 같은 숫자를 말한다."""
        return frozenset(end for end in self.interval if abs(end) != math.inf)

    @cached_property
    def keys(self):
        """상대를 찾아볼 어간. 문장이 시키는 일("8분 동안 말린다")은 상대의 이름말("말리는 시간")과도 겹친다."""
        return self.around | self.doing


def _unnumbered(text):
    """줄 첫머리의 작업 번호를 같은 길이의 빈칸으로 가린 글"""
    return _WORK_NUMBER.sub(lambda match: " " * len(match[0]), text)


def _quantities(text):
    """글에 적힌 (찾은 자리, 종류, 아래 값, 위 값, 단위). "1시간 30분"은 한 값이라 읽지 않는다."""
    text = _unnumbered(text)
    for match in _MEASURED_VALUE.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        unit = _unit_per_time("".join(normalize("NFKC", match["unit"]).split()), before)
        if unit not in _MEASURE_SCALES:
            continue
        kind, scale = _MEASURE_SCALES[unit]
        if kind in ("time", "시간") and _in_long_time(before, after):
            continue
        low, high = (end * Fraction(scale) for end in _span(match))
        yield match, _DIMENSION_FIELD.get(kind, kind), low, high, unit


def _short_name(word, text):
    """토씨가 붙은 한 글자 이름에서 토씨를 뗀다: 추를, 휠이. 글에 "붙이는"으로 적힌 "붙이"는 풀이말이다. 이름에는 토씨 "이"와 "는"이 함께 붙지 않는다."""
    short = None if heading_name(word) or word in _WITH_I or f"{word}는" in text.split() else _SHORT_NAME.match(normalize("NFD", word))
    return normalize("NFC", short[1] or short[2]) if short else word


def _content(text):
    """값을 가르는 낱말. 붙여 쓴 "토출압력"은 토출과 압력으로 나누고, "3단으로"처럼 번호로 가른 이름은 "3단"으로 센다."""
    plain = re.sub(r"[|:：]", " ", NUMBERED.sub(" ", RECORD_NUMBER.sub(" ", text)))
    found = {_short_name(_VERB_END.sub("", word), plain) for word in _words(" ".join(JOINED_MEASURE.sub(r" \1", word) for word in plain.split()))}
    return {word for word in found if not _PLAIN_TERM.fullmatch(word) and (len(word) > 1 or word.isalpha())} | {
        number + kind for kind, number in _numbered(text)}


# "잘라 내는 폭", "눌러 두는 시간"의 내는, 두는은 앞의 풀이말을 도울 뿐이다.
_HELPING = re.compile(r"(?<=[아어라러여려워와겨켜춰눠꿔])\s+(?:내는|낸|두는|둔|놓는|놓은)(?=\s)")


def _naming(text):
    """이름말. "넣는다", "조인다" 같은 풀이말은 세지 않는다."""
    return {word for word in _content(_HELPING.sub("", text)) if not word.endswith("다")}


# 같은 일을 뜻하는 우리말의 어간과 한자어
_SAME_ACTS = {normalize("NFD", plain): normalize("NFD", formal) for plain, formal in {
    "자르": "절단", "말리": "건조", "식히": "냉각", "데우": "가열", "달구": "가열", "씻": "세척", "바꾸": "교체", "교환": "교체",
    "끼우": "삽입", "조이": "체결", "벗기": "제거", "떼": "제거", "기다리": "대기", "돌리": "회전", "누르": "가압", "잇": "연결"}.items()}


def _stem(word):
    """풀이말의 끝을 뗀 것. 굳힌다와 굳혔는지, 당겨와 당김, 자른다와 절단이 같아진다."""
    whole = normalize("NFD", word)
    word = normalize("NFD", _VERB_END.sub("", word))
    if word in _SAME_ACTS.values():
        return word
    word = _TENSE.sub("", _INFLECTED.sub("", word))
    word = re.sub("(?<=[\u1161\u1165\u1167\u116a\u116f])\u110c[\u1167\u1175]$", "", word)  # 달궈졌는지, 말려졌는지
    for end, plain in (("[\u1161\u1165]", "\u1173"), ("\u116f", "\u116e"), ("\u1167", "\u1175")):  # 담가·담그, 채워·채우, 말려·말리
        word = re.sub(f"{end}$", plain, word)
    word = re.sub("\u11af\u1105\u1173$", "\u1105\u1173", word)  # 눌러·누르, 잘라·자르
    return _SAME_ACTS.get(word, word) or whole  # "면"처럼 끝을 떼면 남지 않는 이름


def _stems(text):
    """"문을 닫고 기다린다"와 "문 닫은 뒤 기다리는 시간"을 견주도록 풀이말의 끝을 뗀 낱말"""
    return {_stem(word) for word in _content(text)}


# 앞일과 뒷일을 잇는 풀이말: "덮고", "열면", "닫은 뒤", "넣기 전에". "센서", "창고", "표면"은 아니다.
_JOINT = re.compile(
    r"\S*(?:[가-힣](?<![창재최경광참장금])(?:고|며)|[아어여해가와려켜펴워져쳐면겨내꿔러라셔둬놔]서"
    r"|[가-힣](?<![표전후측정단화도평양바윗뒷앞옆])면)(?=[\s,])|\S+기\s+전에?(?=[\s,])|(\S+)\s+(?:뒤|후|다음)에?(?=[\s,])")
_FIRST_VERB = re.compile(r"\S*(?:(?<![마보])다|고|며|는지|인지|도록|(?<=[가-힣])[여려겨켜펴쳐춰워러라]|눌러)(?=[\s.,。]|$)")
_JOINED_VERB = re.compile(r"\s+(\S*(?:(?<![마보])다|고|며))(?=[\s.,。]|$)")  # 앞의 풀이말에 바로 이어진 풀이말: "눌러 붙인다"
_WITH_PARTICLE = re.compile(
    r"(?<!\S)(?!(?:새|따|바|서|별도|그대)로(?!\S))(\S*?[가-힣A-Za-z0-9)])(?:[은는이가을를의에로도만]|으로|에서|까지)(?=[\s,]|$)")


def _clause(text, start, end):
    """문장에서 값이 딸린 토막의 (이름이 든 글, 풀이말의 어간). "틀을 덮고 증기를 25분 동안 쐰다"의 25분은 증기의 값이다.

    토막에 이름말이 없으면 앞 토막까지 본다.
    """
    after = _MEASURED_VALUE.sub(" ", text[end:])
    verb = _FIRST_VERB.search(after)
    parts, last = [], 0
    for joint in _JOINT.finditer(text[:start]):
        if not joint[1] or (ord(joint[1][-1]) - 0xAC00) % 28 == 4:  # "닫은 뒤"이고 "모터 뒤"는 아니다.
            parts.append(text[last:joint.start()])
            last = joint.end()
    following = re.sub(r"^\S+", "", after[:verb.start()] if verb else after)  # 값에 붙은 토씨는 이름이 아니다: "12 m/min으로"
    names = " ".join([text[last:start], *_WITH_PARTICLE.findall(following)])
    while parts and all(map(_is_item, _naming(names))):
        names = f"{_MEASURED_VALUE.sub(' ', parts.pop())} {names}"
    doing = [verb[0]] if verb else []
    if verb and (joined := _JOINED_VERB.match(after, verb.end())) and verb[0][-1] in "여려겨켜펴쳐춰워러라":
        doing.append(joined[1])
    return names, frozenset(_stem(word) for word in doing if not _PLAIN_VERB.fullmatch(word))


def _is_item(word):
    """온도, 시간처럼 값의 종류를 말할 뿐인 이름인가"""
    return bool(heading_name(word)) or word in MORE_MEASURES


def _settled(items):
    """(값, 표의 이름, 낱말, 근거)마다 값이 같은 짝과 가장 많이 겹친 낱말 수와 그런 짝의 장을 {짝이 표에 있는가: (수, 장들)}로 적는다."""
    same, found = defaultdict(list), []
    for item in items:
        same[item[0]].append(item)
    for value, table, words, entry in items:
        most = {False: (0, set()), True: (0, set())}
        for _, home, others, other in same[value]:
            if other.at != entry.at and not (home and home == table):  # 같은 표의 다른 행은 짝이 아니다.
                count, (best, chapters) = len(words & others), most[bool(home)]
                if count >= best:
                    most[bool(home)] = count, {other.chapter} | (chapters if count == best else set())
        found.append(most)
    return found


def _already_matched(items, settled, i, j):
    """둘 가운데 하나가 값이 같고 낱말도 더 많이 겹치는 짝을 이미 가졌는가.

    겹친 수가 같으면 세 곳 가운데 한 곳만 다른 값일 수 있어 묻는다. 다만 이미 맞은 짝과 같은 장의 값이면 다른 일의 값이다.
    """
    common = len(items[i][2] & items[j][2])
    for one, other in ((i, j), (j, i)):
        most, chapters = settled[one][bool(items[other][1])]
        if common < most or common == most and items[other][3].chapter in chapters - {""}:
            return True
    return False


def _best_rows(scored):
    """(표, 겹친 정도, 행)에서 표마다 가장 많이 겹치는 행만 남긴다. 그 행의 값이 맞으면 다른 행은 다른 항목이다."""
    best = {}
    for table, score, row in scored:
        if table not in best or score > best[table][0]:
            best[table] = score, []
        if score == best[table][0]:
            best[table][1].append(row)
    return best.values()


def _is_named_value(line):
    """이름과 값만 적은 줄인가: "공급 전압: 12 V", "절단 길이 415 mm" """
    named = LABEL.match(line)
    if named:
        return bool(re.search(r"\d", named[2]))
    return bool(re.fullmatch(rf"\D{{2,24}}{_MEASURED_VALUE.pattern}\s*(?:{_BOUNDS})?", line.strip()))


def _verified_measures(sections, owners):
    """문장, "이름: 값" 줄, 표의 칸에서 값을 읽고 그 값이 가리키는 말을 함께 모은다."""
    chapters = _chapters(sections, owners)
    for section in sections:
        locator, rows = section["locator"], section["text"].splitlines()
        title, header, header_row = "", [], 0
        for number, row in enumerate(rows, 1):
            above, at = rows[number - 2] if number > 1 else "", f"{locator} {number}행"
            cells, label = [cell.strip() for cell in row.split("|")], False
            found = list(_quantities(row)) if _readable_row(row) else []
            if len(cells) > 1:
                if "|" not in above:
                    header, header_row = [], number
                    if not found and number < len(rows) and "|" in rows[number]:
                        header = cells
                        continue
                names, start = header if len(header) == len(cells) else [""] * len(cells), 0
                parts = []
                for name, part in zip(names, row.split("|")):
                    parts.append((start, start + len(part), name))
                    start += len(part) + 1
            elif not (label := _is_named_value(_plain(row))):
                title = _plain(row)
            for match, kind, low, high, unit in found:
                after = row[match.end():]
                bound = _LIMIT_TEXT.match(after)
                named = LABEL.match(_plain(row))
                name = named[1] if named else ""
                if is_caution(row) and not bound or heading_name(name) == "공구":
                    continue
                if len(cells) > 1:
                    column, name = next((index, name) for index, (first, last, name) in enumerate(parts) if first <= match.start() < last)
                    if _RECORDED.search(name) or heading_name(name) in ("수량", "공구"):
                        continue
                    text, context, place = (" | ".join(header) + "\n" if header else "") + row, title, (locator, header_row, column)
                else:
                    text, place = row, ()
                    # "간격: 3~6 mm"의 이름은 바로 위의 글에, 문장이 딸린 곳은 장의 제목에 있다.
                    context = title if label else chapters[at][0].rpartition(" > ")[2]
                entry = Evidence(kind, match[0], at, text, owners.get((locator, number)), work=_plain(row), chapter=chapters[at][0], label=name)
                line, doing = entry.subject, frozenset()
                if place or label:
                    entry.work = " ".join(f"{context} {line}".split())
                interval = (low, high)
                if bound:
                    interval = (low, math.inf) if bound[1] in ("이상", "초과") else (-math.inf, high)
                own, titled = _naming(line), _naming(context)
                if place:
                    own |= _naming(row[parts[column][0]:match.start()])  # 칸에 값과 함께 적힌 이름: "반죽기 | 소금 90 g"의 소금
                    doing = frozenset(_stem(cell.rstrip(" .。").split()[-1]) for cell in cells if cell.rstrip(" .。").endswith("다") and tells_doing(cell))
                around = own | titled
                if not (place or label):
                    first = max((part.end() for part in SENTENCES.finditer(row, 0, match.start())), default=0)
                    last = next((part.start() for part in SENTENCES.finditer(row, match.end())), len(row))
                    names, doing = _clause(_unnumbered(row)[first:last], match.start() - first, match.end() - first)
                    own = _naming(names)
                if after.startswith("마다"):
                    own, around = own | {"주기"}, around | {"주기"}
                side = next((side for word, side in _ONE_SIDED.items() if word in line), 0)
                # 어간으로 바꾸기 전에 본다: "시간"의 어간은 "시가"다.
                names, kinds = {word for word in own if not _is_item(word)}, set(filter(_is_item, around))
                own, around, names, kinds = ({_stem(word) for word in words} for words in (own, around, names - {kind} or names, kinds))
                yield _Measured(entry, interval, bound[1] if bound else "", side, _stems(f"{context} {line}" if label else line),
                                own, around, names, kinds, titled if label else None, place, label or bool(place and name), doing)


def _incompatible(one, other):
    """두 값이 함께 성립할 수 없는가"""
    first, second = ((-math.inf, item.interval[1]) if item.side < 0 else (item.interval[0], math.inf) if item.side > 0 else item.interval
                     for item in (one, other)) if one.side != other.side else (one.interval, other.interval)
    low, high = max(first[0], second[0]), min(first[1], second[1])
    if first[0] == second[0] == -math.inf or first[1] == second[1] == math.inf:
        return first != second  # 합격 기준이 두 곳에서 다르다: "75 dB 이하"와 "85 dB 이하"
    return low > high or low == high and any(
        item.bound == "미만" and interval[1] == high or item.bound == "초과" and interval[0] == low for interval, item in ((first, one), (second, other)))


def _other_property(one, other):
    """같은 물건이어도 견줄 수 없는 값인가. 떼는 부품과 새로 끼우는 부품, 공구의 크기와 그 공구를 말하지 않는 길이"""
    if any(LOOSENS.search(old) and not FASTENS.search(old) and not _REPLACEMENT.search(old) and _REPLACEMENT.search(new)
           for old, new in ((one.sentence, other.sentence), (other.sentence, one.sentence))):
        return True
    tools = [entry.field == "길이" and _TOOL_SIZE.match(entry.after) for entry in (one, other)]
    return any(tool and not near and tool[1] not in entry.subject for tool, near, entry in ((*tools, other), (*tools[::-1], one)))


def _told_together(one, other):
    """한 장(제목이 없으면 한 쪽) 안에서 둘 다 시키는 문장인가. 같은 물건을 다른 값으로 두 번 시키는 것은 따로 하는 일이다."""
    places = [entry.chapter or entry.at.partition("쪽")[0] for entry in (one, other)]
    return one.told and other.told and places[0] == places[1]


def _is_cycle(entry):
    """되풀이하는 간격인가: "2주마다", "교체 주기: 3일". 한 번에 걸리는 시간과 견주지 않는다."""
    return entry.after.startswith("마다") or "주기" in entry.subject


def _incomparable(one, other):
    """대상이 같아도 두 값이 함께 맞는 까닭이 글에 있는가. 쌍을 고르는 세 곳이 함께 쓴다."""
    totals = [bool(_TOTAL.search(f"{entry.label} {entry.sentence}")) for entry in (one, other)]
    return (bool(_TRIGGER.match(one.after)) != bool(_TRIGGER.match(other.after)) or totals[0] != totals[1]
            or _is_cycle(one) != _is_cycle(other) or _other_scope(one, other) or _other_property(one, other) or _other_machines(one, other))


SINGLE_PAIRS = 600  # 둘째 검수에서 하나씩 묻는 쌍. 여섯씩 물으면 놓치는 것이 많다. 넘으면 여섯씩 묻는다.
VALUE_PAIRS = 2  # 문장이나 이름표의 값 하나에 새로 묻는 쌍. 이름말이 드물게 겹치는 쌍부터 고른다.


class _Partners:
    """값마다 제 낱말로 더 잘 맞는 짝이 따로 있는지 찾아 둔다.

    문장이 제 낱말과 시키는 일로 상대의 이름과 겹치는 수를 센다. 장 제목으로만 겹치는 것과 값의 종류를 말할 뿐인 말은 세지 않는다.
    """

    def __init__(self, measured):
        self.measured = measured
        self.places = {(item.entry.at, item.entry.value): place for place, item in enumerate(measured)}
        self.most = Counter()  # (값, 장)마다 그 장에서 가장 잘 맞는 문장이 겹친 수
        self.same = Counter()  # 문장마다 숫자가 같은 짝과 겹친 수
        index = defaultdict(list)
        for place, item in enumerate(measured):
            for word in item.names:
                index[item.entry.field, word].append(place)
        for i, one in enumerate(measured):
            if one.column:
                continue
            for j, count in Counter(j for word in one.names | one.doing for j in index[one.entry.field, word]).items():
                other, chapter = measured[j], one.entry.chapter
                if other.entry.at == one.entry.at:
                    continue
                if one.ends == other.ends:
                    self.same[i] = max(self.same[i], count)
                if count > self.most[j, chapter] and not _incomparable(one.entry, other.entry):
                    self.most[j, chapter] = count

    def elsewhere(self, left, right):
        """둘 가운데 하나의 짝이 따로 있는가: "멸균 시간 | 6분"의 짝은 "20분 말린다"가 아니라 같은 장의 "4분 동안 멸균한다"이다.

        장 제목으로만 겹치는 문장이 숫자가 같은 짝을 이미 가졌을 때도 그렇다.
        """
        places = [self.places.get((entry.at, entry.value)) for entry in (left, right)]
        if None in places:
            return False
        for one, other in (places, places[::-1]):
            item = self.measured[one]
            if not item.column:
                count = len((item.names | item.doing) & self.measured[other].names)
                if count < self.most[other, item.entry.chapter] or not count and self.same[one]:
                    return True
        return False


def _verified_conflicts(sections, owners, measured=None, partners=None):
    """같은 것을 다르게 적은 값의 후보. 대상과 조건이 같은지는 낱말만으로 알 수 없으므로 경고가 아니라 모델에 물을 쌍이다."""
    measured = measured or list(_verified_measures(sections, owners))
    partners, groups = partners or _Partners(measured), defaultdict(list)
    for item in measured:
        groups[item.entry.field].append(item)
    for group in groups.values():
        index = defaultdict(set)
        items = [(item.ends, item.column[:2], item.stems, item.entry) for item in group]
        settled = _settled(items)
        for place, item in enumerate(group):
            for word in item.keys:
                index[word].add(place)
        weight = {word: math.log(1 + len(group) / len(places)) for word, places in index.items()}
        found = {}
        for i, one in enumerate(group):
            if one.column:
                continue  # 표의 값은 문장에서 가장 잘 맞는 행을 찾을 때만 쓴다. 표끼리는 열 제목만으로 같은 항목이라고 확정하지 않는다.
            scored = []
            for j in {place for word in one.keys for place in index[word]} - {i}:
                other = group[j]
                if one.entry.at == other.entry.at or one.heading and other.heading and one.heading.isdisjoint(other.heading):
                    continue  # 이름표끼리는 딸린 작업이나 제목도 겹쳐야 한다: 서로 다른 작업의 "가압 시간"
                common = one.own & other.keys | other.own & one.keys
                if common <= one.kinds | other.kinds:
                    continue
                # 이름말이 하나뿐이면 한쪽의 이름말이 모두 겹치고, 둘 다 시키는 문장은 아니어야 한다.
                if len(common) == 1 and (other.column and not other.named or one.entry.told and other.entry.told
                                         or not any(item.names and item.names <= common for item in (one, other))):
                    continue
                if all(item.entry.field == "길이" and _TOOL_SIZE.match(item.entry.after) for item in (one, other)):
                    continue  # 공구끼리는 _pairs가 견준다.
                if _told_together(one.entry, other.entry) or _incomparable(one.entry, other.entry):
                    continue
                scored.append((other.column or j, sum(weight[word] for word in common), j))
            for score, rows in _best_rows(scored):
                if all(_incompatible(one, group[j]) for j in rows):
                    found.update({(min(i, j), max(i, j)): score for j in rows if not _already_matched(items, settled, i, j)})
        used = Counter()
        for i, j in sorted(found, key=lambda pair: (-found[pair], pair)):
            written = [place for place in (i, j) if not group[place].column]
            if partners.elsewhere(group[i].entry, group[j].entry):
                continue
            if all(used[place] < VALUE_PAIRS for place in written):
                used.update(written)
                yield group[i].entry, group[j].entry


# "적용 모델: ZX-2", "대상 재료: PLA"
_COVERS = re.compile(r"^\W*(?:(?:적용|대상|해당)\s*[가-힣]{1,4}\s*[:：|]|(?:모델|제품|기종|형식|품번)명?\s*[:：])\s*([^|]+)$")


def _other_models(sections):
    """문서가 다루지 않는 모델의 행이 있는 자리. "적용 모델: ZX-2"가 있고 그 이름이 표의 한 행에만 나오면 같은 열에 다른 이름이 적힌 행이다."""
    def squeezed(text):
        return "".join(text.split()).casefold()

    covered = [found[1] for section in sections for line in section["text"].splitlines() if (found := _COVERS.match(line))]
    names = {squeezed(name) for text in covered for name in re.split(r"[,、/]|\s및\s", text)} - {""}
    others = set()
    for section in sections if names else ():
        for in_table, lines in groupby(enumerate(section["text"].splitlines(), 1), key=lambda line: "|" in line[1]):
            rows = [(number, [squeezed(cell) for cell in line.split("|")]) for number, line in lines] if in_table else []
            found = [(number, place) for number, cells in rows for place, cell in enumerate(cells) if cell in names]
            if len(found) != 1:
                continue
            (kept, place), = found
            others.update(f"{section['locator']} {number}행" for number, cells in rows[1:] if number != kept and len(cells) > place
                          and _is_name_cell(cells[place]) and not re.search("공용|공통|전체|모든", cells[place]))
    return others


def _converted(entry, like):
    """단위가 다르면 like의 단위로 바꾼 값: "2000 mL" → "2 L". 모델은 단위가 다르면 환산해서 같은 값이라고 잘못 읽는다."""
    (mine, theirs) = (list(_quantities(item.value)) for item in (entry, like))
    if len(mine) != 1 or len(theirs) != 1 or mine[0][1] != theirs[0][1]:
        return entry.value
    (_, _, *ends, unit), (_, _, *others, wanted) = mine[0], theirs[0]
    scale = Fraction(_MEASURE_SCALES[wanted][1])
    if Fraction(_MEASURE_SCALES[unit][1]) == scale:
        return entry.value
    for digits in range(3, 9):  # 셋으로 줄여 상대와 같아지면 더 자세히 적는다.
        shown = [f"{float(f'{float(end / scale):.{digits}g}'):f}".rstrip("0").rstrip(".") for end in ends]
        if [Fraction(end) * scale for end in shown] != others:
            break
    return f"{'~'.join(dict.fromkeys(shown))} {theirs[0][0]['unit']}"


def _in_chapter(entry):
    """모델에 보일 기록. 기계 이름이 장 제목에만 있으면 work 앞에 그 제목을 적는다."""
    record, title = entry.record(), entry.chapter.rpartition(" > ")[2]
    if title and not entry.machines <= _words(f"{entry.text} {entry.work}"):
        record["work"] = f"{title}: {entry.work}"
    return record


def _asked_pair(number, left, right, record):
    """모델에 보일 한 쌍. 오른쪽 값은 왼쪽 단위로 바꿔 적고, 경고 문구에는 원문의 값만 쓴다."""
    shown, value = record(right), _converted(right, left)
    if value != right.value:
        shown.update({part: re.sub(rf"(?<![\d.,]){re.escape(right.value)}", value, shown[part]) for part in ("value", "text", "work")})
    return {"id": number, "field": left.field, "left": record(left), "right": shown}


def _worth_asking_again(left, right):
    """대상이 같고 값이 정말 다른가. "소켓 렌치"와 "13 mm 소켓 렌치"는 한쪽이 더 자세할 뿐이다."""
    if left.written in right.written or right.written in left.written:
        return False
    return any((target := _target(one.work)) and _words(other.work).issuperset(target) for one, other in ((left, right), (right, left)))


def review_pdf(sections, owners, client):
    """원문에서 뽑은 두 근거의 관계만 모델에 묻고, 값·위치·검수 문구는 서버에서 만든다.

    모델이 다르다고 답하지 않은 쌍에는 경고를 내지 않는다. 표가 본문의 순번을 직접 가리켜 같은 번호끼리 견주는 쌍(anchored)만 예외다.
    """
    entries = [entry for section in sections for entry in _observations(section, owners)]
    chapters = _chapters(sections, owners)
    for entry in entries:
        entry.chapter = chapters[entry.at][0]
        if "|" in entry.text and not entry.step and not _target(entry.work):
            named = (word for word in entry.chapter.rpartition(" > ")[2].split() if not PLAIN_CHAPTER.fullmatch(word))
            entry.work = " ".join([*named, entry.work]).strip()  # "실린더 헤드 볼트 체결표" 아래의 "1차 | 20 N·m"
    others = _other_models(sections)
    if others:  # 다른 모델의 행은 숫자를 지워 견주지 않는다.
        sections = [{**section, "text": "\n".join(
            re.sub(r"\d[\d.,]*", "-", line) if f"{section['locator']} {number}행" in others else line
            for number, line in enumerate(section["text"].splitlines(), 1))} for section in sections]
    measured = list(_verified_measures(sections, owners))
    records = {(item.entry.at, item.entry.value): item.entry for item in measured}
    _name_machines([*entries, *(item.entry for item in measured)], chapters, client)
    partners = _Partners(measured)
    warnings, references, names, reported, asked = [], defaultdict(dict), _PartNames(client, records), set(), set()
    again, once = {}, set()  # 하나씩 다시 물을 쌍, 다시 묻기로 한 값의 자리와 항목

    def key_of(left, right):
        return frozenset((entry.at, entry.written) for entry in (left, right))

    def place_of(left, right):
        """같은 자리의 같은 숫자는 "22 mm 소켓"과 "22 mm"처럼 읽은 모양이 달라도 한 번만 묻는다."""
        return frozenset((entry.at, *re.findall(NUMBER, entry.written)[:1]) for entry in (left, right))

    def compared(pairs, prompt, subject, record, single=0):
        """모델에 물은 쌍과, 다르다고 했는지, 빈칸에 참고할 값이라고 했는지"""
        for batch in _batches(pairs, single):
            data = {"pairs": [_asked_pair(number, *pair, record) for number, pair in enumerate(batch, 1)]}
            try:
                result = client.run(prompt, data, ReviewSelection)
                _check_context(client)
            except LocalModelError:
                warnings.append(f"{batch[0][0].at}부터 {subject} 비교를 완료하지 못했습니다.")
                continue
            for number, (left, right) in enumerate(batch, 1):
                yield left, right, number in result.conflicts, number in result.references

    kept = [entry for entry in entries if entry.missing or entry.at not in others]
    # 여섯씩 물을 때 장 제목까지 적으면 모델이 제목만 보고 답한다. 제목은 하나씩 물을 때만 적는다.
    for left, right, conflict, reference in compared(_pairs(kept, partners), REVIEW_PROMPT, "관련 원문", Evidence.record):
        asked.add(place_of(left, right))
        if left.missing:
            if reference:
                references[left.at, left.field].setdefault(right.written, right)
        elif conflict and not _distinct_components(left, right) and (
                _same_review_subject(left, right) or not names.differ(left, right)):
            reported.add(key_of(left, right))
            _warn_conflict(left, right, warnings)
        elif not conflict and _worth_asking_again(left, right):  # 여섯씩 물은 답은 곁의 쌍에 따라 흔들린다.
            ends = {(entry.at, entry.field) for entry in (left, right)}
            if not ends & once:
                once |= ends
                again[key_of(left, right)] = left, right

    def candidates():
        yield from again.values()
        for left, right, anchored in _context_pairs(sections, owners, records, partners):
            key = key_of(left, right)
            asked.add(place_of(left, right))
            if key in reported or key in again or anchored and _agree(left, right):
                continue
            if anchored and not any(_BOUND.search(entry.text) for entry in (left, right)):
                _warn_conflict(left, right, warnings)
                reported.add(key)
            else:
                yield left, right
        for left, right in _verified_conflicts(sections, owners, measured, partners):
            if place_of(left, right) not in asked:
                yield left, right

    for left, right, conflict, _ in compared(candidates(), CONTEXT_PROMPT, "추가 설정값", _in_chapter, SINGLE_PAIRS):
        if conflict and not names.unlike(left, right):
            _warn_conflict(left, right, warnings)
    for entry in entries:
        if entry.missing:
            message = f"AI 검수: 값이 없음 · {entry.missing} · {entry.at}"
            if entry.value:
                message += f" 「{entry.value}」"
            for related in references[entry.at, entry.field].values():
                message += f" · 참고 {related.citation()}"
            _report(entry.step, message, warnings)
    return warnings
