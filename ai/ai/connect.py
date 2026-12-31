"""백엔드가 원문과 저장을 담당한다. 이 모듈은 추출된 단계, 영상과 퀴즈, 질의응답만 반환한다."""
import os

from ai import manuals, quiz, rag, video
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


def make_content(manual, steps, video_path, progress):
    """승인한 단계로 퀴즈와 영상을 만든다. 단계에 적힌 글만 쓰므로 모델이 꺼져 있어도 된다."""
    progress("퀴즈를 만드는 중")
    questions = quiz.make(steps)
    scenes, seconds = video.make(manual, steps, video_path, progress)
    return {"scenes": scenes, "quiz": questions, "seconds": seconds}


def ask(connect, account_id, manual_id, question):
    hybrid = Hybrid(connect)
    return rag.ask(connect, client(), account_id=account_id, manual_id=manual_id, question=question, hybrid=hybrid)
