"""승인한 단계로 교육 영상(mp4)과 퀴즈를 만든다. 인터넷과 외부 AI는 쓰지 않는다.

- 장면: 단계마다 한 장면. 글은 승인한 단계의 칸을 그대로 쓰고 모델은 쓰지 않는다.
  단계의 원문 쪽(locator의 'PDF N쪽')을 왼쪽에 그림으로 보이고, 단계의 원문 근거(quote)가 그 쪽에서
  한 곳으로만 찾아지면 그 자리에 강조 상자를 그린다. 못 찾으면 상자 없이 쪽만, 쪽을 모르면 글 화면만 보인다.
- 움직임: ffmpeg만 쓴다. 쪽 그림을 천천히 확대하며 강조 자리로 옮기고(zoompan), 장면이 바뀔 때 짧게 겹쳐 바뀐다.
- 음성: Windows 기본 한국어 음성(System.Speech). 못 쓰면 글자 수로 길이를 정한 무음 영상이다.
- 합성: ffmpeg로 H.264 + AAC mp4(+faststart). 위치는 WISYNC_FFMPEG, 없으면 PATH.
- 방식: .env의 WISYNC_VIDEO_STYLE=iso|comic|slide (기본 iso, iso_video.py). iso를 못 쓰면(브라우저·글꼴 없음) 만화로 대신하고 note에 남긴다.
- 만화풍(comic): ai/assets/characters에 캐릭터 4명 그림이 있으면 comic.py로 만든다(없으면 위 슬라이드 방식 그대로).
- 퀴즈: 로컬 모델이 단계마다 한 문제를 내고, 코드가 원문과 견줘 맞지 않는 문제는 버린다.
"""
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

from pydantic import BaseModel, Field

from ai import values as vals
from ai.llm.local import LocalModelError

QUIZ_PROMPT = Path(__file__).resolve().parent / "prompts" / "quiz.md"
MAX_QUESTIONS = 10  # 전체 문제 수
QUIZ_BATCH = 5  # 한 번에 모델에 보내는 단계 수(많아도 이만큼)
QUIZ_CHARS = 2400  # 한 번에 보내는 단계 글의 글자 수(문맥 4096 토큰에 지시문·답이 함께 들어가야 한다, 검토 15번)
FIELD_CUT = 600  # 칸 하나를 모델에 보낼 때 이 글자 수까지만(문제는 check_draft가 잘리지 않은 원문과 견준다)
WIDTH, HEIGHT = 1280, 720
RATE = 22050  # 음성과 무음의 표본 빈도(16비트 모노)
GAP = 0.8  # 장면 끝의 쉬는 시간(초)
FIELDS = (("part", "부품"), ("tool", "공구"), ("spec", "규격"), ("condition", "조건"), ("direction", "방향"))
FONTS = tuple(str(Path(os.environ.get("WINDIR", "")) / "Fonts" / f) for f in ("malgun.ttf", "gulim.ttc"))
MARKER = re.compile(r"^\s*\(?\d+[.)]\s+")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
FPS = 30
FADE = 0.4  # 장면이 바뀔 때 겹치는 시간(초). 앞 장면 끝의 쉬는 시간(GAP) 안이다
PANEL = (20, 86, 600, 616)  # 쪽 그림 자리: 왼쪽, 위, 너비, 높이
SHARP = 3  # 확대해도 흐리지 않게 쪽 그림을 화면보다 이만큼 크게 그린다
PAGE = re.compile(r"PDF ([1-9][0-9]*)쪽")
MAX_VIDEO_STEPS = 60  # 영상 한 편에 넣는 단계 수 상한(검토 10번). 서버가 편별 출력 경로를 준다
FFMPEG_LIMIT = 3600  # ffmpeg 한 번에 기다리는 가장 긴 시간(초). 영상 길이에 비례하되 이보다 길게 기다리지 않는다
TOO_LONG = "영상을 만드는 데 너무 오래 걸려 멈췄어요. 다시 만들어 주세요. 계속 그러면 매뉴얼을 작업별로 나눠 올려 주세요."
_pdfium_lock = threading.Lock()


# ---- 퀴즈 ----
class Draft(BaseModel):
    step: int
    prompt: str = Field(max_length=300)
    answer: str = Field(max_length=200)
    wrong: list[str] = Field(max_length=4)


class Drafts(BaseModel):
    questions: list[Draft] = Field(max_length=QUIZ_BATCH * 2)


def flat(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def step_text(step):
    return " ".join(str(step.get(key) or "") for key in ("title", "detail", "caution", *(k for k, _ in FIELDS)))


def source_line(step, answer):
    """해설: 정답이 적힌 원문 줄을 그대로 쓴다. 모델의 글은 쓰지 않는다."""
    lines = [step["title"], *str(step.get("detail") or "").splitlines(), str(step.get("caution") or ""),
             *(f"{label}: {step.get(key) or ''}" for key, label in FIELDS)]
    for line in lines:
        if flat(answer) in flat(line):
            return MARKER.sub("", line).strip()
    return step["title"]


# 문제 글에 원문에 없는 공구 이름이 들어가면 버린다(검토 4번). 원문에 쓴 공구만 문제에 나와야 한다
TOOL_WORDS = ("드라이버", "렌치", "스패너", "펜치", "망치", "니퍼", "플라이어", "육각", "십자", "일자", "토크 렌치",
              "소켓", "몽키", "커터", "칼", "가위", "드릴", "임팩트")
NAME_FIELDS = ("part", "tool", "spec", "condition", "direction")


def step_lines(step):
    """값을 견줄 원문: 칸마다 줄을 나눠(줄 앞 번호 '4. '를 값으로 보지 않게) 이은 글."""
    return "\n".join(str(step.get(key) or "") for key in ("title", "detail", "caution", *NAME_FIELDS))


def spaced(text):
    return re.sub(r"\s+", " ", vals.tidy(str(text or ""))).strip().casefold()


def at_boundary(answer, step):
    """정답이 원문에 낱말 경계로 있는지: 앞은 글자·숫자가 아니고 뒤는 영문·숫자가 아니어야 한다(조사는 붙어도 된다).
    '30초'의 '3', '십자드라이버'의 '드라이버'는 원문 낱말의 일부라 통과하지 않는다."""
    words = [re.escape(word) for word in spaced(answer).split(" ")]
    if not words or not words[0]:
        return False
    pattern = re.compile(r"(?<![0-9A-Za-z가-힣.,])" + r"\s*".join(words) + r"(?![0-9A-Za-z]|[.,]\d)")
    return any(pattern.search(spaced(line)) for line in step_lines(step).splitlines())


def part_of_value(answer, step):
    """정답이 한 칸 값(공구·부품·규격 등, 쉼표로 나눈 하나)의 일부이기만 하면 True. '십자 드라이버' 칸의 '드라이버'."""
    mine = vals.flat(answer)
    items = [vals.flat(item) for key in NAME_FIELDS for item in re.split(r"[,/;\n]", str(step.get(key) or "")) if item.strip()]
    return mine not in items and any(mine in item for item in items)


def check_draft(draft, step):
    """맞으면 퀴즈 한 문제(dict), 원문과 맞지 않으면 (None, 까닭).
    값은 (숫자, 단위)로 견준다(규칙은 back-end/values.py와 같다, ai/ai/values.py)."""
    source = flat(step_text(step))
    known = vals.values(step_lines(step))
    prompt, answer = " ".join(draft.prompt.split()), " ".join(draft.answer.split()).rstrip(".")
    if not prompt or not answer:
        return None, "빈 문제나 정답"
    if flat(answer) not in source:
        return None, "정답이 원문에 없음"
    found = vals.values(vals.PLACE.sub("", answer))
    if found and vals.not_in(found, known):
        return None, "정답의 값이 원문에 없음"
    if not at_boundary(answer, step) or part_of_value(answer, step):
        return None, "정답이 원문 낱말의 일부"
    if flat(answer) in flat(prompt) or (found and vals.same_value(answer, prompt)):
        return None, "문제에 정답이 들어 있음"
    if vals.not_in(vals.values(vals.PLACE.sub("", prompt)), known):
        return None, "문제에 원문에 없는 숫자가 있음"
    plain = vals.flat(step_text(step))
    codes = [word for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", prompt)
             if re.search(r"[A-Za-z]", word) and len(word) > 1 and not re.fullmatch(vals.UNIT, word, re.I)]
    if any(vals.flat(word) not in plain for word in codes):
        return None, "문제에 원문에 없는 영문·숫자 이름이 있음"
    if any(word in spaced(prompt) and vals.flat(word) not in plain for word in TOOL_WORDS):
        return None, "문제에 원문에 없는 공구 이름이 있음"
    wrong = []
    for one in draft.wrong:
        one = " ".join(one.split()).rstrip(".")
        values = vals.values(vals.PLACE.sub("", one))
        if (not one or vals.flat(one) == vals.flat(answer) or vals.flat(one) in vals.flat(step_text(step))
                or vals.same_value(one, answer)  # '2.0 N·m'와 '2 N·m'처럼 정답과 같은 값
                or (values and all(unit for _, unit in values) and not vals.not_in(values, known))  # 원문의 다른 값이라 맞는 답일 수 있다
                or any(vals.flat(one) == vals.flat(other) or vals.same_value(one, other) for other in wrong)):
            continue
        wrong.append(one)
    if len(wrong) < 2:
        return None, "틀린 보기가 2개보다 적음"
    choices = [answer, *wrong[:3]]
    random.Random(step["no"]).shuffle(choices)  # 같은 단계는 언제나 같은 자리
    return {"prompt": prompt, "choices": choices, "correct": choices.index(answer),
            "explanation": f"{step['no']}단계: {source_line(step, answer)}", "step": step["no"]}, ""


def pick_steps(steps, variant=0):
    """문제를 낼 단계. 값(규격·공구·주의)이 있는 단계를 먼저 고르고 원래 순서로 돌린다.
    variant가 있으면(다시 만들 때) 값의 수가 같은 단계 사이에서는 다른 단계를 고른다."""
    steps_in = list(steps)
    if variant:
        random.Random(variant).shuffle(steps_in)
    rich = sorted(steps_in, key=lambda s: -sum(bool(str(s.get(k) or "").strip()) for k in ("spec", "tool", "caution", "part")))
    chosen = {id(s) for s in rich[:MAX_QUESTIONS]}
    return [s for s in steps if id(s) in chosen]


def stops_all(exc):
    """연결 실패·시간 초과처럼 다음 묶음도 안 될 오류. 그 밖(형식 오류 등)은 그 묶음만 버린다(검토 9번)."""
    return exc.code in ("timeout", "connection", "missing_model") or exc.code.startswith("http_")


def ask_batch(client, data, progress):
    try:
        return client.run(QUIZ_PROMPT, data, Drafts)
    except LocalModelError as exc:
        if exc.code != "timeout":
            raise
        progress("AI가 아직 준비 중이라 한 번 더 물어보고 있어요.")
        return client.run(QUIZ_PROMPT, data, Drafts)  # 모델을 올리느라 늦은 것이면 두 번째는 빨리 끝난다


def quiz_item(step):
    """모델에 보낼 단계 하나. 긴 칸은 FIELD_CUT자까지 자르고 '…'를 붙인다(Ollama는 넘친 입력을 말없이 자른다)."""
    item = {"step": step["no"]}
    for key in ("title", "detail", "caution", *(k for k, _ in FIELDS)):
        text = str(step.get(key) or "").strip()
        if text:
            item[key] = text if len(text) <= FIELD_CUT else text[:FIELD_CUT].rstrip() + "…"
    return item


def quiz_batches(targets):
    """[(단계 목록, 보낼 글 목록)]. 글자 수(QUIZ_CHARS)와 단계 수(QUIZ_BATCH)를 넘지 않게 나눈다. 한 단계가 홀로 넘으면 그 단계만 보낸다."""
    batches = []
    for step in targets:
        item = quiz_item(step)
        size = len(json.dumps(item, ensure_ascii=False))
        last = batches[-1] if batches else None
        if last and len(last[0]) < QUIZ_BATCH and last[2] + size <= QUIZ_CHARS:
            last[0].append(step)
            last[1].append(item)
            last[2] += size
        else:
            batches.append([[step], [item], size])
    return [(part, items) for part, items, _ in batches]


def model_quiz(steps, client, progress, variant=0):
    by_no = {step["no"]: step for step in steps}
    quiz, dropped = [], []
    targets = pick_steps(steps, variant)
    done = 0
    for part, items in quiz_batches(targets):
        done += len(part)
        progress(f"퀴즈를 만들고 있어요 ({done}/{len(targets)}단계)")
        data = {"steps": items}
        try:
            result = ask_batch(client, data, progress)
        except LocalModelError as exc:
            if stops_all(exc):
                raise
            logging.warning("퀴즈 모델 응답 형식 오류(%s~%s단계 묶음만 버림): %s", part[0]["no"], part[-1]["no"], exc.code)
            dropped.extend((s["no"], "모델 응답 형식 오류") for s in part)
            continue
        for draft in result.questions:
            step = by_no.get(draft.step)
            if step not in part or any(one["step"] == draft.step for one in quiz):
                dropped.append((draft.step, "요청하지 않은 단계이거나 같은 단계의 두 번째 문제"))
                continue
            made, why = check_draft(draft, step)
            if made:
                quiz.append(made)
            else:
                dropped.append((draft.step, why))
    for number, why in dropped:
        logging.info("퀴즈 문제를 버렸어요: %s단계, %s", number, why)
    quiz.sort(key=lambda one: one["step"])
    return quiz[:MAX_QUESTIONS], dropped


def rule_quiz(steps):
    """모델의 문제를 모두 버렸을 때: '다음 중 N단계의 작업은?' (정답과 보기 모두 승인한 단계 제목)."""
    quiz = []
    titles = [s["title"] for s in steps]
    if len(set(titles)) < 2:
        return quiz
    for step in steps[:MAX_QUESTIONS]:
        wrong = [t for t in dict.fromkeys(titles) if t != step["title"]]
        random.Random(step["no"]).shuffle(wrong)
        choices = [step["title"], *wrong[:2]]
        random.Random(step["no"] * 7).shuffle(choices)
        quiz.append({"prompt": f"다음 중 {step['no']}단계의 작업은 무엇인가요?", "choices": choices,
                     "correct": choices.index(step["title"]), "explanation": f"{step['no']}단계: {step['title']}",
                     "step": step["no"]})
    return quiz


def warm_up(client, progress):
    """모델을 미리 올려 둔다(처음 올릴 때 오래 걸린다). 늦으면 그냥 넘어가고 퀴즈 요청에서 한 번 더 기다린다."""
    if not hasattr(client, "warm_up"):
        return
    progress("AI 모델을 준비하고 있어요.")
    try:
        client.warm_up()
    except LocalModelError as exc:
        if exc.code != "timeout":
            raise


def vary(client, variant):
    """다시 만들 때 지난번과 다른 문제가 나오게 한다(검토 5번). 처음 만들 때는 temperature 0 그대로다.
    문제는 어느 쪽이든 check_draft가 원문과 견줘 거른다."""
    if variant and hasattr(client, "sampling"):
        client.sampling = {"temperature": 0.7, "seed": int(variant) % 2 ** 31}


def make_quiz(steps, client, progress, variant=0, notes=None):
    """퀴즈 목록. notes(목록)를 주면 관리자에게 남길 메모(뺀 문제 수)를 넣는다(검토 16번)."""
    try:
        warm_up(client, progress)
        vary(client, variant)
        quiz, dropped = model_quiz(steps, client, progress, variant)
    except LocalModelError as exc:
        if exc.code == "timeout":
            raise ValueError("AI가 아직 준비 중이라 퀴즈를 만들지 못했어요(응답 시간 초과). 잠시 뒤 다시 만들어 주세요. "
                             "자주 그러면 서버의 .env에서 WISYNC_MODEL_TIMEOUT(초)을 늘려 주세요.") from None
        if exc.code in ("connection", "missing_model") or exc.code.startswith("http_"):
            raise ValueError("AI 모델에 연결하지 못해 퀴즈를 만들지 못했어요. AI가 켜져 있는지 확인하고 다시 만들어 주세요.") from None
        logging.warning("퀴즈 모델 응답 형식 오류: %s", exc.code)
        quiz, dropped = [], [(0, "모델 응답 형식 오류")]
    if dropped:
        progress(f"원문과 맞지 않는 퀴즈 {len(dropped)}문제를 뺐어요.")
        if notes is not None:
            notes.append(f"원문과 맞지 않는 퀴즈 {len(dropped)}문제를 뺐어요.")
    if not quiz:
        quiz = rule_quiz(steps)
    if not quiz and len({s["title"] for s in steps}) < 2:  # 대신 낼 '몇 단계의 작업은?' 문제는 제목이 둘 이상 있어야 한다(검토 12번)
        why = "단계가 1개라" if len(steps) == 1 else "단계 제목이 모두 같아"
        raise ValueError(f"원문으로 확인할 수 있는 퀴즈를 만들지 못했어요. {why} 대신 낼 문제가 없어요. "
                         "단계 내용을 보태거나 다시 만들어 주세요.")
    if not quiz:
        raise ValueError("원문으로 확인할 수 있는 퀴즈를 만들지 못했어요. 단계 내용을 확인하고 다시 만들어 주세요.")
    return quiz


# ---- 슬라이드 ----
def font_path():
    for path in (os.getenv("WISYNC_FONT", ""), *FONTS):
        if path and Path(path).is_file():
            return path
    raise ValueError("영상에 쓸 한글 글꼴을 찾지 못했어요. 서버의 .env에 WISYNC_FONT를 적어 주세요.")


WARN_HEAD = re.compile(r"^\s*(?:주의(?:사항)?|경고|위험)\s*[:：]\s*")


def is_caution_line(line, caution):
    """줄이 주의사항과 같을 때만(앞의 번호와 '주의:'는 빼고 견준다). 주의 글이 일부만 든 작업 줄은 남긴다."""
    caution = flat(WARN_HEAD.sub("", str(caution or "")))
    return bool(caution) and flat(WARN_HEAD.sub("", MARKER.sub("", line))) == caution


def body_lines(step, keep_marker=True):
    """제목과 같은 줄, 주의사항과 같은 줄을 뺀 작업 설명. 주의사항은 따로 한 번만 보이고 읽는다."""
    return [line.strip() if keep_marker else MARKER.sub("", line).strip()
            for line in str(step.get("detail") or "").strip().splitlines()
            if line.strip() and flat(MARKER.sub("", line)) != flat(step["title"])
            and not is_caution_line(line, step.get("caution"))]


def wrap(draw, text, font, width):
    lines = []
    for paragraph in str(text).splitlines() or [""]:
        line = ""
        for char in paragraph:
            if draw.textlength(line + char, font=font) > width and line:
                cut = line.rfind(" ")
                if cut > 0:
                    lines.append(line[:cut])
                    line = line[cut + 1:] + char
                else:
                    lines.append(line)
                    line = char
            else:
                line += char
        lines.append(line)
    return lines


def in_order(steps):
    """단계 번호가 1..N으로 이어지는지. 보류한 단계가 빠지면 번호가 건너뛴다(번호는 내용 확인 화면과 같다)."""
    return [step["no"] for step in steps] == list(range(1, len(steps) + 1))


def step_heading(steps, index):
    """기존 화면의 머리 글: 번호는 단계 번호(퀴즈·학습 화면과 같다). 보류한 단계가 있으면 몇 번째인지 따로 적는다(검토 11번)."""
    no = steps[index]["no"]
    if in_order(steps):
        return f"{no}단계 / 전체 {len(steps)}단계"
    return f"{no}단계 · 승인 {len(steps)}단계 중 {index + 1}번째"


def slide(step, heading, manual, path, with_page=False):
    """장면 바탕 그림. heading은 머리 글(step_heading). with_page면 왼쪽 PANEL 자리를 비우고 글은 오른쪽에 쓴다(쪽 그림은 ffmpeg가 얹는다)."""
    from PIL import Image, ImageDraw, ImageFont
    name = font_path()
    image = Image.new("RGB", (WIDTH, HEIGHT), "#ffffff")
    draw = ImageDraw.Draw(image)
    small = ImageFont.truetype(name, 22)
    body, head, line_height, head_height = ((ImageFont.truetype(name, 26), ImageFont.truetype(name, 34), 36, 46) if with_page
                                            else (ImageFont.truetype(name, 30), ImageFont.truetype(name, 40), 40, 56))
    draw.rectangle((0, 0, WIDTH, 70), fill="#1f3a5f")
    draw.text((40, 20), heading, font=small, fill="#ffffff")
    top = f"{manual.get('name', '')} {manual.get('version', '')}".strip()
    draw.text((WIDTH - 40 - draw.textlength(top, font=small), 20), top, font=small, fill="#dbe4f0")
    if with_page:
        x, y, w, h = PANEL
        draw.rectangle((x - 1, y - 1, x + w, y + h), outline="#c5ced9")
        left = x + w + 30
    else:
        left = 60
    y, width = 100, WIDTH - 60 - left
    for line in wrap(draw, step["title"], head, width)[:3 if with_page else 2]:
        draw.text((left, y), line, font=head, fill="#111111")
        y += head_height
    y += 20
    caution = str(step.get("caution") or "").strip()
    detail = "\n".join(body_lines(step))
    rows = [f"{label}: {step[key].strip()}" for key, label in FIELDS  # 본문에 이미 보이는 값은 한 번만
            if str(step.get(key) or "").strip() and flat(step[key]) not in flat(detail)]
    lines = wrap(draw, detail, body, width) + ([""] + [l for r in rows for l in wrap(draw, r, body, width)] if rows else [])
    box = wrap(draw, f"주의: {caution}", body, width - 40)[:3 if with_page else 2] if caution else []
    box_height = (line_height + 4) * len(box) + 20
    room = (HEIGHT - 70 - y - (box_height + 20 if box else 0)) // line_height
    if len(lines) > room:
        lines = lines[:max(room - 1, 1)] + ["…"]
    for line in lines:
        draw.text((left, y), line, font=body, fill="#222222")
        y += line_height
    if box:
        top_box = HEIGHT - 60 - box_height
        draw.rectangle((left - 10, top_box, WIDTH - 50, HEIGHT - 60), fill="#fdecea", outline="#c62828", width=3)
        for number, line in enumerate(box):
            draw.text((left + 10, top_box + 10 + (line_height + 4) * number), line, font=body, fill="#b71c1c")
    draw.text((left, HEIGHT - 45), f"원문: {step.get('locator', '')}", font=small, fill="#666666")
    image.save(path)


# ---- 원문 쪽 ----
def page_number(locator):
    """locator의 'PDF N쪽'에서 N. 없으면 None."""
    found = PAGE.search(str(locator or ""))
    return int(found.group(1)) if found else None


def _squeeze(text, table=False):
    """띄어쓰기를 뺀 글. 표 위치의 근거는 칸을 ' | '로 이어 붙였으므로 구분자도 뺀다."""
    text = re.sub(r"\(cid:\d+\)", "\ufffd", str(text or ""))
    return re.sub(r"[\s|]+" if table else r"\s+", "", text)


def _page_chars(page):
    """보이는 자리의 똑바로 선 글자를 화면의 줄 순서(위→아래, 줄 안에서 왼쪽→오른쪽)로."""
    left, top, right, bottom = page.cropbox
    chars = [c for c in page.dedupe_chars().chars if c.get("upright", True) and _squeeze(c["text"])
             and left <= (c["x0"] + c["x1"]) / 2 <= right and top <= (c["top"] + c["bottom"]) / 2 <= bottom]
    rows = []
    for char in sorted(chars, key=lambda c: c["bottom"]):
        if rows and char["bottom"] - rows[-1][-1]["bottom"] <= 3:
            rows[-1].append(char)
        else:
            rows.append([char])
    return [char for row in rows for char in sorted(row, key=lambda c: c["x0"])]


def _spans(text, needle):
    found, at = [], text.find(needle)
    while at >= 0:
        found.append((at, at + len(needle)))
        at = text.find(needle, at + 1)
    return found


def find_box(page, quote, table=False):
    """원문 근거가 쪽 안에서 한 곳으로만 찾아지면 그 자리(쪽 너비·높이에 대한 0~1 비율의 x0, y0, x1, y1).
    못 찾거나 여러 곳이거나 돌린 쪽이면 None. 자리를 짐작하지 않는다."""
    if (page.rotation or 0) % 360:
        return None
    chars = _page_chars(page)
    stream = [_squeeze(c["text"]) for c in chars]
    text, owner = "".join(stream), [n for n, piece in enumerate(stream) for _ in piece]
    whole = _squeeze(quote, table)
    if len(whole) < 2:
        return None
    spans = _spans(text, whole)
    if len(spans) != 1:  # 통째로 한 곳에 없으면 줄마다 찾는다(여러 줄 칸 등). 줄마다 꼭 한 곳이어야 한다
        lines = [_squeeze(line, table) for line in str(quote).splitlines()]
        lines = [line for line in lines if line]
        found = [_spans(text, line) for line in lines]
        if not lines or any(len(one) != 1 or len(line) < 2 for one, line in zip(found, lines)):
            return None
        spans = [one[0] for one in found]
    used = [chars[owner[at]] for start, end in spans for at in range(start, end)]
    left, top, right, bottom = page.cropbox
    width, height = right - left, bottom - top
    return (max(0.0, (min(c["x0"] for c in used) - left) / width), max(0.0, (min(c["top"] for c in used) - top) / height),
            min(1.0, (max(c["x1"] for c in used) - left) / width), min(1.0, (max(c["bottom"] for c in used) - top) / height))


def page_lock():
    """pdfium은 여러 스레드가 함께 쓰면 안 된다. 서버(back-end/pdf.py)의 잠금이 있으면 그것을 같이 쓴다."""
    return getattr(sys.modules.get("pdf"), "pdfium_lock", None) or _pdfium_lock


def page_views(pdf, steps, folder, size=None):
    """단계마다 (쪽 그림 경로, 그림 안 강조 자리 비율 또는 None) 또는 None(쪽을 모름 → 글 화면만).
    size는 쪽을 보일 칸의 (너비, 높이), 없으면 PANEL. 쪽은 하나씩 그려 파일로 쓰고 바로 놓는다(긴 매뉴얼의 메모리, 검토 10번)."""
    views = [None] * len(steps)
    wanted = [(n, page_number(step.get("locator"))) for n, step in enumerate(steps)]
    if not pdf or not any(number for _, number in wanted):
        return views
    import io

    import pdfplumber
    import pypdfium2
    from PIL import Image, ImageDraw
    w, h = (size or PANEL[2:])[0] * SHARP, (size or PANEL[2:])[1] * SHARP
    try:
        with page_lock():
            document = pypdfium2.PdfDocument(pdf)
            try:
                count = len(document)
                sizes = {number: document[number - 1].get_size() for number in {number for _, number in wanted if number and number <= count}}
            finally:
                document.close()
    except Exception as exc:  # 깨진 PDF여도 글 화면으로는 만든다
        logging.warning("원문 쪽을 그리지 못해 글 화면만 써요: %s", exc)
        return views
    boxes = {}
    try:
        with pdfplumber.open(io.BytesIO(pdf)) as document:
            for n, number in wanted:
                if number not in sizes:
                    continue
                page = document.pages[number - 1]
                left, top, right, bottom = page.cropbox
                size = sizes[number]
                # 두 프로그램이 본 쪽 모양이 다르면(돌림·자름 차이) 자리를 믿을 수 없다
                if abs((right - left) / max(bottom - top, 1) - size[0] / max(size[1], 1)) > 0.02:
                    continue
                locator = str(steps[n].get("locator") or "")
                boxes[n] = find_box(page, steps[n].get("quote") or "", table="번 표" in locator)
                page.flush_cache()
    except Exception as exc:
        logging.warning("원문에서 강조 자리를 찾지 못해 쪽만 보여요: %s", exc)
    try:
        for number in sorted(sizes):
            with page_lock():
                document = pypdfium2.PdfDocument(pdf)
                try:
                    page = document[number - 1]
                    scale = min(w / max(sizes[number][0], 1), h / max(sizes[number][1], 1))
                    picture = page.render(scale=scale).to_pil().convert("RGB")
                    page.close()
                finally:
                    document.close()
            for n, wanted_number in wanted:
                if wanted_number != number:
                    continue
                canvas = Image.new("RGB", (w, h), "#e9edf2")
                x0, y0 = (w - picture.width) // 2, (h - picture.height) // 2
                canvas.paste(picture, (x0, y0))
                box = boxes.get(n)
                if box:
                    pad = 4 * SHARP
                    rect = (x0 + box[0] * picture.width - pad, y0 + box[1] * picture.height - pad,
                            x0 + box[2] * picture.width + pad, y0 + box[3] * picture.height + pad)
                    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                    ImageDraw.Draw(layer).rectangle(rect, fill=(255, 214, 0, 60), outline=(229, 57, 53, 255), width=3 * SHARP)
                    canvas = Image.alpha_composite(canvas.convert("RGBA"), layer).convert("RGB")
                    box = (max(rect[0], 0) / w, max(rect[1], 0) / h, min(rect[2], w) / w, min(rect[3], h) / h)
                path = folder / f"page-{steps[n]['no']}.png"
                canvas.save(path)
                views[n] = (path, box)
            del picture
    except Exception as exc:
        logging.warning("원문 쪽을 그리지 못해 글 화면만 써요: %s", exc)
        return [None] * len(steps)
    return views


# ---- 음성 ----
SPEAK = r"""
param([string]$list, [int]$rate = 0)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$ko = $voice.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'ko-KR' } | Select-Object -First 1
if (-not $ko) { exit 3 }
$voice.SelectVoice($ko.VoiceInfo.Name)
$voice.Rate = $rate
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($pair in Get-Content -LiteralPath $list -Encoding UTF8) {
  $text, $wav = $pair -split "`t", 2
  $voice.SetOutputToWaveFile($wav, $format)
  $voice.Speak((Get-Content -LiteralPath $text -Raw -Encoding UTF8))
}
$voice.SetOutputToNull()
"""


def narration(step):
    caution = str(step.get("caution") or "").strip()
    parts = [step["title"], *(MARKER.sub("", line).strip() for line in body_lines(step, False))]
    if caution:
        parts.append(f"주의. {caution}")
    return ". ".join(part.rstrip(". ") for part in parts if part) + "."


def speak(steps, folder):
    """단계별 wav 경로 목록. 음성을 못 쓰면 None."""
    return speak_texts([narration(step) for step in steps], folder)


def speak_texts(texts, folder, rate=0):
    """글마다 wav 하나(같은 순서). rate는 말 빠르기(-10~10, 0이 보통). 음성을 못 쓰면 None."""
    if os.name != "nt" or os.getenv("WISYNC_TTS", "").lower() in ("0", "off", "false"):
        return None
    script, pairs = folder / "speak.ps1", []
    script.write_text(SPEAK, encoding="utf-8-sig")
    wavs = []
    for number, said in enumerate(texts, 1):
        text, wav = folder / f"say-{number}.txt", folder / f"say-{number}.wav"
        text.write_text(said, encoding="utf-8")
        pairs.append(f"{text}\t{wav}")
        wavs.append(wav)
    (folder / "say.txt").write_text("\n".join(pairs), encoding="utf-8-sig")
    try:
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                               "-File", str(script), str(folder / "say.txt"), "-rate", str(int(rate))],
                              capture_output=True, timeout=60 + 10 * len(texts), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logging.warning("음성을 만들지 못해 무음으로 만들어요: %s", exc)
        return None
    if done.returncode or not all(w.is_file() and w.stat().st_size > 44 for w in wavs):
        logging.warning("음성을 만들지 못해 무음으로 만들어요 (code %s): %s", done.returncode,
                        done.stderr.decode("utf-8", "replace")[-500:])
        return None
    return wavs


def silent_seconds(step):
    return min(max(len(narration(step)) / 7, 4.0), 20.0)  # 한국어 읽기 1초에 7자쯤


# ---- 합성 ----
def ffmpeg_path():
    found = os.getenv("WISYNC_FFMPEG", "").strip() or shutil.which("ffmpeg")
    if not found or not Path(found).is_file():
        raise ValueError("영상을 만들 ffmpeg를 찾지 못했어요. 서버의 .env에 WISYNC_FFMPEG를 적거나 ffmpeg를 설치해 주세요.")
    return found


def join_audio(wavs, seconds, path):
    """장면마다 음성(없으면 무음)을 이어 붙여 하나의 wav로 만든다. 장면 길이가 정확히 맞는다."""
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        for number, length in enumerate(seconds):
            frames = round(length * RATE)
            data = b""
            if wavs:
                with wave.open(str(wavs[number]), "rb") as one:
                    if (one.getnchannels(), one.getsampwidth(), one.getframerate()) != (1, 2, RATE):
                        raise ValueError("음성 형식이 예상과 달라요.")
                    data = one.readframes(one.getnframes())[:frames * 2]
            out.writeframes(data + b"\0" * (frames * 2 - len(data)))


def wav_seconds(path):
    with wave.open(str(path), "rb") as one:
        return one.getnframes() / one.getframerate()


def ffmpeg_limit(seconds):
    return min(seconds, FFMPEG_LIMIT)


def run_ffmpeg(command, seconds, what):
    try:
        done = subprocess.run(command, capture_output=True, timeout=ffmpeg_limit(120 + 10 * seconds), stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ValueError(TOO_LONG) from None
    if done.returncode:
        logging.error("ffmpeg 오류(%s): %s", what, done.stderr.decode("utf-8", "replace")[-1000:])
        raise ValueError("영상을 합치지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.")


def motion(box, frames):
    """zoompan 식: 장면 앞 60% 동안 부드럽게 확대하며 강조 자리(없으면 가운데)로 옮기고 그 뒤로는 멈춘다."""
    if box:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        zoom = min(max(min(0.75 / max(box[2] - box[0], 0.01), 0.75 / max(box[3] - box[1], 0.01)), 1.15), 2.2)
    else:
        cx, cy, zoom = 0.5, 0.5, 1.08
    p = f"min(on/{max(frames * 0.6, 1):.2f},1)"
    ease = f"({p}*{p}*(3-2*{p}))"
    return (f"z='1+{zoom - 1:.4f}*{ease}'"
            f":x='max(0,min(iw-iw/zoom,(0.5+{cx - 0.5:.4f}*{ease})*iw-iw/zoom/2))'"
            f":y='max(0,min(ih-ih/zoom,(0.5+{cy - 0.5:.4f}*{ease})*ih-ih/zoom/2))'")


def first_frame(background, view, path):
    """장면의 첫 화면(확대 전). 앞 장면의 끝에서 이 그림으로 겹쳐 바뀐다."""
    from PIL import Image
    image = Image.open(background).convert("RGB")
    if view:
        x, y, w, h = PANEL
        image.paste(Image.open(view[0]).convert("RGB").resize((w, h), Image.LANCZOS), (x, y))
    image.save(path)


def scene_clip(ffmpeg, background, view, length, following, clip):
    """장면 하나를 length초(정확히 length*FPS프레임) mp4로. following(다음 장면의 첫 화면)이 있으면
    마지막 FADE초 동안 그 그림으로 겹쳐 바뀐다. 이 시간은 장면 끝의 쉬는 시간(GAP) 안이라 말과 겹치지 않는다."""
    frames = round(length * FPS)
    inputs = ["-loop", "1", "-framerate", str(FPS), "-i", str(background)]
    if view:
        x, y, w, h = PANEL
        inputs += ["-i", str(view[0])]
        graph = (f"[1:v]zoompan={motion(view[1], frames)}:d={frames}:s={w}x{h}:fps={FPS},setsar=1[page];"
                 f"[0:v][page]overlay={x}:{y}:shortest=1,format=yuv420p,setsar=1,settb=1/{FPS}[scene]")
    else:
        graph = f"[0:v]trim=end_frame={frames},format=yuv420p,setsar=1,settb=1/{FPS}[scene]"
    if following:
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{FADE:.2f}", "-i", str(following)]
        graph += (f";[{2 if view else 1}:v]format=yuv420p,setsar=1,settb=1/{FPS}[next];"
                  f"[scene][next]xfade=transition=fade:duration={FADE:.2f}:offset={length - FADE:.2f}[out]")
    else:
        graph += ";[scene]null[out]"
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
               "-map", "[out]", "-frames:v", str(frames), "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "23", "-pix_fmt", "yuv420p", "-video_track_timescale", "15360", "-an", str(clip)]
    run_ffmpeg(command, length, "장면")
    if not clip.is_file():
        raise ValueError("영상을 합치지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.")


def concat_line(path):
    """ffmpeg concat 목록의 한 줄. 경로의 '는 '\\''로 바꾼다(작은따옴표 안에서는 다른 글자를 이스케이프하지 않는다, 검토 17번)."""
    return "file '" + Path(path).as_posix().replace("'", "'\\''") + "'"


def make_video(manual, steps, video_path, progress, shown=None):
    """영상을 만들고 장면 시각 목록과 전체 길이를 돌려준다. 방식은 iso_video.video_style():
    iso(아이소메트릭, 기본), comic(캐릭터 그림이 있으면 만화풍), slide(쪽 그림 슬라이드)."""
    from ai import comic, iso_video
    style = iso_video.video_style()[0]
    if style == "iso":
        return iso_video.make_video(manual, steps, video_path, progress, shown)
    if style == "comic" and comic.available():
        return comic.make_video(manual, steps, video_path, progress, shown)
    ffmpeg = ffmpeg_path()
    video_path = Path(video_path)
    with tempfile.TemporaryDirectory(prefix="wisync-video-", dir=video_path.parent, ignore_cleanup_errors=True) as name:
        folder = Path(name)
        progress("영상 화면을 만들고 있어요.")
        views = page_views(manual.get("pdf"), steps, folder)
        backgrounds = []
        for index, (step, view) in enumerate(zip(steps, views)):
            backgrounds.append(folder / f"slide-{step['no']}.png")
            slide(step, step_heading(steps, index), manual, backgrounds[-1], with_page=bool(view))
        progress("음성을 만들고 있어요.")
        wavs = speak(steps, folder)
        # 0.1초 단위로 맞춘다(30fps에서 3프레임). 장면 길이가 프레임 수와 정확히 맞는다
        seconds = [round((wav_seconds(w) if wavs else silent_seconds(s)) + GAP + 0.05, 1) for s, w in zip(steps, wavs or steps)]
        join_audio(wavs, seconds, folder / "voice.wav")
        total = round(sum(seconds), 1)
        firsts = [folder / f"first-{step['no']}.png" for step in steps]
        for background, view, first in zip(backgrounds, views, firsts):
            first_frame(background, view, first)
        clips = []
        for number, (step, view, background, length) in enumerate(zip(steps, views, backgrounds, seconds), 1):
            progress(f"영상 장면을 만들고 있어요 ({number}/{len(steps)})")
            clips.append(folder / f"scene-{step['no']}.mp4")
            scene_clip(ffmpeg, background, view, length, firsts[number] if number < len(steps) else None, clips[-1])
        (folder / "list.txt").write_text("\n".join(concat_line(clip) for clip in clips), encoding="utf-8")
        progress("영상을 합치고 있어요.")
        run_ffmpeg([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(folder / "list.txt"),
                    "-i", str(folder / "voice.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "96k", "-t", f"{total:.1f}", "-movflags", "+faststart", "-f", "mp4", str(video_path)],
                   total, "합치기")
        if not video_path.is_file() or not video_path.stat().st_size:
            raise ValueError("영상을 합치지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.")
    scenes, at = [], 0.0
    for step, length in zip(steps, seconds):
        scenes.append({"no": step["no"], "start": round(at, 1), "end": round(at + length, 1)})
        at += length
    return scenes, total, bool(wavs)


def make_content(manual, steps, video_path, progress, client):
    if not steps:
        raise ValueError("영상에 넣을 승인한 단계가 없어요.")
    paths = manual.get("video_paths") or [video_path]
    from ai import process_preview
    pdf = manual.get("pdf")
    if pdf:
        # stands: 관리자가 저장한 작업자 자리 {단계 번호: (x, y)}(설비 설정이 있는 매뉴얼의 함체 장면만 쓴다)
        groups = process_preview.prepare(pdf, steps, manual.get("stands"))
    else:
        # Pre-PDF callers retain the original renderer and progress messages.
        active = [s for s in steps if not s.get("holds")]
        groups = [active[i:i + MAX_VIDEO_STEPS] for i in range(0, len(active), MAX_VIDEO_STEPS)]
    if not groups:
        raise ValueError("영상에 넣을 승인한 단계가 없어요.")
    if len(paths) != len(groups):
        raise ValueError(f"영상 한 편에는 승인한 단계를 {MAX_VIDEO_STEPS}개까지 넣을 수 있어요(지금 {len(steps)}개). "
                         "공정과 단계 수에 맞춰 편별 출력 경로를 나눠 올려 주세요.")
    steps = [step for group in groups for step in group]
    notes = [process_preview.MARKER] if pdf else []
    if manual.get("quiz") is not None:
        # 영상만 다시 만들기: 앞서 만든 퀴즈(문제·보기·정답)를 그대로 쓴다. 모델을 부르지 않는다
        quiz = manual["quiz"]
        notes.append("작업자 위치를 반영해 영상만 다시 만들었어요. 퀴즈와 확인·빼기 결정은 그대로예요.")
    else:
        quiz = make_quiz(steps, client, progress, manual.get("variant") or 0, notes)
    from ai import comic, iso_video
    style, why = iso_video.video_style()
    if why:  # 아이소메트릭을 못 써서 다른 방식으로 만든 까닭
        notes.append(why)
    scenes, seconds, voiced = [], 0, True
    for index, path in enumerate(paths):
        group = groups[index]
        shown = []
        def report(message):
            progress(f"{index + 1}/{len(paths)}편 · {message}" if len(paths) > 1 else message)
        part, length, sound = make_video(manual, group, path, report, shown)
        (iso_video.check_shown if style == "iso" else comic.check_shown)(shown, group)
        # 편 안의 시각을 유지한다. 서버가 실제 MP4 길이를 읽어 과정 시각으로 바꾼다.
        if [scene["no"] for scene in part] != [step["no"] for step in group]:
            raise ValueError(f"{index + 1}편의 영상 장면이 승인한 단계와 달라요.")
        scenes.extend(part)
        seconds += length
        voiced = voiced and sound
    # 영상을 만든 뒤에 적는다: 함체 그림으로 그리지 못해 지금 방식으로 바꾼 장면(step['cabinet_off'])까지 알린다
    review = process_preview.review_note(groups) if pdf else ""
    if review:
        notes.insert(1, review)
    if not voiced:
        notes.append("음성을 쓸 수 없어 소리 없는 영상이에요.")
    progress(" ".join(["다 만들었어요.", *notes]))
    # note: 만든 뒤에도 미리보기에서 관리자가 볼 메모(back-end/llm.py Content.note)
    return {"scenes": scenes, "quiz": quiz, "seconds": seconds, "note": " ".join(notes)}
