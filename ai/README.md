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

### 백엔드 연결

`start_llm.bat`을 더블클릭하면 Ollama 앱과 서버를 켜고 브라우저를 엽니다. 답변과 임베딩 모두 11434를 쓰므로
Ollama 앱에 `qwen3.5:9b`와 `qwen3-embedding:0.6b`가 있어야 합니다. PC에 PostgreSQL 17~19가 설치되어 있으면
처음 한 번 그 프로그램만 자료 폴더로 복사해 씁니다. 설치된 데이터베이스에는 접속하지 않습니다.

직접 켤 때는 Ollama를 먼저 켜고 저장소 루트에서 `python back-end/start.py`를 실행합니다.
PDF 분석·답변 생성의 기본 포트는 11435입니다. 11434에 같은 모델이 설치된 경우 서버 자료 폴더의 `.env`에
`WISYNC_OLLAMA_PORT=11434`를 적고 서버를 다시 켭니다. 다른 포트로 자동 전송하지 않습니다.

- 서버가 PDF의 글과 위치를 읽고 `ai.connect.make_steps`가 단계와 경고를 반환합니다. 저장은 서버에서 한 번만 합니다.
  그림이 있는 쪽은 `ai.connect.read_image`가 그림에만 있는 글을 읽습니다.
- Ollama가 꺼져 있거나 모델이 없으면 `ai.connect`의 함수가 `ConnectionError`를 냅니다. 서버는 PDF를 실패로 두지 않고
  10초마다 `ai.connect.check`로 확인하다가, 켜지면 이어서 정리합니다.
- 로그인한 관리자는 `AI 매뉴얼 도우미` 화면(`#/ask`)에서 본인이 올린 문서에 질문합니다.
  화면의 질문은 `POST /api/questions`(`back-end/questions.py`)를 거쳐 `ai.connect.ask`로 옵니다.
- `GET /api/llm`의 `connected`, `content`는 각각 분석, 영상·퀴즈 생성 모듈의 로드 여부입니다.
  Ollama가 켜져 있는지는 관리 > 서버 상태의 "AI 연결"에서 봅니다. 영상·퀴즈 생성은 예시 자료만 지원합니다.

### 하이브리드 검색

`AI 매뉴얼 도우미`의 질문은 단계별 키워드 순위와 의미 유사도 순위를 RRF로 합쳐 찾습니다.
Ollama에 `qwen3-embedding:0.6b`가 필요합니다. 앱은 모델을 자동으로 내려받지 않습니다.
임베딩은 로컬 Ollama 11434를 사용합니다. 다른 로컬 포트는 같은 `.env`에
`WISYNC_EMBED_PORT=11435`처럼 적습니다.

- 백엔드의 DB 초기화 과정에서 `back-end/tables.sql`이 `wisync_server.step_embeddings`를 생성합니다.
  이미 운영 중인 DB라면 마이그레이션 권한으로 해당 파일을 적용해야 합니다.
- 첫 검색에서 허용된 단계만 벡터로 만들어 PostgreSQL `real[]`에 저장합니다. 질문 벡터는 저장하지 않습니다.
  모델 digest나 단계 본문이 바뀌면 해당 벡터를 다시 계산합니다. 첫 질문은 오래 걸릴 수 있습니다.
- 질문 벡터는 CPU로 계산합니다. GPU 메모리가 8GB면 임베딩 모델을 올릴 때마다 답변 모델이 내려가 답이 20초 넘게 늦어지기 때문입니다.
- 규격·설비·단계 번호 조건과 보류·충돌 검사를 우선합니다. 의미 검색은 코사인 유사도 0.55 이상 최대 5단계를 사용합니다.
  두 검색 모두 후보가 없고 주기·횟수 등 관계를 묻는 낱말이 없으면 0.33 이상이며 2위보다 0.05 이상 높은 1위만 추가합니다.
  이 기준은 초기 설정이며 실제 작업지침서로 조정할 수 있습니다.
- `ask` 결과의 `retrieval`이 `hybrid`면 두 검색을 실행한 것이고, `keyword_fallback`이면 임베딩을 사용할 수 없어
  키워드만 사용한 것입니다. 이때 서버 창에도 기록이 남습니다. 순서 질문 등 벡터 검색을 생략한 경우는 `keyword`입니다.
- 직접 호출할 때는 `from ai.hybrid import Hybrid` 후 `rag.search` 또는 `rag.ask`에
  `hybrid=Hybrid(connect)`를 요청별로 전달합니다. 생략하면 기존 키워드 검색을 사용합니다.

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

## 4. PDF 분석 결과를 DB에 저장하고 질문하기

`ai/manuals.py`는 서버가 불러 쓸 함수 세 개입니다. 서버와 화면은 들어 있지 않습니다.
PostgreSQL에 `database/migrations/postgresql` 001~004와 권한 SQL이 적용돼 있어야 합니다.

```python
import psycopg
from psycopg.rows import dict_row

from ai.llm.local import OllamaClient
from ai.manuals import ManualError, analyze_manual, ask_manual, get_manual

def connect():  # 서버가 접속 정보를 관리합니다. 부를 때마다 새 연결을 만들고, 행은 dict_row여야 합니다.
    return psycopg.connect(dsn, row_factory=dict_row)

client = OllamaClient()
try:
    # PDF는 서버가 content_dir 아래에 먼저 저장해 둡니다. source_path는 그 아래 상대 경로입니다.
    saved = analyze_manual(connect, client, content_dir, account_id=account_id,
                           source_path="manuals/12/source.pdf", title="배전반 조립", version_label="Rev.1",
                           source_filename="올린 파일 이름.pdf")
    again = get_manual(connect, account_id=account_id, manual_id=saved.manual_id)  # outline, status, warnings
    result = ask_manual(connect, client, content_dir, account_id=account_id,
                        manual_id=saved.manual_id, question="M8 볼트 체결 토크는?")
    print(result.status, result.answer, result.pages)
except ManualError as error:
    print(error.code, error)
```

- `account_id`는 **서버가 로그인 세션에서 확인한 값**이어야 합니다. 브라우저가 보낸 값을 그대로 넘기면 권한 확인이 무너집니다.
- `source_path`도 서버가 정합니다. 사용자가 입력한 경로를 넘기지 마세요.
- 문서는 올린 본인만 볼 수 있습니다. 서버 관리자도 볼 수 없습니다(`database/docs/design-draft.md` 2장).
- 제목과 주의사항은 원문 글자 그대로 저장하고, 고칠 수 있는 것은 내용과 부품·공구·규격 같은 칸입니다. 나누는 기준은 아래 "제목·주의사항·내용 나누기"에 있습니다.
- 번호가 있는 작업 바로 뒤의 `주기: 2주마다 1회` 같은 항목은 모델이 빠뜨려도 같은 분석 묶음 안에서 `detail`과 `quote`에 보존합니다.
  분석 대상 행이 어느 단계에도 포함되지 않으면 쪽과 행 번호를 경고로 남깁니다.
- 주기 항목은 라벨과 함께 `condition`에 저장합니다. 이미 다른 적용 조건이 있으면 기존 값을 유지하고 단계의 `issues`에 주기 확인을 요청합니다.
- 이미지나 도면이 있는 쪽은 JPEG로 렌더링해 `run_image()`에 전달합니다. 스캔과 이미지에서 읽은 문구는 `PDF n쪽 이미지 판독`으로 표시하고, 원본 대조가 끝날 때까지 해당 단계는 보류합니다.
- `saved.warnings`는 단계에 붙일 수 없는 문서 경고입니다. 글을 읽지 못한 쪽(스캔 등), 제외한 행, 단계에서 빠진 원문이 있어도 저장은
  성공합니다. 경고는 `manuals.error_message`에 한 줄씩 저장되고 `get_manual`로 다시 읽을 수 있습니다.
  서버가 검토 저장을 만들 때 `error_message`를 비우면 이 경고가 사라집니다.
- `status`는 경고나 단계의 `issues`가 하나라도 있으면 `needs_review`, 없으면 `draft`입니다.
- 답은 원문 인용입니다. 모델은 근거 번호만 고르고, 쪽 번호는 검색한 원문에서 나옵니다. `result.citations`에는 인용마다 원문(`quote`)과 그것을 나눈 `title`, `detail`, `caution`이 있습니다.
- "주의사항은?"처럼 대상 없이 물으면 모델 없이 그 PDF의 주의사항을 모두 돌려줍니다.
- 모델 호출이 여러 번일 수 있어 분석과 질문 모두 오래 걸릴 수 있습니다. 후보 6개마다 한 번씩 부릅니다.

### 제목·주의사항·내용 나누기

`ai/llm/pdf_parts.py`가 모델 없이 나누므로 같은 글은 늘 같게 나뉩니다. 모델이 제목이나 주의사항을 바꿔 답해도 저장하지 않습니다.

- **제목**: 번호 붙은 제목 행, 작업표의 작업명·공정명 칸, 공정표의 공정명. 제목 행 아래의 1), 2)는 같은 제목의 단계가 됩니다. 제목 행이 없으면 작업 문장이 제목입니다.
- **주의사항**: `주의:`, `※`, `[경고]` 같은 표시, "~하지 않는다", "말 것", "금지", "위험이 있다"로 끝나는 문장, "주의사항" 아래에 이어진 행, 표의 주의사항 칸. 규칙이 놓친 문장은 모델이 고른 것 가운데 위험이나 보호구를 말하는 문장만 받고, 글은 원문에서 가져옵니다.
- **내용**: 나머지입니다. "12 N·m로 조이되 더 조이지 않는다", "10 N·m를 넘지 않는다"처럼 작업 값이 든 문장은 고칠 수 있어야 하므로 내용에 둡니다.
- 공정명 칸이 있는 공정표는 한 장이 한 단계이고 모델을 부르지 않습니다. 작업 없이 주의사항만 있으면 `detail`이 빈 단계로 남깁니다.
- 단계를 더하거나 원문 근거를 바꿀 때는 `parts_of(section, quote, 저장된 주의사항)`으로 같은 규칙을 다시 씁니다. 이미 주의사항으로 저장한 글은 규칙이 몰라보는 문장이어도 주의사항으로 둡니다.

### 업로드한 PDF 안에서 누락과 불일치 찾기

`analyze_sections`는 작업 단계 추출 후 해당 PDF의 본문, 표, 이미지 판독 행으로 임시 검색 색인을 만듭니다. 모델 학습과 별도 벡터 DB 없이 동작합니다. 다른 업로드나 이전 판은 검수 근거에 들어가지 않습니다.

- **값이 없음**은 명시된 기술 항목의 빈칸·미기재 표시, 측정값의 단위 누락 등을 표시합니다. 표의 열 제목과 단위 열, 이어지는 행을 함께 읽고 병합된 자리는 제외합니다.
- **값이 다름**은 같은 항목의 작업 대상과 조건을 검색해 관련 원문을 최대 3개씩 대조합니다. 모델은 충돌하거나 빈칸에 참고할 수 있는 근거 쌍의 번호만 반환합니다. 서버가 실제 근거에서 쪽·표·행과 값을 가져와 `issues`에 넣습니다.
- 검수자가 원본을 확인하고 수정하거나 보류합니다. 참고값으로 빈칸을 자동으로 채우지 않습니다. 단계에 연결하기 어려운 행과 비교 실패는 문서 경고에 남습니다.

`outline`은 내용 확인·직접 수정 화면이 그대로 읽는 단계 배열입니다. 모든 칸이 항상 있습니다.

| 칸 | 내용 |
| --- | --- |
| `title` | 제목. 원문 그대로이고 180자까지입니다. 고치지 않습니다. |
| `detail` | 내용. 원문에서 제목 행과 주의사항을 뺀 글입니다. 주의사항만 있는 단계는 빈 문자열입니다. |
| `caution` | 주의사항. 원문 그대로이고 없으면 빈 문자열입니다. 고치지 않습니다. |
| `quote` | 그 단계의 원문 전체 |
| `locator` | 쪽 단위 `PDF 3쪽`. 화면에 주는 원문 목록(`sections`)의 `locator`와 같아야 합니다. |
| `part`, `tool`, `spec`, `condition`, `direction` | 모델이 옮긴 원문 값. 없으면 빈 문자열입니다. 주의 문장은 넣지 않습니다. |
| `ordered` | 번호로 시작하고 앞 단계 번호와 이어지면 `true`. 공정표와 주의사항만 있는 단계도 `true`입니다. |
| `issues` | 사람이 확인할 문구 배열. 없으면 `[]`입니다. |

| 결과 | 뜻 |
| --- | --- |
| `result.status == "answered"` | 답변함 |
| `result.status == "no_evidence"` | 이 문서에 근거 없음. `result.omitted`가 있으면 모델에 보내지 못한 후보가 있습니다. |
| `not_found` | 문서가 없거나, 남의 문서이거나, 정지된 계정(구분하지 않음) |
| `source_missing` / `source_path` | 원문 파일 없음 / 저장 폴더 밖이거나 링크를 지나는 경로 |
| `source_in_use` | 이미 등록된 원문 위치 |
| `unreadable` / `no_steps` | PDF에서 글을 읽을 수 없음 / 작업 단계를 찾지 못함 |
| `model_unavailable` | 모델 연결 실패, 시간 초과, HTTP 오류(`error.detail`로 구분) |
| `model_response` | 모델 응답 형식 오류 |
| `invalid_question` | 질문이 1~400자가 아님 |

`not_found`부터는 모두 `ManualError.code` 값입니다. 분석이 실패하면 DB에 아무 행도 남지 않습니다.
PDF를 읽는 pdfplumber는 이 폴더의 `requirements.txt`에, DB 연결에 쓰는 psycopg는 `database/requirements.txt`에 있습니다.

시험은 PostgreSQL 서버 도구(`initdb`)가 있는 PC에서 실행합니다. 임시 서버를 새로 띄우고 끝나면 지웁니다. 모델은 가짜입니다.
Node가 있으면 `front-end`의 내용 확인·직접 수정 화면 코드도 함께 돌립니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r ..\database\requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

제목·주의사항·내용 나누기만 볼 때는 PostgreSQL이 필요 없습니다: `-m unittest discover -s tests -p test_parts.py`

## 5. 저장한 문서 전체에 질문하기 (RAG)

`ai/rag.py`는 문서를 고르지 않고 물어도 본인의 작업지침서 전체에서 맞는 단계를 찾아 답합니다.
DB에 저장된 단계를 검색하고, 찾은 단계만 모델에 보내 답을 쓰게 한 뒤, 답의 수치·방향·이름이 근거와 맞는지 대조합니다.

```python
from ai import rag

result = rag.ask(connect, client, account_id=account_id, question="M8 볼트 체결 토크는?")
print(result.status, result.answer)
for source in result.sources:
    print(source["document"], source["version_label"], source["step_no"], source["page"], source["detail"])

found = rag.search(connect, account_id=account_id, question="M8 볼트")  # 모델 없이 검색만
```

- `connect`, `client`, `account_id`는 4번과 같습니다. `manual_id`를 주면 그 문서에서만, `approved_only=True`를 주면 승인된 문서에서만 찾습니다.
- 답만 보여 주지 말고 `sources`의 문서, 판, 단계, 쪽을 함께 보여 주세요. `approved`가 `False`이면 검토 전 문서입니다.
- `generated`가 `True`이면 모델이 쓴 문장, `False`이면 DB에 저장된 글 그대로입니다. 모델의 문장이 근거와 다르면 저장된 글을 돌려줍니다.
- 이름이 같은 문서는 개정일이 가장 늦은 판에서만 찾습니다. 개정일이 없으면 올린 날로 봅니다. 찾지 않은 옛 판은 `older`에 있습니다.
- 순서를 묻거나 문서 이름만 말하면 모델 없이 그 문서의 단계를 저장된 순서대로 돌려줍니다.
- 주의사항을 물으면 저장된 주의사항만 글자 그대로 답하고 `cautions_only`가 `True`입니다. "냉각팬 교체 주의사항"처럼 문서 이름만 말하면 모델 없이 그 문서의 주의사항을 모두 답합니다.
- 다른 질문에서는 모델이 내용으로만 답을 쓰고, 근거로 고른 단계의 주의사항을 그 아래에 그대로 붙입니다. 모델이 주의사항을 바꿔 쓴 답은 버리고 저장된 글을 돌려줍니다.
- 나누기 전에 저장한 문서도 읽을 때 같은 규칙으로 나눠 답합니다(`rag.divided`). 웹 서버도 같은 함수로 나눠 보여 주고, 내용 확인을 저장하면 나눈 대로 저장합니다.
- 제목은 고치지 않으므로, 내용의 값을 고치면 제목에 옛 값이 남을 수 있습니다. 이때 화면에는 `rag.shown_title(step)`이 주는 내용의 첫 줄을 보여 줍니다.
- 질문에 `M8`, `3호기`처럼 규격이나 설비 번호가 있으면 그것이 적힌 단계나 문서에서만 찾습니다.
- “유압 펌프 교체 주기”에서 “교체 주기”만 일치하는 필터 단계는 검색에서 제외합니다. 검색 후보가 없으면 답변 생성 모델을 호출하지 않습니다.
- DB에서 읽는 것은 `manuals`의 제목, 판, 개정일, 상태, `outline`입니다. 퀴즈 정답, 점수, 사원 정보는 읽지 않습니다.
- 분석이 끝난 문서(`draft`, `needs_review`, `approved`)에서만 찾습니다. 새 판이 아직 분석 중이면 그 전 판으로 답합니다.
- 검토에서 고친 `detail`로 답합니다. 고치기 전 값이 다른 칸에 남아 있으면 쓰지 않습니다. `quote`는 원문입니다.

| `result.status` | 뜻 |
| --- | --- |
| `answered` | 답변함 |
| `no_evidence` | 저장된 문서에서 답을 찾지 못함 |
| `choose_document` | 순서나 주의사항 전체를 물었는데 어느 문서인지 정할 수 없음. `choices`에서 고른 문서의 `manual_id`를 넣어 다시 물으세요. |

`omitted`는 질문과 맞지만 답에 쓰지 않은 단계입니다. 비어 있지 않으면 빠진 단계가 있다고 화면에 알려 주세요.
보류한 단계가 질문에 더 잘 맞으면 다른 단계로 대신 답하지 않고 `no_evidence`와 함께 여기에 알립니다.

| `reason` | 뜻 |
| --- | --- |
| `held` | 검토에서 보류한 단계 |
| `conflict` | 검토하면서 `spec`만 고쳐 `detail`과 값이 다름. `detail`도 고치면 다시 쓰입니다. |
| `unreadable` | 읽을 수 없는 글자가 들어 있음 |
| `directive` | 작업이 아니라 AI에게 하는 지시가 들어 있음 |
| `not_sent` | 한 번에 보내는 양(8단계, 2,000자)을 넘음. 질문을 더 자세히 하면 줄어듭니다. |

실패하면 4번과 같은 `ManualError`(`invalid_question`, `model_unavailable`, `model_response`)가 납니다.
남의 문서나 정지된 계정이면 문서가 없는 것과 똑같이 `no_evidence`이고, `account_id`가 번호가 아니면 `not_found`입니다.

낱말로 검색합니다. 활용형, 붙여 쓴 말, 자주 쓰는 비슷한 말(조이다·체결, 바꾸다·교체)은 맞추지만 뜻만 비슷한 말은 놓칠 수 있습니다.
벡터 검색은 DB에 벡터 열이 없고 설치된 임베딩 모델도 없어 넣지 않았습니다.

## 폴더 구성

| 경로 | 내용 |
| --- | --- |
| `ai/llm/local.py` | 모델 호출과 응답 검증 |
| `ai/llm/pdf_retrieval.py` | PDF에서 추출한 글에서 질문의 근거 찾기 |
| `ai/llm/pdf_parts.py` | 원문을 제목·주의사항·내용으로 나누기, 공정표 읽기(모델 없음) |
| `ai/llm/pdf_vision.py` | 쪽 그림에서 글 읽기. 글자층에 있는 글은 다시 넣지 않습니다. |
| `ai/manuals.py` | PDF 분석 저장, 재조회, 문서별 질문(PostgreSQL 연동) |
| `ai/rag.py` | 저장한 문서 전체에서 근거를 찾아 답하기(RAG) |
| `ai/llm/pdf_review.py`, `ai/prompts/pdf_review.md` | 현재 PDF의 원문 검색과 검수 판정(RAG) |
| `ai/prompts/` | PDF 작업 단계 나누기(`pdf_steps.md`), 질문의 근거 고르기(`pdf_answer.md`), DB 근거로 답 쓰기(`rag_answer.md`) 지시문 |
| `scripts/` | 설치, 서버 실행, 모델 다운로드 |
| `tests/` | `ai/manuals.py`, `ai/rag.py`, `ai/llm/pdf_parts.py` 시험, 시험용 임시 PostgreSQL |

웹 화면, 서버, DB 접속 설정은 들어 있지 않습니다.

## 문제가 생기면

| 증상 | 조치 |
| --- | --- |
| WinGet이 없거나 설치할 수 없음 | Python 3.12와 Ollama를 직접 설치하고 새 창에서 다시 실행합니다. |
| 11435 포트 사용 중 | 이미 켜 둔 AI 서버 창에서 Ctrl+C로 종료합니다. |
| 모델 다운로드 중단 | `scripts\download_models.ps1`을 다시 실행합니다. |
| 서버 시작 실패 | `ai/models/ollama/server.log`를 확인합니다. |
