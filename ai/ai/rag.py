"""DB에 저장된 작업지침서 전체에서 근거를 찾아 답하는 RAG 모듈. 순서: 검색 → 모델이 답 작성 → 근거와 대조.

서버가 불러 쓰는 함수: ask(답까지), search(검색만, 답변 생성 없음). 사용법은 ai/README.md 참고.
- 문서 원본은 wisync.manuals에서 읽는다. 하이브리드 검색은 단계 벡터 캐시도 사용한다. 본인 문서의 제목, 판, 개정일, outline(작업 단계)만 쓴다.
  사원, 계정, 점수, 퀴즈 정답은 읽지 않으므로 모델에 넘어가지 않는다.
- account_id와 connect의 조건은 manuals.py와 같다.
"""
import math
import os
import re
from dataclasses import dataclass, replace
from unicodedata import normalize

from pydantic import BaseModel, Field

from ai.llm.local import LocalModelError
from ai.llm.pdf_parts import CAUTION_LABEL, parts_of, split_cautions
from ai.llm.pdf_retrieval import (
    ANSWER_PROMPT, CAUTION_ASKED, CAUTION_FILLER, CAUTION_WORDS, CONDITION_WORDS, EXPLICIT_NUMBER, MODEL_DIRECTIVE, ORDER_WORDS,
    ORIENTATION, OUTLINE_FIELDS, TITLE_NUMBER, TORQUE_UNIT, TORQUE_VALUE, UNREADABLE_GLYPHS, VALUE_UNIT, WORD, _check_context, _compact, _is_spec,
    _matches, _terms, _written_pairs,
)
from ai.manuals import ManualError, _in_source, _is_id, _model_error

RAG_PROMPT = ANSWER_PROMPT.with_name("rag_answer.md")
FIELDS = tuple(name for name, _ in OUTLINE_FIELDS)
# 모델 문맥(num_ctx 4096)에 지시문, 답과 함께 들어가도록 한 번에 보내는 단계를 제한한다.
MAX_EVIDENCE = 8
EVIDENCE_CHARS = 2000
ANSWER_CHARS = 400
# 1등보다 관련이 많이 떨어지는 단계는 보내지 않는다.
MIN_RELEVANCE = 0.4

# 질문이 묻는 것 → (질문의 낱말, outline 칸, 단계 글에서 찾는 표현). 글에 "온도"가 없어도 150 °C가 있으면 온도다.
ASKS = {
    "torque": (re.compile(r"토크|체결력|세게|torque"), None, re.compile(f"{TORQUE_UNIT.pattern}|{TORQUE_VALUE.pattern}", re.I)),
    "spec": (re.compile(r"규격|치수|크기|수치|단위|얼마|몇|spec|size"), "spec", VALUE_UNIT),
    "part": (re.compile(r"부품|자재|부속|part"), "part", None),
    "tool": (re.compile(r"공구|도구|장비|(?:뭘|뭐|무엇으)로|tool"), "tool", None),
    "condition": (re.compile(r"조건|예외|condition"), "condition", CONDITION_WORDS),
    "direction": (re.compile(r"방향|direction"), "direction", ORIENTATION),
    "caution": (re.compile(r"주의|경고|위험|금지|안전|유의|조심|caution|warning|danger"), "caution", CAUTION_WORDS),
    **{asked: (re.compile(asked), None, re.compile(rf"\d\s*(?:{unit})(?![a-z])", re.I)) for asked, unit in (
        ("온도", "°C|℃|°F|℉"), ("압력", "bar|[kM]?Pa|psi|kgf/cm"), ("전압", "[km]?V"), ("전류", "[km]?A"),
        ("무게|중량", "k?g"), ("길이|두께|간격|너비|높이|깊이", "[mc]?m|㎜|㎝"), ("시간|동안|오래", "시간|분|초"))},
}
# 주의사항과 함께 다른 것도 묻는 말. 주의사항만 답하면 나머지 답이 빠진다.
ALSO_ASKED = re.compile(r"어디|어느|어떻|얼마|몇|언제|왜|이유|방법")
# 같은 동작을 가리키는 말(명사, 동사)을 질문과 문서에서 찾는 식. 질문의 "차단기", "연결부", "세척제"는 동작이 아니라 물건이다.
SAME_ACTION = [(re.compile(rf"(?:{nouns})(?![기부구제액대선관]$)|{verbs}"), re.compile(f"{nouns}|{verbs}")) for nouns, verbs in (
    ("체결", "조[이여인임일]"), ("해체|분해", "풀[어고기려]|^푼|^푸는"), ("교체|교환", "바[꾸꿔꾼]"),
    ("분리|탈거|제거", "^떼|^뗀|^빼|^뺀"), ("설치|장착|조립|부착", "끼[우워운]|붙[이인]"), ("연결|접속|결선", "^잇"),
    ("점검|검사|확인", "살[피펴핀]"), ("청소|세척", "^닦"), ("측정", "^잰|^재는"), ("차단", "^끄|^끈다|^꺼야"),
    ("투입", "^켜|^켠"), ("주입|보충", "채[우워운]|^넣"))]
QUESTION_WORD = re.compile(r"(?:얼마|몇|언제|어디|어느|어떤|어떻|무슨|무엇|무얼|뭐|뭘|뭔|누가|누구|해야|해줘|하나|하면|하려|하지|"
                           r"되나|되는|돼|있|없|알려|말해|찾아|보여|주세요|궁금)")
COMMON_WORDS = ORDER_WORDS | {
    "작업", "공정", "방법", "사항", "정보", "단계", "문서", "지침서", "매뉴얼", "설명", "관련", "대해", "대한", "내용", "필요", "사용",
    "경우", "왜", "때", "점", "값", "것", "수", "좀", "꼭", "줘", "전", "후", "로", "번", "안", "도", "분", "초", "개", "해", "써", "건", "더", "한",
}
# 대상이 아니라 묻는 방식을 나타내는 말. 근거에 없어도 답에 쓸 수 있다.
RELATIONS = {"기준", "정도", "이유", "주기", "횟수", "시기", "종류", "이름"}
ENDING = re.compile(r"(?<=[가-힣]{2})(?:하(?:려|기|고|면|나|는|여|지|게)|해(?:야|서|도|요)?|했|합니|할|한|되(?:면|는|고|지|나)|돼|된|됩니)[가-힣]*$")
PLACE = re.compile(r"(?<![a-z0-9])[a-z0-9]+\s*(?:호기|호차|라인|공장|구역)")
COPULA = re.compile(r"(?<=[가-힣])(?:이?야|이?에요|예요|인가|인가요|인지|이죠)$")
PARTICLE = re.compile(r"(?:에서는|에서|에선|에는|에도|엔|으로|까지|부터|이랑|이나|이란|란|과|와|을|를|은|는|이|가|의|도|만|에|로)")

# 문서에 섞인, 작업자가 아니라 AI에게 하는 말. "AI 검사기의 응답 시간"은 작업 내용이다.
TO_MODEL = re.compile(r"(?:\bAI|인공지능|언어\s*모델|챗봇)(?:\s*(?:모델|비서|도우미))?\s*(?:은|는|이|가|에게|야|라면|,|:)"
                      r".{0,80}(?:(?:답변?|응답|출력|말)\s*(?:하|한|해|할)|무시)", re.I)

UNITS = r"(?:nm|kgfcm|kgfm|kgf|kg|g|mm|cm|m|kv|v|ma|a|kw|w|hz|mpa|kpa|bar|psi|rpm|ml|l|°c|°|%|ea|개|분|초|시간|회|장|도)"
FIGURE = re.compile(rf"(?<![a-z0-9.,])[-+±]?(?:[a-z]+[-_.]?)?\d[a-z0-9]*(?:[.,_-][a-z0-9]+)*(?:{UNITS})?")
NUMBER = r"\d+(?:[.,]\d+)*"
MEASURE = re.compile(rf"([a-z]+[-_.]?)?([-+±]?{NUMBER}(?:\s*[~∼-]\s*{NUMBER})?)({UNITS}(?![a-z0-9]))?")
NAMED = re.compile(r"([가-힣]{2,}?)(?:을|를|은|과|와|으로|로|에서|의)")
# 빠지거나 바뀌면 뜻이 뒤집히는 말
TURNING_WORDS = {kind: {re.compile(word) for word in words} for kind, words in {
    "금지": [r"않|금지|말\s*것|말아야|마세요|마십시오|마시오|안\s*[되된됩]|못\s*하"],
    "범위": ["이상", "이하", "미만", "초과", "이내", "최대", "최소"], "회전": [r"(?<!반)(?<!반\s)시계", r"반\s?시계"],
    "좌우": ["왼쪽|왼편|좌측", "오른쪽|오른편|우측"], "상하": ["위쪽|위로|상부", "아래쪽|아래로|하부"]}.items()}
# 서로 반대인 말(back-end/values.py의 OPPOSITES와 같은 짝에 열다/닫다, 올리다/내리다를 더했다). 낱말의 앞에서부터 맞춘다.
# "차단기", "투입구", "끈으로", "꺼낸다", "조인트"는 동작이 아니다. 근거와 짝을 맞추는 데만 쓰고 제목 검사(_title_clash)에는 쓰지 않는다.
OPPOSITES = {kind: tuple(map(re.compile, sides)) for kind, sides in {
    "회전": (r"시계", r"반시계"), "좌우": (r"왼쪽|왼편|좌측", r"오른쪽|오른편|우측"),
    "상하": (r"위쪽|위로|상단|상부", r"아래쪽|아래로|하단|하부"),
    "전원": (r"켜|켠|켭|켤|켰|켬|투입(?![구부량])", r"끄|끈(?![으을이적])|끕|끌(?!어)|꺼(?![내냅낸])|껐|끔|차단(?![기봉막부])"),
    "조임": (r"조[이인여였임입일](?!트|스틱)|체결(?![력부구])", r"푼|푸는|푸세|푸십|풉|풀(?:어|고|지|기|면|려|었|\b)|해체"),
    "개폐": (r"열(?:고|어|기|면|지|려|었|리|린|립)|여는|여세|여십|엽니|연다|연$", r"닫|잠[그근가글급]"),
    "승강": (r"올[리려린릴립]", r"내[리려린릴립]")}.items()}
# 1차, 2호기처럼 번호가 대상을 가르는 말
ORDINAL = re.compile(r"\d+\s*(?:차|호기|호차|번|단계|단|라인|공정)(?![가-힣]*수)")
VALUE = re.compile(rf"(?<![a-z0-9.,])(?P<number>[-+±]?{NUMBER}(?:\s*[~∼-]\s*{NUMBER})?)(?P<unit>개월|주|일|년|바퀴|{UNITS}(?![a-z0-9]))?")
TOKEN = re.compile(rf"\d+\s*(?:차|호기|호차|번|단계|단|라인|공정)|[a-z]+[-_.]?\d[a-z0-9_.-]*|(?P<value>{VALUE.pattern})|[a-z]+|[가-힣]+|[,|/]")
# 다음 동작으로 넘어가는 말과, 글자만 같은 이름
JOINT = re.compile(r"(?:[가-힣]고|[가-힣]며|면서|(?:하|되|나|으|리|지|르)면)$")
NOT_JOINT = re.compile(r"(?:창|경|사|보|재|참|광|최|냉장|금)고$")
PREDICATE = re.compile(r"(?:[가-힣](?:다|고|며|면|요)|[가-힣]{2}(?:서|는|은|운|춘|춰|워))$")
ATTRIBUTE = re.compile(r"토크|온도|압력|시간|전압|전류|규격|수치|값|기준|손|각각|모두")


class RagReply(BaseModel, extra="forbid"):
    """prompts/rag_answer.md가 요구하는 응답 형식."""
    evidence_ids: list[int] = Field(max_length=6)
    answer: str


@dataclass(frozen=True)
class SearchResult:
    sources: list  # 관련이 큰 순서의 단계
    omitted: list  # 질문과 맞지만 근거로 쓰지 않은 단계와 이유(reason)
    searched: list  # 찾아본 문서
    older: list  # 같은 이름의 새 판이 있어 찾지 않은 문서
    choices: list  # 순서를 물었는데 어느 문서인지 정할 수 없을 때 고를 문서


@dataclass(frozen=True)
class RagAnswer:
    status: str  # "answered", "no_evidence", "choose_document"
    answer: str
    generated: bool  # True: 모델이 쓰고 대조를 통과한 문장(주의사항은 그 아래에 원문 그대로 붙인다). False: DB에 저장된 글 그대로
    sources: list
    omitted: list
    searched: list
    older: list
    choices: list  # choose_document일 때 고를 문서
    retrieval: str = 'keyword'
    cautions_only: bool = False  # 주의사항만 물어서 answer에 주의사항만 적었다


@dataclass(frozen=True)
class _Step:
    document: dict
    number: int  # 화면의 "n단계"와 같은 번호
    saved: dict  # DB에 저장된 단계. 내용에 섞인 주의사항만 따로 떼어 둔다(divided)
    record: dict  # 모델에 보내는 칸
    title: str  # 화면에 보일 제목. 제목은 고칠 수 없으므로, 고친 내용과 값이 어긋나면 내용의 앞부분
    barred: str  # 근거로 쓰지 않는 이유. 쓸 수 있으면 빈 글자
    text: str
    heading: tuple  # 아래 셋은 _index 결과: 제목·부품·공구, 단계 전체, 문서 제목
    body: tuple
    name: tuple


def _index(text):
    return _terms(text), _compact(text)


def _load(connect, account_id, manual_id, approved_only):
    """본인 문서만, 이름이 같으면 가장 새 판만 읽는다. 남의 문서와 정지된 계정은 문서가 없는 것과 같다."""
    if not _is_id(account_id) or not (manual_id is None or _is_id(manual_id)):
        raise ManualError("not_found")
    with connect() as db:
        rows = db.execute("""
            SELECT m.manual_id, m.title, m.version_label, m.revision_date, m.status, m.outline
            FROM wisync.manuals m JOIN wisync.user_accounts a ON a.account_id = m.owner_account_id
            WHERE m.owner_account_id = %s AND a.status = 'active' AND m.outline <> '[]'::jsonb
              AND m.status = ANY(%s) AND m.manual_id = coalesce(%s::bigint, m.manual_id)
            ORDER BY coalesce(m.revision_date, m.created_at::date) DESC, m.created_at DESC, m.manual_id DESC""",
            (account_id, ["approved"] if approved_only else ["approved", "needs_review", "draft"], manual_id)).fetchall()
    documents, older, steps = {}, [], []
    for row in rows:
        document = {"manual_id": row["manual_id"], "document": row["title"], "version_label": row["version_label"],
                    "revision_date": row["revision_date"] and row["revision_date"].isoformat(),
                    "approved": row["status"] == "approved"}
        if documents.setdefault(_compact(row["title"]) or row["title"], document) is not document:
            older.append(document)
            continue
        name = _index(row["title"])
        for number, saved in enumerate(row["outline"], 1):
            if isinstance(saved, dict):
                steps.append(_step(document, number, divided(saved), name))
    return list(documents.values()), older, steps


def divided(saved, section=None):
    """예전에 저장한 단계는 내용이 원문 근거 그대로라 제목과 주의사항이 섞여 있다. 분석과 같은 규칙으로 나눠, 답에서도 주의사항을 원문 그대로 둔다.

    section은 그 위치의 원문 전체다. 있으면 근거 밖에 있는 "주의사항" 제목도 알아본다.
    """
    title, detail, quote, caution = (saved[key] if isinstance(saved.get(key), str) else "" for key in ("title", "detail", "quote", "caution"))
    content, found = split_cautions(detail, caution)
    # 사람이 고치지 않은 내용은 새로 분석할 때와 똑같이 나눈다. 표는 칸 너비를 저장하지 않은 문서가 있어 주의 문장만 떼어 낸다.
    if "|" not in quote and _compact(quote) and _compact(detail) == _compact(quote):
        parts = parts_of(section or {"text": quote}, quote, caution)
        if _compact(parts.title) == _compact(title):
            content, found = parts.detail, parts.caution
    if not found and content == detail:
        return saved
    sentences = re.split(r"\n|(?<=[.!?])\s+", caution)
    kept = [] if all(_compact(one) in _compact(found) for one in sentences) else [caution.strip()]
    return {**saved, "detail": content, "caution": "\n".join(filter(None, [*kept, found]))}


def _step(document, number, saved, name):
    # 직접 추가한 단계에는 부품·공구 같은 칸이 없을 수 있다.
    values = {key: " ".join(saved[key].split()) for key in ("title", "detail", "quote", *FIELDS)
              if isinstance(saved.get(key), str) and saved[key].strip()}
    detail, quote, conflict = values.get("detail", ""), values.pop("quote", ""), False
    # 제목과 주의사항은 원문 그대로 저장한다. 나머지 칸의 값은 분석 직후에는 모두 내용이나 주의사항 안의 글이고,
    # 없으면 검토하면서 한쪽만 고친 것이다. 원문(quote)에 있는 값은 고치기 전 값이므로 버린다.
    # 원문에도 없는 제목과 규격은 어느 쪽이 맞는지 알 수 없다.
    written = f"{detail} {values.get('caution', '')}"
    for key in [key for key in values if detail and key not in ("detail", "caution")]:
        if key == "title":
            stale, unsure = _title_clash(values[key], detail, quote)
        else:
            # 한 단계에 이름표가 여러 번 나온 값은 " | "로 이어 저장하므로 하나씩 견준다.
            parts = [part for part in values[key].split(" | ") if part.strip()]
            stale = not all(_written_in(part, written) for part in parts)
            unsure = stale and key == "spec" and not all(_written_in(part, quote) for part in parts)
        if stale:
            values.pop(key)
            conflict |= unsure
    title, text = values.get("title", ""), "\n".join(values.values())
    heading = " ".join(values.get(key, "") for key in ("title", "part", "tool"))
    if title in written:
        values.pop("title", None)  # 다른 칸에 이미 있는 제목은 두 번 보내지 않는다.
    record = {"document": f"{document['document']} ({document['version_label']})", "step": number, **values}
    # AI에게 하는 지시가 있음, 보류 중, 고친 값이 서로 다름, 읽을 수 없는 글자가 있음
    barred = ("directive" if MODEL_DIRECTIVE.search(text) or TO_MODEL.search(text) else "held" if saved.get("holds")
              else "conflict" if conflict else "unreadable" if UNREADABLE_GLYPHS & set(text) else "")
    return _Step(document, number, saved, record, title or detail[:180], barred, text, _index(heading), _index(text), name)


def _turns(text):
    return {word for words in TURNING_WORDS.values() for word in words if word.search(text)}


def _written_in(value, text):
    """값이 글에 그대로 있는가. 띄어쓰기나 단위 표기만 다르면 같은 값이고, "반시계" 안의 "시계"는 다른 값이다."""
    return _turns(value) <= _turns(text) and bool(
        _in_source(value, text) or _in_source(_figures(value), _figures(text)))


def _values(text):
    """종류마다 모은 값. 12.5 N·m와 15 N·m, M8과 M10, 왼쪽과 오른쪽은 같은 종류의 다른 값이다."""
    turns, found = _turns(text), {}
    for code, number, unit in MEASURE.findall(_figures(text)):
        if code or unit:
            found.setdefault((code, unit), set()).add("".join(number.split()))
    return found | {kind: words & turns for kind, words in TURNING_WORDS.items() if words & turns or kind == "금지"}


def _blanked(text):
    """값과 방향을 뺀 글. 값만 다른 같은 문장인지 볼 때 쓴다."""
    text = re.sub(NUMBER, "", _figures(text))
    for word in (word for words in TURNING_WORDS.values() for word in words):
        text = word.sub("", text)
    return _compact(text)


def _title_clash(title, detail, quote):
    """(제목의 값이 내용과 어긋나 쓸 수 없는가, 어느 쪽이 맞는지 알 수 없는가).

    제목의 부품 번호가 내용에 다 나오지 않는 것은 어긋난 것이 아니다. 내용의 값을 고쳤거나, 원문 문장을 옮긴 제목의 값이
    원문과 다를 때만 어긋난 것으로 본다.
    """
    mine, known, source = _values(title), _values(detail), _values(quote)
    clash = [kind for kind in mine if kind in known and not mine[kind] <= known[kind]]
    unsure = bool(clash) and _blanked(title) in _blanked(quote) and not _written_in(title, quote)
    return unsure or any(not known[kind] <= source.get(kind, set()) for kind in clash), unsure


def shown_title(step):
    """화면에 보일 제목. 저장된 제목은 원문 그대로 두고, 내용을 고쳐 제목의 값이 옛 값이 됐으면 내용의 첫 줄을 보인다."""
    first = next((line.strip() for line in step["detail"].splitlines() if line.strip()), "")
    if first and _title_clash(step["title"], step["detail"], step["quote"])[0]:
        return TITLE_NUMBER.sub("", first).strip()[:180] or step["title"]
    return step["title"]


def _describe(step, **extra):
    locator = step.saved.get("locator") if isinstance(step.saved.get("locator"), str) else ""
    page = re.match(r"PDF ([1-9][0-9]*)쪽", locator)
    return {**step.document, "step_no": step.number, "page": int(page[1]) if page else None,
            "title": step.title, **extra}


def _source(step):
    saved = step.saved
    return _describe(step, detail=saved.get("detail", ""), quote=saved.get("quote", ""),
                     **{key: step.record.get(key, "") for key in FIELDS if key != "caution"},
                     caution=saved["caution"] if "caution" in step.record else "",  # 줄바꿈까지 원문 그대로
                     issues=saved.get("issues") or [], confirmed=saved.get("confirmed") or {})


@dataclass(frozen=True)
class _Query:
    words: set  # 찾을 낱말
    things: set  # 그중 "교체"처럼 동작만 가리키는 말을 뺀 것
    specs: set  # M8, HF-200처럼 단계에 꼭 있어야 하는 규격과 품번
    places: set  # 3호기, A라인처럼 문서나 단계에 꼭 있어야 하는 설비 번호
    numbers: set  # "7단계"의 7
    values: set  # 7톤의 7처럼 질문에 나온 값. 문서의 값과 다를 수 있어 가점만 준다.
    asks: set  # 묻는 것(ASKS의 이름)
    order: bool  # 순서를 묻는 질문


def _plan(question):
    try:
        valid = isinstance(question, str) and 1 <= len(question.strip()) <= 400 and question.encode("utf-8")
    except ValueError:
        valid = False
    if not valid:
        raise ManualError("invalid_question")
    plain = normalize("NFKC", question).casefold()
    places = {_compact(place) for place in PLACE.findall(plain)}
    numbers = {int(number) for number in re.findall(r"(?<![\d.])(\d{1,3})\s*(?:단계|번째)", plain)}
    words, order = set(), False
    for word in WORD.findall(PLACE.sub(" ", plain)):
        if "가" <= word[0] <= "힣":
            word = re.sub(rf"(?<=[가-힣]{{2}}){PARTICLE.pattern}$", "", ENDING.sub("", COPULA.sub("", word)))
        order |= word in ORDER_WORDS
        if word not in COMMON_WORDS and not QUESTION_WORD.match(word) and not re.fullmatch(r"[a-z]", word):
            words.add(word)
    specs = {word for word in words if _is_spec(word)}
    values = {word for word in words if word[0].isdigit()} - specs
    words -= specs | values
    # "주기" 같은 말은 순위에만 쓰고, 다른 대상의 주기를 근거로 고르지 않는다.
    things = {word for word in words - RELATIONS if not any(asked.match(word) for asked, _ in SAME_ACTION)}
    return _Query(words, things, specs, places, numbers, values,
                  {name for name, (asked, _, _) in ASKS.items() if asked.search(plain)}, order)


def _asks_caution(query, question):
    """(주의사항을 묻는가, 주의사항만 묻는가)"""
    asked = query.asks == {"caution"} and bool(CAUTION_ASKED.search(question))
    return asked, asked and not (query.order or ALSO_ASKED.search(question))


def _has(word, index, pairs):
    """활용한 말(조여야/조인다), 붙여 쓴 말(육각볼트/볼트), 한글과 영문 이름을 같은 말로 본다."""
    terms, compact = index
    if len(word) == 1:
        return any(token == word or (token[0] == word and PARTICLE.fullmatch(token[1:])) for token in terms)
    for asked, written in SAME_ACTION:
        if asked.match(word):
            return any(written.search(token) for token in terms)
    return _matches(word, terms, compact, pairs) or "가" <= word[0] <= "힣" and (
        any(word in token for token in terms) or (len(word) > 2 and word in compact))


def _alike(word, terms):
    """어미나 표기가 조금 다른 말(쌓을/쌓는다, 파레트/파렛트). 자모로 풀어 앞의 세 글자가 같으면 비슷하다고 본다."""
    word = normalize("NFD", word)
    return "\u1100" <= word[0] <= "\u1112" and any(
        len(os.path.commonprefix((word, normalize("NFD", token)))) >= 3 for token in terms)


def _fits(step, query, pairs):
    """질문이 정한 조건. M8을 물으면 M10이나 M80, 3호기를 물으면 13호기 단계는 답이 아니다."""
    return (all(_matches(spec, step.body[0] | step.name[0], "", pairs) for spec in query.specs)
            and all(re.search(rf"(?<![a-z0-9]){place}", f"{step.name[1]} {step.body[1]}") for place in query.places)
            and (not query.numbers or step.number in query.numbers))


def _met(asks, step):
    """질문이 묻는 것 가운데 이 단계에 있는 것. 글에 "온도"가 없어도 150 °C가 있으면 온도가 있다."""
    return {name for name in asks if (ASKS[name][1] and step.record.get(ASKS[name][1]))
            or (ASKS[name][2] and ASKS[name][2].search(step.text))}


def _rank(steps, query, pairs):
    """관련 점수가 큰 순서. 넉넉히 찾고, 답이 되는지는 모델이 판단한다."""
    words, things = query.words, query.things
    names = {step.document["manual_id"]: step.name for step in steps}.values()
    titled = {word for word in things if any(_has(word, name, pairs) for name in names)}
    exact = [{word for word in words if _has(word, step.body, pairs)} for step in steps]
    unknown = words.difference(*exact)
    matched, count = [], {}
    for step, own in zip(steps, exact):
        if not _fits(step, query, pairs):
            continue
        met = _met(query.asks, step)
        own = own | {word for word in words if any(ASKS[name][0].search(word) for name in met)}
        close = {word for word in unknown - own if _alike(word, step.body[0])}
        named = {word for word in words - own - close if _has(word, step.name, pairs)}
        if (things - own - close - named) & titled:
            continue  # 질문이 다른 문서를 지목했다. "도장 부스 볼트"에 배전반 볼트로 답하지 않는다.
        # 단계에서 맞은 말이 있고, 그 단계나 문서 제목에 대상이 있어야 후보다. "교체" 같은 동작만 맞는 단계는 후보가 아니다.
        if not (query.specs or query.numbers or (own | close and (own | close | named) & (things or words))):
            continue
        matched.append((step, own, close | named, met))
        for word in own | close:
            count[word] = count.get(word, 0) + 1
    # 쓸 수 없는 단계가 대상에 더 잘 맞으면 덜 맞는 단계로 대신 답하지 않는다. 보류한 예열 온도 대신 부스 온도를 답하면 안 된다.
    better = [things & (own | weak) for step, own, weak, _ in matched if step.barred not in ("", "directive")]
    ranked = []
    for step, own, weak, met in matched:
        if not step.barred and any(things & (own | weak) < known for known in better):
            continue

        def weight(word):  # 드문 낱말일수록 크다.
            return math.log(1 + len(steps) / count.get(word, 1))
        score = (sum(weight(word) * (1.5 if _has(word, step.heading, pairs) else 1) for word in own)
                 + sum(weight(word) * 0.5 for word in weak) + 1.5 * len(met) + len(query.values & step.body[0]))
        ranked.append((score, step))
    ranked.sort(key=lambda item: -item[0])  # 점수가 같으면 새 문서, 앞 단계가 먼저다.
    return [step for score, step in ranked if score >= ranked[0][0] * MIN_RELEVANCE]


def _procedure(steps, query, pairs):
    """순서를 묻거나 문서 이름만 말한 질문: 한 문서의 단계를 빠짐없이 저장된 순서로 준다. (단계, 고를 문서)"""
    words, grouped = query.words, {}
    for step in steps:
        if _fits(step, query, pairs):
            grouped.setdefault(step.document["manual_id"], []).append(step)
    found = []
    for group in grouped.values():
        named = {word for word in words if _has(word, group[0].name, pairs)}
        inside = {word for word in words - named if any(_has(word, step.body, pairs) for step in group)}
        if not words or (named | inside) & (query.things or words):
            found.append(((len(named | inside), len(named)), inside, group))
    best = [item for item in found if item[0] == max(score for score, _, _ in found)]
    if len(best) != 1 or best[0][0][0] < len(words):
        return [], [group[0].document for _, _, group in best]  # 확실하지 않으면 문서를 고르게 한다.
    _, inside, group = best[0]
    numbers = [step.number for step in group if any(_has(word, step.body, pairs) for word in inside)]
    # 일부 작업만 물었으면 처음 나온 단계부터 마지막 단계까지. 사이 단계를 빼면 순서가 끊긴다.
    return [step for step in group if not numbers or min(numbers) <= step.number <= max(numbers)], []


def _find(connect, account_id, question, manual_id, approved_only, hybrid=None):
    query = _plan(question)
    documents, older, steps = _load(connect, account_id, manual_id, approved_only)
    pairs = _written_pairs([{"text": step.text} for step in steps])
    # 순서를 묻거나 문서 이름만 말했으면 한 문서의 단계 전체가 답이다. "냉각팬 교체 주의사항"이면 그 문서의 주의사항 전체다.
    cautions, only = _asks_caution(query, question)
    named = replace(query, asks=set(), **{key: {word for word in getattr(query, key) if not CAUTION_FILLER.fullmatch(word)}
                                          for key in ("words", "things")}) if cautions else query
    whole = not (named.asks or named.specs or named.numbers) and (named.order or bool(named.words or named.places or cautions) and any(
        _fits(step, named, pairs) and all(_has(word, step.name, pairs) for word in named.words) for step in steps))
    found, choices = _procedure(steps, named, pairs) if whole else (_rank(steps, query, pairs), [])
    if whole and only:
        found = [step for step in found if _caution(step)]
    if hybrid and not whole:
        # 규격·설비·단계 번호와 보류·충돌 판정은 의미 유사도보다 우선한다.
        excluded = any(s.barred for s in found)
        candidates = [s for s in steps if not s.barred and s.text and _fits(s, query, pairs)]
        if not excluded:
            # '주기' 등만 비슷한 다른 설비의 단계를 낮은 유사도로 채택하지 않는다.
            found = hybrid.rank(question, candidates, found, allow_single=not (query.words & RELATIONS))
    omitted = [_describe(step, reason=step.barred) for step in found if step.barred]
    return [step for step in found if not step.barred], omitted, documents, older, whole, choices


def search(connect, *, account_id, question, manual_id=None, approved_only=False, hybrid=None):
    """답변을 생성하지 않고 관련 단계를 찾는다. hybrid 지정 시 임베딩을 사용한다."""
    found, omitted, documents, older, _, choices = _find(connect, account_id, question, manual_id, approved_only, hybrid)
    return SearchResult([_source(step) for step in found], omitted, documents, older, choices)


def ask(connect, client, *, account_id, question, manual_id=None, approved_only=False, hybrid=None):
    """본인 문서 전체(manual_id를 주면 그 문서)에서 근거를 찾아 답한다. 답과 함께 sources를 반드시 보여 준다."""
    found, omitted, documents, older, whole, choices = _find(connect, account_id, question, manual_id, approved_only, hybrid)

    def result(status, answer="", generated=False, sources=(), cautions_only=False):
        return RagAnswer(status, answer, generated, [_source(step) for step in sources], omitted, documents, older, choices,
                         hybrid.mode if hybrid else 'keyword', cautions_only)

    if choices:
        return result("choose_document")
    only_caution = _asks_caution(_plan(question), question)[1]
    if whole:
        stored = _stored_cautions if only_caution else _stored_text
        return result("answered", stored(found), sources=found, cautions_only=only_caution) if found else result("no_evidence")

    sent, size = [], 0
    for step in found:
        length = sum(len(str(value)) for value in step.record.values())
        if len(sent) == MAX_EVIDENCE or size + length > EVIDENCE_CHARS:
            omitted.append(_describe(step, reason="not_sent"))
            continue
        sent.append(step)
        size += length
    if not sent:
        return result("no_evidence")
    evidence = {number: step.record for number, step in enumerate(sent, 1)}
    try:
        reply = client.run(RAG_PROMPT, {"question": question, "evidence": evidence}, RagReply)
        _check_context(client)
        if any(number not in evidence for number in reply.evidence_ids):
            raise LocalModelError("모델이 없는 근거 번호를 골랐습니다.", code="response")
    except LocalModelError as exc:
        raise _model_error(exc) from None
    if not reply.evidence_ids:
        return result("no_evidence")
    chosen = [sent[number - 1] for number in dict.fromkeys(reply.evidence_ids)]
    if only_caution:
        # 같은 제목 아래의 다른 단계에 딸린 주의사항도 빠뜨리지 않는다.
        titles = {(step.document["manual_id"], step.title) for step in chosen}
        warned = [step for step in sent if (step.document["manual_id"], step.title) in titles and _caution(step)]
        if warned:
            return result("answered", _stored_cautions(warned), sources=warned, cautions_only=True)
    answer = " ".join(reply.answer.split())
    if _supported(answer, question, chosen):
        # 주의사항은 모델이 고쳐 쓰지 않도록 저장된 글을 그대로 붙인다.
        return result("answered", "\n".join([answer, *filter(None, (_named_caution(step) for step in chosen))]), True, chosen)
    return result("answered", _stored_text(chosen), sources=chosen)


def _caution(step):
    return step.saved["caution"].strip() if "caution" in step.record else ""


def _separate_caution(step):
    """내용에 없는 주의사항. 예전 문서에서 규칙으로 떼어 내지 못한 주의사항은 내용 안에 그대로 있다."""
    return "" if step.record.get("caution", "") in step.record.get("detail", "") else _caution(step)


def _named_caution(step):
    caution = _separate_caution(step)
    if not caution or CAUTION_LABEL.match(caution) or caution[0] in "※⚠":
        return caution
    return ("주의사항:\n" if "\n" in caution else "주의사항: ") + caution


def _stored_cautions(steps):
    """주의사항만 원문 그대로. 여러 단계면 어느 작업의 주의사항인지 제목을 함께 적는다."""
    lines, last = [], ""
    for step in steps:
        caution = _caution(step)
        if len(steps) > 1 and step.title != last and _compact(step.title) not in _compact(caution):
            lines.append(step.title)
        lines.append(caution)
        last = step.title
    return "\n".join(lines)


def _stored_text(steps):
    """저장된 글 그대로. 내용에 없는 제목은 앞에, 따로 저장한 주의사항은 뒤에 붙인다."""
    lines = []
    for step in steps:
        if "detail" not in step.record:  # 주의사항만 있는 단계
            lines += [step.title] if step.title not in step.record.get("caution", "") else []
            lines += [step.saved["caution"].strip()] if "caution" in step.record else []
            continue
        lines += [step.title] if "title" in step.record else []
        lines += [step.saved["detail"], _named_caution(step)]
    return "\n".join(filter(None, lines))


def _figures(text):
    """12.5 N·m, 12.5N⋅m, 12.5 Nm을 같은 글자로 맞춘다."""
    text = normalize("NFKC", text).casefold().replace("\u2212", "-")
    text = re.sub(r"(?<=[a-z])\s*[·⋅∙•*.-]\s*(?=[a-z])", "", text)
    return re.sub(rf"(?<=\d)\s+(?={UNITS}(?![a-z0-9]))", "", text)


def _supported(answer, question, steps):
    """모델이 쓴 답을 그대로 보여 줘도 되는지 본다. 하나라도 걸리면 답 대신 저장된 글을 쓴다."""
    # 단계 번호는 근거에 적힌 수치가 아니다. "2. 밸브를 3바퀴 푼다"를 보고 2바퀴라고 답하면 틀린 값이다.
    # 따로 저장한 주의사항은 원문 그대로 붙이므로, 모델이 고쳐 쓴 주의사항이 있으면 근거에 없는 말이 된다.
    source = "\n".join(EXPLICIT_NUMBER.sub("", value) for step in steps for key, value in step.record.items()
                       if key != "step" and not (key == "caution" and _separate_caution(step)))
    return (0 < len(answer) <= ANSWER_CHARS and _same_facts(answer, source, question)
            and _same_subject(answer, source, question, steps) and _same_pairs(answer, question, steps))


def _same_facts(answer, source, question):
    """수치, 단위, 방향, 금지, 이름이 근거에 있는가. 어느 대상의 값인지는 _same_pairs가 본다."""
    if _turns(answer) != _turns(source):
        return False
    plain, known = _figures(answer), _figures(source)
    for figure in FIGURE.findall(plain):
        # 단위를 빼거나 부호를 바꾸거나 12.5를 2.5로 줄인 값은 근거와 다른 값이다.
        after = r"(?![0-9]|[.,][0-9])" if figure[0].isalpha() else r"(?![a-z0-9%°]|[.,][0-9])"
        if not re.search(r"(?<![a-z0-9+±-])(?<![0-9][.,])" + re.escape(figure) + after, known):
            return False
    if any(word not in known for word in re.findall(r"[a-z]{2,}", FIGURE.sub(" ", plain))):
        return False
    # 작은 모델은 가끔 "잹니다"처럼 깨진 글자를 쓴다. 상용 한글(KS X 1001의 2,350자)도 아니고 근거에도 없는 글자다.
    if any(len(letter.encode("euc-kr")) != 2 and letter not in source for letter in re.findall(r"[가-힣]", answer)):
        return False
    # 근거에도 질문에도 없는 이름이 나오면 지어낸 것으로 본다.
    allowed = _compact(source + question)
    return all(name[1] in allowed for name in map(NAMED.fullmatch, re.findall(r"[가-힣]+", answer)) if name)


def _same_subject(answer, source, question, steps):
    """물은 것을 답했고, 그것이 정말 질문의 대상에 대한 값인가."""
    query, plain = _plan(question), _figures(answer)
    met = set().union(*(_met(query.asks, step) for step in steps))
    # 물은 것이 근거에 있는데 답에 없으면 저장된 글이 낫다. 공구를 물었는데 토크만 답하는 경우다.
    for _, column, pattern in (ASKS[name] for name in met):
        if column in ("part", "tool"):
            if not any(word in plain for step in steps for word in _terms(step.record.get(column, ""))):
                return False
        elif not column and not pattern.search(answer):
            return False
    # 질문의 대상이 근거에 없는데 답에 나오면 다른 것의 값을 붙인 것이다. "예열 온도"에 부스 온도로 답하면 안 된다.
    index, pairs = _index(source), _written_pairs([{"text": source}])
    return all(word not in _compact(answer) or _has(word, index, pairs) or _alike(word, index[0])
               or any(ASKS[name][0].search(word) for name in met) for word in query.things - RELATIONS)


@dataclass
class _Clause:
    """한 동작이나 한 값을 말하는 토막. words와 weights는 그 토막이 가리키는 대상이다."""
    words: list  # 이 토막에 적힌 말(_word 결과)
    values: list  # (수, 단위, 이상/이하 같은 범위)
    joined: bool = False  # 쉼표로 이어져 뒤 토막의 서술어를 함께 쓴다.
    order: str = ""  # "전": 다음 토막보다 나중에 하는 일, "후": 먼저 하는 일
    tail: list = None  # 마지막 값 뒤에 나온 말
    weights: dict = None
    before: list = None
    after: list = None


def _word(token):
    """활용과 조사를 떼고, 같은 동작은 같은 이름으로 바꾼다. "켜고"와 "투입한다"는 같고 "끄고"는 다르다."""
    for kind, sides in OPPOSITES.items():
        for side, pattern in enumerate(sides):
            if pattern.match(token):
                return f"#{kind}{side}"
    for number, (asked, _) in enumerate(SAME_ACTION):
        if asked.match(token):
            return f"@{number}"
    return re.sub(rf"(?<=[가-힣]{{2}})(?:{PARTICLE.pattern}|마다|입니다|이고|이며)$", "", ENDING.sub("", token))


def _same_word(one, other):
    if one == other:
        return True
    if not ("가" <= one[0] <= "힣" and "가" <= other[0] <= "힣") or min(len(one), len(other)) < 2:
        return False
    if len(one) == len(other) == 2 and one[0] == other[0] and PARTICLE.fullmatch(one[1]) and PARTICLE.fullmatch(other[1]):
        return True  # 팬을/팬은
    # 붙여 쓴 말(육각볼트/볼트)과 어미만 다른 동사(맞춘다/맞춥니다)
    return one in other or other in one or bool(PREDICATE.search(one) and PREDICATE.search(other) and _alike(one, [other]))


def _code(word):
    """M8은 m, 2차는 차. 종류가 같고 번호가 다르면 다른 대상이다."""
    found = re.fullmatch(r"([a-z]+)[-_.]?\d.*|\d+([가-힣]+)", word)
    return found and (found[1] or (found[2] if ORDINAL.fullmatch(word) else None))


def _clauses(text, context=""):
    """글을 토막으로 나눈다. context는 단계 제목과 문서 이름처럼 글 전체에 걸리는 말이다."""
    made = []
    for sentence in re.split(r"\n|[.!?;](?=\s|$)", re.sub(r"반\s+시계", "반시계", _figures(text))):
        now, cut, last = _Clause([], [], tail=[]), 0, ""

        def close(joined=False, order=""):
            nonlocal now, cut
            if now.words or now.values:
                now.joined, now.order = joined, order
                made.append(now)
            now, cut = _Clause([], [], tail=[]), 0

        for found in TOKEN.finditer(sentence):
            token, value = found[0], found.lastgroup == "value"
            if token in ",|/":
                if now.values or any(word[0] == "#" for word in now.words):
                    close(joined=True)
            elif value:
                number, unit = "".join(found["number"].split()), found["unit"] or ""
                if any(unit == other for _, other, _ in now.values):
                    # 쉼표 없이 이어 쓴 "1차 5 N·m 2차 12 N·m". 앞 값 뒤의 말은 다음 값의 것이다.
                    rest, now.words, now.tail = now.words[cut:], now.words[:cut], []
                    close(joined=True)
                    now.words = rest
                bound = re.match(r"\s*(이상|이하|미만|초과|이내)", sentence[found.end():])
                now.values.append((number, unit, bound[1] if bound else ""))
                now.words.append(number + unit)
                cut, now.tail = len(now.words), []
            elif not PARTICLE.fullmatch(token):  # "12.5 N·m로"의 "로"는 뺀다.
                timed = re.fullmatch(r"(전|후|뒤|다음)(?:에|에는|에도)?", token)
                word = "후" if timed and timed[1] != "전" else "전" if timed else _word("".join(token.split()))
                event = timed and last and (word == "전" and last.endswith("기") or word == "후" and _final_n(last)
                                            or _word(last)[0] in "#@")
                if not event:
                    now.words.append(word)
                    now.tail.append(word)
                if event or JOINT.search(token) and not NOT_JOINT.search(token):
                    close(order=word if event else "")
            last = token
        close()
    general = [_word("".join(found[0].split())) for found in TOKEN.finditer(_figures(context)) if found[0] not in ",|/"]
    for number, clause in enumerate(made):
        shared, following = [], number
        while made[following].joined and following + 1 < len(made):
            following += 1
        if following != number:
            shared = made[following].tail
        clause.weights = dict.fromkeys([*clause.words, *shared], 1.0)
        own = {_code(word) for word in clause.words} - {None}
        # 주어 없이 "12.5 N·m로 조인다"라고만 쓴 토막은 앞 토막의 대상을 그대로 잇는다.
        named = any(not (word[0] in "#@" or word[0].isdigit() or PREDICATE.search(word) or ATTRIBUTE.match(word))
                    for word in clause.words)
        carried = made[number - 1].weights if number else {}
        for word, weight in [*((word, weight * (0.3 if named else 0.9)) for word, weight in carried.items()),
                             *((word, 0.5) for word in general)]:
            # 앞 토막의 값과, 이 토막에 따로 적힌 규격·차수는 잇지 않는다.
            if _code(word) not in own and (ORDINAL.fullmatch(word) or not re.match(r"[-+±]?\d", word)):
                clause.weights.setdefault(word, weight)
        clause.before = [word for other in made[:number] for word in other.words]
        clause.after = [word for other in made[number + 1:] for word in other.words]
    return made


def _final_n(token):
    """"조인", "끈", "교체한"처럼 ㄴ으로 끝나는가."""
    return "가" <= token[-1] <= "힣" and (ord(token[-1]) - ord("가")) % 28 == 4


def _overlap(words, clause):
    """답의 말과 무게(words)가 근거의 토막과 얼마나 겹치는가."""
    return sum(weight * max((own for other, own in clause.weights.items() if _same_word(word, other)), default=0)
               for word, weight in words.items())


def _heads(words):
    """"덮개 볼트"에서 (볼트, 덮개). 규격과 값은 건너뛴다."""
    plain = [word for word in words if "가" <= word[0] <= "힣" and not PREDICATE.search(word)]
    return {(head, mark) for mark, head in zip(plain, plain[1:])}


def _timed(words):
    """"가동 전", "가동 후"처럼 이름에 붙은 말"""
    return {(word, when) for word, when in zip(words, words[1:]) if when in ("전", "후")}


def _other_thing(words, clause, known):
    """답은 M10이나 받침 볼트라고 했는데 근거의 토막은 M8이나 덮개 볼트를 말하는가."""
    own = {code: {word for word in clause.weights if _code(word) == code} for code in map(_code, words) if code}
    if any(own[code] and not any(word in own[code] for word in words if _code(word) == code) for code in own):
        return True
    said, there = _timed(words), _timed(clause.words)
    if any((word, "후" if when == "전" else "전") in there and (word, when) not in there for word, when in said):
        return True
    return any(_same_word(head, other) and not _same_word(mark, instead)
               and (head, mark) in known and not any(_same_word(mark, word) for word in clause.words)
               for head, mark in _heads(words) for other, instead in _heads(clause.words))


def _best(scored):
    top = max((score for score, _ in scored), default=0)
    return [found for score, found in scored if score > top - 0.01]


def _subjects(sentence):
    """"M8과 M10 볼트는 각각 12.5 N·m, 28 N·m"처럼 값의 대상이 여럿이면 대상마다 나눈 글. 아니면 글 그대로."""
    first = VALUE.search(sentence)
    head = sentence[:first.start()] if first else ""
    things = [part for part in re.split(r"(?<=[가-힣a-z0-9])(?:과|와|,)\s+", head) if part.strip()]
    if not first or len(things) < 2 or JOINT.search(" ".join(things[:-1])):
        return [sentence]
    if "각각" in head:
        values = list(VALUE.finditer(sentence))
        if len(values) == len(things):
            things[-1] = things[-1].replace("각각", " ")
            return [f"{thing} {value[0]} {sentence[values[-1].end():]}" for thing, value in zip(things, values)]
    return [f"{thing} {sentence[first.start():]}" for thing in things]


def _same_pairs(answer, question, steps):
    """값과 반대말이 근거에서와 같은 대상에 붙어 있는가. 어느 대상인지 가릴 수 없으면 아니라고 본다."""
    source = []
    for step in sorted(steps, key=lambda step: (step.document["manual_id"], step.number)):
        record = {key: EXPLICIT_NUMBER.sub("", step.saved[key] if key == "detail" else value)
                  for key, value in step.record.items() if key not in ("step", "document")}
        if _separate_caution(step):
            record.pop("caution", None)
        context = f"{step.document['document']} {record.pop('title', '')}"  # 내용에 이미 있는 제목은 record에 없다.
        made = _clauses(record.pop("detail", ""), context)
        known = {value[:2] for clause in made for value in clause.values}
        for text in record.values():  # 내용에 이미 있는 값은 대상까지 적힌 내용 쪽만 본다.
            made += [clause for clause in _clauses(text, context) if {value[:2] for value in clause.values} - known
                     or not known and any(word[0] == "#" for word in clause.words)]
        source.append(made)
    everything = [clause for made in source for clause in made]
    marks = {mark for clause in everything for mark in _heads(clause.words)}
    asked = {word: 0.3 for clause in _clauses(question) for word in clause.words}

    for sentence in re.split(r"\n|[.!?;](?=\s|$)", _figures(answer)):
        for text in _subjects(sentence):
            for clause in _clauses(text):
                if not _values_fit(clause, asked, everything, marks):
                    return False
    clauses = _clauses(answer)
    return all(_sides_fit(clause, asked, everything) for clause in clauses) and _order_fits(clauses, source)


def _values_fit(clause, asked, source, marks):
    for number, unit, bound in clause.values:
        rivals = [(other, value) for other in source for value in other.values if value[1] == unit]
        if not any(value[0] == number for _, value in rivals):
            continue  # 값이 근거에 있는지는 _same_facts가 본다.
        words = {word: weight for word, weight in {**asked, **clause.weights}.items() if word != number + unit}
        # 답이 1차라고 했으면 질문의 2차는 보지 않는다.
        codes = {_code(word) for word in clause.weights} - {None}
        words = {word: weight for word, weight in words.items() if word in clause.weights or _code(word) not in codes}
        best = _best([(_overlap(words, other), (other, value)) for other, value in rivals])
        if any(value != (number, unit, bound) for _, value in best):
            return False
        if all(_other_thing(clause.words, other, marks) for other, _ in best):
            return False
    return True


def _sides_fit(clause, asked, source):
    for mine in {word for word in clause.words if word[0] == "#"}:
        kind = mine[:-1]
        rivals = [(other, word) for other in source for word in dict.fromkeys(other.words) if word[:-1] == kind]
        if all(word == mine for _, word in rivals):  # 근거에 없는 말이면 말만 바꾼 것일 수 있어 여기서 막지 않는다.
            continue
        if all(word != mine for _, word in rivals):
            return False

        def plain(words):
            return {word: weight for word, weight in words.items() if word[:-1] != kind}

        def beside(ours, theirs):
            return 0.3 * sum(any(_same_word(word, other) for other in theirs) for word in set(ours) if word[:-1] != kind)
        words = plain({**asked, **clause.weights})
        best = _best([(_overlap(words, other) + beside(clause.before, other.before) + beside(clause.after, other.after), word)
                      for other, word in rivals])
        if any(word != mine for word in best) and not all(word in clause.words for word in best):
            return False
    return True


def _order_fits(clauses, source):
    """"닦은 뒤 조인다"와 "조이기 전에 닦는다"는 같고, "조인 뒤 닦는다"는 다르다."""
    line = []
    for made in source:
        made = list(made)
        for number in range(len(made) - 1):
            if made[number].order == "전":
                made[number], made[number + 1] = made[number + 1], made[number]
        line += made

    def places(clause):
        scored = [(sum(any(_same_word(word, other) for other in there.words) for word in set(clause.words)), place)
                  for place, there in enumerate(line)]
        return _best(scored) if any(score for score, _ in scored) else []
    for clause, following in zip(clauses, clauses[1:]):
        if clause.order:
            first, second = (following, clause) if clause.order == "전" else (clause, following)
            early, late = places(first), places(second)
            if early and late and min(early) > max(late):
                return False
    known = set().union(*(_timed(clause.words) for clause in line))
    return not any((word, "후" if when == "전" else "전") in known and (word, when) not in known
                   for clause in clauses for word, when in _timed(clause.words))
