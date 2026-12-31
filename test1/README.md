# WI-Sync Windows 팀원용 빠른 시작

**Windows x64에서 test1 폴더의 start.bat를 더블클릭하세요. Python이 없어도 시작합니다.** Windows PowerShell 5.1, Windows 기본 curl.exe와 tar.exe, 인터넷 연결, 기본 웹 브라우저가 필요합니다. 일반 사용자 권한으로 실행하세요.

1. 아래 Git 명령으로 feature/test1을 받거나 ZIP 전체를 풀어 test1 폴더를 엽니다. 압축 파일 안에서 실행하지 마세요.
2. start.bat를 열고 화면의 프로그램·모델·저장 위치를 확인합니다. **Y를 입력하고 Enter를 한 번** 누르면 필요한 항목만 다운로드합니다. 다른 응답은 취소입니다. 모든 항목이 준비되어 있으면 설치 질문 없이 실행합니다.
3. 새 로컬 시험 DB와 서버가 준비되면 자동으로 열린 브라우저에서 가짜 관리자 계정을 만드세요. 이후 기본 주소는 http://localhost:8000/ 입니다.
4. 서버 창에서 Ctrl+C를 누르고 DB 종료를 기다리세요. 배치 종료 확인이 나오면 Y를 누릅니다. 다시 시작할 때도 start.bat를 엽니다. 브라우저만 닫으면 서버는 계속 실행됩니다. 별도 로컬 Ollama는 앱 종료 후에도 실행될 수 있습니다.
5. 오류 창은 메시지를 읽을 수 있도록 대기합니다. 아래 해결표를 확인한 뒤 다시 실행하세요. [구조와 검증 기록](WI-Sync_개발인수인계.md)도 참고하세요.

## 얼마나 받나요?

Windows에서 모두 없을 때 **약 9.53 GB + pip 패키지**입니다. 아래는 2026-12-31 기준 십진 단위의 네트워크 전송 예상량입니다. 설치 후 디스크 점유량은 압축 해제와 캐시 때문에 달라집니다. 처음에는 **여유 공간 20 GB 이상**을 권장합니다. PDF와 생성 영상 보관 공간은 별도로 준비하세요.

| 항목과 출처 | 다운로드 | 기본 위치 |
|---|---:|---|
| [Python 3.14.11 x64, Astral 배포본](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) | 23.77 MB | 자료 폴더의 python |
| [PostgreSQL 17.12, EDB](https://www.enterprisedb.com/download-postgresql-binaries) | 386.26 MB | postgres |
| [Ollama 0.40.26](https://github.com/ollama/ollama/releases/tag/v0.40.26) | 1.812 GB | ollama |
| [FFmpeg 9.1 essentials, Gyan](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) | 119.47 MB | ffmpeg |
| [분석·도우미 qwen3.5:9b](https://ollama.com/library/qwen3.5:9b) | 6.551 GB | 사용자 홈의 .ollama/models |
| [검색 qwen3-embedding:0.6b](https://ollama.com/library/qwen3-embedding:0.6b) | 639.15 MB | 같은 모델 저장소 |

네 프로그램은 총 2,341,544,561바이트입니다. [Windows용 llama.cpp 모델의 공개 명세](https://registry.ollama.ai/v2/library/qwen3.5/manifests/9b)에서 본체 5,629,109,120바이트, 이미지 처리용 projector 921,704,832바이트와 기타 레이어·설정 11,598바이트를 합치면 6,550,825,550바이트입니다. 공식 페이지의 7.6 GB는 별도 MLX 형식입니다. [임베딩 전체](https://registry.ollama.ai/v2/library/qwen3-embedding/manifests/0.6b)는 639,150,858바이트입니다. 태그의 최신 파일과 로컬 캐시에 따라 실제 전송량은 달라집니다.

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

## 2. 자동 설치와 저장 위치

기본 자료 폴더는 사용자 홈 아래 WI-Sync-test1입니다. 다른 드라이브를 쓰려면 아래처럼 저장소 밖의 **새 경로**를 정하고 같은 PowerShell에서 실행하세요. 다음에도 같은 명령을 쓰세요. 이 창의 환경변수는 탐색기에 전달되지 않습니다.

~~~powershell
$env:WISYNC_DATA_DIR = Join-Path $HOME 'WI-Sync-test1'
.\start.bat
~~~

- Windows 설치 서비스 등록이나 시스템 PATH 변경 없이 전용 폴더에 풉니다. 기존 Python 3.10~3.14 x64와 venv·ensurepip, Ollama CLI 0.17.0 이상, libx264·AAC 지원 FFmpeg를 탐색합니다. PostgreSQL은 자료 폴더의 16 이상 바이너리만 재사용합니다. 시스템 DB는 연결하지 않습니다.
- tools.json에 적힌 HTTPS 주소에서 받아 크기와 SHA-256이 모두 일치할 때만 압축을 풉니다. 기존 프로그램 폴더를 덮어쓰지 않습니다. 버전 확인 실패 시 해당 폴더를 보존하고 중단합니다.
- 기본 11434 포트의 로컬 Ollama 목록을 확인합니다. 꺼져 있으면 동의 화면에 두 모델 모두 예상량으로 표시하고, 동의 후 로컬 서버를 시작해 다시 확인합니다. 이미 있는 태그는 유지하고 누락 모델만 Ollama pull로 받은 뒤 이름, 크기와 digest를 확인합니다. 모델이 다른 드라이브에 있으면 그 드라이브에도 공간이 필요합니다. 이미 실행 중인 서버의 저장 설정이 우선합니다.
- 프로그램과 모델, pip 패키지를 받을 때만 외부 다운로드가 필요합니다. 추론은 로컬에서 진행합니다. 합성 시험 자료만 사용하세요.

## 3. 실행기가 하는 일과 설정

~~~powershell
.\start.bat
~~~

아래는 도구가 갖춰진 개발자용 직접 실행입니다. 프로그램·모델 설치 단계는 생략합니다. 두 방식을 동시에 실행하지 마세요. 시스템 Python이 없으면 py -3 대신 자료 폴더의 python 안에 있는 python.exe를 사용하세요.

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

start.bat가 두 모델을 준비하므로 일반 사용자는 따로 내려받지 않아도 됩니다. 기존 로컬 서버가 별도 포트라면 자료 폴더의 .env에서 WISYNC_OLLAMA_PORT와 WISYNC_EMBED_PORT를 지정하세요. 새 설정은 둘 다 11434입니다. 이전 .env에 분석 포트가 없으면 기존 코드 기본값 11435를 유지합니다. 분석 지연 시 WISYNC_MODEL_TIMEOUT=180처럼 초 단위로 설정합니다.

설치 후 별도 PowerShell에서 기본 포트의 모델 목록을 확인할 수 있습니다.

~~~powershell
(Invoke-RestMethod http://127.0.0.1:11434/api/tags).models | Select-Object name,size
~~~

- 영상은 [FFmpeg](https://ffmpeg.org/download.html)의 libx264와 AAC, 한글 글꼴을 사용합니다. 기본 iso 그림에는 Chrome 또는 Edge가 필요합니다. 자동 탐색이 안 되면 .env에 WISYNC_FFMPEG, WISYNC_BROWSER, WISYNC_FONT를 각각 실행 파일이나 글꼴 파일의 전체 경로로 적습니다. 선택 음성은 Windows System.Speech 한국어 음성입니다. 없으면 무음이 될 수 있고 WISYNC_TTS=0으로 끌 수 있습니다.

~~~powershell
$ff = Join-Path $HOME 'WI-Sync-test1\ffmpeg\bin\ffmpeg.exe'
if (!(Test-Path $ff)) { $ff = 'ffmpeg' }
& $ff -version
& $ff -hide_banner -encoders 2>&1 | Select-String 'libx264| aac '
Test-Path "$env:WINDIR\Fonts\malgun.ttf"
Get-Item "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe","$env:ProgramFiles\Google\Chrome\Application\chrome.exe" -ErrorAction SilentlyContinue | Select-Object Name,VersionInfo
~~~

관리번호 DEMO-00-01과 가상 단계만 담은 합성 PDF를 만들어 등록한 뒤 근거 검토 → 승인 → 영상·퀴즈 생성 → 공개 → 학습과 도우미 순서로 확인합니다. 실제 매뉴얼, 설비 원본과 캐릭터 PNG는 제외했습니다. 포함한 JSON은 가상 1칸 설비라 실제 장면을 재현하지 않습니다. comic은 캐릭터가 없으면 슬라이드로 대체됩니다.

## 6. 문제가 생기면

| 증상 | 확인할 내용 |
|---|---|
| PowerShell 정책 차단 | 신뢰할 수 있는 Git 원격에서 직접 복제하세요. 조직 정책으로 스크립트 실행이 제한되면 담당자에게 승인된 실행 방법을 문의하세요. 실행 정책은 변경하지 않습니다. |
| 다운로드 중단·오프라인 | 연결과 여유 공간을 확인하고 재실행하세요. 완료한 도구와 모델은 재사용합니다. 중단된 프로그램 압축 파일은 다시 받습니다. |
| 해시 불일치·실행 파일 누락 | 검증을 끄지 말고 최신 브랜치와 배포처를 확인하세요. 기존 폴더는 보존하고 새 시험 경로로 다시 준비하세요. |
| Python 직접 실행 불가 | 포터블 방식은 시스템 PATH를 바꾸지 않습니다. 자료 폴더의 python 또는 venv/Scripts에 있는 python.exe를 사용하세요. |
| 포트 사용 중 | 자료 폴더의 .env에서 WISYNC_PORT=8010처럼 빈 번호로 바꾸고 다시 실행합니다. 기존 프로세스를 종료하지 마세요. |
| PostgreSQL 누락 또는 실행 실패 | postgres 바로 아래 bin, lib, share가 있는지, 버전과 Windows 실행 라이브러리가 맞는지 확인합니다. pgsql이 한 번 더 중첩되면 안 됩니다. |
| DB가 실행 중이거나 준비가 불완전함 | 중복 실행 여부와 자료 폴더의 postgres.log, postgres-server.log를 확인합니다. 잠금 파일이나 DB를 지우지 말고 새 폴더로 분리하세요. |
| pip 오류, 모듈 누락 | 네트워크, Python 버전과 패키지 범위를 확인합니다. 서버가 꺼진 상태에서 자료 폴더의 venv 전용 Python으로 위 pip install과 pip check를 실행하세요. |
| 첫 설정 창이 안 열림 | 기본 브라우저를 지정하고 이번 시험 서버를 Ctrl+C로 종료한 뒤 다시 실행하세요. 첫 설정은 자동으로 열린 탭에서만 가능합니다. |
| AI·영상 실패 | 위 모델 목록과 로컬 포트, FFmpeg 인코더, 브라우저, 글꼴을 확인하세요. .env 변경 후에는 시험 서버를 다시 시작합니다. |

## 검증 범위

Windows PowerShell 5.1에서 아래 모의 시험을 실행했습니다. 한글·공백 경로의 합성 압축 파일, 잘못된 해시, 기존 폴더 보호, 오프라인, 용량 부족, 통합 동의 및 거절, 모델 재사용과 실패, 포트 충돌을 확인합니다. 프로그램 배포 URL의 응답과 크기, 공개 체크섬, 두 모델의 명세도 확인했습니다.

~~~powershell
powershell.exe -NoProfile -File .\tests\bootstrap.tests.ps1
~~~

이전 실행기와 장면 시험은 Python 3.12 및 3.14에서 각각 10개 통과했습니다. 실제 설치 패키지 전체 다운로드와 해시 재계산, 모델 다운로드·추론, pip 설치, PostgreSQL 초기화, 서버·브라우저와 영상 생성 통합은 이번 점검에서 실행하지 않았습니다.
