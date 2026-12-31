"""백엔드가 원문과 저장을 담당한다. 이 모듈은 추출된 단계, 영상과 퀴즈, 질의응답만 반환한다."""
import logging
import os

from ai import manuals, pictures, quiz, rag, video
from ai.manuals import ManualError
from ai.hybrid import Hybrid
from ai.llm.local import LocalModelError, OllamaClient


def client():
    try:
        return OllamaClient(port=int(os.getenv("WISYNC_OLLAMA_PORT", "11435")))
    except ValueError:
        raise ValueError("WISYNC_OLLAMA_PORT 설정을 확인하세요.") from None


def make_steps(pdf, sections, progress):
    """검토 화면과 동일한 원문 위치를 쓰기 위해 서버가 읽어 둔 sections를 사용한다."""
    progress("작업 단계를 분석하고 있습니다.")
    try:
        steps, notes = manuals.analyze_sections(sections, client(), pdf)
    except LocalModelError as exc:
        raise ValueError(str(manuals._model_error(exc))) from None
    if not steps:
        raise ValueError(str(ManualError("no_steps")))
    return {"steps": steps, "note": "\n".join(dict.fromkeys(notes))}


def find_pictures(pdf, steps):
    """단계 순서대로, 단계마다 [(쪽, (x0, y0, x1, y1), 이름), ...]. 그림이 없는 단계는 []다. 모델을 쓰지 않는다.

    쪽은 1부터, 자리는 보이는 쪽의 왼쪽 위에서 잰 pt, 이름은 200자까지라 서버의 pictures.add에 그대로 넣을 수 있다. 그림을 찾지 못해도 오류를 내지 않는다."""
    try:
        known = [{"no": no, **{key: step.get(key) or "" for key in ("title", "quote", "locator")}} for no, step in enumerate(steps, 1)]
        found = pictures.find(pdf, known)
        return [[(one.page, tuple(one.box), one.label[:200].strip()) for one in found[step["no"]]] for step in known]
    except Exception:
        logging.exception("단계의 그림을 찾지 못함")
        return [[] for _ in steps]


def make_content(manual, steps, video_path, progress):
    """승인한 단계로 퀴즈와 영상을 만든다. 단계에 적힌 글만 쓰므로 모델이 꺼져 있어도 된다.

    단계의 picture_places(find_pictures가 단계마다 주는 목록과 같은 모양)는 관리자가 고른 그림이다. 없거나 None이면 원문에서 찾고, []이면 그림을 넣지 않는다."""
    progress("퀴즈를 만드는 중")
    questions = quiz.make(steps)
    scenes, seconds = video.make(manual, steps, video_path, progress)
    return {"scenes": scenes, "quiz": questions, "seconds": seconds}


def ask(connect, account_id, manual_id, question):
    hybrid = Hybrid(connect)
    return rag.ask(connect, client(), account_id=account_id, manual_id=manual_id, question=question, hybrid=hybrid)
