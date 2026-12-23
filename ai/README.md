# WI-Sync 로컬 LLM (Windows)

내 PC에서 `qwen3.5:9b` 모델을 실행하고 Python 코드로 호출합니다. API 키는 필요 없습니다.
아래 명령은 모두 이 `ai` 폴더에서 PowerShell을 열고 실행합니다.

## 1. 설치 (처음 한 번)

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Python 가상환경, Ollama, 모델(약 6.6GB)을 준비합니다. `Setup OK`가 나오면 끝입니다.
Python 3.11~3.14나 Ollama가 없으면 WinGet으로 설치합니다.

## 2. AI 서버 켜기

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

창을 열어 두세요. 주소는 `http://127.0.0.1:11435`이고 종료는 Ctrl+C입니다.

## 3. 사용하기

이 폴더에 아래 내용을 `test.py`로 저장합니다.

```python
from ai.llm.local import OllamaClient

client = OllamaClient()
print(client.chat("한국어로 한 문장만 답하세요.", "볼트를 조이기 전에 확인할 것은?"))
```

새 PowerShell 창에서 실행합니다. 첫 답변은 모델을 불러오느라 오래 걸릴 수 있습니다.

```powershell
.\.venv\Scripts\python.exe test.py
```

- `client.chat(지시문, 질문)`: 일반 텍스트 답변
- `client.run(프롬프트 파일, 데이터, Pydantic 모델)`: 정해진 JSON 구조로 답변
- `client.run_image(프롬프트 파일, 데이터, 이미지 bytes, Pydantic 모델)`: 이미지 분석

## 폴더 구성

| 경로 | 내용 |
| --- | --- |
| `ai/llm/local.py` | 모델 호출과 응답 검증 |
| `ai/llm/pdf_retrieval.py` | PDF에서 추출한 글에서 질문의 근거 찾기 |
| `ai/prompts/` | PDF 작업 단계 나누기(`pdf_steps.md`), 질문의 근거 고르기(`pdf_answer.md`) 지시문 |
| `scripts/` | 설치, 서버 실행, 모델 다운로드 |

PDF에서 글을 추출하는 기능, 웹 화면, 서버, DB는 들어 있지 않습니다.

## 문제가 생기면

| 증상 | 조치 |
| --- | --- |
| WinGet이 없거나 설치할 수 없음 | Python 3.12와 Ollama를 직접 설치하고 새 창에서 다시 실행합니다. |
| 11435 포트 사용 중 | 이미 켜 둔 AI 서버 창에서 Ctrl+C로 종료합니다. |
| 모델 다운로드 중단 | `scripts\download_models.ps1`을 다시 실행합니다. |
| 서버 시작 실패 | `ai/models/ollama/server.log`를 확인합니다. |
