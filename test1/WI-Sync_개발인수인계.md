# WI-Sync 개발 인수인계

2026-12-31 기준 작업 중인 변경과 새 파일을 선별한 공개본입니다. [설치와 실행](README.md)은 새 자료 폴더에서 진행하세요. PostgreSQL 16 이상을 사용합니다.

## 어디를 고치나요?

| 작업 | 먼저 볼 파일 |
|---|---|
| 화면 전환, API 연결 | front-end/pages/prototype/router.js, screens 폴더, front-end/services/prototype-api.js |
| 실행과 계정 | back-end/start.py → main.py, auth.py, members.py |
| PDF와 검토 | back-end/pdf.py, manuals.py, reviews.py, ai/ai/llm과 prompts |
| 교육 자료와 도우미 | back-end/courses.py, questions.py, ai/ai/content.py, rag.py |
| 작업자 위치 | back-end/stands.py, ai/ai/scene_plan.py, stand_edit.py, process_preview.py |
| 영상 구성 | ai/ai/iso_video.py, cabinet_art.py, cabinet_video.py |

### DB 준비

local_db.py가 자료 폴더의 postgres를 사용해 postgres-data를 만들고 앱과 소유자 계정을 분리합니다. store.py와 database/db/directory/postgres.py에서 초기화 경로와 적용 이력을 확인하세요. database/migrations/postgresql의 번호 순 SQL, grants, back-end/tables.sql이 한 세트입니다. 013은 영상 편과 시간, 014는 단계별 작업자 좌표와 동시 수정 확인용 row_version을 저장합니다. 적용한 SQL은 해시를 검사하므로 다음 번호로 변경을 추가하세요. 기존 DB 연결은 자동 준비 경로가 다릅니다. 이 공개본은 운영 반영·복구 절차와 과거 내부 문서를 제공하지 않습니다. 오류에 원본 문서 경로가 표시되면 새 시험 환경 설정부터 확인하세요.

### 한 과정을 따라가기

1. 시험용 PDF 첫 쪽에 관리번호 DEMO-00-01과 공정명, 애자 확인 같은 가상 단계만 적습니다. ai/ai/equipment의 같은 번호 JSON은 가상 1칸 설비입니다. 등록 후 추출한 쪽, 표, 숫자와 단위, 주의 사항을 PDF와 대조합니다. 스캔 자료는 오독 가능성이 있습니다.
2. 단계와 근거를 고쳐 승인합니다. 설정이 없으면 함체를 추측하지 않습니다. 위치가 연결된 함체 장면에서 작업자 자리를 옮긴 뒤 장애물, 문, 이동 경로와 손 도달 여부를 확인합니다. 충돌 시 다시 불러와 최신 위치를 확인하고 저장하세요. 저장한 좌표는 기존 MP4에 즉시 반영되지 않습니다.
3. 기존 자료에서 영상만 다시 만들기를 선택합니다. courses.py가 원본 문제 순서, 제외한 문제와 확인·제외 결정까지 복사합니다. 전체 재생성은 문제가 달라질 수 있습니다. 재생성 전후 문제와 정답, 근거, 결정 상태를 비교하세요.
4. 편 경계와 재생 시간, 자막을 확인하고 공개합니다. 가상 학습자로 영상 시청과 퀴즈 응시를 시험하세요. 도우미에 PDF로 답할 수 있는 질문과 근거가 없는 질문을 각각 넣고 인용 쪽과 답변을 대조하세요. 로컬 모델 연결은 connect.py에서 확인합니다. 지연 시 WISYNC_MODEL_TIMEOUT을 조정하세요. hybrid.py의 임베딩 모델은 qwen3-embedding:0.6b이며 WISYNC_EMBED_PORT 기본값은 11434입니다.

### 영상 디자인과 회귀 점검

- 기본 iso는 같은 편에서 인물 크기를 유지합니다. 일반 편은 가장 큰 장면에 맞춰 최대 1.7배, 함체가 그려지는 혼합편은 일반 장면도 1.7배로 맞춥니다. 작업자 기준 높이는 약 301픽셀입니다.
- 걷는 중에도 제목, 단계 배지, 주의 카드와 자막을 가리지 않게 합니다. 손이 닿지 않으면 팔을 늘려 표현하지 않습니다. 장면 대체 안내와 잘림을 확인하세요.
- 설명에서 제목과 주의 중복을 빼고 PDF 줄바꿈을 이어 문장과 쉼표로 자막을 나눕니다. 함체 장면으로 바꾸어도 조각과 시간을 유지하세요. 음성은 Windows 한국어 음성을 사용하며 지원하지 않으면 무음일 수 있습니다.
- 공개 허락 미확인 캐릭터 PNG는 제외했습니다. comic에 그림이 없으면 슬라이드로 처리합니다. 글꼴은 동봉한 OFL을 따릅니다.

### 검증 기록과 다음 작업

- 초기 공개 때 Python 3.14로 독립 시험 4개가 통과했습니다. 이후 start.bat와 실행기 시험 6개를 추가해 Python 3.12와 3.14에서 총 10개가 통과했습니다. 실행 방법과 준비물은 README를 따르세요. 설비 미등록, 가상 배치, 배율 상수, 프롬프트 개수와 014 존재를 검사합니다. 실제 영상 품질을 검사하는 시험은 아닙니다.
- 기존 시험의 과거 실패 내역은 이 공개본에서 재현하거나 해결 여부를 확인하지 못했습니다. 이번에는 기본 Python에 pydantic과 pdfplumber가 없어 아래 두 묶음이 각각 import 단계에서 멈췄습니다. 준비한 가상환경 Python으로 다시 실행하세요.

~~~powershell
& "$env:WISYNC_DATA_DIR/venv/Scripts/python.exe" -m unittest discover -s ai/tests
& "$env:WISYNC_DATA_DIR/venv/Scripts/python.exe" -m unittest discover -s back-end/tests
~~~

- 다음 작업은 깨끗한 PC에서 설치, 014 적용, Ollama 응답, 합성 PDF 업로드부터 학습까지, 위치 동시 수정, 혼합편 렌더링과 퀴즈 보존을 검증하는 것입니다. 실제 설비나 문서가 섞일 수 있는 기존 시험 자료는 제외했으므로 합성 회귀 시험을 늘려 주세요.
- 각자 별도 브랜치와 새 자료 폴더를 쓰세요. 가짜 계정만 쓰고 PDF, 설비 원본, 로그, DB, 영상, 백업, 환경 파일은 커밋하지 마세요. 변경 전후 시험 명령과 결과를 남기고 git diff --cached로 공개 범위를 확인하세요.

## Windows 설치기 유지보수

- 시작 경로는 start.bat → bootstrap.ps1 → back-end/start.py --desktop → main.py입니다. Windows PowerShell이 tools.json의 고정 버전과 SHA-256을 읽어 기존 프로그램을 탐색합니다. 전용 PostgreSQL은 자료 폴더의 postgres/bin에서만 사용합니다. Python이 없어도 설치를 시작합니다.
- 설치 화면은 프로그램 4개와 qwen3.5:9b, qwen3-embedding:0.6b 중 필요한 항목을 묶어 한 번 동의를 받습니다. 전부 없으면 Windows 기준 약 9.53 GB 외에 pip 패키지가 필요합니다. 여유 공간은 20 GB 이상을 권장합니다. 모델 사이트의 7.6 GB는 MLX용입니다. Windows GGUF 본체와 projector를 포함한 용량 계산은 README에서 확인하세요.
- Ollama가 꺼져 있으면 두 모델을 계획에 넣고 동의 후 로컬 서버를 시작합니다. 각 포트의 /api/tags를 다시 확인하고 없는 태그만 pull합니다. 프로그램 버전과 달리 모델 태그는 가리키는 파일이 바뀔 수 있습니다. 기존 서버와 모델은 삭제하지 않습니다. 오류가 나면 연결과 공간을 확인하고 재실행하세요.
- 배포본을 바꿀 때는 원본 URL과 공개 체크섬, 바이트 수, 압축 내부 경로와 실행 확인 조건을 함께 대조하세요. 모델명 변경 시 ai/ai/llm/local.py, hybrid.py, back-end/desktop.py, bootstrap.ps1, README를 함께 점검하세요. 새 버전으로 기존 DB를 자동 교체하지 마세요.
- tests/bootstrap.tests.ps1은 임시 경로에서 합성 파일과 모의 응답을 사용합니다. 실제 설치와 다운로드는 하지 않습니다. 다음 통합 점검에서는 별도 승인받은 깨끗한 Windows x64 환경에서 새 설치 → 재실행 → 합성 PDF 분석 → 학습 → 종료를 확인해야 합니다.
