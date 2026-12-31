# WI-Sync 팀원용 빠른 시작

**Windows에서 Python과 PostgreSQL을 한 번 준비한 뒤 이 폴더의 start.bat를 더블클릭하세요.** 관리자 권한은 필요 없습니다. 첫 실행과 의존성 변경 시에는 전용 가상환경에 Python 패키지를 자동 설치합니다. 외부 프로그램과 모델은 직접 준비해야 합니다.

1. 아래 방법으로 feature/test1을 받고 **test1** 폴더를 엽니다. ZIP 안에서 바로 실행하지 마세요.
2. Python 3.10 이상과 PostgreSQL 16 이상 Windows ZIP을 준비합니다. ZIP 속 pgsql 폴더를 사용자 홈의 **WI-Sync-test1 안에 postgres라는 이름**으로 복사합니다. 아래에 복사 명령이 있습니다.
3. start.bat를 더블클릭합니다. 새 로컬 DB가 준비되고 서버가 시작되면 기본 브라우저가 열립니다. 첫 화면에서 가짜 관리자를 만드세요. 이후 접속 주소는 http://localhost:8000/ 입니다.
4. 종료할 때는 서버 창에서 **Ctrl+C**를 누르고 DB 종료를 기다리세요. 배치 종료 확인이 나오면 Y를 누릅니다. 다시 시작할 때는 같은 start.bat를 누르세요. 브라우저만 닫으면 서버가 계속 실행됩니다.
5. 오류가 나면 창이 대기합니다. 위쪽 메시지를 읽고 아래 해결표를 확인하세요. 다른 서버가 사용 중인 포트는 건드리지 말고 시험용 포트를 바꾸세요.

PDF 분석·도우미에는 로컬 Ollama와 모델, 교육 영상에는 FFmpeg와 글꼴 등이 추가로 필요합니다. [구조·영상 규칙·인수인계](WI-Sync_개발인수인계.md)도 확인하세요.

## 1. Git 또는 ZIP으로 받기

PowerShell에서 쓰기 가능한 빈 작업 폴더를 열고 한 가지 방법만 선택하세요. 이후 명령은 start.bat가 있는 test1에서 실행합니다.

~~~powershell
git --version
git clone --single-branch --branch feature/test1 https://github.com/tnals4780-glitch/shinji-s.git wi-sync-team
Set-Location .\wi-sync-team\test1
~~~

Git이 없으면 [브랜치 ZIP](https://github.com/tnals4780-glitch/shinji-s/archive/refs/heads/feature/test1.zip)을 내려받아 전체 압축을 풀고 안쪽 test1을 엽니다. 명령으로 받으려면 다음을 사용하세요.

~~~powershell
Invoke-WebRequest -Uri 'https://github.com/tnals4780-glitch/shinji-s/archive/refs/heads/feature/test1.zip' -OutFile .\wi-sync-team.zip
Expand-Archive .\wi-sync-team.zip -DestinationPath .\wi-sync-team
Set-Location (Get-ChildItem .\wi-sync-team -Directory | Select-Object -First 1).FullName
Set-Location .\test1
Get-Item .\start.bat, .\requirements.txt
~~~

## 2. 최초 준비

[Python Windows](https://www.python.org/downloads/windows/)에서 pip와 venv가 포함된 64비트 CPython을 준비하세요. 시작 코드의 하한은 3.10이며 3.12를 권장합니다. 자동 실행은 py -3을 먼저 확인하고 python으로 대체합니다. 아래에서 py가 없으면 py -3을 python으로 바꾸세요.

~~~powershell
py -3 --version
py -3 -m pip --version
py -3 -c "import venv, sys; print(sys.executable)"
~~~

[PostgreSQL Windows 바이너리 ZIP](https://www.enterprisedb.com/download-postgresql-binaries) 16 이상을 받아 압축을 풉니다. Windows 서비스 등록은 필요 없습니다. 아래는 다운로드 폴더 바로 아래에 pgsql이 있는 경우입니다. 다른 위치에 풀었다면 첫 줄만 바꾸세요. **기존 DB 폴더를 복사하거나 덮어쓰지 마세요.**

~~~powershell
$src = Join-Path $HOME 'Downloads\pgsql'
$env:WISYNC_DATA_DIR = Join-Path $HOME 'WI-Sync-test1'
$pg = Join-Path $env:WISYNC_DATA_DIR 'postgres'
if (!(Test-Path "$src\bin\initdb.exe")) { throw 'pgsql 폴더 위치를 확인하세요.' }
if (Test-Path $pg) { throw '이미 postgres가 있습니다. 덮어쓰지 말고 버전을 확인하세요.' }
New-Item -ItemType Directory -Force $env:WISYNC_DATA_DIR | Out-Null
Copy-Item -LiteralPath $src -Destination $pg -Recurse
& "$pg\bin\postgres.exe" --version
& "$pg\bin\pg_ctl.exe" --version
& "$pg\bin\initdb.exe" --version
~~~

프로젝트와 별도인 새 시험 폴더만 사용하세요. 기본 경로는 위 명령과 같습니다. 별도 위치를 지정할 경우 같은 창에서 환경변수를 먼저 설정한 뒤 그 위치에 postgres를 준비하고 .\start.bat를 실행합니다. PowerShell에서 바꾼 값은 탐색기 더블클릭에 전달되지 않습니다.

## 3. 실행기가 하는 일과 설정

~~~powershell
.\start.bat
~~~

같은 동작을 Python에서 직접 시작하려면 아래 한 줄만 사용하세요. 두 방식을 동시에 실행하지 마세요.

~~~powershell
py -3 .\back-end\start.py --desktop
~~~

- 처음에는 자료 폴더의 .env를 만들고 기존 파일은 유지합니다. 환경변수가 .env보다 우선합니다. 기본 예시는 다음과 같습니다. 따옴표 없이 한 줄에 한 값씩 적으세요.
- 일반 start.py를 옵션 없이 호출하면 다른 기본 폴더와 DB 연결 규칙을 쓰므로 팀 시험에는 --desktop을 사용하세요.

~~~ini
WISYNC_HOST=127.0.0.1
WISYNC_PORT=8000
WISYNC_OLLAMA_PORT=11434
WISYNC_VIDEO_STYLE=iso
~~~

- DATABASE_URL, WISYNC_MIGRATION_DATABASE_URL, WISYNC_CONTENT_DIR, WISYNC_BACKUP_DIR, WISYNC_BASE_URL이 이미 지정되어 있으면 보호를 위해 중단합니다. 운영용 설정을 바꾸지 말고 분리된 환경을 사용하세요.
- 전용 venv와 설치 기록은 자료 폴더 안에 둡니다. 첫 준비에는 인터넷이 필요합니다. 이후에는 네 requirements.txt의 내용을 비교합니다. 설치가 끝나야 venv/installed.txt가 기록됩니다. 가상환경을 직접 활성화할 필요가 없습니다.
- local_db.py가 새 postgres-data를 초기화하고 로컬 전용 포트 55432 또는 사용 가능한 포트를 고릅니다. 앱 계정과 소유자 계정을 분리하고 store.py에서 마이그레이션과 권한, tables.sql을 적용합니다. 014_scene_stands.sql은 위치와 수정 버전용입니다. check_db.py는 해당 열과 권한을 점검합니다. SQL 파일을 직접 실행하거나 수정하지 마세요.
- 서버가 바인딩된 뒤 첫 설정 창이 열립니다. 첫 관리자 ID는 예를 들어 demo_owner처럼 영문 소문자로 시작하는 3~64자로 정합니다. 비밀번호는 영문과 숫자를 섞은 12~128자로 직접 만드세요. 설정 주소, 비밀번호 파일, DB와 로그를 공유하지 마세요.
- 학습자 시험은 관리자 화면에서 직원 명단 양식을 받아 가짜 직원 한 명을 등록합니다. CSV UTF-8 첫 줄은 사원 번호,이름,부서이고 다음 줄 예시는 90001,시험하나,연습팀입니다. 로그아웃 후 가입 신청하고 관리자로 승인한 뒤 학습자로 로그인합니다.

다른 PowerShell에서 아래처럼 확인합니다. 포트를 변경했다면 주소에도 반영합니다. 정상이라면 리디렉션 뒤 200이 나오고 브라우저에서 첫 설정 또는 로그인 화면이 보입니다.

~~~powershell
(Invoke-WebRequest -UseBasicParsing http://localhost:8000/).StatusCode
~~~

## 4. Python 패키지와 시험

루트 requirements.txt 한 개가 아래 세 목록을 묶습니다. 겹치는 항목은 pip가 공통으로 만족하는 버전을 고릅니다. 버전을 완전히 고정한 파일은 아닙니다.

| 파일 | 포함하는 항목 |
|---|---|
| back-end/requirements.txt | FastAPI, Uvicorn, argon2-cffi, psycopg의 binary와 pool, python-multipart, pypdfium2, pdfplumber |
| ai/requirements.txt | httpx, pydantic, pdfplumber, Pillow, pypdfium2 |
| database/requirements.txt | psycopg의 binary, argon2-cffi |

자동 설치를 쓰면 수동 설치는 건너뜁니다. **서버 없이 의존성만 확인**하려면 별도 새 시험 환경에서 다음을 실행하세요. 앱의 venv와 분리되어 있습니다.

~~~powershell
$check = Join-Path $env:TEMP ("wi-check-" + [guid]::NewGuid())
$env:WISYNC_DATA_DIR = Join-Path $check 'data'
New-Item -ItemType Directory $env:WISYNC_DATA_DIR | Out-Null
py -3 -m venv "$check\venv"
$python = Join-Path $check 'venv\Scripts\python.exe'
& $python -m pip install -r .\requirements.txt
& $python -m pip check
& $python -c "import fastapi, uvicorn, argon2, psycopg, psycopg_pool, python_multipart, pypdfium2, pdfplumber, httpx, pydantic, PIL"
& $python -m unittest discover -s ai/tests
& $python -m unittest discover -s back-end/tests
~~~

이 시험 창은 끝나면 닫으세요. 공개 시험은 표준 unittest를 쓰므로 별도 pytest 설치가 필요 없습니다. 의존성 설치 없이 실행할 수 있는 장면·실행기 시험은 다음과 같습니다.

~~~powershell
py -3 -m unittest discover -s tests
~~~

## 5. AI와 영상 기능

외부 도구와 모델은 실행기가 내려받지 않습니다. 프로그램은 배포 페이지에서 파일 크기와 이용 조건을 확인하세요. 모델은 태그별 용량과 디스크 여유를 먼저 확인하고 동의한 경우에만 아래 pull을 실행하세요. 모델 다운로드에는 인터넷이 필요합니다. 문서 내용은 로컬에서만 처리하고 합성 자료만 사용하세요.

- [Ollama](https://ollama.com/download/windows)에서 로컬 실행 환경을 준비합니다. 앱이 이미 떠 있다면 serve를 또 실행하지 마세요. 꺼져 있다면 별도 창에서 ollama serve를 실행합니다. 배치 기본값은 11434이고 코드 자체의 모델 기본 포트는 11435입니다. 다른 포트는 .env의 WISYNC_OLLAMA_PORT로 맞춥니다. 지연이 길면 WISYNC_MODEL_TIMEOUT=180처럼 초 단위로 설정합니다.
- [기본 분석 모델](https://ollama.com/library/qwen3.5:9b)과 [선택 임베딩 모델](https://ollama.com/library/qwen3-embedding:0.6b)의 크기는 링크에서 확인하세요. 임베딩 포트는 WISYNC_EMBED_PORT이며 기본 11434입니다.

~~~powershell
ollama --version
ollama list
ollama pull qwen3.5:9b
# 선택 기능을 사용할 때만 다음 줄의 주석을 해제하세요.
# ollama pull qwen3-embedding:0.6b
ollama list
~~~

- 영상은 [FFmpeg](https://ffmpeg.org/download.html)의 libx264와 AAC, 한글 글꼴을 사용합니다. 기본 iso 그림에는 Chrome 또는 Edge가 필요합니다. 자동 탐색이 안 되면 .env에 WISYNC_FFMPEG, WISYNC_BROWSER, WISYNC_FONT를 각각 실행 파일이나 글꼴 파일의 전체 경로로 적습니다. 선택 음성은 Windows System.Speech 한국어 음성입니다. 없으면 무음이 될 수 있고 WISYNC_TTS=0으로 끌 수 있습니다.

~~~powershell
ffmpeg -version
ffmpeg -hide_banner -encoders 2>&1 | Select-String 'libx264| aac '
Test-Path "$env:WINDIR\Fonts\malgun.ttf"
Get-Item "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe","$env:ProgramFiles\Google\Chrome\Application\chrome.exe" -ErrorAction SilentlyContinue | Select-Object Name,VersionInfo
~~~

관리번호 DEMO-00-01과 가상 단계만 담은 합성 PDF를 만들어 등록한 뒤 근거 검토 → 승인 → 영상·퀴즈 생성 → 공개 → 학습과 도우미 순서로 확인합니다. 실제 매뉴얼, 설비 원본과 캐릭터 PNG는 제외했습니다. 포함한 JSON은 가상 1칸 설비라 실제 장면을 재현하지 않습니다. comic은 캐릭터가 없으면 슬라이드로 대체됩니다.

## 6. 문제가 생기면

| 증상 | 확인할 내용 |
|---|---|
| Python을 못 찾음 | 새 터미널에서 py -3 --version 또는 python --version을 확인합니다. Microsoft Store 바로가기만 있으면 Python을 먼저 준비하세요. |
| 포트 사용 중 | 자료 폴더의 .env에서 WISYNC_PORT=8010처럼 빈 번호로 바꾸고 다시 실행합니다. 기존 프로세스를 종료하지 마세요. |
| PostgreSQL 누락 또는 실행 실패 | postgres 바로 아래 bin, lib, share가 있는지, 버전과 Windows 실행 라이브러리가 맞는지 확인합니다. pgsql이 한 번 더 중첩되면 안 됩니다. |
| DB가 실행 중이거나 준비가 불완전함 | 중복 실행 여부와 자료 폴더의 postgres.log, postgres-server.log를 확인합니다. 잠금 파일이나 DB를 지우지 말고 새 폴더로 분리하세요. |
| pip 오류, 모듈 누락 | 네트워크, Python 버전과 패키지 범위를 확인합니다. 서버가 꺼진 상태에서 자료 폴더의 venv 전용 Python으로 위 pip install과 pip check를 실행하세요. |
| 첫 설정 창이 안 열림 | 기본 브라우저를 지정하고 이번 시험 서버를 Ctrl+C로 종료한 뒤 다시 실행하세요. 첫 설정은 자동으로 열린 탭에서만 가능합니다. |
| AI·영상 실패 | ollama list와 로컬 포트, FFmpeg 인코더, 브라우저, 글꼴을 확인하세요. .env 변경 후에는 시험 서버를 다시 시작합니다. |

## 검증 범위

새로 받은 공개본을 기준으로 Python 모듈과 패키지 목록을 대조했습니다. Python 3.12와 3.14에서 기본 시험 10개가 통과했습니다. 가상환경 생성·설치 재사용과 도구 응답은 모의 시험입니다. Windows 한글·공백 경로에서 배치의 설정 생성과 포트 충돌·PostgreSQL 누락 중단을 확인했습니다. 실제 설치, PostgreSQL 초기화, 서버·브라우저 통합, 모델과 영상 생성은 이번 점검에서 실행하지 않았습니다. 기존 AI·PDF 시험의 의존성 누락이 설치 후 해소되는지는 위 별도 환경에서 재확인이 필요합니다.
