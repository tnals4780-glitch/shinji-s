# WI-Sync 공개 개발본

작업 지침 PDF를 사람이 검토한 뒤 영상과 퀴즈로 만들어 학습하는 앱입니다. 이 폴더만 복사해도 같은 상대 경로를 씁니다. [개발 인수인계](WI-Sync_개발인수인계.md)에서 구조와 검증 범위를 확인하세요.

## 새 Windows 시험 환경

Python 3.10 이상, PostgreSQL Windows 바이너리, 로컬 Ollama, FFmpeg, 한글 글꼴과 Chrome 또는 Edge가 필요합니다. 아래는 코드에서 확인한 절차입니다. 이번 공개 점검에서는 설치와 서버 구동을 하지 않았습니다.

1. 이 README가 있는 폴더에서 새 PowerShell을 열고 다음을 실행합니다. 외부 DB나 파일 경로가 설정된 터미널은 사용하지 마세요.

~~~powershell
$env:WISYNC_DATA_DIR = Join-Path $env:TEMP ("wisync-" + [guid]::NewGuid())
New-Item -ItemType Directory $env:WISYNC_DATA_DIR
python -m unittest discover -s tests
~~~

2. 새 자료 폴더에 PostgreSQL 배포본 전체를 풀어 postgres/bin/initdb.exe와 pg_ctl.exe가 오게 합니다. DATABASE_URL, WISYNC_MIGRATION_DATABASE_URL, WISYNC_CONTENT_DIR은 설정하지 않습니다. 앱이 로컬 DB를 준비합니다. 임시 폴더에 장기 보관 자료를 두지 마세요.
3. 별도 터미널에서 로컬 Ollama에 qwen3.5:9b가 있는지 ollama list로 확인합니다. 없으면 시험 환경에서 ollama pull qwen3.5:9b로 준비하세요. 기본 포트 11434에서 ollama serve를 실행하는 경우 자료 폴더의 .env에 다음을 저장합니다. 환경변수가 파일보다 우선합니다. 앱 기본 모델 포트는 11435입니다.

~~~ini
WISYNC_OLLAMA_PORT=11434
WISYNC_HOST=127.0.0.1
WISYNC_PORT=8000
WISYNC_VIDEO_STYLE=iso
~~~

4. FFmpeg는 PATH 또는 WISYNC_FFMPEG로 지정합니다. 브라우저와 한글 글꼴을 못 찾으면 WISYNC_BROWSER와 WISYNC_FONT에 각 파일 위치를 적으세요. 공개본에서 OS별 고정 경로를 제거했습니다.
5. 첫 터미널에서 python back-end/start.py로 시작합니다. 자료 폴더에 venv를 만들고 back-end와 ai의 requirements.txt를 설치하므로 첫 준비에는 인터넷이 필요합니다. 기존 서버와 포트가 겹치면 새 포트를 사용하세요.

자동으로 열린 초기 설정 화면에서 가짜 관리자만 만드세요. 이후 기본 주소는 http://127.0.0.1:8000/ 입니다. Ctrl+C로 종료합니다. 합성 PDF만 사용하고 설정 코드와 .env는 공유하지 마세요.

## 확인 순서

관리자로 합성 PDF 등록 → 단계와 근거 쪽 검토 → 승인 → 영상과 퀴즈 생성 → 미리보기와 공개 → 시험 학습자로 재생·응시·도우미 확인 순서입니다. 위치 조정은 설비 설정이 일치해야 합니다. 영상만 다시 만들 때 퀴즈와 검토 결정을 비교하세요. 실제 매뉴얼과 캐릭터 원본은 들어 있지 않습니다.
