"""백엔드가 원문과 저장을 담당한다. 이 모듈은 그림에서 읽은 글, 추출된 단계, 질의응답만 반환한다.

AI가 꺼져 있으면 ConnectionError를 낸다. 서버는 올린 PDF를 실패로 두지 않고 AI가 켜질 때까지 기다린다.
"""
import os

from ai import manuals, rag
from ai.hybrid import Hybrid
from ai.llm.local import LocalModelError, OllamaClient
from ai.llm.pdf_vision import read_image_section
from ai.manuals import ManualError

OFF = ("connection", "missing_model", "http_404")  # AI를 켜거나 모델을 설치하면 풀리는 오류


def client():
    try:
        return OllamaClient(port=int(os.getenv("WISYNC_OLLAMA_PORT", "11435")))
    except ValueError:
        raise ValueError("WISYNC_OLLAMA_PORT 설정을 확인하세요.") from None


def _run(function, *args):
    """function(client, *args). 모델 오류를 서버가 구분하는 오류로 바꾼다."""
    model = client()
    try:
        return function(model, *args)
    except LocalModelError as exc:
        if exc.code in OFF:
            raise ConnectionError(str(exc)) from None
        raise ValueError(str(manuals._model_error(exc))) from None


def check():
    """AI가 켜져 있고 모델이 설치됐는지 확인한다. 모델을 메모리에 올리지는 않는다."""
    _run(OllamaClient.check_model)


def read_image(pdf, page, text):
    """쪽의 그림에만 있는 글을 {locator, text}로 돌려준다. text는 그 쪽에서 이미 읽은 글이다."""
    return _run(read_image_section, pdf, page, text)


def make_steps(pdf, sections, progress):
    """검토 화면과 동일한 원문 위치를 쓰기 위해 서버가 읽어 둔 sections를 사용한다."""
    progress("작업 단계를 분석하고 있습니다.")
<<<<<<< HEAD
    steps, notes = _run(lambda model: manuals.analyze_sections(sections, model, pdf))
=======
    try:
        steps, notes = manuals.analyze_sections(sections, client(), pdf)
    except LocalModelError as exc:
        raise ValueError(str(manuals._model_error(exc))) from None
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    if not steps:
        raise ValueError(str(ManualError("no_steps")))
    return {"steps": steps, "note": "\n".join(dict.fromkeys(notes))}


def ask(connect, account_id, manual_id, question):
    hybrid = Hybrid(connect)
    return rag.ask(connect, client(), account_id=account_id, manual_id=manual_id, question=question, hybrid=hybrid)
