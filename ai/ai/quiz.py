"""승인한 단계로 퀴즈를 만든다.

정답은 단계에 적힌 글을 그대로 쓰고, 틀린 보기는 같은 매뉴얼의 다른 단계에서 고른다. AI가 문장을 짓지 않으므로 매뉴얼에 없는 값이 정답이 되지 않는다.
그 단계에서도 맞는 말일 수 있는 보기(같은 공구의 다른 이름, 단계에 함께 적힌 값, 뜻이 같은 주의사항)는 쓰지 않는다.
"""
import random
import re
from collections import Counter
from functools import lru_cache
from unicodedata import normalize

from ai.llm.pdf_labels import TORQUE_UNIT, heading_name

FEWEST, MOST = 3, 10  # 문제 수. 단계마다 하나쯤 낸다
WRONG = 3  # 틀린 보기의 수
LOOK = 300  # 단계가 이보다 많으면 이만큼만 골라 문제와 틀린 보기를 찾는다
WEIGHT = {"caution": 3, "number": 3, "tool": 2, "spec": 2, "next": 2, "part": 1, "name": 1}  # 클수록 자주 낸다
ASK = {"tool": "에 쓰는 공구는 무엇인가요?", "spec": "에 적힌 규격은 무엇인가요?", "part": "에 쓰는 부품은 무엇인가요?", "caution": "에 적힌 주의사항은 무엇인가요?"}
FIELDS = ("title", "detail", "part", "tool", "spec", "condition", "direction", "caution")

NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?"
VALUE = re.compile(rf"({NUMBER})(\s*[^\s\d|,~∼〜±()]{{1,9}})?")  # 40 N·m, 220V. 범위나 "40 N·m 이상"은 묻지 않는다
MEASURE = re.compile(r"(토크|온도|압력|전압|전류|길이|두께|간격|깊이|폭|속도|회전수)\s*(?:[(\[].*)?$")  # 이름표가 이렇게 끝나는 값만 묻는다
IN_SENTENCE = {"토크": TORQUE_UNIT, "온도": r"℃|°\s*C", "압력": r"[kM]Pa|bar|psi"}  # 이름표 없이 문장에 적힌 값
LIMIT = re.compile(r"\s*(?:[~∼〜±]|이상|이하|초과|미만|까지|내외|정도|를?\s*넘)")
ABOUT = re.compile(r"(?:[~∼〜±≤≥<>]|약|최대|최소|max\.?|min\.?)\s*$", re.I)
NOTHING = re.compile(r"[\s./–—-]*|(?:해당\s*(?:사항)?\s*)?없음|n/?a|none|\d+\s*(?:개|매|장|본|회|번|ea|set)", re.I)
CODE = re.compile(r"\S*-\S*\d\S*-\S*|\S*_\S*|(?=\S*\d)(?=\S*[A-Za-z])\S{13,}")  # 외워서 고를 수 없는 긴 품번
BOLT = re.compile(r"M(\d+)(?:(\s*[xX×*]\s*)(\d+))?(?![\d.])")

BLANK = "( ? )"  # 제목에 정답이 있으면 그 자리에 적는다
COMMON_TOOLS = ("육각 렌치", "십자 드라이버", "토크 렌치", "니퍼", "고무 망치", "줄자", "펜치", "압착기", "전동 드릴", "에어 건")  # 매뉴얼에 다른 공구가 모자랄 때만 틀린 보기로 쓴다
# 이름은 달라도 같은 공구일 수 있는 것끼리 묶었다
SAME_TOOL = [re.compile(names, re.I) for names in (
    r"육각|L\s*-?\s*렌치|hex|allen", r"십자|\+|phillips", r"일자|\(-\)|flat", r"몽키|멍키|adjustable", r"스패너|복스|소켓|래칫|라쳇|spanner|socket|ratchet",
    r"펜치|플라이어|롱\s*노즈|plier", r"드릴|임팩|전동|충전|드라이버\s*기|impact|drill", r"압착|터미널|crimp", r"망치|해머|맬릿|hammer", r"에어|air",
    r"토크|torque", r"니퍼|커터|절단|칼|가위|cutter|nipper", r"천|걸레|헝겊|와이퍼|cloth|wiper", r"자$|캘리퍼|노기스|게이지|gauge")]
USUAL = {"작업", "반드", "항상", "주의", "경고", "위험", "전에", "후에", "중에", "하기", "모든", "해당"}  # 주의사항끼리 견줄 때 뜻이 없는 말


# ---- 글 읽기 ----
def tidy(text):
    return " ".join(text.split())


@lru_cache(20000)
def bare(text):
    """같은 말인지 견줄 글. 띄어쓰기와 기호, 대소문자를 무시한다."""
    return re.sub(r"[^0-9a-z가-힣.+-]+", "", re.sub("[×✕]", "x", normalize("NFKC", text)).casefold()).strip(".")


def pattern(value, gap=""):
    """값을 글에서 찾는 식. 40은 140이나 400에 적힌 것이 아니다."""
    before, after = r"(?<!\d)(?<!\d\.)" if value[:1].isdigit() else "", r"(?!\.?\d)" if value[-1:].isdigit() else ""
    return before + gap.join(map(re.escape, value)) + after


def written(value, text):
    """값이 bare를 거친 글에 적혀 있는가."""
    return re.search(pattern(bare(value)), text) is not None


def words(text):
    return re.findall(r"[0-9a-z가-힣]+", normalize("NFKC", text).casefold())


def short(text, most=60):
    text = tidy(text).rstrip(". ")
    return text if len(text) <= most else text[:most].rstrip() + "…"


def pair(text):
    """ "이름: 값"이면 (이름, 값), 아니면 None. 10:30의 쌍점이나 "다음을 확인한다: …"처럼 문장 뒤의 쌍점은 이름표가 아니다."""
    found = re.fullmatch(r"([^:：]{1,20})(?:(?<!\d)[:：]|[:：](?!\d))(?!//)\s*(\S.*)", tidy(text).lstrip("-–•·*※▶■□●○ "))
    return (found[1].strip(), found[2]) if found and found[1].strip() and not re.search(r"(?:다|시오|세요|것|하라)\s*$", found[1]) else None


def labeled(detail):
    """내용에서 "이름: 값"으로 적힌 것: [(이름, 값)]. 한 줄에 "|"로 여러 개가 있을 수 있다."""
    return [found for part in re.split(r"[|\n]", detail) if (found := pair(part))]


def items(text):
    """한 칸에 적힌 값들: "토크 렌치 | 니퍼". 순번, 수량, "없음"은 뺀다."""
    found = (re.sub(r"^(?:\d{1,2}[.)]\s+|[①-⑳]\s*)", "", tidy(one)).strip(" ,;·") for one in re.split(r"[|\n]|,\s", text))
    return [one for one in dict.fromkeys(found) if len(one) <= 40 and re.search(r"[가-힣]|[A-Za-z]{2}|[A-Za-z]\d", one)
            and not NOTHING.fullmatch(one) and not CODE.search(one)]


def cautions(step):
    """주의사항 한 문장씩. 문제가 주의사항을 물으므로 앞에 적힌 "주의:"는 뺀다."""
    lines = (re.sub(r"^[\s•·※*-]*(?:\[?\s*주의(?:\s*사항)?\s*(?:\]\s*:?|[:：]))?[\s•·※*-]*", "", tidy(line)) for line in re.split(r"\n|\||(?<=[.!?])\s+", step["caution"]))
    return [line for line in dict.fromkeys(lines) if 4 <= len(line) <= 70 and len(words(line)) > 1]


@lru_cache(5000)
def measure(name):
    """이름표가 가리키는 양: 체결 토크, BOLT TORQUE → 토크. 재는 값이 아니면 빈 글."""
    return next((found[1] for one in (heading_name(name), name) if (found := MEASURE.search(one))), "")


def numbers(step):
    """한 값으로 딱 적힌 토크나 온도: {이름: (수, 단위)}. 같은 이름이 두 번 나오면 어느 것을 묻는지 알 수 없어 뺀다."""
    text, pairs, found = step["detail"], labeled(step["detail"]), {}
    names = Counter(name for name, _ in pairs)
    for name, value in pairs:
        match = VALUE.fullmatch(value)
        if match and names[name] == 1 and measure(name):
            found[name] = match[1], match[2] or ""
    for name, unit in IN_SENTENCE.items():
        here = list(re.finditer(rf"(?<![\d.,A-Za-z])({NUMBER})(\s*(?:{unit}))(?![A-Za-z])", text))
        if len(here) == 1 and name not in map(measure, names) and not LIMIT.match(text, here[0].end()) and not ABOUT.search(text[:here[0].start()]):
            found[name] = here[0][1], here[0][2]
    return found


def number(text):
    return float(re.match(NUMBER, text)[0].replace(",", ""))


# ---- 틀린 보기 ----
def near(value, rng):
    """헷갈릴 만한 다른 수들. 소수점 아래 자리 수를 맞춘다."""
    base, places = number(value), len(value.partition(".")[2])
    found = {f"{base * times:.{places}f}" for times in (.5, .6, .7, .8, 1.2, 1.3, 1.5, 1.8, 2)}
    if len(found) < 6:
        found |= {f"{base + more:.{places}f}" for more in (1, 2, 3)}
    found = sorted(one for one in found if float(one) > 0)
    rng.shuffle(found)
    return found


def bolts(answer, rng):
    """M8X20과 헷갈릴 만한 다른 볼트 크기."""
    match = BOLT.search(answer)
    if not match:
        return []
    size, cross, long = int(match[1]), match[2] or "", match[3] or ""
    found = [f"M{other}{cross}{long}" for other in (4, 5, 6, 8, 10, 12, 16) if other != size]
    found += [f"M{size}{cross}{other}" for other in (10, 15, 20, 25, 30, 40) if long and other != int(long)]
    found = [answer[:match.start()] + one + answer[match.end():] for one in found]
    rng.shuffle(found)
    return found


def same_value(one, other):
    one, other = bare(one), bare(other)
    return one in other or other in one


def same_tool(one, other):
    if same_value(one, other):
        return True
    sizes = [re.findall(r"\d+(?:\.\d+)?", text) for text in (one, other)]
    if all(sizes) and sizes[0] != sizes[1]:  # M8 소켓과 M10 소켓은 다른 공구다
        return False
    return any(kind.search(one) and kind.search(other) for kind in SAME_TOOL)


def same_caution(one, other):
    """끝말만 다른 주의사항은 같은 뜻일 수 있다: "전원을 끈다"와 "전원을 차단한다"."""
    a, b = ({word[:2] for word in words(text)[:-1]} - USUAL for text in (one, other))
    return same_value(one, other) or bool(a & b)


def same_title(one, other):
    return bare(one) == bare(other) or set(words(one)) == set(words(other))


SAME = {"tool": same_tool, "part": same_value, "spec": same_value, "caution": same_caution}


@lru_cache(20000)
def shape(text):
    return re.sub(r"[A-Za-z]+", "A", re.sub(r"\d+", "9", text))


def pick(answer, others, same, rng, known=(), most=WRONG):
    """others에서 고른 틀린 보기. known(그 단계에서 맞는 말들)과 같을 수 있는 것은 빼고, 정답과 모양과 길이가 비슷한 것부터 쓴다."""
    others = list(dict.fromkeys(others))
    rng.shuffle(others)
    others.sort(key=lambda one: (shape(one) != shape(answer), abs(len(one) - len(answer)) // 5))
    chosen = []
    for one in others:
        if len(chosen) < most and not any(same(one, other) for other in (answer, *known, *chosen)):
            chosen.append(one)
    return chosen


def other_titles(steps, at, answer, rng, known=()):
    """틀린 보기로 쓸 다른 단계의 제목. 순서를 아는지 물으므로 가까운 단계의 것부터 쓴다."""
    chosen = []
    for some in (steps[max(0, at - 4):at + 7], steps):
        if len(chosen) < WRONG:
            titles = [short(step["title"]) for step in some if len(tidy(step["title"])) <= 60]
            chosen += pick(answer, titles, same_title, rng, [*known, *chosen], WRONG - len(chosen))
    return chosen


# ---- 문제 ----
def question(kind, step, ask, answer, wrong, source=None):
    """step은 문제에 적는 단계, source는 정답이 적힌 단계(바로 다음 작업을 물을 때만 다르다). secret은 다른 문제에 보이면 안 되는 글이다."""
    source, title, secret = source or step, short(step["title"]), ""
    if kind in ("next", "name"):  # 제목이 정답인 단계의 제목
        secret = f"\n{source['no']}단계 「"
    elif (blanked := re.sub(pattern(re.sub(r"\s", "", answer), r"\s*"), BLANK, title, flags=re.I)) != title:
        title, secret = blanked if words(blanked) else answer, title
    prompt = f"{step['no']}단계{ask}" if kind == "name" else f"{step['no']}단계 「{title}」{ask}"
    page = re.match(r"PDF \d+쪽", source["locator"])
    # 관리자가 원문과 다르게 고친 값이면 원문 쪽을 알려 주지 않는다
    where = f"원문 {page[0]}" if page and written(answer, bare(source["quote"])) else f"승인한 매뉴얼의 {source['no']}단계"
    return {"kind": kind, "prompt": prompt, "answer": answer, "wrong": wrong, "step": source["no"], "about": step["no"],
            "explanation": f"{where}에 적혀 있어요.", "secret": secret, "text": "\n".join(("", prompt, answer, *wrong))}


def leaks(one, other):
    """한 문제의 글에 다른 문제의 정답이 보이는가."""
    return any(a["secret"] and a["secret"] in b["text"] for a, b in ((one, other), (other, one)))


def restarts(step, after):
    """원문의 번호가 다시 1부터 시작하는 곳은 다른 작업이다. 두 단계를 이어서 묻지 않는다."""
    first, second = (re.match(r"\s*\(?(\d{1,3})\s*[.)|]", one["quote"]) for one in (step, after))
    return bool(first and second) and int(second[1]) <= int(first[1])


def usable(found):
    """틀린 보기가 없거나 문제에 정답이 보이는 것을 뺀다."""
    return [one for one in found if one["wrong"] and bare(one["answer"]) not in bare(one["prompt"])]


def candidates(steps, rng):
    """낼 수 있는 모든 문제."""
    found, look = [], sorted(rng.sample(range(len(steps)), min(len(steps), LOOK)))
    parts = {kind: {at: items(steps[at][kind]) for at in look} for kind in ("tool", "spec", "part")}
    parts["caution"] = {at: cautions(steps[at]) for at in look}
    every = {kind: list(dict.fromkeys(one for some in lists.values() for one in some)) for kind, lists in parts.items()}
    measured = {at: numbers(steps[at]) for at in look}
    for at in look:
        step, text = steps[at], bare(" ".join(steps[at][name] for name in FIELDS))
        for kind, lists in parts.items():
            others = [one for one in every[kind] if bare(one) not in text] if lists[at] else []
            for answer in lists[at]:
                wrong = pick(answer, others, SAME[kind], rng, lists[at])
                more = COMMON_TOOLS if kind == "tool" else bolts(answer, rng) if kind == "spec" else ()
                wrong += pick(answer, [one for one in more if bare(one) not in text], SAME[kind], rng, [*lists[at], *wrong], WRONG - len(wrong))
                found.append(question(kind, step, ASK[kind], answer, wrong))
        for name, (value, unit) in measured[at].items():
            real = [other for some in measured.values() for label, (other, its) in some.items() if measure(label) == measure(name) and bare(its) == bare(unit)]
            rng.shuffle(real)
            wrong = {}
            for other in (*real, *near(value, rng)):
                if len(wrong) < WRONG and number(other) not in (number(value), *wrong) and not written(other + unit, text):
                    wrong[number(other)] = other + unit
            found.append(question("number", step, f"의 {name} 값은 얼마인가요?", value + unit, [*wrong.values()]))
        after = steps[at + 1] if at + 1 < len(steps) else step
        if after["no"] == step["no"] + 1 and step["ordered"] and after["ordered"] and len(tidy(after["title"])) <= 60 \
                and not same_title(step["title"], after["title"]) and not restarts(step, after):
            answer = short(after["title"])
            found.append(question("next", step, " 다음에 바로 하는 작업은 무엇인가요?", answer, other_titles(steps, at, answer, rng, [step["title"]]), after))
    return usable(found)


def names(steps, rng):
    """다른 문제를 낼 수 없는 짧은 매뉴얼에서 쓴다: 몇 단계에서 하는 작업인가."""
    titles = Counter(bare(step["title"]) for step in steps)
    found = [question("name", step, "에서 하는 작업은 무엇인가요?", short(step["title"]), other_titles(steps, at, short(step["title"]), rng))
             for at, step in enumerate(steps[:LOOK]) if titles[bare(step["title"])] == 1 and len(tidy(step["title"])) <= 60]
    return usable(found)


def choose(found, steps, count, rng, chosen=()):
    """단계와 문제 종류가 고르게 섞이도록 하나씩 고른다. chosen은 이미 고른 문제다."""
    zone = {step["no"]: at * count // len(steps) for at, step in enumerate(steps)}  # 매뉴얼의 앞, 가운데, 뒤에서 고루 낸다
    common = Counter(bare(one["answer"]) for one in found)
    used, zones, kinds, answers = Counter(), Counter(), Counter(), Counter()

    def rank(one):
        answer = bare(one["answer"])
        return (used[one["about"]], zones[zone[one["about"]]], (kinds[one["kind"]] + 1) / WEIGHT[one["kind"]] + answers[answer]
                + (common[answer] * 2 > len(steps) > 3) / 2 + (len(one["wrong"]) < WRONG) / 2)

    rng.shuffle(found)
    chosen, waiting = [], list(chosen)
    while waiting or found and len(chosen) < count:
        one = waiting.pop() if waiting else min(found, key=rank)
        chosen.append(one)
        found = [other for other in found if other is not one and not leaks(one, other)]
        for counter, key in ((used, one["about"]), (zones, zone[one["about"]]), (kinds, one["kind"]), (answers, bare(one["answer"]))):
            counter[key] += 1
    return chosen


def make(steps, rng=None):
    """[{prompt, choices, correct, explanation, step}]. 낼 문제가 없으면 ValueError."""
    rng = rng or random.Random()
    chosen = choose(candidates(steps, rng), steps, max(FEWEST, min(MOST, len(steps))), rng)
    if len(chosen) < FEWEST:
        chosen = choose(names(steps, rng), steps, FEWEST, rng, chosen)
    if not chosen:
        raise ValueError("퀴즈로 낼 내용이 부족합니다. 단계를 더 승인하거나, 공구와 규격을 적고 다시 만들어 주세요.")
    result = []
    for one in sorted(chosen, key=lambda one: (one["about"], one["kind"])):
        choices = [one["answer"], *one["wrong"]]
        rng.shuffle(choices)
        if one["kind"] == "number":
            choices.sort(key=number)
        result.append({"prompt": one["prompt"], "choices": choices, "correct": choices.index(one["answer"]),
                       "explanation": one["explanation"], "step": one["step"]})
    return result
