"""백엔드가 원문과 저장을 담당한다. 이 모듈은 추출된 단계와 질의응답만 반환한다."""
import os

from ai import content, manuals, rag
from ai.manuals import ManualError
from ai.hybrid import Hybrid
from ai.llm.local import LocalModelError, OllamaClient


DEFAULT_TIMEOUT = 110  # 초. 모델이 느린 PC는 .env의 WISYNC_MODEL_TIMEOUT으로 늘린다


def model_timeout():
    text = os.getenv("WISYNC_MODEL_TIMEOUT", "").strip()
    try:
        return float(text) if text else DEFAULT_TIMEOUT
    except ValueError:
        raise ValueError("WISYNC_MODEL_TIMEOUT 설정을 확인하세요(초 단위 숫자).") from None


def client():
    try:
        port = int(os.getenv("WISYNC_OLLAMA_PORT", "11435"))
    except ValueError:
        raise ValueError("WISYNC_OLLAMA_PORT 설정을 확인하세요.") from None
    timeout = model_timeout()
    try:
        return OllamaClient(port=port, timeout=timeout)
    except ValueError:
        raise ValueError("WISYNC_OLLAMA_PORT, WISYNC_MODEL_TIMEOUT 설정을 확인하세요.") from None


def make_steps(pdf, sections, progress):
    """검토 화면과 동일한 원문 위치를 쓰기 위해 서버가 읽어 둔 sections를 사용한다."""
    progress("작업 단계를 분석하고 있습니다.")
    try:
        steps, notes = manuals.analyze_sections(sections, client(), pdf)
    except LocalModelError as exc:
        raise ValueError(str(manuals._model_error(exc))) from None
    if not steps:
        raise ValueError(str(ManualError("no_steps")))
    from ai.process_preview import prepare, review_note
    plan = prepare(pdf, [dict(step, no=n) for n, step in enumerate(steps, 1)])
    for group in plan:
        for item in group:
            steps[item["no"]-1]["process"] = item["process"]
    note = review_note(plan)
    if note:
        notes.append(note)
    return {"steps": steps, "note": "\n".join(dict.fromkeys(notes))}


def make_content(manual, steps, video_path, progress):
    """승인한 단계로 영상(video_path에 mp4)과 퀴즈를 만든다. 장면 글은 단계 그대로, 퀴즈는 모델이 내고 코드가 원문과 견준다."""
    return content.make_content(manual, steps, video_path, progress, client())


def ask(connect, account_id, manual_id, question, approved_only=False):
    """account_id는 매뉴얼을 올린 계정이다. 직원이 물을 때 서버는 올린 관리자의 id와 approved_only=True를 넘긴다."""
    hybrid = Hybrid(connect)
    return rag.ask(connect, client(), account_id=account_id, manual_id=manual_id, question=question,
                   approved_only=approved_only, hybrid=hybrid)
