# WI-Sync 데이터베이스 사용 매뉴얼 (PostgreSQL, 마이그레이션 013 기준)

- 대상: 서버를 설치하고 운영하는 담당자
- 기준 파일: `database/migrations/postgresql/001`~`013`, `database/rollback/postgresql_013_down.sql`, `database/rollback/postgresql_012_down.sql`, `database/rollback/postgresql_011_down.sql`, `database/rollback/postgresql_010_down.sql`, `database/rollback/postgresql_009_down.sql`, `database/rollback/postgresql_008_down.sql`, `database/rollback/postgresql_007_down.sql`, `database/rollback/postgresql_006_down.sql`, `database/rollback/postgresql_005_down.sql`, `database/rollback/postgresql_004_down.sql`, `database/migrations/postgresql/grants/`
- 설계 근거: [design-draft.md](../design-draft.md) (2026-12-23 owner 승인)
- 이 문서의 사원 번호, 이름, 비밀번호, 주소는 모두 **가짜 값**입니다. 실제 값을 문서나 파일에 적지 마세요.

> **운영 DB 주의**
> 마이그레이션 004는 기존 데이터를 지웁니다. 지우는 것은 활성화 코드 테이블, 계정·역할 다대다 테이블, `login_id` 칼럼, 활성화 대기 계정입니다.
> 지금까지는 **테스트용 PostgreSQL에서만 확인했습니다.**
> 운영 DB에 적용하기 전에 반드시 데이터를 백업(11장)하고 **별도 승인**을 받으세요.

## 목차

1. 개요
2. 설치와 환경 설정
3. 마이그레이션 적용과 되돌리기
4. 사원 디렉터리 CLI
5. 테이블 트리와 식별키
6. 화면과 테이블 대응표
7. 신입 사원 번호 등록과 회원가입
8. 비밀번호 초기화
9. 콘텐츠 종류별 저장 방식
10. 관리자 ID 생성 절차
11. 백업과 복구 (DB와 콘텐츠 파일 함께)
12. 오류 해결

---

## 1. 개요

이 데이터베이스는 매뉴얼(작업지침서 PDF)을 교육 콘텐츠로 바꾸는 프로그램의 저장소입니다. 콘텐츠는 동영상, 미니게임, 퀴즈 세 가지입니다.

- **PostgreSQL**: 데이터를 표(테이블) 형태로 저장하는 데이터베이스 프로그램입니다. 모든 테이블은 `wisync`라는 스키마에 둡니다. 스키마는 테이블을 묶는 폴더 같은 것입니다.
- **마이그레이션**: DB 구조를 바꾸는 SQL 파일입니다. `001`부터 번호순으로 한 번씩만 적용합니다.
- **독립 서버**: 프로그램은 인터넷 없이 사내 서버에서 동작합니다. 외부 클라우드를 쓰지 않습니다.
- **로그인 ID**:
  - 사원은 **사원 번호**로 로그인합니다. 별도 아이디나 이메일 인증은 없습니다.
  - 서버 관리자는 사원 번호가 아닌 **관리자 ID**로 로그인합니다.
- **파일**: 동영상, 미니게임, 원본 PDF는 서버 폴더에 둡니다. DB에는 그 폴더 안의 **상대 경로**(기준 폴더부터의 경로, 예: `contents/12/lesson.mp4`)만 저장합니다.
- **백엔드와 저장소**: 백엔드(`back-end/`, 다른 팀원 담당)는 PostgreSQL `wisync`를 씁니다. 켤 때 이 폴더의 마이그레이션과 권한 파일을 직접 적용하고(3.1절), wisync에 자리가 없는 값만 자기 스키마 `wisync_server`(`back-end/tables.sql`)에 둡니다(9.3절). 2026-12-24 PR #41(`63b60a5`)부터 007의 자리(승인 내용, 검토 기록, 생성 번호, 장면 시간, 문항별 결과)에 직접 씁니다. 2026-12-28 PR #60(`9ccbbaa`)부터 008의 영상 시청 기록 자리(`video_watches`)에 시청 기록과 이어 볼 위치를 직접 씁니다(9.4절). AI 검색용 단계 임베딩은 `wisync_server.step_embeddings`에 두며, 009가 wisync에 만든 같은 뜻의 표는 아무도 쓰지 않아 010에서 지웠습니다(9.5절). 장면별 안전 주의사항을 작업 내용과 따로 둘 칸 `video_scenes.caution`은 011이 더했습니다(2026-12-28, 9.7절. PR #74로 develop에 들어감, 3.8절). 백엔드는 2026-12-28 PR #76(`124a25f`)부터 장면을 저장할 때 이 칸에 주의사항을 넣고 화면에 보내며, 학습·미리보기 화면이 보여 줍니다(9.7절). 사원 번호와 관리자 ID를 동시에 등록해도 같은 로그인 값이 둘 생기지 않게 하는 잠금은 012가 더합니다(2026-12-28, 7.2절·10장. 2026-12-29 PR #78로 develop에 들어감, 3.8절). 작업지침서의 그림(작업 위치 사진 등)이 원문 PDF의 몇 쪽 어느 자리에 있는지 적는 그림 목록 표 `manual_pictures`는 013이 만듭니다(2026-12-31 팀원 요청, 9.8절. PR #130으로 develop에 들어감). 백엔드는 2026-12-31 `30fb20b`(develop `6d94267`)부터 단계마다 그림 번호(`pictures`)를 저장하고, 저장·승인 때 같은 매뉴얼의 그림인지 확인하며, 013과 권한이 없으면 켜지지 않습니다(3.9절). 2026-12-31 `04b2e9c`(develop `60bfc3f`)부터는 관리자가 화면(`pictures.js`)에서 원문 그림을 골라 이 표에 줄을 넣고(`POST /api/manuals/{id}/pictures`), 고른 자리만 잘라 봅니다. `77d225b`(develop `db46b51`)부터는 영상을 만들 때 단계의 그림 자리를 AI 기능에 넘깁니다. 다만 AI의 영상 코드는 아직 이 값을 읽지 않고 원문 PDF에서 그림을 스스로 찾으며, PDF를 정리할 때 그림을 저절로 찾아 넣는 AI 기능(`find_pictures`)도 아직 없습니다(9.8절, **다른 팀원 담당, 확인 필요**). SQLite 저장소(`migrations/sqlite/001`~`012`, `db/training.py`)는 이제 백엔드가 쓰지 않으며 보존만 합니다. 고치거나 지우지 마세요.

## 2. 설치와 환경 설정

인터넷이 없는 서버를 기준으로 설명합니다. 설치 파일은 인터넷이 되는 PC에서 미리 받아 USB 등으로 옮깁니다.

### 2.1 준비물 (인터넷이 되는 PC에서)

1. PostgreSQL 설치 파일을 받습니다. Windows 서버는 PostgreSQL 공식 사이트에서 안내하는 Windows 설치 파일을 받습니다. **PostgreSQL 16 이상이 필요하고, 시험은 19에서 했습니다.** 16 이상이어야 하는 이유는 2.2의 마지막 `GRANT … WITH INHERIT FALSE, SET TRUE` 문법입니다. 이 문서의 모든 시험 기록은 PostgreSQL 19입니다(004 무렵 17.12에서도 했다고 적혀 있으나 지금은 17 실행 파일이 없어 다시 확인하지 못함). 다른 팀원 문서(`front-end/README.md`, `back-end/local_db.py`, `ai/README.md`)의 버전 안내가 이와 다르면 이 문서를 기준으로 하고 담당자에게 알려 주세요.
2. Python 설치 파일을 받습니다. 이 문서의 DB 도구는 3.12 이상, 백엔드 `back-end/start.py`는 3.10 이상, AI 안내(`ai/README.md`)는 3.11~3.14를 적고 있으므로 **3.12~3.14** 중 하나를 고르세요. 서버에 설치할 것과 **같은 버전(예: 3.12.x면 3.12)** 이어야 합니다(3번).
3. Python 패키지를 내려받아 둡니다. **패키지(package)** 는 프로그램이 쓰는 추가 Python 부품이고, **wheel(`.whl`)** 은 바로 설치할 수 있게 묶인 패키지 파일입니다. 서버는 처음 켤 때 백엔드와 AI 패키지도 설치하므로 **세 목록을 모두** 받습니다.

   | 목록 파일 | 누가 쓰나 | 담당 |
   | --- | --- | --- |
   | `database\requirements.txt` | 이 문서의 DB 도구(`migrate`, 사원 디렉터리 CLI 등, 3·4장) | DB |
   | `back-end\requirements.txt` | 앱 서버(`back-end/start.py`가 처음 켤 때 설치) | 다른 팀원 담당 |
   | `ai\requirements.txt` | AI 기능(`back-end/start.py`가 함께 설치) | 다른 팀원 담당 |

   2026-12-28 `origin/develop`(`c64a7d8`) 기준 목록 안의 패키지: DB는 `psycopg[binary]`, `argon2-cffi`. 백엔드는 `fastapi`, `uvicorn`, `argon2-cffi`, `psycopg[binary,pool]`, `python-multipart`, `pypdfium2`, `pdfplumber`. AI는 `httpx`, `pydantic`, `pdfplumber`. 2026-12-31 `6d0ce32`(영상·퀴즈 만들기, develop `60bfc3f`에 들어감)부터 AI 목록에 `pillow`(그림 처리), `av`(영상 파일 만들기)가 더해졌습니다(origin/develop `db46b51`의 `ai/requirements.txt`: `httpx`, `pydantic`, `pdfplumber`, `pypdfium2`, `pillow>=11,<14`, `av>=17,<20`). 아래 명령은 목록 파일을 그대로 읽으므로 따로 할 일은 없고, `wheelhouse`에 `pillow`, `av`의 `.whl`도 생겨야 합니다. 이 두 패키지를 실제로 받거나 설치해 보지는 않았습니다(**미검증**). 목록은 바뀔 수 있으니 받기 직전에 서버에 옮길 저장소의 파일을 그대로 씁니다.

   **서버와 같은 운영체제(예: Windows 64비트)와 같은 Python 버전**의 PC에서, 서버에 옮길 저장소의 최상위 폴더에서 실행하세요. 운영체제나 Python 버전이 다르면 서버에 맞지 않는 파일을 받습니다. 세 목록을 **한 번에** 넘겨야 서로 맞는 버전으로 고릅니다. 목록에 없는 숨은 의존 패키지(**전이 의존성**: 패키지가 다시 필요로 하는 패키지, 예: `cffi`, `pydantic-core`)도 함께 받아집니다.

   ```powershell
   python -m pip download -r database\requirements.txt -r back-end\requirements.txt -r ai\requirements.txt -d wheelhouse
   ```

   AI 담당이 알려 준 판(2026-12-31, owner가 전달): 시험한 판은 `pillow` 13.0.0, `av` 19.1.0이고 함께 필요한 다른 패키지는 없습니다. 둘 다 지금 `ai/requirements.txt`의 범위(`pillow>=11,<14`, `av>=17,<20`) 안입니다. `pillow` 설치 파일은 서버의 Python 판에 맞아야 하므로 서버와 같은 Python 판의 PC에서 받습니다(AI 담당이 알려 줌, **미검증**: 이 PC에서 받거나 설치해 보지 않음).

   예상 결과: 마지막에 `Successfully downloaded …`가 나오고 `wheelhouse` 폴더에 `psycopg`, `psycopg_binary`, `argon2_cffi`, `fastapi`, `uvicorn`, `pypdfium2`, `pdfplumber`, `httpx`, `pydantic`, `pillow`, `av` 등의 `.whl` 파일이 생깁니다. **미검증**: 이 PC에서는 설치·내려받기를 하지 않아 명령 문법만 확인했습니다. 받은 파일 중 이름이 `.tar.gz`로 끝나는 것(소스 묶음)이 있으면 서버에서 따로 빌드 도구가 필요할 수 있습니다(확인 필요). 이것을 미리 막으려면 명령 끝에 `--only-binary=:all:`(wheel만 받기)을 붙일 수 있습니다. 그러면 wheel이 없는 패키지가 있을 때 받는 PC에서 바로 오류가 나므로 빠진 것을 일찍 알 수 있습니다(이 PC에서는 실행하지 않음, **미검증**).

   두 목록에 같은 패키지가 다른 범위로 적혀 있어도 괜찮습니다. 예를 들어 `pdfplumber`는 백엔드 `>=0.11,<1`, AI `>=0.11.11,<0.12`인데, 위처럼 세 목록을 한 번에 넘기면 pip가 두 범위를 모두 만족하는 버전(0.11.11 이상 0.12 미만)을 고릅니다.

4. `wheelhouse` 폴더를 저장소와 함께 USB 등으로 서버에 옮깁니다. 앱 서버는 **자료 폴더(`WISYNC_DATA_DIR`, 기본 `%USERPROFILE%\WI-Sync`) 바로 아래의 `wheelhouse`** 를 찾으므로(2.2의 4번), 서버에서는 이 폴더를 자료 폴더에 둡니다. 저장소 안에는 두지 않습니다(`front-end/README.md`의 "인터넷이 없는 서버").
5. AI 쪽 준비물(다른 팀원 담당, 확인 필요): `ai/README.md`는 **Ollama**(로컬 LLM 실행 프로그램)와 모델 `qwen3.5:9b`, `qwen3-embedding:0.6b`(합쳐 약 6.6GB)가 필요하고 앱은 모델을 자동으로 받지 않는다고 적고 있습니다. 같은 문서의 준비 스크립트(`ai/scripts/setup.ps1`)는 Python이나 Ollama가 없으면 WinGet(인터넷 필요)으로 설치하고 패키지도 인터넷에서 받습니다. 인터넷 없는 서버로 Ollama 설치 파일과 모델을 옮기는 방법, WinGet 대신 쓸 설치 방법은 이 문서에서 확인하지 않았습니다(**다른 팀원 담당, 확인 필요**).

### 2.2 서버에 설치

1. PostgreSQL을 설치합니다. 접속은 서버 자신(`127.0.0.1`)이나 사내망에서만 받게 하세요.
2. 2.1에서 고른 것과 같은 버전의 Python을 설치합니다.
3. DB 도구용: 저장소 최상위 폴더에서 **가상 환경**(이 폴더 전용 Python 패키지 공간)을 만들고, 옮겨 온 `wheelhouse`에서 인터넷 없이 설치합니다. `--no-index`는 인터넷(PyPI) 대신 `--find-links` 폴더만 보라는 뜻입니다.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --no-index --find-links $env:USERPROFILE\WI-Sync\wheelhouse -r database\requirements.txt
   ```

   예상 결과: `Successfully installed ...`. `No matching distribution found for …`가 나오면 그 패키지가 `wheelhouse`에 없거나 운영체제·Python 버전이 다른 PC에서 받은 것입니다. 2.1의 3번을 서버와 같은 환경에서 다시 합니다.

   `wheelhouse`는 2.1의 4번대로 자료 폴더에 둔 것을 씁니다. 자료 폴더를 바꿨으면(`WISYNC_DATA_DIR`) `$env:USERPROFILE\WI-Sync` 대신 그 폴더를 적습니다. 이 폴더에는 2.1의 3번처럼 세 목록을 모두 받아 두면 됩니다. 백엔드 안내(`front-end/README.md`의 받기 명령)는 `back-end\requirements.txt`와 `ai\requirements.txt` 두 목록만 받는데, 2026-12-31 develop `3d318ab`부터 그 안내에 "`database\requirements.txt`의 패키지는 백엔드 목록에 모두 들어 있어, 이 폴더로 데이터베이스 도구도 설치할 수 있습니다"가 더해졌습니다. 두 목록을 읽어 견줬습니다(origin/develop `d9b6029`): DB 목록 `psycopg[binary]>=3.2,<4`, `argon2-cffi>=23.1,<26`, 백엔드 목록 `psycopg[binary,pool]>=3.2,<4`, `argon2-cffi>=23.1,<26`으로 범위가 같고, 백엔드 쪽은 `pool`이 더 있을 뿐입니다. 그래서 두 목록만 받은 폴더로도 위 명령이 될 것으로 보입니다(설치는 하지 않음, **미검증**). **DB 목록에 새 패키지를 넣거나 범위를 바꾸면 백엔드 담당에게 알립니다**(백엔드 담당 요청, 2026-12-31).

4. 앱 서버용(백엔드·AI, 다른 팀원 담당): 따로 설치하지 않습니다. `python back-end/start.py`는 처음 켤 때(또는 두 목록 `back-end\requirements.txt`, `ai\requirements.txt`의 내용이 바뀌었을 때) 자료 폴더에 가상 환경 `venv`를 만들고 두 목록을 설치하는데, **2026-12-31 develop `d99bd7a`부터 자료 폴더에 `wheelhouse` 폴더가 있으면 `--no-index --find-links <자료 폴더>\wheelhouse`로 그 폴더에서만 설치하고, 없으면 예전처럼 인터넷(PyPI)에서 받습니다**(`back-end/start.py:16` `WHEELS`, `:38-40`, origin/develop `6fab2d3`. 코드 읽기만 함). 폴더가 있는데 필요한 파일이 없거나 Python 판이 맞지 않으면 `준비하지 못했어요. <자료 폴더>\wheelhouse 폴더에 필요한 설치 파일이 없거나 이 PC의 Python 3.x과 맞지 않아요. …`로 멈춥니다(`:57-60`). 새 코드를 받아 목록이 바뀌면 2.1의 3번부터 다시 해 `wheelhouse`를 통째로 바꿉니다. **미검증**: 설치를 하지 않는 규칙이라 `start.py`로 실제로 설치해 보지 않았습니다(백엔드 시험 `back-end/tests/test_start.py`가 있지만 실행하지 않음). `database\requirements.txt`는 `start.py`가 설치하지 않습니다(위 3번).

   **`d99bd7a` 전 코드의 한계(2026-12-28 `origin/develop` `c64a7d8` 기준. 지금 코드는 위처럼 바뀜, 예전 코드를 쓰는 서버만 해당):** `python back-end/start.py`는 처음 켤 때(또는 두 목록 내용이 바뀌었을 때) 자료 폴더(`WISYNC_DATA_DIR`, 기본 `%USERPROFILE%\WI-Sync`)에 가상 환경 `venv`를 새로 만들고, `back-end\requirements.txt`와 `ai\requirements.txt`를 `pip install`로 설치합니다(`back-end/start.py` 27~39줄). 이 명령에는 `--no-index`나 `--find-links`가 없어서, pip 설정이 따로 없으면 **인터넷(PyPI)에서 받으려고 합니다.** 그래서 인터넷 없는 서버에서 아무 설정 없이 켜면, 위 4번처럼 다른 가상 환경에 미리 설치해 두었더라도 `start.py`가 자기 가상 환경(`<자료 폴더>\venv`)에 다시 설치하려다 실패하고 `준비하지 못했어요. 인터넷 연결을 확인하고 다시 켜 주세요.`로 멈춥니다(52~54줄, 코드 읽기. origin/develop `db46b51`에서는 `prepare_python` 28~39줄, 멈춤 54~55줄). **2026-12-31 develop(`60bfc3f` 이후)을 받으면 `ai\requirements.txt`에 `pillow`, `av`가 더해져 목록이 바뀌므로, 이미 쓰던 PC도 다음에 켤 때 `start.py`가 다시 설치하려 합니다**(`installed.txt`와 목록을 견줌, 31~36줄, 코드 읽기). 인터넷 없는 서버라면 develop을 받기 전에 `wheelhouse`에 두 패키지를 넣고 아래 임시 방법을 준비하세요(**미검증, 다른 팀원 담당, 확인 필요**). 아래 임시 방법처럼 pip가 미리 받은 폴더를 보게 설정하면 달라질 수 있습니다. `database\requirements.txt`는 `start.py`가 설치하지 않습니다(백엔드 목록에 같은 `psycopg`, `argon2-cffi`가 들어 있음).

   - **백엔드 담당과 맞출 일**: `start.py`가 미리 받은 폴더에서 설치하도록 바꾸는 것 → 2026-12-31 `d99bd7a`에서 반영됨(자료 폴더의 `wheelhouse`, 위 4번).
   - `d99bd7a` 전 코드를 쓸 때의 임시 방법 후보(**미검증**, 백엔드 담당 확인 필요): pip는 `PIP_NO_INDEX`, `PIP_FIND_LINKS` 환경 변수를 `--no-index`, `--find-links`와 같은 뜻으로 읽고, `start.py`는 환경 변수를 그대로 pip에 넘깁니다. 그래서 `start.py`를 켜는 창에서 아래처럼 두 값을 정하면 `wheelhouse`에서 설치될 것으로 보입니다. 이 PC에서는 pip가 두 값을 읽어 인터넷 대신 지정한 폴더만 보는 것까지만 확인했고(빈 폴더를 넣은 `pip install --dry-run`이 `Looking in links: <그 폴더>`를 출력하고 패키지를 찾지 못해 끝남. 실제 설치 없음), `start.py`로 처음 켜는 전체 과정은 시험하지 않았습니다.

     ```powershell
     $env:PIP_NO_INDEX = '1'
     $env:PIP_FIND_LINKS = 'D:\wisync\wheelhouse'
     python back-end\start.py
     ```

     `start.py`는 pip를 부르기 전에 자료 폴더의 `.env`를 읽어 환경 변수로 넣으므로(`back-end/start.py` 17~24줄, 46줄), 같은 두 줄(`PIP_NO_INDEX=1`, `PIP_FIND_LINKS=D:\wisync\wheelhouse`)을 `<자료 폴더>\.env`에 적어도 같은 효과일 것으로 보입니다(코드 읽기만 함, **미검증**, 백엔드 담당 확인 필요).

5. PostgreSQL 관리자(DBA)가 DB와 역할을 만듭니다. **역할(role)** 은 PostgreSQL의 사용자 또는 권한 묶음입니다. 비밀번호는 예시이므로 반드시 바꾸고 파일에 적지 마세요.

   ```sql
   CREATE ROLE wisync_owner LOGIN PASSWORD '<스키마 소유자 비밀번호>';
   CREATE DATABASE wisync OWNER wisync_owner;
   -- 권한 묶음(NOLOGIN): 직접 로그인하지 않고 아래 로그인 계정에 부여
   CREATE ROLE wisync_app_runtime NOLOGIN;
   CREATE ROLE wisync_directory_operator NOLOGIN;
   CREATE ROLE wisync_app LOGIN PASSWORD '<앱 서버 비밀번호>' IN ROLE wisync_app_runtime;
   CREATE ROLE wisync_operator LOGIN PASSWORD '<운영자 비밀번호>' IN ROLE wisync_directory_operator;
   REVOKE CONNECT ON DATABASE wisync FROM PUBLIC;
   GRANT CONNECT ON DATABASE wisync TO wisync_app, wisync_operator;
   -- 백엔드가 직원 관리 화면에서 사원 명단을 다룰 때만 SET LOCAL ROLE로 골라 쓰는 권한 (PostgreSQL 16 이상)
   GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE;
   ```

   예상 결과: `CREATE ROLE`, `CREATE DATABASE` 등이 차례로 출력됩니다.

   마지막 줄은 현재 백엔드(`back-end/store.py`의 `directory()`)가 요구합니다(`front-end/README.md`). **2026-12-31 develop `d99bd7a`부터 서버는 켤 때 이 권한을 봅니다.** 앱 계정(`DATABASE_URL`의 로그인)이 `wisync_directory_operator`를 `SET`으로 쓸 수 없으면 켜지지 않고 `- 앱 서버 계정 wisync_app에 직원 관리 권한(wisync_directory_operator)이 없어요. …`처럼 그 로그인 이름을 보입니다(`back-end/check_db.py:110-120`, origin/develop `d9b6029`, 9.6절, 임시 PostgreSQL 19에서 확인). 앱 서버 로그인을 여러 개 쓰면 **로그인마다** 이 줄을 줍니다. `check_db.py after`도 `wisync_app_runtime`에 든 로그인(슈퍼유저 제외)을 모두 보아, 이 권한이 없는 로그인이 **하나라도 있으면** 그 이름을 같은 문구로 알리고 1로 끝납니다(develop `3d318ab`부터). `INHERIT FALSE`라서 평소 앱 계정에는 운영자 권한이 없고, 백엔드가 직원 관리 작업 한 묶음 안에서만 운영자 권한으로 바꿉니다. 운영자 역할의 표 권한은 `grants/directory_004.sql`이 줍니다. 2026-12-28부터 여기에 **잘못 등록한 미가입 사원 지우기**(`DELETE ON wisync.employees`)가 들어 있습니다(4.2절).

   서버를 한 PC에서만 쓸 때는 백엔드가 자료 폴더의 PostgreSQL 프로그램으로 같은 역할과 DB를 직접 만들고 `127.0.0.1`에서만 켭니다(`back-end/local_db.py`, 다른 팀원 담당). 이때는 이 단계를 하지 않습니다.

   PostgreSQL 관리자 계정(`postgres`)과 프로그램의 서버 관리자 ID(10장)는 서로 다른 것입니다.

### 2.2.1 확장 기능 (필요 없음)

**확장 기능**은 PostgreSQL에 따로 설치해 붙이는 추가 프로그램입니다. 001~013은 PostgreSQL 기본 기능만 쓰므로 확장을 설치할 필요가 없습니다. AI 검색용 단계 임베딩도 백엔드 표 `wisync_server.step_embeddings`에 기본 자료형 `real[]`(4바이트 실수 목록)로 저장합니다.

- pgvector(벡터 검색 확장)는 **보류 중**입니다. 2026-12-24 owner 결정으로 MSVC(윈도우용 C 컴파일러) 설치를 보류해 빌드할 수 없고, 지금 AI 코드는 DB에서 검색하지 않고 Python에서 계산하기 때문입니다. 나중에 pgvector로 바꾸려면 새 마이그레이션이 필요합니다(9.5절).

### 2.3 환경 변수

**환경 변수**는 프로그램이 실행될 때 읽는 설정값입니다. 접속 정보와 비밀번호는 파일이 아니라 환경 변수로만 넘깁니다. `.env` 파일을 쓰면 저장소에 커밋하지 마세요.

| 이름 | 쓰는 곳 | 예시(가짜 값) |
| --- | --- | --- |
| `WISYNC_MIGRATION_DATABASE_URL` | 스키마 소유자. `migrate`, `create-admin` | `host=127.0.0.1 port=5432 dbname=wisync user=wisync_owner` |
| `DATABASE_URL` (운영자 창) | 운영자 CLI(`department`, `import`, `reset-password`, `disable` 등) | `host=127.0.0.1 port=5432 dbname=wisync user=wisync_operator` |
| `DATABASE_URL` (앱 서버) | 앱 서버(가입·로그인·콘텐츠 저장) | `host=127.0.0.1 port=5432 dbname=wisync user=wisync_app` |
| `WISYNC_MIGRATION_DATABASE_URL` (앱 서버) | 백엔드가 켤 때 마이그레이션·권한 적용, 첫 관리자 만들기, 관리자 추가. **운영 DB에서는 비워 둠**(아래) | `host=127.0.0.1 port=5432 dbname=wisync user=wisync_owner` |
| `WISYNC_CONTENT_DIR` | 앱 서버. 콘텐츠 파일 기준 폴더 | `D:\wisync\content` |
| `PGPASSWORD` | 비밀번호 (대화형으로 넣지 않을 때만) | 화면 기록에 남지 않게 주의 |

`DATABASE_URL`은 이름은 같지만 **프로그램마다 다른 계정**으로 접속합니다. 운영자 CLI는 `wisync_operator`(운영자 권한), 앱 서버는 `wisync_app`(앱 권한)을 씁니다. 앱 서버의 `DATABASE_URL`을 운영자 계정이나 스키마 소유자 계정으로 두지 마세요. 권한이 필요 이상으로 넓어집니다. 현재 백엔드는 `WISYNC_MIGRATION_DATABASE_URL`(스키마 소유자)도 함께 읽어, 이 값이 있으면 켤 때마다 `migrate`와 권한 파일을 실행합니다(`back-end/store.py`). 이 값을 비워 두면 자동 적용과 화면의 관리자 추가가 꺼집니다(첫 관리자와 관리자 추가는 10장의 CLI로 합니다).

**결정(2026-12-24 owner): 운영 DB에서는 앱 서버 환경에 `WISYNC_MIGRATION_DATABASE_URL`을 비워 둡니다.** 서버를 켤 때 마이그레이션이 자동으로 적용되지 않게 하기 위해서입니다. 운영 DB의 마이그레이션은 11장대로 백업하고 별도 승인을 받은 뒤 3.1절의 CLI로만 적용합니다. 개발·시험 DB(내장 서버 포함)에서는 이 값을 넣어 자동 적용을 써도 됩니다.

PowerShell에서 운영자 창(현재 창)에만 설정하는 예:

```powershell
$env:WISYNC_MIGRATION_DATABASE_URL = 'host=127.0.0.1 port=5432 dbname=wisync user=wisync_owner'
$env:DATABASE_URL = 'host=127.0.0.1 port=5432 dbname=wisync user=wisync_operator'
```

앱 서버를 띄우는 창에서는 `$env:DATABASE_URL = 'host=127.0.0.1 port=5432 dbname=wisync user=wisync_app'`처럼 앱 계정을 넣습니다.

비밀번호는 `%APPDATA%\postgresql\pgpass.conf`(Windows) 또는 `~/.pgpass`에 두면 명령에 적지 않아도 됩니다.

## 3. 마이그레이션 적용과 되돌리기

### 3.1 적용

1. 서버(앱)와 예약 작업을 멈춥니다.
2. 운영 DB라면 11장대로 백업하고 **별도 승인**을 받습니다(004는 데이터를 지움).
3. 저장소 최상위 폴더에서 실행합니다.

   ```powershell
   .\.venv\Scripts\python.exe -m database.db.directory.cli migrate
   ```

   예상 결과: `처리 완료`. 이미 적용한 번호는 건너뛰므로 다시 실행해도 같은 결과입니다.

   적용하지 않은 번호를 **한 트랜잭션**(전부 되거나 전부 취소되는 작업 묶음)으로 적용합니다. 예를 들어 004~006을 함께 적용하다가 006의 사전 검사에서 멈추면 004와 005도 적용되지 않습니다. 이때는 3.4절대로 처리하고 다시 실행합니다.

4. 권한 파일을 스키마 소유자로 실행합니다. `psql`이 없으면 pgAdmin의 Query Tool에서 파일 내용을 실행해도 됩니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/migrations/postgresql/grants/exchange.sql
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/migrations/postgresql/grants/app.sql
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/migrations/postgresql/grants/directory_004.sql
   ```

   예상 결과: 각각 `BEGIN`, `GRANT`(또는 `REVOKE`) 여러 줄, `COMMIT`.

   백엔드를 `WISYNC_MIGRATION_DATABASE_URL`과 함께 켜면 3번과 4번(그리고 `back-end/tables.sql`)을 백엔드가 같은 순서로 실행합니다. 이 자동 적용은 **개발·시험 DB에서만** 씁니다. 운영 DB는 앱 서버 환경에 이 값을 비워 두고(2.3절 결정), 1~2번(서버 멈춤, 백업과 승인) 뒤 위 CLI와 권한 파일로만 적용합니다. 이때 `back-end/tables.sql`도 스키마 소유자로 한 번 실행해야 합니다(백엔드 담당 파일, 내용은 백엔드 담당과 확인).

   004 이후에는 `grants/directory.sql`을 다시 실행하지 마세요. 지운 테이블과 칼럼을 가리켜 실패합니다. 005와 006은 새 테이블이 없어 권한 파일을 바꾸지 않았습니다. 005의 새 칼럼 `manuals.revision`은 앱 역할이 이미 가진 `manuals` 표 전체 권한(SELECT, INSERT, UPDATE)으로 읽고 쓸 수 있습니다. 007이 기존 테이블에 더한 칼럼도 같은 이유로 `app.sql` 권한에 들어갑니다. 007·008·009의 새 테이블 권한은 **마이그레이션 안**(역할이 있을 때만)과 **`grants/app.sql`**(표가 있을 때만) 두 곳에서 같은 범위로 줍니다. **010부터는 새 표의 권한을 `grants/app.sql`에만 둡니다**(010 파일에는 GRANT가 없음). 011의 새 칼럼 `video_scenes.caution`은 앱 역할이 이미 가진 `video_scenes` **표 전체** 권한(SELECT, INSERT, UPDATE, 칼럼 단위가 아님. DELETE는 2026-12-29에 회수)으로 읽고 쓰므로 011 때 `grants/app.sql`을 바꾸지 않았습니다(임시 DB에서 앱 계정 `wisync_app`으로 확인).
   - 007 `approved_outlines`, `review_logs`: SELECT, INSERT, 시퀀스 `review_logs_review_log_id_seq` USAGE
   - 008 `video_watches`: SELECT, INSERT, 칼럼 `position_seconds`·`seen_seconds`·`watched_at`의 UPDATE
   - 009 `step_embeddings`(010에서 지움. 지금 DB에서는 이 블록을 건너뜀): SELECT, INSERT, 칼럼 `text_hash`·`model_digest`·`embedding`의 UPDATE(DELETE 없음, 시퀀스 없음)
   - 013 `manual_pictures`(2026-12-31, 013 파일에는 GRANT 없음): SELECT, INSERT, 시퀀스 `manual_pictures_picture_id_seq` USAGE만. **UPDATE·DELETE·TRUNCATE는 주지 않고, 손으로 준 것이 있으면 이 파일을 다시 실행할 때 `REVOKE`로 회수합니다**(칼럼 단위 UPDATE도 함께 회수, 임시 DB에서 확인). 승인한 내용이 가리키는 그림 줄이 나중에 바뀌지 않게 하려는 것입니다(9.8절). 운영자 역할·PUBLIC에는 아무 권한도 주지 않습니다.
   - 적용 기록 `schema_migrations`(2026-12-31 더함): **이름(`name`) 칼럼의 SELECT 하나만** 줍니다. 백엔드(develop `d99bd7a`부터)가 켤 때 적용한 번호의 이름을 읽어, 코드가 모르는 번호나 빠진 번호가 있으면 켜지 않기 위해서입니다(3.7절 7번, 9.6절). 체크섬 `sha256`과 적용 시각 `applied_at`은 읽지 못하고, INSERT·UPDATE·DELETE·TRUNCATE도 없습니다. 파일은 먼저 이 표의 앱 역할 권한을 `REVOKE ALL`(칼럼 권한까지 회수)로 모두 지운 뒤 이 한 칸만 주므로, 손으로 더 준 권한이 있어도 다시 실행하면 이 한 칸만 남습니다. 표는 `migrate`가 처음 적용할 때 만들고, 표가 없는 DB(손으로 SQL만 실행한 DB)에서는 이 줄을 건너뜁니다. 운영자 역할·교환 역할·PUBLIC에는 주지 않습니다(`check_postgres_app_manuals` 7단계, 임시 PostgreSQL 19에서 확인).

   **작업지침서(`manuals`)는 앱이 지울 수 없습니다(2026-12-29부터).** 앱 역할은 `manuals`에 SELECT·INSERT·UPDATE만 받습니다. 예전 `app.sql`은 DELETE도 줬는데, 매뉴얼 행을 지우면 FK CASCADE(부모를 지우면 자식도 함께 지우는 규칙)로 생성 기록·콘텐츠·학습 결과·시청 기록·승인 내용·검토 기록이 함께 사라지므로 회수했습니다. 백엔드는 매뉴얼 행을 지우지 않고 `wisync_server.manual_work.deleted_at`에 표시만 하므로 영향이 없습니다(9.6절). `app.sql` 안에 `REVOKE DELETE ON wisync.manuals FROM wisync_app_runtime;`이 있어, 예전 권한을 받은 DB도 이 파일을 다시 실행하면(백엔드를 켤 때 포함) 회수됩니다. 매뉴얼 행을 정말 지워야 하면 백업(11장)과 승인 뒤 스키마 소유자로 지웁니다.

   **콘텐츠 표 여섯도 앱이 직접 지울 수 없습니다(2026-12-29부터).** `contents`, `content_videos`, `video_scenes`, `content_games`, `quiz_questions`, `quiz_choices`는 SELECT·INSERT·UPDATE만 받고, `app.sql`의 `REVOKE DELETE ON …`이 예전 DELETE를 회수합니다. 백엔드·AI 코드가 이 표들을 직접 지우지 않고(`git grep origin/develop` `f0d9420`), `check_db`도 DELETE를 요구하지 않기 때문입니다. 이 표들을 지우면 학습 결과(`content_results`)와 시청 기록(`video_watches`)도 CASCADE로 함께 사라집니다.
   - **생성 삭제는 그대로 됩니다.** 앱이 `generations` 행을 지우면 그 생성의 콘텐츠·영상·장면·게임·문항·보기·결과·시청 기록이 FK CASCADE로 함께 지워집니다. CASCADE는 표 소유자 권한으로 동작하므로 자식 표의 DELETE 권한이 없어도 됩니다(`check_postgres_app_manuals`로 확인).
   - **DELETE를 남긴 표**: `generations`(백엔드 `courses.py:173`(origin/develop `7ba1b0c`)이 게시하지 않은 예전 생성을 지우고, `check_db.py:41` `USES`가 DELETE를 요구), `account_sessions`(백엔드 `auth.py:269·281·320·342`와 사원 디렉터리 CLI `accounts.py`가 로그아웃·만료 세션을 지움). 앱 역할이 DELETE할 수 있는 `wisync` 표는 이 둘뿐입니다.
   - **앞으로 주의**: 백엔드가 장면·문항 등을 "지우고 다시 넣는" 방식으로 바뀌면 42501로 실패합니다. 그때는 그 표의 DELETE를 `app.sql`에 다시 넣어야 합니다(다른 팀원 담당 코드와 함께 확인).
   - **`contents`·`content_videos`의 UPDATE는 남겨야 합니다.** 백엔드는 이 두 표의 값을 고치지 않지만, 예전 자료를 치우는 `clean_old`(`back-end/courses.py:160-175`, origin/develop `7ba1b0c`, 다른 팀원 담당)가 지우기 전에 `SELECT … FROM wisync.contents … FOR UPDATE`와 `SELECT … FROM wisync.content_videos … FOR UPDATE`(167~169줄)로 잠급니다. 같은 때 저장 중인 시청 기록·퀴즈 결과가 함께 지워지지 않게 하려는 잠금이고, PostgreSQL에서 `FOR UPDATE`는 그 표의 UPDATE 권한이 있어야 합니다. 2026-12-29 PR #89(`4f65561`)부터 켤 때 점검(`check_db.py:42-44`의 `USES`, 9.6절)이 이 두 표의 SELECT·INSERT·UPDATE를 확인합니다. 그래서 UPDATE를 빼면 `- wisync.contents 표를 쓸 권한이 없어요. (UPDATE)`(또는 `content_videos`)로 알리고 서버가 켜지지 않습니다(2026-12-29 임시 PostgreSQL 19, `7ba1b0c` 사본 `check_db.py after` 결과 코드 1 확인). 그 전 코드(`010fe42`)는 이 두 표를 보지 않아, UPDATE를 빼도 점검은 통과하고 `clean_old`만 `42501 permission denied for table contents`로 실패했습니다. 앞으로 앱 권한을 줄일 때 이 두 표의 UPDATE는 빼지 마세요.
   - **`wisync_server` 표도 앱이 지울 수 없습니다.** 백엔드 `back-end/tables.sql:103-107`(origin/develop `010fe42`, PR #83 `47aaa28`, 다른 팀원 담당)이 `manual_work`, `generation_work`, `step_embeddings`에 앱 역할 SELECT·INSERT·UPDATE만 주고 `REVOKE DELETE ON ALL TABLES IN SCHEMA wisync_server FROM wisync_app_runtime;`으로 예전 DELETE를 회수합니다. 이 표들의 행은 매뉴얼·생성을 지울 때 FK CASCADE로 함께 지워집니다. 예전 DELETE를 받은 DB도 `tables.sql`을 다시 실행하면(백엔드를 켤 때 포함) 회수됩니다(2026-12-29 임시 DB에서 DELETE 권한 3개 → 0개 확인).

   마이그레이션을 적용한 뒤 앱 역할을 만들었다면 `grants/app.sql`을 다시 실행하면 됩니다(2026-12-24부터. 그 전에는 007 권한을 SQL로 따로 줘야 했음). 아직 적용하지 않은 번호의 표는 건너뛰므로 004 이후 어느 DB에서 실행해도 됩니다.

5. 확인합니다.

   ```sql
   SELECT name FROM wisync.schema_migrations ORDER BY name;
   ```

   예상 결과: 13줄.

   ```text
   001_employee_directory.sql
   002_directory_exchange.sql
   003_key_names.sql
   004_accounts_and_contents.sql
   005_manual_revision.sql
   006_block_terminated_reactivation.sql
   007_backend_alignment.sql
   008_video_watches.sql
   009_step_embeddings.sql
   010_drop_step_embeddings.sql
   011_video_scene_caution.sql
   012_login_id_lock.sql
   013_manual_pictures.sql
   ```

004가 기존 데이터에 하는 일:

| 대상 | 변경 |
| --- | --- |
| `account_activation_tokens`, `account_roles` | 테이블 삭제 |
| `user_accounts.login_id` | 칼럼 삭제. 로그인 ID는 사원 번호 |
| 활성화 대기(`pending`) 계정 | 삭제. 해당 사원은 새 절차로 가입 |
| 기존 계정 | 모두 `member`(일반 사용자). 이전 admin·educator·learner 역할 값은 삭제 |
| `user_accounts.created_at` | 기존 계정은 004 적용 시각으로 채워짐 |

005가 하는 일: `manuals`에 칼럼 `revision`(정수, 기본값 0, 0 이상)을 하나 더합니다. 기존 행과 권한은 그대로이고 기존 행의 `revision`은 0에서 시작합니다. 자세한 쓰임은 9.1절을 보세요.

006이 하는 일: 데이터는 바꾸지 않습니다. **트리거**(행을 바꿀 때 DB가 자동으로 실행하는 검사) `user_accounts_active_guard`를 추가해, 퇴사한 사원(`employment_status`가 `employed`가 아님)의 계정을 `active`로 바꾸지 못하게 막습니다. CLI `enable`, 앱 서버, SQL 직접 수정 모두 막힙니다. 이용 정지(`disabled`)로 바꾸는 것과 관리자 ID 계정은 막지 않습니다. 사원의 재직 상태만 SQL로 `terminated`로 바꾸면 계정은 `active`로 남으므로, 퇴사 처리는 계정도 함께 정지하는 CLI `terminate`(4장)로만 하세요.

006 트리거가 실제로 검사하는 때(006 파일의 주석 "active로 둔 채 수정할 때"와 다름, 2026-12-24 확인): `UPDATE … SET status = …`처럼 **SET에 `status` 칼럼이 들어 있는 수정**에서 새 값이 `active`이고 사원 계정일 때만 검사합니다(값이 이미 `active`여도 검사해 막음). 비밀번호·마지막 로그인 시각처럼 다른 칼럼만 바꾸는 수정은 퇴사자 계정이 `active`로 남아 있어도 막지 않습니다(임시 DB에서 확인). 새 계정(INSERT)은 004의 `user_accounts_guard`가 막고, 사원의 재직 상태만 바꾸는 수정은 계정을 건드리지 않습니다. 006은 마이그레이션이라 주석을 고치지 않고 이 문서에 바르게 적습니다.

007이 하는 일: 백엔드가 자기 스키마 `wisync_server`(`back-end/tables.sql`)에 두던 값의 자리를 `wisync`에 만듭니다. **007 자체는 데이터를 지우거나 옮기지 않습니다.** 값 옮기기는 백엔드의 `tables.sql`이 합니다(2026-12-24 PR #41, 9.3절). PR #41 백엔드를 임시 DB에서 앱 역할로 실행해 007 제약·권한과 맞는 것을 확인했습니다.

| 대상 | 변경 | 백엔드가 예전에 두던 곳(PR #41부터 007 자리 사용) |
| --- | --- | --- |
| `generations.manual_revision` | 칼럼 추가(정수, 0 이상, 기본값 0 = 모름). 서버가 생성할 때 넣어야 함 | `wisync_server.generation_work.revision` |
| `generations_one_published` | 제약 추가: 매뉴얼당 게시본(`published_at` 있음) 하나. **커밋할 때 검사**(DEFERRABLE INITIALLY DEFERRED) | 게시할 때 이전 게시본을 내림(`courses.py`) |
| `generations` CHECK 이름 | `generations_check` → `generations_finished_check`, `generations_check1` → `generations_published_check` | |
| `video_scenes.start_seconds`, `end_seconds` | 칼럼 추가(초, 둘 다 비거나 둘 다 있음, 0 ≤ 시작 ≤ 끝) | `wisync_server.generation_work.scene_times` |
| `content_results.details` | 칼럼 추가(jsonb 목록, 기본 `[]`). 기존 행은 `[]` | `wisync_server.result_details` |
| `exchange_receipt` 제약 이름 | `exchange_receipt_import_id_fkey`·`_key` → `exchange_receipt_import_batch_id_fkey`·`_key` | |
| `approved_outlines` | 새 테이블: 승인할 때의 outline (칼럼이 백엔드 표와 같음) | `wisync_server.approved_outlines` |
| `review_logs` | 새 테이블: 내용 확인 기록(검수기록.csv) (칼럼이 백엔드 표와 같음, 동작 낱말 CHECK) | `wisync_server.review_logs` |

한 매뉴얼에 게시본이 둘 이상이면 007은 아무것도 바꾸지 않고 멈춥니다. 처리 방법은 3.5절을 보세요.

008이 하는 일(2026-12-24): 직원이 영상을 어디까지 봤는지(**시청 위치**)와 끝까지 봤는지(**시청 기록**)를 저장할 새 테이블 `video_watches` 하나를 만듭니다. 기존 데이터를 지우거나 옮기지 않습니다. 백엔드는 2026-12-28 PR #60(`9ccbbaa`)부터 이 테이블을 쓰고, 켤 때 `wisync_server.video_views`의 예전 값을 한 번만 옮긴 뒤 예전 표를 지웁니다(9.4절).

| 대상 | 변경 | 백엔드가 지금 두는 곳 |
| --- | --- | --- |
| `video_watches` | 새 테이블: 사람 한 명 × 영상 하나 = 한 줄. 처음 연 때, 이어 볼 위치, 본 곳의 끝, 끝까지 본 때 | `wisync_server.video_views`(연 때, 끝까지 본 때만. 위치는 저장하지 않음) |

009가 하는 일(2026-12-24): AI 검색(관리자의 질문하기)에 쓰는 **단계 임베딩**을 저장할 새 테이블 `step_embeddings` 하나를 만듭니다. 임베딩은 단계 글의 뜻을 숫자 목록으로 바꾼 것으로, 뜻이 비슷한 단계를 찾는 데 씁니다. 확장 기능이 필요 없습니다. 기존 데이터를 지우거나 옮기지 않고, AI가 `wisync_server.step_embeddings`에 두던 값도 복사하지 않습니다(첫 검색 때 다시 계산, 9.5절). 009를 적용한 뒤 앱 역할을 만들었다면 `grants/app.sql`을 다시 실행합니다(4번). → 009의 표는 010에서 지웠습니다.

010이 하는 일(2026-12-28, owner 결정 "푸시된 010을 임베딩 표만 지우게 고치기"): 009가 만든 `step_embeddings` 하나를 지웁니다(제약·앱 권한 포함). 이 표는 origin/develop(`9ccbbaa`)의 백엔드·AI·화면 어디에서도 쓰지 않았고(시험 파일만 씀), AI(`ai/ai/hybrid.py:55,73`)는 `wisync_server.step_embeddings`를 씁니다. 백엔드·AI·화면 코드는 바꾸지 않아도 됩니다. 008의 `video_watches`는 **지우지 않습니다**(백엔드가 씀, 9.4절). 표에 행이 있으면 010은 아무것도 바꾸지 않고 멈춥니다(3.6절).

011이 하는 일(2026-12-28, owner 요청 "주의사항 칸 추가"): `video_scenes`에 칼럼 `caution`(글, 빈 값 NULL 불가, 기본값 빈 글 `''`) 하나를 더합니다. AI가 정리한 단계에는 안전 **주의사항**이 작업 내용과 따로 있는데(`caution`), 지금은 장면에 그 자리가 없어 학습 화면으로 넘어가면 사라지기 때문입니다(9.7절). 예전 장면은 모두 빈 글로 채워지고, 다른 칼럼·행·권한은 그대로입니다. 사전 검사가 없어 멈추는 경우가 없습니다. `caution` 없이 넣는 예전 백엔드의 저장 SQL도 그대로 동작합니다(기본값 빈 글). 지금 develop 백엔드(PR #76부터)는 `caution`을 넣습니다(9.7절). **011도 모든 팀원이 같은 날 develop을 받아야 합니다**(3.8절).

012가 하는 일(2026-12-28, owner 결정 item 43 "표를 늘리지 않는 잠금 방식", 레드팀 4차 ③로 다시 요청): 표·칼럼·제약·권한·데이터는 바꾸지 않고, 004가 만든 트리거 함수 두 개(`user_accounts_guard`, `employees_admin_id_guard`)의 본문만 `CREATE OR REPLACE`로 바꿉니다. 로그인 칸 하나로 사원 번호와 관리자 ID를 함께 받으므로 004는 둘이 겹치지 않게 막지만, 두 트리거가 다른 표를 **커밋된 행만** 보므로 두 사람이 같은 값(예: 사원 번호 `Admin7`과 관리자 ID `admin7`)을 **동시에** 넣으면 둘 다 들어갔습니다(임시 DB에서 재현: 로그인 칸 `Admin7`로 계정 두 개가 찾힘). 012 뒤에는 두 함수가 검사 전에 같은 로그인 값의 **잠금**(`pg_advisory_xact_lock`, 트랜잭션이 끝나면 저절로 풀리는 DB 안의 이름표 잠금)을 먼저 잡습니다. 뒤에 온 쪽은 앞 트랜잭션이 끝날 때까지 기다렸다가 검사하므로, 앞이 커밋하면 지금과 같은 오류로 거부되고 앞이 취소하면 그대로 들어갑니다. 자세한 내용은 3.8절을 보세요.

- 잠금 키: `(824178411, hashtext(lower(값)))`(두 정수 형식). 마이그레이션 잠금 `824178381`과 백엔드의 `hashtext('wisync …')`(한 정수 형식)와는 키 공간이 달라 겹치지 않고, 백엔드의 두 정수 잠금 `(hashtext('wisync quiz') = 33131188, 계정 번호)`와는 첫 칸이 다릅니다.
- 대소문자·정규화 정책은 그대로입니다: 관리자 ID는 소문자로만 저장(앞뒤 공백 제거 후 소문자, `accounts.normalize_admin_login`), 사원 번호는 입력 그대로(앞자리 0·대문자 보존), 겹침 검사는 `lower(사원 번호) = 관리자 ID`. 잠금 키도 이 비교 값으로 만듭니다.
- 사원 번호를 **넣을 때와 고칠 때**(백엔드 직원 정보 고치기의 `UPDATE … SET employee_number`) 모두 잠급니다. 관리자 ID가 없는 사원 가입(`user_accounts`에 `employee_id`만 넣음)은 잠그지 않습니다. 다른 로그인 값끼리는 기다리지 않습니다.
- 오류 문구와 SQLSTATE는 004와 같습니다: `관리자 ID가 사원 번호와 같습니다.` / `사원 번호가 관리자 ID와 같습니다.`(둘 다 SQLSTATE 23505). 백엔드가 지금 잡는 방식 그대로 쓰면 됩니다.
- **이미 겹친 값**(같은 로그인 값의 사원 번호와 관리자 ID)이 있으면 012는 아무것도 바꾸지 않고 멈춥니다(3.8절).

013이 하는 일(2026-12-31, 팀원 요청 "그림 목록을 저장할 표 하나", owner가 전달): 작업지침서의 그림 하나를 한 줄로 적는 새 테이블 `manual_pictures`를 만듭니다. 그림이 원문 PDF의 몇 쪽(`page_no`), 어느 자리(`x0`·`y0`·`x1`·`y1`, 쪽의 왼쪽 위에서 잰 pt)에 있는지와 원문에 적힌 그림 이름(`label`)만 저장하고, **그림 파일이나 파일 경로는 저장하지 않습니다**(원문 PDF에서 그 자리를 잘라 보여 줌). 기존 표·데이터는 바꾸지 않고, 사전 검사가 없어 적용 중에 멈추는 경우가 없습니다. 앱 권한은 `grants/app.sql`에만 있고 SELECT·INSERT뿐입니다(위 4번). 자세한 내용은 9.8절, 팀원 공지는 3.9절을 보세요.

### 3.2 되돌리기

되돌리기는 **높은 번호부터** 합니다(지금은 013이 가장 높음). 003~013 되돌리기는 모두 먼저 그 번호가 적용됐는지 보고(아니면 `00N이 적용되지 않은 DB입니다.`), 더 높은 번호가 남아 있으면 `00N 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.`라는 오류로 멈춥니다. 두 경우 모두 아무것도 바꾸지 않습니다. (2026-12-24: 003 되돌리기에 이 검사가 없어 004 이후 DB에서 실행하면 003 기록만 지워지고 `migrate`가 다시 실패하던 문제를 고쳤습니다.)

| 파일 | 무손실 여부 | 하는 일 |
| --- | --- | --- |
| `database/rollback/postgresql_013_down.sql` | 무손실(행이 있으면 멈춤) | `manual_pictures` 테이블(PK·UNIQUE 인덱스, 시퀀스, 권한 포함)과 013 적용 기록을 지움. **그림 줄이 하나라도 있으면 아무것도 지우지 않고 멈춤** |
| `database/rollback/postgresql_012_down.sql` | 무손실(함수 본문만 바꿈) | 트리거 함수 두 개를 011 상태(004의 본문 그대로)로 되돌리고 012 적용 기록을 지움. 지우는 데이터가 없어 멈추는 데이터 검사 없음. 되돌린 뒤에는 동시 등록 빈틈이 다시 생김 |
| `database/rollback/postgresql_011_down.sql` | 무손실(주의사항이 적힌 장면이 있으면 멈춤) | `video_scenes.caution` 칼럼과 011 적용 기록을 지움. **빈 글이 아닌 주의사항이 하나라도 있으면 아무것도 지우지 않고 멈춤** |
| `database/rollback/postgresql_010_down.sql` | 무손실(010을 적용할 때 표가 비어 있었음) | `step_embeddings`를 009가 만든 모양 그대로(칼럼, CHECK·PK·FK와 삭제 동작, 앱 역할이 있으면 권한) 다시 만들고 010 적용 기록을 지움. 다시 만든 표는 비어 있음. **표가 이미 있으면 아무것도 만들지 않고 멈춤** |
| `database/rollback/postgresql_009_down.sql` | 무손실(행이 있으면 멈춤) | `step_embeddings` 테이블(권한 포함)과 009 적용 기록을 지움. **임베딩에 행이 있으면 아무것도 지우지 않고 멈춤** |
| `database/rollback/postgresql_008_down.sql` | 무손실(행이 있으면 멈춤) | `video_watches` 테이블(인덱스·권한 포함)과 008 적용 기록을 지움. **시청 기록에 행이 있으면 아무것도 지우지 않고 멈춤** |
| `database/rollback/postgresql_007_down.sql` | 007 칼럼 값만 잃음 | 007이 더한 칼럼·테이블·제약을 지우고 제약 이름을 되돌림. **승인 내용·검토 기록에 행이 있으면 아무것도 지우지 않고 멈춤** |
| `database/rollback/postgresql_006_down.sql` | 무손실 | 트리거·함수와 006 적용 기록만 지움. 업무 행은 그대로 |
| `database/rollback/postgresql_005_down.sql` | `revision` 값만 잃음 | `manuals.revision` 칼럼과 005 적용 기록만 지움. 다른 칼럼과 행은 그대로. 다시 적용하면 모든 행이 0에서 시작 |
| `database/rollback/postgresql_004_down.sql` | **무손실 아님** | 구조를 003으로 되돌림 (아래 주의) |
| `database/rollback/postgresql_003_down.sql` | 무손실 | 칼럼 이름만 003 전으로 되돌리고 003 적용 기록을 지움. 이전 코드와 `grants/directory.sql`로 돌아갈 때만 씀([사원 디렉터리 문서](../EMPLOYEE_DIRECTORY.md)) |

004 되돌리기 주의:
- 004 이후 저장한 매뉴얼, 콘텐츠, 점수, 관리자 처리 기록이 지워집니다.
- 004가 지운 데이터는 돌아오지 않습니다. 계정의 `login_id`는 `account-<번호>`, 역할은 `learner`로 채워집니다.
- 관리자 ID 계정이 있으면 중단합니다. 003 구조에는 사원 없는 계정을 담을 수 없기 때문입니다.
- 다른 스키마의 표가 wisync 표를 FK로 참조하면 **아무것도 바꾸기 전에** `다른 스키마의 표가 wisync 표를 참조하고 있어 되돌리지 않았습니다(아무것도 바뀌지 않음): <참조하는 표 → wisync 표 목록>. …` 오류로 멈춥니다. 백엔드를 한 번이라도 켠 DB는 `wisync_server.manual_work`, `generation_work`, `step_embeddings`(2026-12-28 `9ccbbaa` 기준. 그 전 백엔드는 `video_views`도)가 `wisync.manuals`·`generations`·`user_accounts`를 참조하므로 항상 여기에 해당합니다. 되돌리기 파일은 그 표를 자동으로 지우지 않습니다(다른 팀원 담당이고, 지우는 것은 업무 기록 삭제). 11장대로 백업한 뒤 백엔드 담당과 정리 방법을 정하고 **별도 승인**을 받아 정리한 다음 다시 실행합니다.

007 되돌리기 주의:
- `generations.manual_revision`, 장면 시각, 문항별 결과(`details`) 값이 사라집니다. 다시 적용하면 0·`[]`·빈 값에서 시작합니다.
- `approved_outlines`나 `review_logs`(`wisync` 스키마)에 행이 하나라도 있으면 `승인 내용 또는 검토 기록이 남아 있어 되돌리지 않았습니다.` 오류로 멈춥니다.
- 백엔드는 켤 때 `migrate`를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 007이 다시 적용됩니다. 007 파일이 없는 코드로 바꾼 뒤 켭니다. 기록을 지우는 것은 업무 기록 삭제이므로 백업과 **별도 승인** 뒤에만 합니다.

**빈 표일 때만 거꾸로 갈 수 있습니다.** 007·008·009 되돌리기는 지울 표에 행이 하나라도 있으면 멈춥니다. 2026-12-28 PR #60부터 백엔드가 `video_watches`에 시청 기록을 쓰므로, 백엔드를 쓴 DB에서는 **008 되돌리기가 보통 멈춥니다**. 008 아래로 내려가려면 시청 기록을 지워야 하는데(업무 기록 삭제, 백업과 별도 승인), 그보다 11.2절대로 그 번호를 적용하기 전에 뜬 백업을 새 DB에 복원하는 편이 안전합니다. 다만 복원하면 **그 백업 뒤에 생긴 모든 변경(가입, 자료, 점수, 시청 기록 등)이 사라집니다**.

013 되돌리기 주의:
- **되돌리기 파일을 써도 되는 때는 그림을 한 번도 넣지 않은 DB뿐입니다**(아래 확인 결과가 `0 | f | 0 | 0`). 그림을 한 번이라도 넣었거나, 매뉴얼 단계(`manuals.outline`)나 승인 내용(`approved_outlines.outline`)에 그림 번호가 남아 있으면 **되돌리기 대신 013 적용 전에 뜬 백업으로 복원합니다**(회사 PostgreSQL은 11.2절, 한 PC 내장 서버는 11.3절의 가(자동 백업 되살리기) 또는 나(자료 폴더 통째 복사)). 2026-12-31 owner 결정입니다.
  - 이유: 그림 번호(`picture_id`)는 DB가 1부터 매기는 자동 번호입니다. 그림 줄을 비우고(`TRUNCATE`) 013을 되돌린 뒤 다시 적용하면 번호가 **다시 1부터** 시작합니다. 단계·승인 내용에 남은 옛 번호(JSON 안의 값이라 FK가 아님)가 새로 넣은 **다른 그림**을 가리키게 되고, 백엔드의 저장·승인 검사(`pictures.wrong_step`)는 "이 매뉴얼의 번호인지"만 보므로 막지 못합니다(2026-12-31 임시 PostgreSQL 19에서 재현: 옛 단계의 그림 번호 `[1]`이 다시 적용 뒤 새로 넣은 `다른 그림(조립도)`를 가리킴). 그래서 이 경우에는 그림 줄을 `TRUNCATE`로 비우지 마세요.
  - 복원하면 **백업 뒤에 바뀐 모든 자료(가입, 매뉴얼, 내용 확인, 점수, 시청 기록, 그림 등)가 사라집니다.** 그 백업은 013을 적용하기 **전**에 뜬 것이어야 012 상태로 돌아갑니다(013 뒤에 뜬 백업을 복원하면 013이 그대로 남음). 복원한 뒤에는 013 파일이 없는 코드(그 백업 때의 코드)로 서버를 켭니다(11.2의 8번).
  - 확인(스키마 소유자, 읽기만 함, 013이 적용된 DB에서):

    ```sql
    SELECT (SELECT count(*) FROM wisync.manual_pictures) AS picture_rows,
           (SELECT is_called FROM wisync.manual_pictures_picture_id_seq) AS numbers_used,
           (SELECT count(*) FROM wisync.manuals m,
                   jsonb_array_elements(CASE jsonb_typeof(m.outline) WHEN 'array' THEN m.outline ELSE '[]'::jsonb END) AS s(step)
             WHERE jsonb_typeof(s.step -> 'pictures') = 'array' AND s.step -> 'pictures' <> '[]'::jsonb) AS outline_steps,
           (SELECT count(*) FROM wisync.approved_outlines a,
                   jsonb_array_elements(CASE jsonb_typeof(a.outline) WHEN 'array' THEN a.outline ELSE '[]'::jsonb END) AS s(step)
             WHERE jsonb_typeof(s.step -> 'pictures') = 'array' AND s.step -> 'pictures' <> '[]'::jsonb) AS approved_steps;
    ```

    예상 결과(psql 기본 모양): 되돌려도 되는 DB는 `0 | f | 0 | 0` 한 줄입니다. `picture_rows`는 그림 줄 수, `numbers_used`는 그림 번호를 한 번이라도 나눠 줬는지(`t`면 지금 비어 있어도 넣은 적이 있음), `outline_steps`·`approved_steps`는 그림 번호가 든 단계 수입니다. **하나라도 0이나 `f`가 아니면 되돌리지 말고 복원합니다**(예: 그림 2개를 넣어 단계 하나에 붙이고 승인한 DB는 `2 | t | 1 | 1`). 그림 번호 칸(`pictures`)이 생기기 전에 저장한 단계는 칸이 없어 세지 않습니다(오류 없음). 2026-12-31 임시 PostgreSQL 19에서 두 경우와 예전 단계로 확인했습니다.
  - 그림 줄이 있으면 되돌리기 파일은 `그림 줄(manual_pictures)이 N개 있어 되돌리지 않았습니다. 백업과 승인 뒤 정리하고 다시 실행하세요(매뉴얼 3.9절).` 오류로 멈추고 아무것도 바꾸지 않습니다. 이 문구의 "정리하고 다시 실행"은 커밋된 파일이라 고치지 않았지만, **위 결정대로 정리(`TRUNCATE`)하지 말고 복원합니다.** 그림 줄이 0개여도 `numbers_used`가 `t`이거나 단계에 번호가 남아 있으면 되돌리기 파일은 멈추지 않으므로, 실행하기 전에 꼭 위 확인을 합니다.
- 013이 남아 있으면 012 되돌리기가 `012 다음 마이그레이션이 적용되어 있습니다.`로 멈춥니다. 012 이하까지 되돌릴 때는 013을 먼저 되돌립니다(013 → 012 → 011 → …).
- 백엔드는 소유자 접속 주소가 있으면 켤 때 `migrate`를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 013이 다시 적용됩니다(빈 표). 013 파일이 없는 코드로 바꾼 뒤 켭니다. 백엔드가 이 표를 쓰기 시작한 뒤라면 그 코드도 함께 되돌려야 합니다.

012 되돌리기 주의:
- 012가 남아 있으면 011 되돌리기가 `011 다음 마이그레이션이 적용되어 있습니다.`로 멈춥니다. 011 이하까지 되돌릴 때는 012를 먼저 되돌립니다(012 → 011 → 010 → 009 → 008).
- 되돌린 뒤에는 사원 번호와 관리자 ID를 동시에 등록하면 같은 로그인 값이 둘 생길 수 있습니다(012 전과 같음).
- 백엔드는 소유자 접속 주소가 있으면 켤 때 `migrate`를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 012가 다시 적용됩니다. 012 파일이 없는 코드로 바꾼 뒤 켭니다.

011 되돌리기 주의:
- 빈 글이 아닌 주의사항이 적힌 장면이 하나라도 있으면 `주의사항(video_scenes.caution)이 적힌 장면이 N개 있어 되돌리지 않았습니다. …` 오류로 멈춥니다. 안전 주의사항은 다시 만들 수 없는 업무 내용이므로, 11장대로 백업하고 **별도 승인**을 받은 뒤 `UPDATE wisync.video_scenes SET caution = '';`(예상 결과: `UPDATE <장면 수>`)로 비우고 다시 실행합니다. 모두 빈 글이면 잃는 값이 없습니다.
- 011이 남아 있으면 010 되돌리기가 `010 다음 마이그레이션이 적용되어 있습니다.`로 멈춥니다. 010 이하까지 되돌릴 때는 011을 먼저 되돌립니다(011 → 010 → 009 → 008).
- 백엔드는 켤 때 `migrate`를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 011이 다시 적용됩니다(모든 장면이 빈 글에서 시작). 011 파일이 없는 코드로 바꾼 뒤 켭니다. 지금 develop 백엔드는 `caution`을 쓰고 켤 때 이 칼럼을 점검하므로(2026-12-28 PR #76부터, 9.7절) 그 코드도 함께 되돌려야 합니다(칼럼이 없으면 서버가 켜지지 않고, 저장·조회도 실패).

010 되돌리기 주의:
- 010이 남아 있으면 009 되돌리기가 `009 다음 마이그레이션이 적용되어 있습니다.`로 멈춥니다. 009·008까지 되돌릴 때는 010을 먼저 되돌립니다(010 → 009 → 008).
- `wisync.step_embeddings`가 이미 있으면(손으로 만든 표 등) `다시 만들 표 wisync.step_embeddings가 이미 있습니다.` 오류로 멈춥니다.
- 다시 만든 표는 비어 있고, AI는 여전히 `wisync_server.step_embeddings`를 씁니다.
- 백엔드는 켤 때 `migrate`를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 010이 다시 적용됩니다(표가 비어 있으면 다시 지워짐). 010 파일이 없는 코드로 바꾼 뒤 켭니다.

009 되돌리기 주의:
- `step_embeddings`에 행이 하나라도 있으면 `단계 임베딩이 남아 있어 되돌리지 않았습니다.` 오류로 멈춥니다. 임베딩은 AI가 다시 계산할 수 있는 값이지만, 지우는 것은 백업과 **별도 승인** 뒤에만 합니다.
- 009가 남아 있으면 008 되돌리기가 `008 다음 마이그레이션이 적용되어 있습니다.`로 멈춥니다.
- 백엔드는 켤 때 `migrate`를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 009가 다시 적용됩니다. 009 파일이 없는 코드로 바꾼 뒤 켭니다.

008 되돌리기 주의:
- `video_watches`에 행이 하나라도 있으면 `시청 기록이 남아 있어 되돌리지 않았습니다.` 오류로 멈춥니다. 시청 기록을 지우는 것은 업무 기록 삭제이므로 백업과 **별도 승인** 뒤에만 합니다.
- 백엔드는 켤 때 `migrate`를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 008이 다시 적용됩니다. 008 파일이 없는 코드로 바꾼 뒤 켭니다.

1. 앱과 예약 작업을 멈추고 11장대로 현재 상태를 백업합니다. 013을 되돌릴 때는 그 전에 위 "013 되돌리기 주의"의 확인 SELECT를 실행해, `0 | f | 0 | 0`이 아니면 되돌리지 말고 013 적용 전 백업으로 복원합니다.
2. 스키마 소유자로 013을 먼저 되돌립니다. 012까지 되돌릴 때 이어서 012를, 011까지 되돌릴 때 이어서 011을, 010까지 되돌릴 때 이어서 010을, 009까지 되돌릴 때 이어서 009를, 008까지 되돌릴 때 이어서 008을 되돌립니다. 파일에 한글 오류 문구가 있으므로 한국어 Windows에서는 먼저 같은 창에서 `$env:PGCLIENTENCODING = 'UTF8'`을 실행합니다(3.6절).

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_013_down.sql
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_012_down.sql
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_011_down.sql
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_010_down.sql
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_009_down.sql
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_008_down.sql
   ```

   예상 결과: 013은 `BEGIN`, `pg_advisory_xact_lock` 표(빈 값, `(1개 행)`), `DO`, `DROP TABLE`, `DELETE 1`, `COMMIT`(임시 DB에서 확인). 012는 `BEGIN`, `pg_advisory_xact_lock` 표(빈 값, `(1개 행)`), `DO`, `CREATE FUNCTION`, `CREATE FUNCTION`, `DELETE 1`, `COMMIT`(임시 DB에서 확인). 011은 `BEGIN` … `DO`, `ALTER TABLE`, `DELETE 1`, `COMMIT`. 010은 `BEGIN` … `CREATE TABLE`, `DO`, `DELETE 1`, `COMMIT`. 009·008은 각각 `BEGIN` … `DROP TABLE`, `DELETE 1`, `COMMIT`. 013만 되돌릴 때는 첫 줄만 실행합니다. 각 번호가 준 권한은 테이블과 함께 사라집니다.

3. 007까지 되돌릴 때 이어서 실행합니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_007_down.sql
   ```

   예상 결과: `BEGIN` … `DROP TABLE`, `ALTER TABLE` 여러 줄, `DELETE 1`, `COMMIT`. 007만 되돌릴 때는 여기서 끝납니다. 007이 준 새 테이블 권한은 테이블과 함께 사라집니다.

4. 006까지 되돌릴 때 이어서 실행합니다. (006 되돌리기는 무손실이지만, 되돌린 동안은 퇴사자 계정의 정지 해제도 막히지 않습니다.)

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_006_down.sql
   ```

   예상 결과: `BEGIN` … `DROP TRIGGER`, `DROP FUNCTION`, `DELETE 1`, `COMMIT`. 006만 되돌릴 때는 여기서 끝납니다. 되돌린 뒤에는 퇴사자 계정도 다시 `active`로 바꿀 수 있으니 주의하세요.

5. 005까지 되돌릴 때 이어서 실행합니다. 앱 서버가 `revision`을 쓰고 있다면 먼저 그 코드도 되돌려야 합니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_005_down.sql
   ```

   예상 결과: `BEGIN` … `ALTER TABLE`, `DELETE 1`, `COMMIT`.

6. 004까지 되돌릴 때만 이어서 실행합니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_004_down.sql
   ```

   예상 결과: `BEGIN` … `COMMIT`. 오류가 나면 전체가 취소되고 아무것도 바뀌지 않습니다.

7. 004까지 되돌렸다면 이전 코드와 `grants/directory.sql`로 돌아갑니다.
8. 003까지 되돌릴 때만 이어서 실행합니다(이전 코드로 돌아갈 때). 004가 남아 있으면 멈춥니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_003_down.sql
   ```

   예상 결과: `BEGIN` … `ALTER TABLE` 여러 줄, `DELETE 1`, `COMMIT`.

9. 데이터까지 되돌리려면 11장의 복구 절차로 004 적용 전 백업을 복원합니다.

**001·002 되돌리기(파일 없음).** `database/rollback/`에는 003~013의 되돌리기 파일만 있고 001·002 파일은 없습니다. 001·002는 빈 DB에 `wisync` 스키마와 사원 명단 표(001: 부서·사원·계정·세션·반입 기록, 002: 기업별 반입 설정·대응표·수신 기록)를 처음 만드는 번호라, 그 아래 상태는 "`wisync`가 없는 DB"이기 때문입니다. 001 파일 머리의 안내대로 스키마째 지웁니다. **사원 명단과 계정을 포함한 `wisync`의 모든 표와 행이 사라지므로** 11장대로 백업하고 별도 승인을 받은 뒤에만 합니다.

1. 위 2~8번으로 003까지 되돌립니다(`SELECT name FROM wisync.schema_migrations;` 결과가 `001_employee_directory.sql`, `002_directory_exchange.sql` 두 줄).
2. 백엔드 표(`wisync_server`)가 있으면 먼저 처리합니다. 004 되돌리기는 다른 스키마가 `wisync`를 참조하면 멈추므로, 보통 이 단계까지 왔다면 `wisync_server`가 없거나 이미 정리된 DB입니다(백엔드 표의 처리는 다른 팀원 담당, 확인 필요).
3. 스키마 소유자로 실행합니다.

   ```sql
   BEGIN;
   DROP SCHEMA wisync CASCADE;
   COMMIT;
   ```

   예상 결과: `BEGIN`, `NOTICE:  drop cascades to 12 other objects`(표 수만큼, 001·002만 남은 DB), `DROP SCHEMA`, `COMMIT`. 적용 기록 `schema_migrations`도 `wisync` 안에 있어 함께 지워집니다.

4. 다시 쓰려면 3.1절의 `migrate`를 실행합니다. 001부터 013까지 모두 새로 적용됩니다(예상 결과 `처리 완료`, 적용 기록 13줄).

DB 전체를 처음 상태로 돌리는 더 단순한 방법은 PostgreSQL 관리자가 DB를 지우고 2.2절 5번부터 새로 만드는 것입니다(`DROP DATABASE`, 백업과 승인 필수).

2026-12-30 임시 PostgreSQL 19(저장소 밖)에서 확인: 001~012 적용 → 012~003 되돌리기 각각 종료 코드 0 → 적용 기록 `001_employee_directory.sql,002_directory_exchange.sql` → 위 3번 → `drop cascades to 12 other objects`, `wisync` 스키마 0개 → `migrate` `처리 완료`, 적용 기록 12줄. 같은 날 자료가 있는 DB(부서 1, 사원 3, 계정 3, 매뉴얼 1)에서 012~003 되돌리기 뒤 `migrate`로 다시 올린 구조(칼럼·제약·인덱스·함수·트리거·권한)가 새로 만든 DB와 같음(차이 0줄, 10차 검토).

### 3.3 시험 (테스트용 PostgreSQL)

1. 시험 전용 클러스터를 만듭니다. **클러스터**는 PostgreSQL 데이터 폴더 하나와 그 서버 프로세스입니다. 저장소 밖의 임시 폴더에 만들고, 운영 서버와 겹치지 않는 포트(예: 55433)에서 `127.0.0.1`로만 받게 합니다. trust(비밀번호 없이 접속)는 시험 전용입니다.

   ```powershell
   initdb -D $env:TEMP\wisync_pgtest -U wisync_test_owner -A trust -E UTF8 --locale=C
   pg_ctl -D $env:TEMP\wisync_pgtest -o "-p 55433 -c listen_addresses=127.0.0.1" -l $env:TEMP\wisync_pgtest.log start
   ```

   예상 결과: `서버 시작됨`(영문 환경은 `server started`).

2. 시험을 실행합니다. 시험마다 임시 DB 2개와 역할을 만들고, 끝나면 지웁니다. `-B`는 저장소 안에 캐시 파일(`__pycache__`)을 만들지 않게 합니다.

   ```powershell
   $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=wisync_test_owner dbname=postgres'
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_004
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_008
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_009
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_010
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_011
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_012
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_013
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_remove_employee
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_app_manuals
   .\.venv\Scripts\python.exe -B -m database.tests.check_postgres_roster
   ```

   예상 결과: 항목마다 `[통과]`가 나오고 마지막 줄에 각각 `모두 통과: 111개`, `모두 통과: 44개`, `모두 통과: 50개`, `모두 통과: 49개`, `모두 통과: 50개`, `모두 통과: 52개`, `모두 통과: 100개`, `모두 통과: 26개`, `모두 통과: 55개`, `모두 통과: 87개`가 나옵니다(2026-12-29 PostgreSQL 19, 백엔드 사본 시험 포함. `check_postgres_roster`는 2026-12-30에 더하고 2026-12-31에 웹 규칙 비교를 더함(30 → 87개), `check_postgres_013`은 2026-12-31에 더함, `check_postgres_app_manuals`는 2026-12-31에 적용 기록 읽기 권한과 회사 운영 방식으로 켜기를 더하고(26 → 50개), 같은 날 develop `3d318ab`의 직원 관리 권한 점검에 맞춰 9단계를 고침(50 → 55개), 합계 624개. 2026-12-31 PostgreSQL 19, 백엔드 사본 origin/develop `d9b6029`으로 10개 파일 모두 다시 실행해 실패 0, `[미검증]` 0). `check_postgres_roster`(4.3절 사원 CSV 미리보기 검사)는 저장소의 `back-end/members.py`·`auth.py`를 **읽기만** 해서(실행하지 않음) 웹 규칙과 문구를 견주므로 `back-end/`가 있는 브랜치에서 실행하고, 앱·운영자 역할 세 개(`wisync_app_runtime`, `wisync_app`, `wisync_directory_operator`)와 운영자 로그인 `wisync_testop_<임의>`를 만들었다가 지우므로, 다른 시험처럼 세 역할이 없는 클러스터에서 실행합니다. `check_postgres_app_manuals`(앱 역할의 매뉴얼·콘텐츠 표 DELETE 회수)는 예전 권한(`manuals`와 콘텐츠 표 여섯의 DELETE)을 다시 줘서 앱이 매뉴얼을 지우면 딸린 기록 7줄이 함께 사라지는 것을 재현한 뒤, `grants/app.sql`을 두 번 실행해 없어진 권한이 그 7개 DELETE뿐인지, 앱이 DELETE할 수 있는 표가 `account_sessions`·`generations`뿐인지, 콘텐츠 표 여섯의 SELECT·INSERT·UPDATE가 남는지, 앱 계정의 매뉴얼 DELETE·TRUNCATE와 콘텐츠 표 여섯의 DELETE가 42501(권한 없음)로 막히는지, 매뉴얼 추가·수정, 영상 정보 수정, 세션 지우기(`auth.py`와 같은 SQL), 생성 삭제(CASCADE로 콘텐츠·결과·시청 기록 함께)는 그대로 되는지, 스키마 소유자는 지울 수 있는지, 백엔드 사본(선택)이 두 번 켜지고 `check_db.py after`가 통과하는지 봅니다. 2026-12-31부터는 적용 기록(`schema_migrations`) 권한도 봅니다(7단계): 앱 역할의 권한이 `name` 칼럼 SELECT 하나뿐인지, 앱 계정이 적용한 번호의 이름을 모두 읽는지, `sha256`·`applied_at`·`SELECT *` 읽기와 넣기·고치기·지우기·TRUNCATE가 42501로 막히는지, 운영자 역할·PUBLIC에는 권한이 없는지, 손으로 더 준 표·칼럼 권한이 `app.sql`을 다시 실행하면 사라지는지, 표가 없는 DB에서도 `app.sql`이 오류 없이 도는지. 백엔드 사본 시험이 있으면 9단계에서 **회사 운영 방식**(소유자 주소 없이 앱 계정으로만 켬)으로 켜 봅니다: 그대로 켜짐(경고 없음), 이름 읽기 권한을 뺀 바꾸기 전 상태는 경고만 하고 켜짐, 모르는 번호(`099_fake.sql`)·빠진 번호(마지막 번호 기록을 지움)·직원 관리 `SET` 권한 없음은 켜지지 않고 알림, `check_db.py after`도 같은 것을 알림, 직원 관리 역할이 없는 둘째 앱 로그인(`wisync_app_b`)으로 켜면 멈추고 `check_db.py after`도 멈추며 그 이름만 알림(develop `3d318ab`부터 앱 역할에 든 로그인을 모두 봄, 9.6절. 고치기 전 시험은 "`after` 통과"를 기대해 `d9b6029` 사본에서 실패함을 확인), 직원 관리 역할을 `INHERIT`로만 받은 로그인도 알림, 둘 모두 `SET`이 있으면 통과하고 둘째 로그인으로도 켜짐, 앱 역할에 든 NOLOGIN 역할(`wisync_app_nologin`)과 슈퍼유저 로그인(`wisync_app_super`)은 보지 않음, 앱 역할에 든 로그인이 없으면 `- wisync_app_runtime로 접속하는 앱 서버 계정이 없어요. …`로 멈춤. 이 시험은 위 역할 셋까지 여섯 역할이 하나도 없는 클러스터에서 실행합니다. `check_postgres_remove_employee`(4.2절 미가입 사원 지우기 권한)는 001~012를 모두 적용하고 권한 파일 세 개를 실행한 뒤, 앱 계정 `wisync_app`(운영자 역할을 `WITH INHERIT FALSE, SET TRUE`로 받음)으로 직접 접속해 DELETE 권한 한 줄을 회수한 상태(바꾸기 전, `42501`)와 다시 준 상태(미가입 사원 지우기 성공, 가입한 사원 `23001`, 반입한 사원 `23503`, 역할을 바꾸지 않은 앱 계정 `42501`, 다른 표 DELETE 없음)를 봅니다. 같은 세 역할이 없는 클러스터여야 하고, 백엔드 사본 시험이 없으면 21개입니다. `check_postgres_011`·`check_postgres_012`·`check_postgres_013`은 `WISYNC_TEST_BACKEND_PYTHON`(아래)이 없으면 백엔드 사본 시험을 `[미검증]`으로 건너뛰어 각각 45개·47개·95개이고, `check_postgres_app_manuals`는 35개입니다. 2026-12-31부터 `check_postgres_011`·`check_postgres_012`·`check_postgres_013`도 시험용 앱 계정 `wisync_app`에 직원 관리 역할을 `GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE`로 줍니다(2.2의 5번과 같음). develop `d99bd7a`부터 백엔드가 켤 때 이 권한을 보므로, 이 줄이 없던 시험 파일은 백엔드 사본 시험에서 `- 앱 서버 계정에 직원 관리 권한(wisync_directory_operator)이 없어요.`로 실패했습니다(2026-12-31 고치기 전에 세 파일 모두 실행해 확인). `check_postgres_012`는 012 전 상태에서 동시 등록 문제를 재현할 때 잠금 대기를 10초 동안 지켜보므로 그만큼 더 걸립니다. `check_postgres_008`, `check_postgres_009`, `check_postgres_010`, `check_postgres_011`, `check_postgres_012`는 "앱 역할을 나중에 만들기"(012는 앱·운영자 역할로 등록)를 시험하므로 `wisync_app_runtime` 역할이 없는 시험 클러스터에서 실행합니다(있으면 시작 전에 멈춤). `check_postgres_004`는 007까지, `check_postgres_008`은 008까지 적용해 시험하고, `check_postgres_009`는 시험용 스키마 소유자 역할로 CLI `migrate`를 실행해 있는 번호를 모두 적용한 뒤, 009 다음 번호(지금은 010~013)를 높은 번호부터 되돌려 001~009 상태에서 시험합니다. `check_postgres_010`은 001~009를 적용한 DB(팀원 DB와 같은 상태)에서 서버가 켤 때 쓰는 `postgres.migrate`로 010을 적용하고, 010 다음 번호(지금은 011~013)는 높은 번호부터 되돌려 010 상태에서 시험합니다. `check_postgres_011`은 001~010을 적용한 DB에서 `postgres.migrate`로 011을 적용하고(011 다음 번호, 지금은 012·013은 높은 번호부터 되돌려 011 상태에서 시험), 앱 계정 `wisync_app`(LOGIN, `wisync_app_runtime`의 구성원)으로 **직접 접속**해 시험합니다. 그래서 `wisync_app_runtime`, `wisync_app`, `wisync_directory_operator` 역할이 없는 클러스터여야 하고(있으면 시작 전에 멈춤), 접속은 `127.0.0.1` trust여야 합니다. `check_postgres_012`도 같은 세 역할이 없는 클러스터에서 실행하고, 2026-12-31부터 `postgres.migrate`로 적용한 뒤 012 다음 번호(지금은 013)를 되돌려 012 상태에서 시험합니다. `check_postgres_013`도 같은 세 역할이 없는 클러스터에서 실행하고, 앱 계정 `wisync_app`으로 직접 접속합니다. 2026-12-31부터 `check_postgres_011`·`check_postgres_012`의 백엔드 사본 시험은 마지막 번호(013)까지 올라간 구조에서 013의 새 표를 빼고 011 구조와 견줍니다.

   `check_postgres_011`·`check_postgres_012`·`check_postgres_013`의 백엔드 사본 시험(선택): `$env:WISYNC_TEST_BACKEND_PYTHON`에 `psycopg`와 `psycopg_pool`이 있는 파이썬 경로를 넣으면, origin/develop의 `back-end/`를 운영체제 임시 폴더에 꺼내고(`git archive`, 작업 폴더의 백엔드는 켜지 않음) 이 저장소의 `database/`를 옆에 복사한 뒤 010 상태 DB(012 시험은 011 상태, 013 시험은 012 상태 DB)로 `store.prepare`(켤 때 준비)를 두 번, `check_db.py after`를 한 번 실행합니다. 자료 폴더(`WISYNC_DATA_DIR`)도 임시 폴더로 바꾸고 끝나면 지웁니다. 먼저 `git fetch`로 origin/develop을 최신으로 받습니다.

   시험하는 내용:
   - 003 → 004 적용, 005 적용(004 때 넣은 매뉴얼 행은 그대로, `revision`만 0), `revision` 음수·NULL 차단, 저장 번호 올리기
   - 006 사전 검사(퇴사자인데 active면 멈추고 데이터 그대로), 006 적용
   - 007 사전 검사(게시본이 둘이면 멈추고 구조·행 그대로), 007 적용(006 칼럼의 모든 행 그대로, 기존 행 `manual_revision`=0·`details`=`[]`), 제약 이름
   - 007이 남아 있을 때 004·005·006 되돌리기 차단, 승인 내용·검토 기록이 있으면 007 되돌리기 차단, 007 되돌리기(006 구조와 행 일치)
   - 006이 남아 있을 때 004·005 되돌리기 차단, 006 되돌리기(005 구조와 일치), 005 되돌리기(004 구조와 일치)
   - 004가 남아 있을 때 003 되돌리기 차단, 다른 스키마의 FK가 있으면 004 되돌리기가 아무것도 바꾸지 않고 멈춤(참조하는 표 이름 안내), 004 되돌리기(003 구조와 일치), 003 되돌리기, 003이 없으면 003 되돌리기 차단, 재적용(003~007)
   - 사원 번호 가입, 미등록·이미 가입·퇴사자 차단, 앞자리 0 보존
   - 퇴사자 계정 정지 해제 차단, 재직자·관리자 ID 정지 해제 허용
   - 세 종류 콘텐츠 저장과 삭제, 007 칼럼·승인 내용·검토 기록 저장과 차단(게시본 둘, 장면 시각, 검토 동작 값, 기록을 남긴 계정 삭제), `manual_revision`을 빼고 생성하면 기본값 0(지금 백엔드는 값을 넣음)·새 게시본 먼저 게시하는 순서
   - 권한(앱·운영자 역할도 퇴사자 계정 재활성화 차단, 앱 역할은 검토 기록 수정·승인본 삭제·작업 삭제 불가, 소유자가 작업을 지우면 검토 기록·처리 기록 함께 삭제)
   - (`check_postgres_013`) 001~012 적용(권한 파일 세 개, 012 DB에서 `app.sql`은 새 블록을 건너뜀)과 가짜 매뉴얼, `postgres.migrate`로 013 적용(구조 = 012 구조 + `manual_pictures` 하나, 칼럼 아홉 개와 형식, `numeric(7,2)` 네 개, PK `picture_id`, FK `manual_id` ON DELETE CASCADE, UNIQUE (`manual_id`, `page_no`, `x0`, `y0`, `x1`, `y1`, `label`), CHECK 세 개, 인덱스는 PK·UNIQUE 둘뿐, 파일을 차례로 실행한 구조와 같음, 두 번 실행해도 같음), 013 파일에는 GRANT가 없음, `grants/app.sql` 뒤 앱 역할 SELECT·INSERT·시퀀스 USAGE만(운영자·PUBLIC 없음, 칼럼 단위 없음), 두 번 실행해도 같음, 손으로 준 UPDATE·DELETE·TRUNCATE·`UPDATE(label)`를 `app.sql` 재실행이 회수, 앱 계정으로 접속해 정상 넣기·소수 셋째 자리 반올림(`10.004`→`10.00`, `10.005`→`10.01`)·`-0.004`→`0.00`·`99999.99`, 막히는 값(쪽 0·음수, 자리 음수, `x0 = x1`·`x0 > x1`·`y0 = y1`·`y0 > y1`, 반올림하면 폭 0, 네 칸 각각 NaN, `Infinity`·`-Infinity`·`100000`(22003), `label` NULL·201자, 없는 매뉴얼, `picture_id` 직접 넣기), 한글 200자·4바이트 글자 200자 `label`, `label` 생략 = 빈 글, 같은 자리·빈 `label` 두 번(명시·생략) 차단, 같은 자리·같은 `label` 차단(반올림 뒤 같은 값 포함), 같은 자리·다른 `label`은 들어감, 앞뒤 공백만 다른 `label`은 다른 줄로 들어감, 다른 쪽·다른 매뉴얼은 들어감, 앱 계정의 UPDATE(이름·자리)·DELETE·TRUNCATE·`FOR UPDATE`·`ON CONFLICT DO UPDATE` 거절(42501), `ON CONFLICT DO NOTHING`(대상 지정·생략)은 오류 없이 0줄·번호를 돌려주지 않음·자동 번호는 하나씩 씀, 이름 A → B → A(새 줄은 막히고 예전 A 줄 번호를 SELECT로 찾음), 매뉴얼 삭제 CASCADE(다른 매뉴얼 그림은 그대로)와 `manual_id` 조회가 UNIQUE 인덱스를 씀, 013이 남아 있으면 012 되돌리기 차단, 014가 남아 있으면·그림 줄이 있으면 013 되돌리기 차단(줄 수와 3.9절 안내, 구조·줄 그대로), 비운 뒤 013 되돌리기(012 구조, 시퀀스 없음, `app.sql` 오류 없음. 시험용 가짜 DB에서 되돌리기 파일 동작만 본 것이고, 그림을 넣은 운영 DB는 비우지 말고 복원함, 3.2절), 두 번 되돌리기 차단, 재적용(첫 적용 구조·권한), 013 → 012 → 011 되돌리기와 다시 적용, 013 파일이 없는 코드의 `migrate`가 멈춤, origin/develop 백엔드 사본의 `store.prepare`가 012 상태 DB를 013까지 올리고 `not_ready` 통과(두 번), `check_db.py after` 통과, 구조·권한 같음
   - (`check_postgres_012`) 001~011 적용, **012 전에** 두 연결이 사원 번호 `Admin7`(미커밋)과 관리자 ID `admin7`을 동시에 넣으면 기다리지 않고 둘 다 커밋되고 로그인 칸 `Admin7`로 계정 두 개가 찾힘(문제 재현), 그 상태에서 `postgres.migrate`가 012를 멈추고(겹친 값 `admin7`과 3.8절 안내) 구조·함수·기록 그대로, 정리 뒤 012 적용(구조 = 011 구조, 두 함수에 잠금, 함수 소유자·권한·search_path 그대로, 두 번 실행해도 같음), **012 뒤에** 같은 동시 등록에서 뒤에 온 쪽이 잠금을 기다렸다가 거부됨(사원 번호 먼저 → 관리자 ID `UniqueViolation` 23505 `관리자 ID가 사원 번호와 같습니다.`, 관리자 ID 먼저 → 사원 번호 `ADMIN8` 거부), 앞이 취소하면 기다리던 쪽이 들어감, 사원 번호 고치기(`UPDATE OF employee_number`)도 양쪽 순서 모두 같은 잠금, 다른 값·관리자 ID 없는 가입은 기다리지 않음, 앱 역할 가입(member)·앞자리 0·문자 섞인 번호 보존·미등록·이미 가입·퇴사자 차단, `accounts.create_admin`(앞뒤 공백·대문자 → 소문자), 차례로 넣을 때 차단, 로그인 찾기 각각 한 계정, 012가 남아 있으면 011 되돌리기 차단, 013이 남아 있으면 012 되돌리기 차단, 012 되돌리기(함수 정의 전문·소유자·권한 = 011 DB), 두 번 되돌리기 차단, 재적용과 동시 등록 재확인, 012 → 011 되돌리기와 다시 적용, 012 파일이 없는 코드의 `migrate`가 멈춤, origin/develop 백엔드 사본의 `store.prepare`가 011 상태 DB를 012까지 올리고 `not_ready` 통과(두 번), `check_db.py after` 통과
   - (`check_postgres_011`) 001~010 적용과 가짜 장면 두 줄, `postgres.migrate`로 011 적용(예전 장면 `caution`이 모두 빈 글, 다른 칼럼 값 그대로, 구조 = 010 구조 + 칼럼 하나와 그 NOT NULL 제약, 마지막 칼럼, 두 번 실행해도 같음), NULL 저장·수정 차단(소유자), 앱 역할을 011 뒤에 만들고 `grants/app.sql` 두 번, 앱 계정 `wisync_app`의 칼럼 권한(SELECT·INSERT·UPDATE, 표 단위), 앱 계정으로 접속해 읽기·`caution` 없이 넣는 예전 백엔드 SQL(빈 글로 저장, 시험 출력에는 "지금 백엔드"로 나옴)·`caution`을 넣어 저장·고치기·화면에 줄 장면 읽기·NULL 차단·빈 글로 되돌리기, 011 되돌리기 머리 검사(012가 남음, 주의사항이 적힌 장면, 011이 남아 있으면 010 되돌리기 차단), 비운 뒤 011 되돌리기(010 구조, 다른 값 그대로), 되돌린 뒤 그 예전 백엔드 SQL 동작, 두 번 되돌리기 차단, 재적용(빈 글에서 시작), 011 파일이 없는 코드의 `migrate`가 멈춤, 011 → 010 → 009 → 008 되돌리기(007 구조)와 다시 적용, origin/develop 백엔드 사본의 `store.prepare`가 010 상태 DB를 011까지 올리고 `not_ready` 통과(두 번), `check_db.py after` 통과
   - (`check_postgres_010`) 001~009 적용, 임베딩 행이 있으면 010이 멈추고 구조·적용 기록·행 그대로(줄 수 안내), 비면 010 적용(`step_embeddings`만 없어지고 `video_watches`와 그 행은 그대로, 나머지 구조 = 009 구조에서 한 표만 뺀 것, 두 번 실행해도 같음), 010 파일이 없는 코드의 `migrate`가 멈춤, 앱 역할을 010 뒤에 만들고 `grants/app.sql` 두 번(임베딩 블록 건너뜀, `video_watches` 권한 = 008), 앱 역할로 가입(미등록·이미 가입 차단, 앞자리 0)·콘텐츠 저장·퀴즈 읽기·채점, 백엔드(`9ccbbaa`)의 시청 SQL(열기 두 번에 한 줄, 위치 저장, 끝까지 안 본 요청 거절, 끝까지 본 때, 본 목록), 앱 역할의 매뉴얼 삭제 거부와 소유자 삭제 때 CASCADE(시청 기록 포함), 010 되돌리기 머리 검사(011이 남음, 표가 이미 있음), 010이 남아 있으면 009 되돌리기 차단, 010 되돌리기 뒤 009 구조와 같음(칼럼 순서·자료형·NOT NULL·표 권한까지, 앱 권한 = 009), 되돌린 표에 앱 역할로 저장·덮어쓰기·삭제 거부·CHECK·FK, 행이 있으면 다시 적용 때도 멈춤, 재적용, 010 → 009 → 008 되돌리기(007 구조와 같음)와 다시 적용, 옛 010(`010_drop_watches_and_embeddings.sql`) 기록이 있는 DB에서 `migrate`가 멈춤
   - (`check_postgres_009`) 스키마 소유자로 CLI `migrate`(있는 번호 모두 적용 → 009 다음 번호 되돌리기, 표 소유자 확인), PK·FK·인덱스(PK 하나), 앱 역할을 나중에 만들고 `grants/app.sql` 다시 실행했을 때 권한(009 전 DB에서는 건너뜀), AI 코드의 저장(`ON CONFLICT … DO UPDATE`)·조회(`manual_id = ANY(…) AND model_digest = …`) SQL을 앱 로그인 역할로 실행, 1024개 float32 값 손실 없음, 덮어쓰기, 앱 역할의 DELETE 거부, 제약 위반 거부(원소 0개·4097개, 2차원, NULL·NaN·무한대, 모두 0·-0.0, 첫 번호가 1 아님, 해시·지문 모양, step_no 0, 없는 매뉴얼), 앱 역할의 번호 수정·TRUNCATE 거부, 009가 남아 있을 때 008 되돌리기 차단, 행이 있으면 009 되돌리기 차단, 1천·1만 줄 읽기 시간 측정, 앱 역할의 매뉴얼 삭제 거부와 소유자 삭제 때 함께 삭제, 009 되돌리기(008 구조와 일치), 008 되돌리기, CLI 재적용(첫 적용 구조와 같음)과 다시 009까지 되돌린 구조
   - (`check_postgres_008`) 001~008 적용(008은 `video_watches`만 더함), 키·FK·인덱스, 앱 역할을 나중에 만들고 `grants/app.sql` 다시 실행했을 때 007·008 권한(두 번 실행해도 같음, 008 전 DB에서는 007 권한만), 처음 연 때 한 줄·이어 볼 위치·본 곳의 끝·끝까지 본 때 저장, 제약 위반 거부(음수, NULL, 끝까지 본 때가 연 때보다 앞섬, 같은 사람·영상 두 줄, 퀴즈 콘텐츠, 없는 계정, 자릿수), 앱 역할의 연 때·계정 수정과 삭제 거부, 기록이 있는 계정 삭제 거부, 008이 남아 있을 때 007 되돌리기 차단, 기록이 있으면 008 되돌리기 차단, 앱 역할의 작업 삭제 거부와 소유자 삭제 때 함께 삭제, 008 되돌리기(007 구조와 일치), 007 되돌리기, 재적용

3. 시험이 끝나면 서버를 끄고 임시 폴더를 지웁니다.

   ```powershell
   pg_ctl -D $env:TEMP\wisync_pgtest stop
   Remove-Item -Recurse -Force $env:TEMP\wisync_pgtest, $env:TEMP\wisync_pgtest.log
   ```

4. 운영·개발 DB 주소를 `WISYNC_TEST_POSTGRES_URL`에 넣지 마세요.

### 3.4 006 적용 전 확인: 퇴사자인데 사용 중인 계정

006은 적용하기 전에 "퇴사한 사원인데 계정이 `active`(사용 중)"인 경우가 있는지 확인합니다. 있으면 **데이터를 하나도 바꾸지 않고** 아래 오류로 멈춥니다. 어느 계정을 정지할지는 운영자가 직접 정하도록 일부러 자동 처리하지 않았습니다.

```text
DB 작업 실패. 접속 설정·스키마·입력 제약을 확인하세요 (SQLSTATE P0001).
퇴사한 사원의 계정 1개가 아직 사용 중(active)입니다. 먼저 disable 명령으로 정지한 뒤 다시 적용하세요.
```

1. 해당 계정을 찾습니다(스키마 소유자 또는 운영자 접속).

   ```sql
   SELECT e.employee_number, a.account_id
   FROM wisync.user_accounts a JOIN wisync.employees e ON e.employee_id = a.employee_id
   WHERE a.status = 'active' AND e.employment_status <> 'employed';
   ```

   예상 결과: 오류에 나온 개수만큼 줄이 나옵니다.

2. 정말 퇴사한 사원인지 사내 절차로 확인합니다. 퇴사가 잘못 기록된 경우는 인사 원본을 먼저 바로잡습니다.
3. 퇴사가 맞으면 계정마다 이용 정지합니다(세션도 끊깁니다).

   ```powershell
   .\.venv\Scripts\python.exe -m database.db.directory.cli disable 00012
   ```

   예상 결과: `처리 완료`

4. 3.1의 3번(`migrate`)을 다시 실행합니다. 예상 결과: `처리 완료`.

### 3.5 007 적용 전 확인: 게시본이 둘 이상인 매뉴얼

007은 "매뉴얼당 게시본 하나" 제약을 만들기 전에 이미 게시본이 둘 이상인 매뉴얼이 있는지 확인합니다. 있으면 **데이터를 하나도 바꾸지 않고** 멈춥니다.

```text
게시본이 둘 이상인 매뉴얼이 1개 있습니다. 매뉴얼마다 게시본을 하나만 남긴 뒤 다시 적용하세요.
```

1. 해당 생성을 찾습니다(스키마 소유자).

   ```sql
   SELECT manual_id, generation_id, published_at
   FROM wisync.generations
   WHERE published_at IS NOT NULL
     AND manual_id IN (SELECT manual_id FROM wisync.generations WHERE published_at IS NOT NULL
                       GROUP BY manual_id HAVING count(*) > 1)
   ORDER BY manual_id, published_at;
   ```

2. 매뉴얼마다 남길 게시본을 담당자와 정합니다(보통 가장 최근 것).
3. 나머지의 게시만 내립니다. 행은 지우지 않습니다. `<생성 번호>`는 1번 결과의 값입니다.

   ```sql
   UPDATE wisync.generations SET published_at = NULL WHERE generation_id = <생성 번호>;
   ```

4. 3.1의 3번(`migrate`)을 다시 실행합니다.

007 이후 게시본 교체는 **한 트랜잭션 안에서** 해야 합니다. 제약은 커밋할 때 검사하므로 새 게시본에 시각을 먼저 넣고 이전 게시본을 나중에 내려도 됩니다(현재 백엔드 순서). 트랜잭션이 끝났을 때 게시본이 둘이면 커밋이 `generations_one_published` 오류(SQLSTATE 23P01)로 취소됩니다.

### 3.6 010 적용 전 확인: 임베딩 행, 모두 같은 날 받기, 옛 010이 적용된 DB

**임베딩 행이 있을 때.** 010은 `step_embeddings`를 잠그고 행을 셉니다. 하나라도 있으면 **데이터를 하나도 바꾸지 않고**(같이 적용하던 다른 번호도 취소) 아래 오류로 멈춥니다. 백엔드를 켤 때 이 오류가 나면 서버가 켜지지 않습니다. 이 표는 코드가 쓰지 않으므로 보통은 비어 있습니다.

```text
단계 임베딩(wisync.step_embeddings)에 1줄이 남아 있어 아무것도 바꾸지 않았습니다. 백업(매뉴얼 11장)하고 승인을 받아 행을 지운 뒤 다시 적용하세요(매뉴얼 3.6절).
```

1. 행을 확인합니다(스키마 소유자): `SELECT count(*) FROM wisync.step_embeddings;`
2. 11장대로 백업하고 지울지 **별도 승인**을 받습니다. 임베딩은 AI가 다시 계산하는 값이라 옮기지 않아도 됩니다.
3. 승인 뒤 `DELETE FROM wisync.step_embeddings;`(예상 결과: `DELETE <줄 수>`)를 실행하고, 3.1의 3번(`migrate`)을 다시 하거나 서버를 다시 켭니다. 예상 결과: `처리 완료`.

**모두 같은 날 받기(팀원 공지).** 010을 적용한 DB를 010 파일이 없는 코드로 켜면 `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`로 멈춥니다(임시 DB에서 확인). 백엔드의 내장 DB(`%USERPROFILE%\WI-Sync`)는 한 PC의 모든 작업 폴더가 같이 쓰므로, 한 사람이 010이 든 코드로 한 번 켜면 그 PC의 010이 없는 다른 브랜치·작업 폴더는 모두 켜지지 않습니다. 그래서 010은 develop에 넣었고(2026-12-28 PR #61, 커밋 `c66f592`. QA에도 PR #67로 들어감) 모든 팀원이 develop을 받습니다. 이미 멈췄다면 010이 든 develop을 받아 켜면 됩니다.

서버를 켤 때 `이 서버의 코드가 데이터베이스와 맞지 않아 켜지 않았어요. … - 이 코드에 없는 번호: …`가 나오면(develop `d99bd7a`부터, 서버 창의 안내가 이 절을 가리킴) 먼저 서버 폴더의 코드를 최신으로 받습니다. 최신인데도 나오고 그 번호가 `010_drop_watches_and_embeddings.sql`이면 아래 "옛 010이 적용된 DB"입니다. 다른 번호면 그 번호가 든 코드를 누가 적용했는지 확인합니다(12장).

**옛 010이 적용된 DB.** 2026-12-28 DB 브랜치에 잠시 있던 옛 010(`010_drop_watches_and_embeddings.sql`, 커밋 `d31f5b7`)은 `video_watches`도 지웠습니다. 이 커밋은 새 010 커밋(`c66f592`)과 함께 PR #61로 develop에 들어가 develop의 커밋 기록에는 남아 있습니다. 하지만 병합 결과(`b2ddc38`)와 그 뒤의 develop에는 옛 010 파일이 없고 새 010만 있습니다. 그 커밋으로 서버를 켠 DB가 있으면 지금 코드(새 010)나 develop으로 켤 때 `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`로 멈춥니다(임시 DB에서 확인). 운영 DB처럼 소유자 접속 주소(`WISYNC_MIGRATION_DATABASE_URL`)를 비워 두면 마이그레이션을 보지 않으므로 대신 `데이터베이스에 서버가 쓸 표나 권한이 없어요.` … `- wisync.video_watches의 watched_at 칼럼이 없어요. (008)`로 멈춥니다(임시 DB에서 확인). `d31f5b7`의 백엔드로 켠 DB는 그 아래에 `- wisync_server.video_views의 watched_at에 예전 값이 남아 있어요. (tables.sql)`도 함께 나옵니다(2026-12-28 012 작업 때 임시 DB에서 확인). 이 문구가 나오면 아래 1번으로 확인합니다. DB 담당이 시험한 임시 DB는 모두 지웠고, 팀원 DB에 적용됐는지는 **확인 필요**입니다. 확인과 복구(스키마 소유자, 백업 뒤):

1. `SELECT name, sha256 FROM wisync.schema_migrations WHERE name LIKE '010%';` → 이름이 `010_drop_watches_and_embeddings.sql`(체크섬 `sha256`이 `518430cdb30bfda340b4ed51c5a82734b0705c82db77257122c595be87a5a2b4`)이면 해당합니다. 지금 010은 `010_drop_step_embeddings.sql`(`dfff28a006d5768db528f3429a2f216f17c9e83b910ee265cd4e40fdf8689043`)이고, 이때는 복구할 것이 없습니다. 아무 줄도 안 나오면 010을 아직 적용하지 않은 DB입니다. **운영 DB라면 1번 전에** 3.7절 1·2번(서버 멈춤, 11장 백업)을 먼저 합니다.
2. 옛 010의 되돌리기 파일로 두 표를 다시 만들고 옛 기록을 지웁니다(파일은 git 기록에 있음). 저장소 최상위 폴더의 PowerShell에서 실행합니다.

   ```powershell
   cmd /c "git show d31f5b7:database/rollback/postgresql_010_down.sql > %TEMP%\old_010_down.sql"
   $env:PGCLIENTENCODING = 'UTF8'
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f $env:TEMP\old_010_down.sql
   ```

   - 첫 줄은 git이 내보낸 글자를 **그대로**(UTF-8, BOM 없음) 파일에 씁니다. `cmd /c`(Windows 기본 명령 창)의 `>`는 바이트를 바꾸지 않기 때문입니다. 예상 결과: 아무것도 나오지 않음. 파일 크기 4,292바이트(`(Get-Item $env:TEMP\old_010_down.sql).Length`). 임시 폴더 경로에 띄어쓰기가 있으면(사용자 이름에 띄어쓰기) `%TEMP%`와 `$env:TEMP` 대신 띄어쓰기 없는 폴더(예: 미리 만든 `C:\wi_tmp`)를 두 줄 모두에 씁니다.
   - PowerShell에서 `git show … > 파일`을 바로 쓰지 마세요. Windows PowerShell 5.1(Windows에 기본으로 든 PowerShell)의 `>`는 **UTF-16**(한 글자를 2바이트로 쓰는 방식, 파일 앞에 `FF FE`)으로 바꿔 저장하고, psql은 이 파일을 읽지 못해 `ERROR:  invalid byte sequence for encoding "UTF8": 0xff`로 멈춥니다(아무것도 바뀌지 않음, 임시 DB에서 확인). PowerShell 7에서는 같은 명령이 그대로 저장되지만, 두 판 모두에서 같게 동작하도록 `cmd /c`를 씁니다.
   - 둘째 줄은 psql에 "파일이 UTF-8"이라고 알립니다. 이 파일에는 한글 오류 문구가 있어, Windows의 글자 설정이 한국어(코드 페이지 949)인 PC에서는 이 줄이 없으면 `ERROR:  character with byte sequence 0xec 0x9d in encoding "UHC" has no equivalent in encoding "UTF8"`로 멈춥니다(임시 DB에서 `PGCLIENTENCODING=UHC`로 흉내 내 확인). 이 설정은 이 PowerShell 창을 닫으면 사라집니다.

   예상 결과: `BEGIN`, `pg_advisory_xact_lock` 표(빈 값, `(1개 행)`), `DO`, `CREATE TABLE`, `CREATE INDEX`, `CREATE TABLE`, `DO`, `DELETE 1`, `COMMIT`. 다시 만든 `video_watches`는 비어 있습니다(옛 010 때 비어 있었음).
3. 새 010을 적용합니다. 앱 서버 환경에 스키마 소유자 접속 주소(`WISYNC_MIGRATION_DATABASE_URL`, 2.3절)가 **있는지 없는지**에 따라 방법이 다릅니다. 서버는 이 값이 있을 때만 켤 때 마이그레이션을 적용합니다(`back-end/store.py` 54~55줄, 다른 팀원 담당).

   - **3-가. 값이 있는 개발·시험 PC**(내장 DB 포함): 지금 코드로 서버를 켭니다. 새 010과 그 뒤 번호(지금은 011~013), 권한 파일, `tables.sql`이 자동으로 적용되고 `store.prepare`가 통과합니다(임시 DB에서 확인). 그 뒤 4번으로 확인합니다.
   - **3-나. 값을 비워 둔 운영 DB**(2.3절 결정): 서버를 그냥 켜면 **새 010(과 011~013)이 적용되지 않습니다.** 서버가 켤 때 하는 점검(`check_db.not_ready`)은 표와 권한만 보고 마이그레이션 기록은 보지 않기 때문입니다. develop의 `tables.sql`을 이미 실행한 DB는 서버가 켜지기는 하고(4차 검토 때 `a567e57`로 임시 DB에서 확인: 서버 점검 통과, 기록은 `009_step_embeddings.sql`까지, `wisync.step_embeddings` 남음), `d31f5b7`의 백엔드로 켠 DB는 `- wisync_server.video_views의 watched_at에 예전 값이 남아 있어요. (tables.sql)`로 멈춥니다(임시 DB에서 확인). 어느 쪽이든 서버를 켜기 전에 3.7절 3~6번을 차례로 합니다(서버 멈춤과 백업은 1번 전에 이미 했음).
     1. `migrate`(3.1의 3번, 스키마 소유자): 예상 결과 `처리 완료`.
     2. 권한 파일 세 개(3.1의 4번): 각각 `BEGIN`, `GRANT`·`REVOKE` 여러 줄, `COMMIT`.
     3. `back-end/tables.sql`(3.7절 5번, 스키마 소유자, 백엔드 담당 파일). `NOTICE: … already exists, skipping` 줄은 이미 있는 것을 건너뛴다는 안내라 괜찮습니다. `ERROR`가 없으면 됩니다.
     4. `python back-end/check_db.py after`(스키마 소유자 접속, 읽기만 함): 예상 결과 `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.` `migrate`를 빠뜨렸으면 적용하지 않은 번호마다 `- 010_drop_step_embeddings.sql을 적용하지 않았어요.`, `- 011_video_scene_caution.sql을 적용하지 않았어요.`, `- 012_login_id_lock.sql을 적용하지 않았어요.`가 나오고 1로 끝납니다. 012는 함수 본문만 바꾸므로 서버 점검(`not_ready`)으로는 빠진 것을 알 수 없고 이 검사와 4번 확인으로만 압니다.
     5. 4번 확인 뒤 서버를 켭니다.
4. 확인(스키마 소유자): 아래 두 줄을 실행합니다.

   ```sql
   SELECT name FROM wisync.schema_migrations WHERE name LIKE '010%';
   SELECT to_regclass('wisync.video_watches') AS watches, to_regclass('wisync.step_embeddings') AS embeddings;
   ```

   예상 결과: 첫 줄은 `010_drop_step_embeddings.sql` 한 줄, 둘째 줄은 `watches`가 `wisync.video_watches`, `embeddings`가 빈 값(NULL)입니다. 011·012도 적용됐는지는 3.8절, 013은 3.9절의 확인 SQL로 봅니다.

   2026-12-28(4차 검토 뒤) 임시 PostgreSQL 19(저장소 밖, trust)에서 `d31f5b7`의 `migrate`로 옛 010 DB를 만들고 1~4번을 그대로 실행했습니다: 1번 `010_drop_watches_and_embeddings.sql|518430cd…a5a2b4`, 2번 `size=4292` … `DELETE 1`, `COMMIT`, 3-나에서 서버만 켜면 `not_ready` 통과·기록은 `009_step_embeddings.sql`까지, `check_db.py after`(migrate 전) `- 010_drop_step_embeddings.sql을 적용하지 않았어요.`(rc 1) → `migrate` `처리 완료` → 권한 파일 세 개 `BEGIN`…`COMMIT` → `tables.sql` rc 0 → `check_db.py after` `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.`(rc 0) → 4번 예상 결과와 같음 → 서버 켜기 통과.

   2026-12-28(012 작업 때, 011·012가 든 지금 코드) 같은 방법으로 다시 확인했습니다. 임시 PostgreSQL 19(저장소 밖, trust)에 `d31f5b7`의 백엔드(`store.prepare`, 소유자 주소 있음)로 옛 010 DB 두 개를 만들었습니다(1번 결과 `010_drop_watches_and_embeddings.sql|518430cd…a5a2b4`). 지금 코드로 켜면 소유자 주소가 있을 때 `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`, 없을 때 `… video_watches의 watched_at 칼럼이 없어요. (008)`와 `… video_views의 watched_at에 예전 값이 남아 있어요. (tables.sql)`. 2번(PowerShell 7, `cmd /c`)은 두 DB 모두 `size=4292`, 앞 바이트 `45,45,32`, `BEGIN` … `DELETE 1`, `COMMIT`(rc 0). **3-가**: 소유자 주소를 넣고 켜기 두 번 `not_ready` `[]` → 기록 `009`, `010_drop_step_embeddings.sql`, `011_video_scene_caution.sql`, `012_login_id_lock.sql`, 두 함수에 012 잠금, `check_db.py after` 통과. **3-나**(가짜 사원 `00123`과 관리자 ID `fakeadmin`을 넣은 DB): 그냥 켜면 `video_views` 줄로 멈춤(rc 1), `check_db.py after` `문제가 4개 있어요.`(010·011·012 미적용과 `video_views` 줄, rc 1) → `migrate` `처리 완료` → 권한 파일 세 개 rc 0 → `tables.sql` rc 0 → `check_db.py after` `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.`(rc 0) → 소유자 주소 없이 켜기 통과 → 4번 예상 결과와 같고, 3.8절 확인 SQL도 `011_video_scene_caution.sql`, `012_login_id_lock.sql`, `caution | text | NO | ''::text`, 잠금 함수 2개. 넣어 둔 사원·관리자 ID는 그대로였습니다. 012·011이 끼어도 1~4번 순서는 바뀌지 않습니다.

### 3.7 공유·운영 DB에 반영하는 순서 (한 번에 한 버전)

여러 사람이 같이 쓰는 DB(운영 DB, 공유 개발 DB)는 아래 순서로, **한 가지 버전의 코드**로만 반영합니다. 마이그레이션은 한 트랜잭션이라 실패하면 모두 취소되지만(`postgres.py`의 `migrate`), 백엔드의 `store.prepare`(`back-end/store.py:60-84`, `migrate`·커밋·권한 파일·`tables.sql`은 77~84줄, origin/develop `d9b6029`, 다른 팀원 담당)는 `migrate`를 먼저 커밋한 뒤 권한 파일과 `tables.sql`을 하나씩 실행하므로, 뒤 단계가 실패하면 **앞 단계만 반영된 채로** 남을 수 있습니다.

1. **쓰기 중지**: 서버(앱)와 예약 작업을 멈춥니다. 다른 사람이 같은 DB로 서버를 켜지 않게 알립니다.
2. **백업**: 11.1절대로 DB 전체(`wisync`·`wisync_server` 두 스키마와 `schema_migrations`), 역할 정보, 콘텐츠 파일 폴더를 함께 백업합니다.
3. **migrate**: 먼저 `python back-end/check_db.py before`(스키마 소유자 접속, 읽기만 함)로 예전 값이 007 규칙에 맞는지 봅니다. 예상 결과: `예전 값이 모두 새 규칙에 맞아요. 반영해도 돼요.` 그다음 반영할 버전 하나의 코드에서 3.1의 3번을 실행합니다. 예상 결과: `처리 완료`.
4. **grants**: 3.1의 4번(권한 파일 세 개)을 `exchange.sql` → `app.sql` → `directory_004.sql` 순서로 실행합니다. **3번(`migrate`)과는 따로 커밋되고, 세 파일도 파일마다 따로 `BEGIN` … `COMMIT`입니다.** 그래서 한 파일이 실패하면 3번과 앞 파일은 반영된 채 남고 실패한 파일만 취소됩니다. 이때는 `migrate`를 되돌리지 말고, 오류 문구(12장)를 보고 원인(접속 계정, 역할 이름 등)을 고친 뒤 **실패한 파일부터** 다시 실행합니다. 세 파일은 다시 실행해도 같은 결과입니다(3.3절 시험). 끝까지 성공하기 전에는 서버를 켜지 않습니다. **`app.sql`은 새 번호가 없어도 2026-12-31 이후 한 번은 다시 실행합니다.** 이때 앱 역할이 적용 기록의 이름(`schema_migrations.name`)을 읽는 권한을 받아야 7번의 켤 때 점검이 작동합니다(3.1의 4번).
5. **tables.sql**: 스키마 소유자로 `back-end/tables.sql`을 한 묶음으로 실행합니다(`psql -1 -v ON_ERROR_STOP=1 -f back-end/tables.sql`, 백엔드 담당 파일). `-1`이라 실패하면 이 파일 전체가 취소되므로, 원인을 고친 뒤 이 파일만 다시 실행합니다.
6. **기동 검사**: `python back-end/check_db.py after`(스키마 소유자 접속, 읽기만 함) → 예상 결과 `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.` **이 결과가 나온 뒤에만 서버를 켭니다.** `문제가 N개 있어요.`가 나오면 그 줄이 가리키는 단계(3~5번)를 다시 하고 6번을 다시 실행합니다. develop `d99bd7a`부터는 `- <번호 파일>을 이 코드가 몰라요. 최신 코드를 받아 주세요.`(이 코드보다 새 번호가 적용된 DB)와 직원 관리 권한(2.2의 5번 마지막 줄)도 알립니다. develop `3d318ab`부터 직원 관리 권한은 앱 역할로 접속하는 로그인(슈퍼유저 제외)을 **모두** 보아, 없는 로그인이 하나라도 있으면 `- 앱 서버 계정 <로그인>에 직원 관리 권한(wisync_directory_operator)이 없어요. …`로 그 이름을 알리고 멈춥니다(9.6절, 12장). 쓰지 않는 예전 앱 로그인이 앱 역할에 남아 있어도 이렇게 멈추므로, 그 로그인에 2.2의 5번 마지막 줄을 주거나 DBA가 앱 역할에서 뺍니다. `check_db`가 보는 범위는 9.6절을 보세요(전부를 보지는 않음).
7. **모든 앱 서버의 코드 확인**: 앱 서버가 여러 대이거나 예전 폴더가 남아 있으면, **켜는 모든 앱 서버가 3번에 쓴 것과 같은 버전의 코드**인지 확인합니다(각 서버의 저장소 폴더에서 `git log --oneline -1`, 또는 `database/migrations/postgresql`에 마지막 번호 파일이 있는지). develop `d99bd7a`부터 백엔드는 운영 방식(소유자 접속 주소를 비워 둠)에서도 켤 때 적용 기록의 이름을 읽어 견주고, 코드가 모르는 번호가 있으면 `이 서버의 코드가 데이터베이스와 맞지 않아 켜지 않았어요. … - 이 코드에 없는 번호: …`로, 적용하지 않은 번호가 있으면 `- <번호 파일>을 적용하지 않았어요.`로 켜지지 않습니다(`back-end/store.py:40-46`, `:94-109`, origin/develop `d9b6029`, 2026-12-31 임시 PostgreSQL 19에서 확인, 3.3절 `check_postgres_app_manuals` 9단계). 다만 **이 확인은 계속 필요합니다.** 이유: ① `d99bd7a` 전 코드는 견주지 않으므로 새 번호를 모르는 예전 코드도 켜집니다(3.9절 013의 예). ② 4번에서 `app.sql`을 다시 실행하지 않은 DB는 앱 계정이 적용 기록을 읽지 못해 서버 창에 `적용한 번호의 기록(wisync.schema_migrations)을 읽을 권한이 없어, … 확인하지 못했어요.`만 남기고 **예전처럼 켜집니다**(임시 DB에서 확인). ③ 6번의 `after`는 앱 역할에 든 로그인만 봅니다. 서버의 `DATABASE_URL`에 적은 로그인이 앱 역할에 들어 있는지는 각 서버가 켤 때 봅니다(6번). 코드를 바꾸는 순서: 1번에서 모든 서버를 멈추고, 3~6번을 마친 뒤 모든 서버의 코드를 새 버전으로 바꾸고 나서 켭니다. 새 코드는 적용하지 않은 번호가 있으면, 예전 코드(`d99bd7a` 이후)는 모르는 번호가 있으면 켜지지 않으므로 순서가 섞이면 한쪽이 멈춥니다(바꾼 것은 없으므로 맞춘 뒤 다시 켜면 됨).

규칙: **이미 적용한 마이그레이션 파일은 한 글자도 고치지 않습니다.** `migrate`는 적용한 파일의 SHA-256을 기록해 두고, 파일이 바뀌거나 없어지면 멈춥니다(`postgres.py:41-61`). 고칠 것이 있으면 새 번호(013부터)를 씁니다. 중간에 실패하면 고치지 말고 오류 문구를 12장에서 찾고, 필요하면 2번 백업으로 되돌립니다(백업 뒤 변경은 사라짐, 11.2절).

### 3.8 011·012 적용: 모두 같은 날 develop 받기 (팀원 공지)

011(`011_video_scene_caution.sql`)은 칼럼 하나만 더하고 사전 검사가 없어 적용 중에 멈추는 경우는 없습니다. 012(`012_login_id_lock.sql`)는 함수 본문 두 개만 바꾸고, 이미 겹친 로그인 값이 있을 때만 멈춥니다(아래). 주의할 것은 **코드 버전이 섞이는 것**입니다.

- 011이나 012를 적용한 DB를 그 파일이 없는 코드로 켜면 `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`로 멈춥니다(임시 DB에서 확인, 3.6절의 010과 같은 일). 소유자 접속 주소가 있는 DB(내장 서버, 개발·시험 DB)에서만 그렇고, 회사 운영 방식에서는 `d99bd7a` 전 코드면 예전 코드도 켜집니다(3.9절). `d99bd7a` 이후 코드는 `grants/app.sql`을 다시 실행한 DB에서 `이 코드에 없는 번호`로 켜지지 않습니다(3.7절 7번).
- 백엔드의 내장 DB(`%USERPROFILE%\WI-Sync`)는 한 PC의 모든 작업 폴더가 같이 쓰므로, 한 사람이 새 번호가 든 코드로 한 번 켜면 그 PC의 그 번호가 없는 다른 브랜치·작업 폴더는 모두 켜지지 않습니다.
- 그래서 새 번호는 develop에 넣고 **모든 팀원이 같은 날 develop을 받습니다.** 011은 2026-12-28 PR #74(`096cb79`)로 develop에 들어갔습니다. 012는 2026-12-29 PR #78(`f0d9420`)로 develop에 들어갔습니다. QA 브랜치에도 2026-12-29 develop 병합(`a2216d3`)으로 011·012가 들어갔습니다(`git ls-tree origin/QA -- database/migrations/postgresql`로 확인. 그 전 QA `cbd3d2d`에는 없어서, develop으로 011·012를 적용한 DB를 그 QA 코드로 켜면 위 오류로 멈췄음). 다음에 새 번호가 생기면 QA에 develop이 병합되기 전까지 같은 일이 생기므로, develop → QA 병합 시점은 담당자가 정합니다.

팀원에게 보낼 공지(예, 012가 develop에 들어간 날):

```text
[DB] 마이그레이션 012(사원 번호·관리자 ID 동시 등록 막기)가 develop에 들어갔습니다.
오늘 모두 develop을 받아 주세요. 012가 든 코드로 한 번 켠 내장 DB는 012가 없는 브랜치로 켜면
"적용된 마이그레이션 파일이 변경되었거나 누락되었습니다."로 멈춥니다. 그때는 develop을 받아 다시 켜면 됩니다.
```

적용 순서:

1. **개발·시험 DB**(소유자 접속 주소 `WISYNC_MIGRATION_DATABASE_URL`이 있음): develop을 받아 서버를 켜면 `store.prepare`가 아직 적용하지 않은 번호(011·012)를 자동으로 적용합니다. origin/develop(`096cb79`) 백엔드 사본으로 010 상태 DB와 011 상태 DB를 켜 012까지 올라가고 켤 때 점검이 통과하는 것을 확인했습니다(3.3절 `check_postgres_011`, `check_postgres_012`).
2. **운영 DB**(소유자 접속 주소를 비워 둠): 서버를 켜도 011·012가 적용되지 않습니다. 3.7절 1~6번 순서로 반영합니다. `check_db.py after`에서 `- 011_video_scene_caution.sql을 적용하지 않았어요.`나 `- 012_login_id_lock.sql을 적용하지 않았어요.`가 나오면 `migrate`를 빠뜨린 것입니다(3.6절 010 때와 같은 검사, `check_db.py` 코드와 임시 DB로 확인). **012는 표를 바꾸지 않으므로 빠뜨려도 서버는 켜지고 동시 등록 빈틈만 남습니다.** 꼭 이 검사나 3번 확인으로 봅니다. 권한 파일은 바뀌지 않았지만 3.7절대로 함께 실행해도 됩니다.
3. 확인(스키마 소유자):

   ```sql
   SELECT name FROM wisync.schema_migrations WHERE name LIKE '011%' OR name LIKE '012%' ORDER BY name;
   SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns
   WHERE table_schema = 'wisync' AND table_name = 'video_scenes' AND column_name = 'caution';
   SELECT count(*) FROM pg_proc WHERE pronamespace = 'wisync'::regnamespace
   AND proname IN ('user_accounts_guard', 'employees_admin_id_guard')
   AND prosrc LIKE '%pg_advisory_xact_lock(824178411%';
   ```

   예상 결과: 첫 줄은 `011_video_scene_caution.sql`, `012_login_id_lock.sql` 두 줄, 둘째 줄은 `caution | text | NO | ''::text` 한 줄, 셋째 줄은 `2`입니다(임시 DB에서 확인).

**012가 이미 겹친 값 때문에 멈출 때.** 012 전에 동시 등록으로 같은 로그인 값의 사원 번호와 관리자 ID가 이미 들어간 DB면, 012는 두 표를 잠그고 확인한 뒤 **아무것도 바꾸지 않고**(같이 적용하던 다른 번호도 취소) 아래 오류로 멈춥니다(임시 DB에서 확인). 백엔드를 켤 때 이 오류가 나면 서버가 켜지지 않습니다. 동시에 등록해야만 생기므로 보통은 없습니다.

```text
사원 번호와 같은 관리자 ID가 있어 아무것도 바꾸지 않았습니다: admin7. 백업(매뉴얼 11장)하고 한쪽을 정리한 뒤 다시 적용하세요(매뉴얼 3.8절).
```

1. 겹친 값을 봅니다(스키마 소유자, 읽기만 함):

   ```sql
   SELECT e.employee_number, a.admin_login_id, a.account_id AS admin_account
   FROM wisync.user_accounts a JOIN wisync.employees e ON lower(e.employee_number) = a.admin_login_id;
   ```

   예상 결과(가짜 예): `Admin7 | admin7 | 3` 한 줄. 이 값으로 로그인하면 계정 두 개가 찾혀 어느 쪽인지 정할 수 없습니다.
2. 11장대로 백업하고, 어느 쪽을 바꿀지 **별도 승인**을 받습니다. 보통은 관리자 ID 쪽을 새로 만들어 바꿉니다(10장, 다른 이름으로 `create-admin` 뒤 예전 관리자 ID는 `disable`로 정지하거나 승인 뒤 정리). 사원 번호는 인사 원본 값이라 함부로 바꾸지 않습니다.
3. 정리한 뒤 `migrate`(3.1의 3번)를 다시 하거나 서버를 다시 켭니다. 예상 결과: `처리 완료`. 정지만 하고 행을 남기면 값이 그대로 겹치므로 012는 다시 멈춥니다. 행을 지우거나 관리자 ID 값을 바꿔야 합니다(`admin_login_id`를 바꾸는 `UPDATE`도 같은 트리거 검사를 받음).

**012를 쓰는 코드가 알아야 할 점**(백엔드·CLI, 다른 팀원 담당 부분은 확인 필요):

- 오류 문구와 SQLSTATE는 004와 같아 새로 잡을 오류가 없습니다. 바뀌는 것은 **동시에 들어온 뒤쪽이 앞 트랜잭션이 끝날 때까지 기다린다**는 것뿐입니다. 같은 로그인 값을 넣은 트랜잭션을 오래 열어 두면(예: 큰 CSV 등록) 같은 값을 넣는 다른 쪽이 그만큼 기다립니다.
- 사원·관리자 ID를 넣거나 사원 번호를 고치는 트랜잭션은 기본 격리 수준(READ COMMITTED, 문장마다 새로 커밋된 값을 봄)으로 둡니다. REPEATABLE READ 이상에서는 기다린 뒤에도 앞에서 커밋한 값을 보지 못해 빈틈이 남습니다. 지금 코드(`back-end/`, `database/db/directory/`)의 쓰기는 모두 기본값입니다(`git grep`으로 확인, 읽기 전용 내보내기 두 곳만 REPEATABLE READ).
- 여러 사원을 한 트랜잭션에서 넣는 등록 두 개가 동시에 돌면 드물게 교착(서로 기다림, SQLSTATE 40P01 `deadlock detected`)으로 한쪽이 취소될 수 있습니다. 012 전에도 같은 사원 번호의 UQ 대기로 생길 수 있던 일이고, 취소된 쪽을 다시 실행하면 됩니다(시험하지 않음, 확인 필요).

### 3.9 013 적용: 그림 목록 표 (팀원 공지)

013(`013_manual_pictures.sql`)은 새 표 하나만 만들고 사전 검사가 없어 적용 중에 멈추는 경우는 없습니다.

**2026-12-31 `30fb20b`(develop PR #133, `6d94267`)부터 백엔드가 이 표를 씁니다. 그래서 지금 백엔드는 013과 `grants/app.sql`의 권한이 없는 DB에서는 켜지지 않습니다.** 켤 때 점검(`back-end/check_db.py:35` `NEEDED`, `:50` `USES`)이 이 표를 보기 때문입니다(9.6절). 2026-12-31 임시 PostgreSQL 19(`6d94267` 사본, 저장소 밖)에서 확인한 결과:

| DB 상태 | 소유자 접속 주소(`WISYNC_MIGRATION_DATABASE_URL`) | 서버를 켜면 |
| --- | --- | --- |
| 012까지(013 없음) | 있음(개발·시험 DB, 내장 서버) | `store.prepare`가 013과 `grants/app.sql`을 스스로 적용하고 켜짐(켤 때 점검 `[]`) |
| 012까지(013 없음) | 없음(회사·운영 PostgreSQL) | 켜지지 않음: `데이터베이스에 서버가 쓸 표나 권한이 없어요. …` 다음 줄 `- wisync.manual_pictures의 label 칼럼이 없어요. (013)` |
| 013은 있고 앱 역할 권한 없음(`grants/app.sql` 빠뜨림) | 없음 | 켜지지 않음: `- wisync.manual_pictures 표를 쓸 권한이 없어요. (SELECT, INSERT)` |
| 013은 있고 앱 역할 권한 없음 | 있음 | 켤 때 `grants/app.sql`을 다시 실행하므로 켜짐 |

`check_db.py after`도 같은 DB에서 각각 `- 013_manual_pictures.sql을 적용하지 않았어요.`와 `- wisync.manual_pictures의 label 칼럼이 없어요. (013)`(결과 코드 1), `- wisync.manual_pictures 표를 쓸 권한이 없어요. (SELECT, INSERT)`(결과 코드 1)를 보였습니다. 그래서 **운영 DB는 013과 `grants/app.sql`을 먼저 반영한 뒤 `6d94267` 이후 백엔드를 켜야 합니다**(아래 적용 순서 2번).

013만 develop에 들어갔던 때(백엔드 `7b83699`는 이 표를 쓰지 않음)에는 013이 먼저 들어가도 서버가 그대로 켜졌습니다. `7b83699` 백엔드 사본(저장소 밖)으로 012 상태 DB를 켜면 `store.prepare`가 013을 적용하고(두 번 켜도 같음) 켤 때 점검과 `check_db.py after`가 통과하는 것을 임시 PostgreSQL 19에서 확인했습니다(3.3절 `check_postgres_013`). 백엔드는 `database/`의 마이그레이션과 권한 파일을 그대로 읽으며 따로 사본을 두지 않습니다(`back-end/store.py:32`의 `GRANTS`, `check_db.py`의 `MIGRATIONS`).

주의할 것은 011·012 때와 같은 **코드 버전 섞임**입니다(3.8절).

- **소유자 접속 주소(`WISYNC_MIGRATION_DATABASE_URL`)가 있는 DB(한 PC 내장 서버, 개발·시험 DB)에서는** 013을 적용한 DB를 013 파일이 없는 코드로 켜면 `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`로 멈춥니다(임시 DB에서 확인). 켤 때 `migrate`가 적용 기록과 파일을 견주기 때문입니다.
- **회사 운영 방식(소유자 접속 주소를 비워 둠)에서 `d99bd7a` 전 코드는 멈추지 않고 켜집니다.** 이때 백엔드는 `migrate`를 실행하지 않고 켤 때 점검(`check_db.not_ready`)도 칼럼·권한만 보므로, 013을 모르는 예전 코드(`30fb20b` 전, 예: `c1aa9a0`)도 013 DB로 켜지고 예전 `check_db.py after`도 통과합니다. 그 코드로 내용 확인을 **한 번 저장하면 매뉴얼 단계의 그림 번호가 모두 사라지고, 확인 기록에도 '그림 번호' 줄이 남지 않습니다**(2026-12-31 임시 PostgreSQL 19에서 확인: 저장 전 `[9]`, `[11]` → 저장 뒤 칸 없음). 그래서 운영 DB는 3.7절 7번대로 **켜는 모든 앱 서버가 새 코드인지** 확인합니다. 2026-12-31 develop `d99bd7a`부터 백엔드가 켤 때 적용 기록과 코드를 견주어 막지만, 앱 계정이 적용 기록을 읽을 권한(`grants/app.sql`, 2026-12-31 더함)을 받은 DB에서만 작동하고, 그 전 코드에는 이 검사가 없으므로 3.7절 7번 확인은 그대로 합니다.
- 그래서 013도 develop에 넣고 **모든 팀원이 같은 날 develop을 받습니다.** QA 등 다른 브랜치에 develop이 병합되기 전까지는 같은 일이 생길 수 있습니다.

팀원에게 보낼 공지(예, 013이 develop에 들어간 날):

```text
[DB] 마이그레이션 013(매뉴얼 그림 목록 표 wisync.manual_pictures)이 develop에 들어갔습니다.
지금 서버 코드는 이 표를 쓰지 않아 바뀌는 동작은 없습니다. 오늘 모두 develop을 받아 주세요.
013이 든 코드로 한 번 켠 내장 DB는 013이 없는 브랜치로 켜면
"적용된 마이그레이션 파일이 변경되었거나 누락되었습니다."로 멈춥니다. 그때는 develop을 받아 다시 켜면 됩니다.
```

백엔드가 이 표를 쓰기 시작한 뒤의 공지(예, `30fb20b`가 develop에 들어간 날. 위 공지의 "바뀌는 동작은 없습니다"는 이때부터 맞지 않음):

```text
[DB] 서버가 매뉴얼 그림 목록 표(wisync.manual_pictures, 013)를 쓰기 시작했습니다(develop 6d94267).
내장 서버와 개발 DB는 develop을 받아 켜면 013과 권한이 저절로 들어갑니다.
회사·운영 PostgreSQL은 013과 grants/app.sql을 먼저 반영해야 서버가 켜집니다.
빠뜨리면 "wisync.manual_pictures의 label 칼럼이 없어요. (013)" 또는
"wisync.manual_pictures 표를 쓸 권한이 없어요. (SELECT, INSERT)"를 보이고 켜지지 않습니다.
회사·운영 PostgreSQL에서는 예전 코드도 013 DB로 켜지는데, 그 코드로 내용 확인을 저장하면
그림 번호가 기록 없이 사라집니다. 반영한 날 모든 앱 서버를 새 코드로 바꿔 주세요.
```

적용 순서:

1. **개발·시험 DB**(소유자 접속 주소 `WISYNC_MIGRATION_DATABASE_URL`이 있음): develop을 받아 서버를 켜면 `store.prepare`가 013을 적용하고 `grants/app.sql`로 권한을 줍니다.
   - **2026-12-31 develop `d99bd7a`부터는 내장 서버가 새 번호를 적용하기 전에 스스로 백업합니다**(origin/develop `d9b6029` `back-end/store.py:49-57` `save_first`, `:72-76`). develop `3d318ab`부터는 `back-end/tables.sql`이 바뀌었을 때와 그 해시 기록(`<자료 폴더>\tables-applied.txt`, 11.3절)이 없을 때도 같은 백업을 합니다. 그래서 `3d318ab` 이후 코드로 **처음 켜는 쓰던 내장 서버는 새 번호가 없어도 한 번 백업**합니다. 적용할 번호가 있고 계정이 하나라도 있으면 서버 창에 `데이터베이스를 새 판으로 바꾸기 전에 백업하고 있어요. …`가 나오고 11.3절 가의 자동 백업과 같은 백업을 만든 뒤 적용합니다. 백업하지 못하면(예: 백업 폴더 디스크가 빠짐) `… 백업하지 못했어요. 그래서 바꾸지 않고 멈췄어요. …`로 **적용하지 않고** 멈춥니다(12장). 계정이 하나도 없는 처음 설치는 백업 없이 적용합니다. 회사의 PostgreSQL(소유자 주소를 직접 넣은 개발·공유 DB 포함)은 백업하지 않습니다. 2026-12-31 임시 PostgreSQL 19(`6fab2d3` 사본, 내장 방식처럼 `local_db.running`을 켜고 PostgreSQL 19의 `pg_dump`를 씀)에서 확인: 012 DB(가짜 계정 1개) → 백업 폴더 하나(`wisync.dump`, `info.json`, `files`)가 생긴 뒤 적용 기록 13줄, 백업 폴더 자리에 파일이 있어 백업 실패 → 적용 기록 12줄 그대로·`manual_pictures` 없음, 계정 없는 012 DB와 빈 DB → 백업 없이 13줄, 그 백업을 새 DB에 `pg_restore`로 되살려 켜기 → 다시 백업한 뒤 13줄. 아래 두 방법은 `d99bd7a` 전 코드로 켤 때만 필요합니다.
   - (`d99bd7a` 전 코드) **한 PC 내장 서버를 실제 업무에 쓰고 있다면, develop을 받기 전에 먼저 백업합니다.** 서버는 켜자마자(`back-end/main.py:19` `local_db.start()` 뒤 `store` 준비) 새 번호를 적용하고, 자동 백업은 그 뒤(`main.py:166` `backup.start()`)에 돌기 때문에 **적용 직전의 백업이 저절로 생기지 않습니다**(2026-12-31 임시 PostgreSQL 19에서 013이 켜자마자 적용되는 것을 확인. 순서는 코드 읽기). 둘 중 하나를 합니다.
     1. (확실한 방법) 서버 창에서 Ctrl+C로 서버를 끄고, 11.3절의 나(자료 폴더 통째 복사) 1~3번을 합니다. 예상 결과: `pg_ctl: 가동 중인 서버가 없음`, `robocopy 결과 코드` 0~7.
     2. (간단한 방법) 관리자 화면의 서버 상태에서 "자동 백업" 칸의 마지막 백업 시각을 봅니다(11.3절의 가). 이 백업으로 되돌리면 **그 시각 뒤에 바뀐 자료는 사라지므로**, 마지막 백업 뒤에 아무도 자료를 바꾸지 않았을 때만 이것으로 대신합니다. 서버를 켠 채 바로 백업을 만드는 버튼은 없습니다.
   - 그다음 서버가 꺼진 상태에서 develop을 받고 서버를 켭니다(2번 방법을 골랐다면 먼저 서버 창에서 Ctrl+C로 끕니다).
2. **운영 DB**(소유자 접속 주소를 비워 둠): 서버를 켜도 013이 적용되지 않습니다. 3.7절 1~7번 순서로 반영합니다(`migrate` 뒤 권한 파일 세 개. **013의 권한은 `grants/app.sql`에만 있으므로 이 파일을 빠뜨리면 앱이 표를 읽지 못합니다**). `check_db.py after`에서 `- 013_manual_pictures.sql을 적용하지 않았어요.`가 나오면 `migrate`를 빠뜨린 것입니다. `6d94267` 이후 백엔드는 켤 때 점검(`NEEDED`·`USES`)이 이 표를 보므로, 013이나 `grants/app.sql`을 빠뜨리면 위 표처럼 서버가 켜지지 않습니다. 그때는 빠뜨린 것을 반영하고 다시 켭니다(바뀐 것은 없음). 반대로 **`d99bd7a` 전 코드는 막히지 않고 켜지므로**(위 "코드 버전 섞임"), 3.7절 7번대로 모든 앱 서버의 코드를 확인한 뒤 켭니다.
3. 확인(스키마 소유자):

   ```sql
   SELECT name FROM wisync.schema_migrations WHERE name LIKE '013%';
   SELECT privilege_type FROM information_schema.role_table_grants
   WHERE table_schema = 'wisync' AND table_name = 'manual_pictures' AND grantee = 'wisync_app_runtime' ORDER BY 1;
   ```

   예상 결과: 첫 줄은 `013_manual_pictures.sql` 한 줄, 둘째 줄은 `INSERT`, `SELECT` 두 줄입니다(임시 DB에서 확인). `UPDATE`나 `DELETE`가 보이면 `grants/app.sql`을 다시 실행합니다(회수됨).

   2026-12-31 이후 `grants/app.sql`을 실행했는지(적용 기록 이름 읽기 권한, 3.7절 4번)도 봅니다.

   ```sql
   SELECT column_name, privilege_type FROM information_schema.column_privileges
   WHERE table_schema = 'wisync' AND table_name = 'schema_migrations' AND grantee = 'wisync_app_runtime';
   ```

   예상 결과: `name | SELECT` 한 줄(임시 DB에서 확인). 0줄이면 `grants/app.sql`을 다시 실행합니다. 이 권한이 없어도 서버는 켜지지만 코드와 DB의 번호를 견주지 못합니다.

013을 되돌려야 할 때는 3.2절 "013 되돌리기 주의"의 확인부터 합니다. 그림을 한 번이라도 넣었으면 되돌리기 파일 대신 013 적용 전 백업으로 복원합니다(2026-12-31 owner 결정).

## 4. 사원 디렉터리 CLI

**CLI**는 명령줄에서 쓰는 관리 도구입니다. 저장소 최상위 폴더에서 `python -m database.db.directory.cli <명령>`으로 실행합니다.

- 결과 코드는 성공 `0`, 실패 `2`입니다.
- 오류 문구는 표준 오류로 나옵니다.

| 명령 | 접속 변수 | 하는 일 |
| --- | --- | --- |
| `migrate` | `WISYNC_MIGRATION_DATABASE_URL` | 마이그레이션 적용 |
| `department <코드> <이름>` | `DATABASE_URL` | 부서 등록·이름 변경 |
| `import <CSV> [--employee-width N] [--approve 값]` | `DATABASE_URL` | 표준 사원 CSV 미리보기 → 승인 |
| `exchange <파일명> --version 1 --batch <ID> [--approve 값]` | `DATABASE_URL` | 기업별 사원 파일 반입 ([사원 디렉터리 문서](../EMPLOYEE_DIRECTORY.md)) |
| `create-admin <관리자 ID>` | `WISYNC_MIGRATION_DATABASE_URL` | 서버 관리자 ID 생성 (10장) |
| `reset-password <사원 번호 또는 관리자 ID>` | `DATABASE_URL` | 임시 비밀번호로 초기화 (8장) |
| `disable <사원 번호 또는 관리자 ID>` | `DATABASE_URL` | 이용 정지, 세션 끊기 |
| `enable <사원 번호 또는 관리자 ID>` | `DATABASE_URL` | 정지 해제. 퇴사자 계정은 해제할 수 없음(006) |
| `terminate <사원 번호>` | `DATABASE_URL` | 퇴사 처리 + 계정 이용 정지 |

004에서 바뀐 점:
- `issue`, `issue-admin`, `activate`, `grant` 명령을 없앴습니다(활성화 코드, 별도 아이디, 다중 역할을 쓰지 않음).
- 사원 CSV의 `login_id` 열과 기업 양식의 `LOGIN_ID`·`로그인ID` 열은 더 이상 받지 않습니다. 이 열이 있으면 머리글 오류가 납니다.
- `database/db/directory/sync_training.py`(PostgreSQL → SQLite 교육 계정 동기화)는 004 이후 실행할 수 없습니다. 삭제된 `account_roles`를 읽고, 이 저장소에 없는 `Back_end` 모듈을 불러옵니다. owner 결정(2026-12-28)으로 파일을 지웠습니다(옛 내용: `git show 0d352e7:database/db/directory/sync_training.py`).

005·006에서 바뀐 점:
- 퇴사한 사원의 계정에 `enable`을 실행하면 `퇴사한 사원의 계정은 다시 사용할 수 없습니다.`라는 오류와 함께 결과 코드 `2`로 끝나고, 계정은 정지 상태 그대로입니다. 재직 상태를 먼저 되돌린 뒤에만 정지 해제할 수 있습니다(아래 4.1절).
- DB 오류 중 트리거·제약이 정한 안내 문구(SQLSTATE `P0001`, `23505`, `23514`)는 SQLSTATE 줄 다음에 한 줄 더 표시합니다. 행 값이 담긴 상세 내용(DETAIL)은 표시하지 않습니다.

### 4.1 퇴사 처리와 퇴사 취소 (2026-12-24 owner 결정)

- 퇴사 처리: CLI `terminate <사원 번호>` 또는 직원 관리 화면의 "퇴사". 재직 상태를 `terminated`로 바꾸고 계정을 이용 정지(`disabled`)합니다. 행은 지우지 않습니다.
- `employees.employment_status`를 SQL로 직접 바꿔 퇴사 처리하지 마세요. 계정이 `active`로 남습니다. CLI `terminate`나 코드에서는 `accounts.terminate_employee`(`database/db/directory/accounts.py`)를 씁니다.
- 퇴사 취소(잘못 누른 퇴사, 재입사): 직원 관리 화면의 "퇴사 취소"로 **재직 상태만** `employed`로 되돌립니다. **계정은 정지 상태 그대로** 둡니다.
- 다시 쓰게 하려면 관리자가 따로 정지 해제합니다(화면의 "정지 해제" 또는 CLI `enable <사원 번호>`). 재직 상태가 `employed`가 아니면 006 트리거가 정지 해제를 막습니다.
- 퇴사 취소는 처리 기록(`account_admin_logs`)에 남지 않고, 이어서 하는 정지 해제가 `enable`로 남습니다(현재 백엔드 동작, `back-end/members.py`).

예시(가짜 사원 번호):

```powershell
.\.venv\Scripts\python.exe -m database.db.directory.cli enable 00012
```

예상 결과: 재직 상태를 되돌린 뒤라면 `처리 완료`. 아직 `terminated`이면 `퇴사한 사원의 계정은 다시 사용할 수 없습니다.`와 결과 코드 `2`.

### 4.2 잘못 등록한 미가입 사원 지우기 (2026-12-28 owner 결정)

**미가입 사원**은 명단에는 있지만 아직 가입(계정 만들기)을 하지 않은 사원입니다. 번호를 잘못 넣은 사원처럼 남길 기록이 없는 경우에만 행을 지웁니다. 그만둔 사원은 지우지 말고 퇴사 처리(4.1절)를 하세요.

- **권한**: `grants/directory_004.sql`이 명단 담당 역할 `wisync_directory_operator`에 `DELETE ON wisync.employees` 하나만 줍니다. 앱 역할 `wisync_app_runtime`과 다른 표(부서, 계정, 반입 기록 등)의 DELETE는 주지 않습니다. 이 파일은 백엔드가 켤 때(`store.prepare`) 다시 실행하므로, 소유자 접속 주소가 있는 서버는 다음에 켤 때 권한이 생깁니다. 소유자 접속 주소를 비워 둔 운영 DB는 3.1의 4번처럼 스키마 소유자가 이 파일을 한 번 실행합니다.
- **DB가 막는 것**(권한이 있어도): 가입한 사원은 `user_accounts`의 FK(**외래 키**, 다른 표의 행을 가리키는 칸, `ON DELETE RESTRICT`)가 SQLSTATE `23001`로 막습니다. 기업 파일(`exchange`)로 반입한 사원은 `exchange_identity`의 FK(`NO ACTION`)가 `23503`으로 막습니다. 이때 아무것도 지워지지 않습니다.
- **지금 화면의 상태**: 백엔드(`back-end/members.py`의 `remove_person`, 245~260줄, origin/develop `010fe42`, 2026-12-29 PR #83 `47aaa28`부터, 다른 팀원 담당)는 다른 명단 작업과 같은 `store.directory()`(앱 계정 + `SET LOCAL ROLE wisync_directory_operator`, `store.py:77-81`) 안에서 아래 2번과 같은 DELETE를 실행합니다. 스키마 소유자 접속은 쓰지 않으므로 소유자 접속 주소를 비워 둔 운영 서버에서도 화면의 "지우기"가 됩니다.
  - 이 DB에 2026-12-28 이후 `grants/directory_004.sql`을 실행하지 않아 운영자 역할에 `DELETE ON wisync.employees`가 없으면, 백엔드가 42501을 받아 503 `이 서버에서는 화면에서 지울 수 없어요. 그만둔 직원이면 "퇴사 처리"를, 번호나 이름이 틀렸다면 "고치기"를 눌러 주세요.`로 안내합니다(`members.py:252-253`). 해결은 스키마 소유자가 `grants/directory_004.sql`을 한 번 실행하는 것입니다(3.1의 4번).
  - 직원 목록을 보낼 때 같은 묶음 안에서 `has_table_privilege('wisync.employees', 'DELETE')`로 지울 수 있는지 보고 `can_remove` 값으로 보냅니다(`members.py:90`. 화면 `admin.js:149`는 false면 미리 안내). 역할을 바꾼 뒤 보므로 운영자 역할 기준입니다.
  - 가입한 사원(23001, `user_accounts`)이나 그사이 가입·퇴사한 사원은 409 `그사이 직원의 상태가 바뀌었어요.`, 기업 파일로 반입한 사원(23503, `exchange_identity`)은 409 반입 사원 안내입니다.
  - 2026-12-29 임시 PostgreSQL 19에서 백엔드 SQL을 앱 계정으로 그대로 실행해 확인했습니다(소유자 접속 없이): 미가입 사원 지워짐, 가입한 사원·반입 사원 막힘, 가입과 겹치면 23001로 막힘, 운영자 DELETE를 회수하면 `can_remove` false와 503 안내.

운영자 로그인으로 직접 지우는 순서(예: `wisync_operator`, 2.2절):

1. 지울 사원이 미가입인지 봅니다(가짜 사원 번호 `00123`).

   ```sql
   SELECT e.employee_number, e.name, e.employment_status, a.account_id
   FROM wisync.employees e LEFT JOIN wisync.user_accounts a ON a.employee_id = e.employee_id
   WHERE e.employee_number = '00123';
   ```

   예상 결과: 한 줄, `employment_status`가 `employed`, `account_id`가 비어 있음.

2. 지웁니다. 조건은 백엔드 `remove_person`과 같습니다(재직 중이고 계정이 없을 때만).

   ```sql
   DELETE FROM wisync.employees e
   WHERE e.employee_number = '00123' AND e.employment_status = 'employed'
     AND NOT EXISTS (SELECT 1 FROM wisync.user_accounts a WHERE a.employee_id = e.employee_id)
   RETURNING e.name;
   ```

   예상 결과: 지운 사원의 이름 한 줄과 `DELETE 1`. 그사이 가입했거나 퇴사 처리했으면 `DELETE 0`(지우지 않음). 반입한 사원이면 `23503` 오류(12장).

백엔드처럼 앱 계정을 쓸 때는 한 묶음 안에서 `BEGIN; SET LOCAL ROLE wisync_directory_operator;` 뒤에 2번을 실행하고 `COMMIT;` 합니다. 앱 계정이 역할을 바꾸지 않고 실행하면 `42501`(`permission denied for table employees`)입니다.

시험: `check_postgres_remove_employee`(3.3절)와 운영자 로그인(`IN ROLE wisync_directory_operator`)으로 2번 직접 실행(임시 PostgreSQL 19, 2026-12-29, `[('가짜 사원',)]`).

### 4.3 사원 CSV 미리보기의 검사 (2026-12-30 더함, 2026-12-31 웹 규칙과 맞춤)

`import`(표준 CSV)와 `exchange`(기업별 파일), 직원 관리 화면의 명단 올리기(백엔드 `members.py`가 같은 `roster.make_plan`을 씀, 다른 팀원 담당)는 **승인 전에 미리보기**로 줄마다 검사하고, 오류가 하나라도 있으면 승인해도 아무 행도 바꾸지 않고 `rejected` 반입 기록만 남깁니다(`database/db/directory/roster.py`). 값을 몰래 고치지(정규화하지) 않고 오류로 알립니다. 2026-12-30부터 아래 검사를 더했고, 2026-12-31부터 새 사원 번호의 글자 규칙을 웹 화면(`back-end/members.py`의 `NUMBER`)과 같게 했습니다.

| 사유(미리보기 `errors`의 `reason`) | 언제 | 왜 |
| --- | --- | --- |
| `사원 번호가 관리자 ID와 같습니다(대소문자 무시). 다른 번호를 쓰세요.` | 사원 번호를 소문자로 바꾼 값이 이미 있는 관리자 ID와 같을 때(예: 관리자 ID `site-admin`이 있는데 `Site-Admin`) | 004 트리거·012 잠금이 승인 때 23505로 막는 값입니다. 전에는 미리보기는 통과하고 승인에서 파일 전체가 취소되며 반입 기록도 남지 않았습니다 |
| `사원 번호에 가운데 공백이나 전각 숫자·영문 같은 글자가 있습니다. 반각 글자로 고쳐 주세요.` | **새로 넣는** 사원 번호에 공백 문자가 있거나(가운데 공백 `00 19`, 줄바꿈 없는 공백 등), NFKC 정규화로 모양이 바뀌는 글자가 있을 때(전각 숫자·영문 `００２０`·`AB１`, 원 숫자 `①`, 자모만 있는 한글 `ㄱㄴ`) | 가입·로그인은 사원 번호를 글자 그대로 비교하므로(앞자리 0 보존 규칙), 엑셀 변환 등으로 섞인 이런 글자가 있으면 사원이 반각으로 쳐서는 가입할 수 없습니다 |
| `사원 번호는 한글, 영문, 숫자와 . _ - 만 쓸 수 있어요. 띄어쓰기는 빼 주세요.` (2026-12-31 더함) | **새로 넣는** 사원 번호가 위 줄에는 걸리지 않지만 웹 규칙에 맞지 않을 때: `/`·`@`·`+`·`"` 같은 기호(`A/B`), 첫 글자가 `.`·`_`·`-`(`-A1`), 한자·`é` 같은 다른 글자, 폭이 없는 공백(U+200B) | 웹 화면의 직원 등록과 같은 규칙입니다. 전에는 `A/B`를 CLI는 받고 웹은 거절했습니다. 문구는 웹(`members.py`의 `BAD_NUMBER`)과 글자까지 같습니다 |

- **새 사원 번호의 규칙(웹과 같음)**: 앞뒤 공백을 뺀 값 **전체**가 `[0-9A-Za-z가-힣][0-9A-Za-z가-힣._-]*`와 맞고 64자까지입니다. 풀어 쓰면, 첫 글자는 숫자·영문·완성형 한글(가~힣)이고, 그 뒤로 숫자·영문·완성형 한글과 `.` `_` `-`를 쓸 수 있습니다. `/`, 공백, 전각 글자, 자모만 있는 한글은 받지 않습니다. 규칙은 `database/db/directory/roster.py`의 `NUMBER`이고, `back-end/members.py`(origin/develop `2dc5aa8`, `members.py:41`)와 글자까지 같습니다(시험이 두 파일을 견줌).
- **그대로 받는 것**: 앞자리 0(`01`, `00123`), 영문 대소문자·숫자·`.` `_` `-`(`A-001`, `a.b_c-d`), 완성형 한글(`가나1`). 값을 바꾸지 않고 글자 그대로 저장합니다. 앞뒤 공백(전각 공백 포함)은 전처럼 읽을 때 뺍니다. 64자 넘음, 제어 문자 거절도 전과 같습니다(이때는 `employee_number 값이 비어 있거나 길이·문자 규칙에 맞지 않습니다.`가 함께 나올 수 있음).
- **이미 DB에 있는 번호의 줄**(이름·부서 수정, 변경 없음)에는 사원 번호 글자 검사를 하지 않습니다. 예전에 들어간 번호(예: `00 99`, `A/B`) 때문에 반입이 막히지 않게 하려는 것이고, 그 줄의 이름·부서는 그대로 고칠 수 있습니다. 웹 화면도 같습니다(번호를 바꾸지 않는 "고치기"는 검사하지 않음). 번호 자체를 바꾸려면 직원 관리 화면의 "고치기"에서 새 번호(새 규칙에 맞아야 함)를 적습니다.
- **적용하는 곳**: CLI의 `import`(표준 CSV)와 `exchange`(기업별 파일)는 둘 다 `roster.make_plan`을 쓰므로 같은 규칙입니다. CLI에는 한 명씩 넣는 명령이 없습니다. 웹 화면의 명단 올리기와 한 명 등록도 같은 `make_plan`을 거칩니다.
- **DB CHECK는 더하지 않았습니다.** 이미 들어간 번호가 규칙에 맞지 않을 수 있어, CHECK를 걸면 그 행을 고칠 때(이름만 바꿔도) 막힐 수 있기 때문입니다. 새 번호만 프로그램이 막습니다. CHECK가 필요하면 먼저 운영 DB의 번호를 조사한 뒤 `NOT VALID`로 거는 방법을 따로 검토합니다(제안, 이번에 바꾸지 않음).
- 관리자 ID 검사는 운영자 역할이 이미 가진 `user_accounts.admin_login_id` 칼럼 SELECT 권한(`grants/directory_004.sql`)으로 읽습니다. 마이그레이션·권한 변경은 없습니다.
- 화면 문구: 백엔드는 `back-end/auth.py`의 `WORDING`에 있는 문구를 화면 말투로 바꾸고, 없는 문구는 그대로 보여 줍니다. `WORDING`은 지금 문구를 **열쇠**로 쓰므로 위 표의 첫 두 문구는 바꾸지 않았습니다. 직원 관리 화면에는 각각 `관리자 ID와 같은 사원 번호예요. 번호를 확인해 주세요.`와 `사원 번호에 띄어쓰기나 폭이 넓은 글자(１２, ＡＢ)가 있어요. 키보드로 다시 적어 주세요.`로 나옵니다(`auth.py:77-79`). 새 세 번째 문구는 웹의 문구와 글자가 같아 `WORDING`이 없어도 화면에 그대로 맞게 나옵니다(백엔드 변경 필요 없음). CLI(`import`·`exchange`)는 위 표의 문구 그대로라 첫 두 줄은 "합니다", 셋째 줄은 "해요" 말투입니다.
- 웹과 같은지 확인한 입력(2026-12-31 임시 PostgreSQL 19, `check_postgres_roster` 8·9번과 백엔드 사본의 `members.register`·`add_person`·`edit_person` 직접 호출): 받음 `01`, `00123`, `A-001`, `가나1`, `a.b_c-d`, 64자, `  A-0099  `(앞뒤 공백), 전각 공백으로 감싼 `가-1`. 거절 `A/B`, `A B`, 줄바꿈 없는 공백, 탭, `０１`, `AB１`, `①`, `.A1`, `_A1`, `-A1`, `ㄱㄴ`, `가ㄱ`, 65자, `é1`, `漢1`, `A@B`, `A+B`, `A"B`, 폭 없는 공백. 이미 있는 `A/B`·`ㄱㄴ`·`.X1`의 이름 고치기는 받음, 같은 모양의 새 번호 `A/C`는 거절. 웹과 CLI의 결과가 모두 같았습니다.
- 길이 세는 순서(2026-12-31 `04b2e9c`부터 같음): 전에는 웹의 한 명 등록이 입력 칸 길이(64자)를 앞뒤 공백을 빼기 전에 보아, 공백 1개 + 64자를 웹은 422로 받지 않고 CLI는 받았습니다. 지금은 웹도 **앞뒤 공백을 뺀 뒤** 64자를 셉니다(origin/develop `db46b51` `members.py:45-57`의 `trimmed`, 이름 120자·부서 64자도 같음). 2026-12-31 임시 PostgreSQL 19 옆에서 백엔드 사본의 입력 모델로 확인: 앞뒤 공백 + 64자 → 받음(64자로 저장), 65자 → 거절, `'  00012  '` → `00012`. 웹 화면의 사원 번호 입력 칸은 공백까지 넣을 수 있게 80자로 늘었습니다(`admin.js:134`, 코드 읽기). 웹의 CSV 올리기는 전처럼 CLI와 같습니다.

예시(가짜 값, 관리자 ID `site-admin`이 있는 DB):

```powershell
.\.venv\Scripts\python.exe -m database.db.directory.cli import E:\fake\staff.csv
```

`staff.csv`가 `00012`, `00 19`, `Site-Admin` 세 줄이면 예상 결과(2026-12-30 임시 PostgreSQL 19에서 그대로 실행, `approval` 값은 매번 다름):

```text
{
  "status": "preview",
  "approval": "8c62…2427",
  "errors": [
    {
      "line": 3,
      "reason": "사원 번호에 가운데 공백이나 전각 숫자·영문 같은 글자가 있습니다. 반각 글자로 고쳐 주세요."
    },
    {
      "line": 4,
      "reason": "사원 번호가 관리자 ID와 같습니다(대소문자 무시). 다른 번호를 쓰세요."
    }
  ],
  "changes": [
    {
      "line": 2,
      "action": "insert",
      "fields": []
    }
  ],
  "insert": 1,
  "update": 0,
  "unchanged": 0
}
```

결과 코드는 `2`입니다. 오류 줄을 고친 파일로 미리보기를 다시 하고, 그 `approval` 값으로 승인합니다. `A/B` 같은 줄이 있으면 그 줄은 `"reason": "사원 번호는 한글, 영문, 숫자와 . _ - 만 쓸 수 있어요. 띄어쓰기는 빼 주세요."`로 나옵니다. 시험: `check_postgres_roster`(3.3절, 87개).

## 5. 테이블 트리와 식별키

**PK**(기본 키)는 행을 하나로 정하는 값, **FK**(외래 키)는 다른 테이블의 행을 가리키는 값, **UQ**(고유)는 중복을 막는 제약입니다. 테이블마다 주된 부모를 하나만 그렸고, 그 밖의 FK는 `참조`로 적었습니다.

```text
departments (PK department_id, UQ code)
└─ employees (PK employee_id, UQ employee_number)          FK department_id → departments  RESTRICT
   ├─ exchange_identity (PK company+source_system+source_id, UQ employee_id)
   │                                                        참조: exchange_installation
   └─ user_accounts (PK account_id, UQ employee_id, UQ admin_login_id)
      │                                                     FK employee_id → employees  RESTRICT
      │                                                     참조: role_code → roles  RESTRICT
      ├─ account_sessions (PK digest)                       FK account_id  CASCADE
      ├─ account_admin_logs (PK admin_log_id)               FK target_account_id  RESTRICT
      │                                                     참조: actor_account_id → user_accounts  RESTRICT
      └─ manuals (PK manual_id, UQ source_path)             FK owner_account_id  RESTRICT
         ├─ approved_outlines (PK manual_id+revision)       FK manual_id  CASCADE  (007)
         ├─ review_logs (PK review_log_id)                  FK manual_id  CASCADE  (007)
         │                                                  참조: actor_account_id → user_accounts  RESTRICT
         ├─ manual_pictures (PK picture_id, UQ manual_id+page_no+x0+y0+x1+y1+label)
         │                                                  FK manual_id  CASCADE  (013)
         └─ generations (PK generation_id, EXCLUDE manual_id WHERE published_at IS NOT NULL)
            │                                               FK manual_id  CASCADE
            └─ contents (PK content_id, UQ generation_id+content_kind, UQ content_id+content_kind)
               │                                            FK generation_id  CASCADE
               ├─ content_videos (PK·FK content_id, UQ file_path)      CASCADE
               │  ├─ video_scenes (PK video_scene_id, UQ content_id+scene_no)  CASCADE
               │  └─ video_watches (PK account_id+content_id)        FK content_id  CASCADE  (008)
               │                                            참조: account_id → user_accounts  RESTRICT
               ├─ content_games (PK·FK content_id, UQ file_path)       CASCADE
               ├─ quiz_questions (PK question_id, UQ content_id+question_no)   CASCADE
               │  └─ quiz_choices (PK choice_id, UQ question_id+choice_no,
               │                   UQ question_id WHERE is_correct)              CASCADE
               └─ content_results (PK content_result_id)            CASCADE
                                                            참조: account_id → user_accounts  RESTRICT
roles (PK role_code: member, server_admin)
exchange_installation (PK singleton, UQ company+source_system)
employee_import_batches (PK import_batch_id)
└─ exchange_receipt (PK company+source_system+batch_key, UQ import_batch_id)
                                                            참조: exchange_installation
schema_migrations (PK name)
```

표 개수: `wisync`의 표는 013 기준 **24개**입니다(`schema_migrations` 포함, 013 전 23개에서 `manual_pictures` 하나가 늘어남. 2026-12-31 임시 PostgreSQL 19에서 `SELECT count(*) FROM information_schema.tables WHERE table_schema = 'wisync' AND table_type = 'BASE TABLE';` → `24`). 백엔드의 `wisync_server` 표는 세지 않았습니다. `manual_pictures`(013)는 매뉴얼의 그림 하나 = 한 줄입니다. outline(JSON) 안에 적는 그림 번호(`picture_id`)는 FK가 아니어서 트리에 그리지 않았습니다(9.8절). 009의 `step_embeddings`(manuals 아래)는 010에서 지웠습니다(2026-12-28). AI 검색용 임베딩은 백엔드의 `wisync_server.step_embeddings`(manuals 아래)에 있습니다(9.3절).

삭제 동작:
- **RESTRICT**: 자식이 있으면 부모를 지울 수 없습니다. 사원과 계정은 지우지 않고 퇴사·이용 정지로 처리합니다.
- **CASCADE**: 부모를 지우면 자식도 함께 지워집니다. 매뉴얼 행을 지우면 생성 기록, 콘텐츠 정보, 점수, 시청 기록, 승인 내용, 검토 기록, 그림 목록(013)이 함께 지워집니다. 그래서 앱 역할은 매뉴얼 행을 지울 수 없고(2026-12-29 DELETE 회수, 3.1의 4번) 스키마 소유자만 지웁니다. 콘텐츠 표 여섯(`contents`~`quiz_choices`)도 앱은 직접 지우지 못하고, 앱이 `generations` 행을 지우면 CASCADE로 함께 지워집니다. 서버 폴더의 파일은 앱이 따로 지워야 합니다.
- 지금 백엔드(PR #41)의 작업 삭제는 매뉴얼 행을 지우지 않습니다. `wisync_server.manual_work`에 지운 때(`deleted_at`)와 지운 관리자(`deleted_by`)를 적고 목록·학습에서만 뺍니다. 학습 기록과 그때의 자료는 남습니다(9.3절). 위 CASCADE는 DB에서 직접 지울 때의 동작입니다. 백엔드는 새로 만든 뒤 게시하지 않았고 학습 기록도 없는 예전 생성만 지웁니다.

### 5.1 주요 칼럼

| 테이블 | 칼럼 | 자료형 | 제약 |
| --- | --- | --- | --- |
| employees | employee_number | text | NN, UQ. 앞자리 0과 문자 보존. 자릿수 규칙은 **확인 필요**(CHECK 없음, 001의 1~64자만) |
| employees | employment_status | text | `employed` 또는 `terminated` |
| user_accounts | employee_id | bigint | FK, UQ, NULL 허용(관리자 ID일 때만 NULL) |
| user_accounts | admin_login_id | text | UQ. 영문 소문자로 시작하는 3~64자 |
| user_accounts | role_code | text | FK → roles. 기본 `member`. `server_admin`은 관리자 ID일 때만 |
| user_accounts | password_hash | text | NN. Argon2id 해시(`$argon2id$`로 시작). 원문 저장 안 함 |
| user_accounts | status | text | `active` 또는 `disabled`. 퇴사자 사원 계정은 `active`로 바꿀 수 없음(006 트리거 `user_accounts_active_guard`) |
| user_accounts | must_change_password | boolean | 초기화 뒤 첫 로그인에 변경 |
| user_accounts | created_at, last_login_at | timestamptz | 가입일, 마지막 로그인 |
| account_admin_logs | action, reason | text | `disable`·`enable`·`password_reset`, 사유 1~100자 |
| manuals | title, version_label, revision_date | text, text, date | 매뉴얼 이름, 판, 개정일 |
| manuals | source_path, source_filename | text | 원본 PDF 상대 경로, 올린 파일 이름 |
| manuals | status | text | `waiting`, `converting`, `draft`, `needs_review`, `approved`, `unreadable` |
| manuals | outline | jsonb | 내용 확인 단계 목록(배열) |
| manuals | revision | integer | NN, 기본값 0, CHECK 0 이상(`manuals_revision_check`). 내용 확인을 저장할 때마다 서버가 1씩 올리는 번호(005). 기존 행은 0에서 시작 |
| manuals | downloaded_at, retention_extended | timestamptz, boolean | 7일 보관 기준, 한 번 연장. 현재 화면·백엔드는 쓰지 않음(백엔드는 관리자가 지울 때까지 보관). 칼럼은 유지 |
| approved_outlines | manual_id, revision, outline | bigint, integer, jsonb | 승인으로 올라간 `manuals.revision`(1 이상)과 그때의 outline(배열). PK (manual_id, revision) (007) |
| review_logs | action | text | `단계 추가`, `수정`, `확인`, `보류`, `원문과 다른 값 확정`, `승인`(백엔드 낱말 그대로) (007) |
| review_logs | revision, step, title, item, old_value, new_value, reason, locator | integer, integer, text… | 저장 뒤 revision(1 이상), 단계 번호(승인 줄은 비어 있음), 나머지 글자 칸은 기본값 빈 글자 (007) |
| review_logs | actor_account_id | bigint | 저장한 관리자. 기록이 있는 계정은 지울 수 없음(RESTRICT) (007) |
| manual_pictures | picture_id | bigint | PK, 자동 번호(GENERATED ALWAYS, 직접 넣을 수 없음). outline의 단계가 가리키는 그림 번호 (013) |
| manual_pictures | manual_id, page_no | bigint, integer | FK → manuals(CASCADE), 원문 PDF 쪽 번호(1 이상, `manual_pictures_page_no_check`) (013) |
| manual_pictures | x0, y0, x1, y1 | numeric(7,2) ×4 | NN. 쪽의 왼쪽 위에서 잰 pt(1/72인치). (x0, y0) 왼쪽 위, (x1, y1) 오른쪽 아래. 소수 셋째 자리는 저장할 때 반올림. 0 이상, x0 < x1, y0 < y1, NaN 불가(`manual_pictures_box_check`), 무한대·100000 이상은 자료형이 거절 (013) |
| manual_pictures | label | text | NN, 기본값 빈 글(`''`), 200자까지(`manual_pictures_label_check`). 원문에 적힌 그림 이름. UQ (manual_id, page_no, x0, y0, x1, y1, label) (013) |
| manual_pictures | created_at | timestamptz | NN, 기본값 지금. 넣은 때. 앱은 고칠 수 없음 (013) |
| generations | status | text | `waiting`(대기), `generating`(생성 중), `ready`(완료), `failed`(실패) |
| generations | manual_revision | integer | NN, 0 이상, 기본값 0(모름). 생성에 쓴 `manuals.revision`. 서버가 넣어야 함 (007) |
| generations | finished_at, published_at | timestamptz | 완료·실패 시각(그 상태일 때만 값), 게시 시각(완료일 때만, 매뉴얼당 하나 `generations_one_published`, 커밋 때 검사) |
| contents | content_kind | text | `video`, `game`, `quiz` |
| content_videos | file_path, duration_seconds | text, numeric(8,2) | 상대 경로, 재생 시간(초) |
| video_scenes | scene_no, title, caption, locator | integer, text, text, text | 장면 순서, 제목, 자막, 원문 위치 |
| video_scenes | start_seconds, end_seconds | numeric(8,2) | 영상 안 시작·끝(초). 둘 다 비거나 둘 다 있음, 0 ≤ 시작 ≤ 끝 (007) |
| video_scenes | caution | text | NN, 기본값 빈 글(`''`). 그 장면(단계)의 안전 주의사항. 빈 글 = 주의사항 없음. 길이·빈 글 CHECK 없음(같은 표의 `caption`과 같은 방식) (011) |
| video_watches | account_id, content_id | bigint, bigint | PK (account_id, content_id): 사람 한 명 × 영상 하나 = 한 줄. content_id는 `content_videos`(영상만, 퀴즈·게임 불가), 시청 기록이 있는 계정은 지울 수 없음(RESTRICT) (008) |
| video_watches | opened_at | timestamptz | NN, 기본값 지금. 처음 연 때. 앱 역할은 고칠 수 없음 (008) |
| video_watches | position_seconds, seen_seconds | numeric(8,2) | NN, 기본값 0, CHECK 0 이상. 이어 볼 위치(마지막으로 보던 곳)와 본 곳의 끝(처음 볼 때 아직 안 본 곳으로 건너뛰지 못하게 하는 기준), 초 (008) |
| video_watches | watched_at | timestamptz | 끝까지 본 때(비면 아직). 처음 연 때보다 앞설 수 없음(`video_watches_watched_check`) (008) |
| content_games | file_path | text | 상대 경로 |
| quiz_questions | question_no, prompt, step_label, explanation | integer, text, text, text | 문항 순서, 문제, 단계(백엔드는 단계 번호를 글자로 저장), 해설. 원문 위치는 같은 단계 장면의 `video_scenes.locator`를 씀 |
| quiz_choices | choice_no, label, is_correct | integer, text, boolean | 보기 순서, 보기, 정답 |
| content_results | content_kind, score, total | text, integer, integer | `quiz`·`game`, 0 ≤ score ≤ total |
| content_results | details | jsonb | 문항별 결과 목록(배열, 기본 `[]`). 정답 여부·고른 답·해설·원문 위치 (007) |

시각 칼럼은 모두 `timestamptz`(시간대 포함 시각)입니다. 백엔드는 화면에 보낼 때 `extract(epoch FROM ...)`로 초 단위 숫자로 바꿉니다.

## 6. 화면과 테이블 대응표

화면 파일은 `front-end/pages/prototype/screens/`에 있으며 다른 팀원 담당입니다.

| 화면 | 화면 이름 | 테이블.칼럼 |
| --- | --- | --- |
| 회원가입 `signup.js` | 사원 번호 | employees.employee_number (앞자리 0 그대로) |
| 회원가입 | 비밀번호 | user_accounts.password_hash |
| 로그인 `login.js` | 사원 번호 또는 관리자 ID, 비밀번호 | employee_number 또는 admin_login_id, password_hash |
| 로그인 | 새 비밀번호(첫 로그인) | user_accounts.must_change_password |
| 홈 `home.js` | `id`, `process`, `version`, `revision_date`, `filename`, `status`, `error`, `created` | manuals.manual_id, title, version_label, revision_date, source_filename, status, error_message, created_at |
| 홈 | `days_left`, `can_extend` | manuals.created_at, downloaded_at, retention_extended로 계산 (현재 화면·백엔드는 쓰지 않음) |
| 업로드 `upload.js` | 매뉴얼 이름, 판, 개정일, PDF | manuals.title, version_label, revision_date, source_path |
| 내용 확인 `review.js`, 직접 수정 `edit.js` | `outline` | manuals.outline |
| 내용 확인, 직접 수정 (저장 요청의 `revision`) | `revision` | manuals.revision |
| 직접 수정 `edit.js` 단계 지우기 (2026-12-29 PR #94 `380f05c`부터) | 지울 단계, 지우는 이유(필수, 500자까지, `edit.js:185`) → 저장 요청의 `removed: [{id, reason}]` | manuals.outline에서 그 단계가 빠짐(새 칸 없음). 지운 단계의 글 전체와 이유는 review_logs에만 남음(9.2절 "단계 지우기·순서 바꾸기 기록") |
| 직접 수정 `edit.js` 단계 순서 바꾸기 (같은 때부터) | 저장 요청 `steps`의 차례 | manuals.outline 안의 배열 순서(새 칸 없음). 자리를 옮긴 단계는 review_logs에 한 줄(9.2절) |
| 미리보기 `preview.js` | course `id`, `status`, `revision` | generations.generation_id, status, manual_revision (아래 상태 대응 참고) |
| 미리보기 | 영상, 재생 시간, 장면 자막 | content_videos.file_path, duration_seconds, video_scenes |
| 미리보기, 작업자 화면 | 퀴즈 `prompt`, `choices`, 정답, `explanation` | quiz_questions.prompt, quiz_choices.label·is_correct, quiz_questions.explanation |
| 작업자 화면 `pkg.js` | 게임 카드 | video_scenes.title (장면 제목을 카드로 사용) |
| 작업자 화면 | 퀴즈·게임 점수 `score`, `total` | content_results |
| 작업자 화면 `live-course.js` | 문항별 결과 `details`(정답 여부, 해설, 원문 위치) | content_results.details (007) |
| 미리보기·작업자 화면 | 장면 `start`, `end` | video_scenes.start_seconds·end_seconds (007) |
| 내용 확인 `review.js`, 직접 수정 `edit.js` (단계의 주의사항) → 미리보기·작업자 화면의 장면 | 단계 `caution`(4000자까지) → 장면 `caution` → 화면의 "주의사항" 상자(`sceneCaution`, `lessonCautions`) | 단계는 manuals.outline·approved_outlines.outline 안의 `caution`. 장면은 video_scenes.caution (011). origin/develop(`f0d9420`) 기준: 백엔드가 장면을 저장할 때 넣고(`courses.py:135-138`), 화면에 주는 장면에 같은 이름 `caution`으로 보냄(`courses.py:235`). 학습 화면 `live-course.js:70`, 미리보기 `preview.js:19,88`, 직원 영상 화면의 주의사항 목록 `pkg.js:23-26`이 보여 줌. 작업 설명에 이미 적힌 주의사항은 두 번 보여 주지 않음(`pkg.js:17-21`). 코드는 다른 팀원 담당(9.7절) |
| 작업자 화면 | 퀴즈 `locator` | 같은 단계(`step_label`) 장면의 video_scenes.locator |
| 게시 `publish.js` | 게시, 게시 내리기 | generations.published_at (매뉴얼당 하나) |
| 학습 `learn.js` | 게시된 영상·퀴즈 목록(이름, 판) | generations(published_at 있음) + manuals.title, version_label |
| 학습 `learn.js` 영상 목록의 재생 시간 (2026-12-29 PR #96 `4c84297`부터) | `seconds`(`learn.js:32·67`) | 그 생성의 content_videos.duration_seconds (백엔드 `courses.py:29-30`의 목록 SQL이 읽음. 값이 없으면 화면이 표시하지 않음) |
| 학습 결과 `results.js` | 이름, 사원 번호, 매뉴얼, 첫 점수, 최고 점수, 푼 횟수, 일시 | employees.name, employee_number, manuals.title·version_label, content_results(score, total, created_at) |
| 학습 결과 `results.js` "아직 안 끝낸 직원" 보기 (2026-12-29 PR #94 `380f05c`부터, `GET /api/results/learners`, 관리자만) | 직원 `people`(사원 번호, 이름, 부서, 상태 `on`·`off`·`none`·`left`), 게시한 자료 `courses`(id, 이름, 판), 영상을 연 기록 `watches`(사원 번호, 자료, 끝까지 봤는지 `done`) | people: employees(employee_number, name, employment_status) + departments.name + user_accounts.status — 사원 정보라 **명단 담당 역할**(`store.directory()`, SET LOCAL ROLE wisync_directory_operator)로 읽음(`courses.py:551-556`). 상태는 퇴사(`terminated`)면 `left`, 계정 없음 `none`, 계정 `active`면 `on`, 그 밖 `off`. courses: generations(published_at 있음) + manuals. watches: video_watches(watched_at 있으면 done) + contents + user_accounts + employees(앱 역할). 2026-12-29 PR #101(`533b24c`)부터 **지운 매뉴얼(`wisync_server.manual_work.deleted_at` 있음)의 시청 기록은 watches에서 빠집니다**(`courses.py:563`, origin/develop `206cbf9`). 매뉴얼 지우기는 `deleted_at`만 적는 것이라 DB의 시청·퀴즈 기록은 지워지지 않고 그대로 있습니다. courses도 지운 매뉴얼을 빼고 줍니다(`courses.py:33`). 저장하는 값은 없음. 화면은 `on`·`none` 직원만 줄을 만들고 퀴즈 결과(content_results)와 합쳐 가입 전·시작 전·영상 보는 중·퀴즈 남음·틀린 문제 남음·완료로 나눔(`results.js:125-160`, 다른 팀원 담당). 2026-12-29 PR #102(`c1dedcf`)부터 화면은 `GET /api/results`에서 **`kind = 'quiz'`인 결과만 합쳐** 완료(모두 맞힘)를 판정하고(게임 점수는 세지 않음, origin/develop `9f94761` 기준 `results.js:214`), 지운 매뉴얼·내린 자료의 결과나 `on`이 아닌 직원의 결과는 표에는 남기되 더 풀 수 없으므로 "아직 안 끝냄"에서 뺍니다. `1434069`부터 이런 줄의 상태 칸은 "틀린 문제 남음" 대신 "더 풀 수 없음"으로 보입니다(`results.js:128·143·163·174`). 이 화면 동작은 다른 팀원 담당입니다 |
| 내용 확인 `review.js` (승인) | 승인한 내용 | approved_outlines (007) |
| 결과물 검수기록.csv | 일시, 관리자 ID, 동작, 단계, 제목, 항목, 전·후 값, 사유, 원문 위치 | review_logs + user_accounts.admin_login_id (007) |
| 첫 관리자 만들기 `setup.js` | 관리자 ID, 비밀번호 | user_accounts.admin_login_id (서버 창에 나온 한 번용 주소로만. 백엔드가 스키마 소유자 접속으로 `create-admin`과 같은 함수를 부름) |
| 관리자 추가·넘기기 `admin.js` | 관리자 ID, 사유 | user_accounts(admin_login_id, status), account_admin_logs. 넘기기는 받을 관리자 ID 계정이 있고 그 계정이 새 비밀번호를 정한 뒤, 넘기는 관리자 계정을 정지(`disable`)함. 사원 계정은 관리자가 되지 않음 |
| 서버 상태 `admin.js` | DB 버전, 응답 시간, DB 크기, 대기 작업 수 | `current_setting('server_version')`, `pg_database_size`, manuals·generations 상태 수 (앱 권한으로 충분) |
| 다운로드 `download.js` | 받은 날 | manuals.downloaded_at (화면 목록에서 "안 쓰는 화면"으로 표시됨) |
| 직원 관리 `admin.js` | 이름, 사원 번호, 부서, 상태(미가입·이용 중·정지·퇴사) | employees(name, employee_number, employment_status) + departments.name + user_accounts.status |
| 직원 관리 | 명단 반입, 정지·해제, 비밀번호 초기화, 퇴사, 퇴사 취소 | 운영자 권한(SET LOCAL ROLE wisync_directory_operator)으로 employees·user_accounts. 퇴사 취소는 재직 상태만 되돌리고 계정은 정지 그대로(4.1절) |
| 회원 관리 | 처리 기록(일시, 처리한 사람, 한 일, 대상, 사유) | account_admin_logs |
| 변환 작업 현황 | 작업 이름, 회원, 올린 때, 상태, 실패 이유 | manuals + generations |
| 작업 삭제 | 지운 때, 지운 관리자 | `wisync_server.manual_work.deleted_at`, `deleted_by` (wisync에는 없음, 9.3절) |
| 작업자 화면 `pkg.js` 교육영상 (영상 끝까지 봐야 퀴즈) | 영상을 연 때, 끝까지 본 때(`watched`) | video_watches.opened_at, watched_at (008). 2026-12-28 PR #60(`9ccbbaa`)부터 백엔드가 씀(9.4절) |
| 작업자 화면 `pkg.js` 교육영상 (아직 안 본 곳으로 건너뛰기 막기) | 본 곳(`seen`) | video_watches.seen_seconds (008). 백엔드가 위치를 받을 때 줄어들지 않게 저장하고 화면에 돌려줌(9.4절) |
| 작업자 화면 `pkg.js` 교육영상 ("지난번에 보던 …부터 이어서") | 이어 볼 위치(`position`) | video_watches.position_seconds (008). 화면이 재생할 때, 5초마다, 창을 닫을 때 위치를 보내고(`Api.position`), 다시 열면 그 위치부터 틂. 끝까지 보면 0으로 돌아감(화면·백엔드는 다른 팀원 담당, `9ccbbaa`에서 확인) |
| 학습 `learn.js` (퀴즈 잠금) | `watched` | video_watches.watched_at이 있는 영상의 생성(`contents.generation_id`) |
| 직접 수정 `edit.js`의 "원문 그림"(고르기·더하기·빼기, `pictures.js`), 내용 확인 `review.js`의 단계 그림 보기 (013. 2026-12-31 `04b2e9c`부터, 화면·백엔드는 다른 팀원 담당) | 단계에 붙일 그림(원문 PDF 쪽에서 그 자리만 잘라 보여 줌), 그림 이름, 쪽 번호 | manual_pictures(picture_id, page_no, x0, y0, x1, y1, label). 단계가 어느 그림을 쓰는지는 manuals.outline·approved_outlines.outline 안 단계마다의 **`pictures`**(그림 번호 `picture_id`의 목록, 50개까지, 없으면 `[]`, 겹친 번호는 하나만 남김)와 **`no_pictures`**(참/거짓. 관리자가 있던 그림을 일부러 모두 뺀 단계면 `true`, 아직 그림을 찾지 못한 단계면 `false`. **서버가 정하고 화면이 보낸 값은 쓰지 않음**, `reviews.py:296`). 줄 번호는 origin/develop `db46b51` 기준 `back-end/llm.py:48`(`MAX_PICTURES`), `:50`(`PictureIds`), `:65-66`. 백엔드가 저장·승인·AI 정리 결과를 넣을 때 같은 매뉴얼의 번호인지 확인합니다(9.8절). 화면과 API(모두 관리자만): 매뉴얼 상세(`GET /api/manuals/{id}`)의 `pictures` = 이 매뉴얼의 그림 줄 목록 `{id, page, box: [x0, y0, x1, y1], label}`(`manuals.py:96`, `pictures.of_manual`), 쪽 크기 목록 `GET /api/manuals/{id}/pages`(`manuals.py:195-202`, `Api.pages`), 그림 한 개를 잘라 낸 JPEG `GET /api/manuals/{id}/pictures/{번호}`(`manuals.py:205-215`, `Api.picture`, 다른 매뉴얼의 번호면 404), 새로 고른 그림 넣기 `POST /api/manuals/{id}/pictures` `{page, box, label}`(`manuals.py:218-232`, `Api.addPicture`, `pictures.js:140`, 줄을 넣고 번호만 받음. 단계에는 내용 확인을 저장할 때 들어감). 원문 쪽 전체 그림은 전처럼 `/api/manuals/{id}/pages/{쪽}`(`manuals.py:185-192`). `image`(작업 사진 이름, 글 200자까지, `llm.py:64`)는 `pictures`와 다른 칸입니다. 사진 고르기 칸은 연결할 사진이 없으면 숨깁니다(`edit.js:227`, `:254`). 사진 주소 `Api.photo` → `/api/manuals/{id}/photos/{name}`(`prototype-api.js:125`)은 그대로 있지만 백엔드는 `assets`를 늘 빈 목록으로 보내고(`manuals.py:96`) 이 경로가 없습니다(`git grep`). 화면 동작은 코드만 읽었고 브라우저로 보지 않았습니다 |
| 화면 없음(AI 검색 내부용). 관리자 질문하기 `ask.js`의 답을 찾을 때 AI 코드가 씀 | (화면에 보이지 않음) | `wisync_server.step_embeddings`(백엔드 `tables.sql`). 009의 wisync 표는 010에서 지움(9.5절) |

생성 상태 대응(백엔드가 화면에 보내는 `status` ← PostgreSQL):

| 백엔드 | PostgreSQL |
| --- | --- |
| `generating` | `generations.status = 'generating'` |
| `review`(게시 전) | `status = 'ready'`, `published_at IS NULL` |
| `published` | `status = 'ready'`, `published_at` 있음 |
| `replaced`(새 게시본에 밀림) | `status = 'ready'`, `published_at IS NULL` + `wisync_server.generation_work.replaced` (wisync에는 두지 않음, owner 결정) |
| `failed` | `status = 'failed'` |

역할 대응: 백엔드 `admin` ↔ `server_admin`, `learner` ↔ `member`. 매뉴얼 상태 `llm_wait`는 백엔드가 화면에 보낼 때 계산하는 값이라 저장하지 않습니다(DB에는 `waiting`). 2026-12-30 `5f4040d`부터 AI가 꺼진 동안 올린 PDF와 정리하는 중에 AI가 꺼진 PDF는 `unreadable`(실패)로 두지 않습니다. `converting`에서 `waiting`으로 되돌려 AI가 켜지면 처음부터 다시 정리합니다(origin/develop `c1aa9a0` 기준 `back-end/manuals.py:451-452`, LLM 담당 기능이 없을 때는 `:405-406`). 화면의 "AI 연결 대기"(`llm_wait`)는 이 `waiting`을 보고 계산합니다(`:58-59`). 변환 진행 글(`progress`, 예: 스캔한 쪽을 몇 번째 읽는 중)은 백엔드 메모리에만 두고(`:23`) DB에 저장하지 않습니다. 내용 확인 화면의 `from_image`(그림에서 읽은 단계인지)·`together`(한꺼번에 확인해도 되는 항목)도 응답할 때 계산하는 값이라 `manuals.outline`에 저장하지 않습니다. 요청의 `fix_reading`(판독 고치기)도 저장하지 않습니다(9.2 "읽는 법" 7번).

DB에 저장하지 않는 것:
- 이메일, 이메일 인증, 알림 메일 설정, 약관 동의, 업로드 권한 확인
- 학습 결과 CSV 파일 불러오기(브라우저에서만 처리), 서버 상태 화면의 값
- 백엔드 내부 처리 값: 원본에서 읽은 글(`sections`. 2026-12-30 `5f4040d`부터 스캔한 쪽을 AI가 그림으로 읽은 글도 원문 위치 `PDF n쪽 이미지 판독`으로 함께 둠, 9.3절), 예시 자료 표시(`mode`), 작업 삭제 표시(`deleted_at`, `deleted_by`) — 백엔드가 `wisync_server.manual_work`에 둠. 새 자료로 바뀜(`replaced`)은 `wisync_server.generation_work`. AI 검색용 단계 임베딩은 `wisync_server.step_embeddings`(9.5절). 영상 시청은 2026-12-28부터 008의 `video_watches`(9.4절). 보류 단계는 승인 내용에서 계산
- 시청할 때마다 쌓는 기록(몇 번 봤는지, 볼 때마다의 시각): 화면에 쓰는 곳이 없어 두지 않음. 사람·영상마다 한 줄만 둡니다(확인 필요)
- 시청 위치를 저장한 시각(마지막 시청 시각): 화면에 쓰는 곳이 없어 두지 않음(확인 필요)
- 로그인 실패 횟수(5번 틀리면 잠시 막음): 백엔드 메모리에만 둠. 서버를 다시 켜면 사라짐

## 7. 신입 사원 번호 등록과 회원가입

### 7.1 사원 번호 등록 (운영자)

1. 표준 CSV를 UTF-8로 준비합니다. 사원 번호 칸은 엑셀이 숫자로 바꾸지 않도록 **텍스트 형식**으로 저장하세요. 새 사원 번호는 첫 글자가 숫자·영문·완성형 한글이고, 그 뒤로 숫자·영문·완성형 한글과 `.` `_` `-`만 쓰며 64자까지입니다(웹 화면과 같은 규칙, 4.3절). `/`, 가운데 공백, 전각 글자(`１２`)는 미리보기에서 오류로 알립니다. 이미 등록된 번호의 줄은 이 규칙과 상관없이 이름·부서를 고칠 수 있습니다.

   ```text
   employee_number,department_code,name
   00012,001,가짜 사원 하나
   ```

2. 미리보기를 실행합니다. `--employee-width`는 사원 번호 자릿수입니다. 자릿수가 다르면 오류로 알려 앞자리 0이 빠진 것을 찾게 해 줍니다. 실제 자릿수는 **확인 필요**입니다.

   ```powershell
   .\.venv\Scripts\python.exe -m database.db.directory.cli import new.csv --employee-width 5
   ```

   예상 결과: `"status": "preview"`, `"approval": "<64자리 값>"`, `"insert": 1`, `"errors": []`. `errors`에 줄이 있으면 그 줄의 사유(4.3절 표)대로 파일을 고친 뒤 미리보기를 다시 합니다. 오류가 있는 채로 승인하면 아무 행도 바뀌지 않고 `"status": "rejected"`가 됩니다.

3. 내용을 확인하고 같은 명령에 승인 값을 붙여 반영합니다.

   ```powershell
   .\.venv\Scripts\python.exe -m database.db.directory.cli import new.csv --employee-width 5 --approve <approval 값>
   ```

   예상 결과: `"status": "applied"`, `"batch_id": <번호>`

### 7.2 회원가입 (사원 본인, 화면)

> 현재 화면(`signup.js`)과 백엔드(`back-end/auth.py`)가 이 절차대로 동작합니다(2026-12-24 확인). 가입 화면은 필수 항목 동의를 받지만 DB에는 저장하지 않습니다.

1. 사원이 사원 번호와 비밀번호(영문+숫자 12자 이상)를 입력합니다. 이름은 확인하지 않습니다.
2. 서버가 `employees`에서 사원 번호를 그대로(앞자리 0 포함) 찾습니다. 그다음 `INSERT INTO wisync.user_accounts(employee_id, password_hash)`를 실행합니다.
3. DB가 다음을 막습니다.

   | 경우 | 막는 곳 | 오류 |
   | --- | --- | --- |
   | 등록되지 않은 사원 번호 | 사원을 찾지 못해 `employee_id`가 비면 CHECK `user_accounts_owner_check`. 없는 번호를 넣으면 트리거 `user_accounts_guard` | SQLSTATE 23514. 트리거 문구는 `등록된 재직 사원만 가입할 수 있습니다.` |
   | 퇴사한 사원 | 트리거 `user_accounts_guard` | 위와 같음 |
   | 이미 가입한 사원 | UQ `user_accounts_employee_id_key` | SQLSTATE 23505 |
   | 관리자 역할로 가입 | 앱 역할 권한 없음, CHECK `user_accounts_role_check` | SQLSTATE 42501 / 23514 |

4. 새 계정은 항상 `member`(일반 사용자)입니다.

> 사원 번호와 관리자 ID는 로그인 칸 하나로 받으므로 서로 겹치면 안 됩니다(대소문자 무시, 예: 사원 번호 `Admin7`과 관리자 ID `admin7`). 004의 트리거가 겹치는 값을 막고(`사원 번호가 관리자 ID와 같습니다.` / `관리자 ID가 사원 번호와 같습니다.`, SQLSTATE 23505), 012부터는 두 사람이 **동시에** 넣어도 뒤에 온 쪽이 앞이 끝날 때까지 기다렸다가 같은 오류로 거부됩니다(3.1·3.8절). 사원 번호를 등록할 때(7.1)와 고칠 때 모두 해당합니다. 관리자 ID가 없는 보통 가입(이 절)은 기다리지 않습니다.

## 8. 비밀번호 초기화

비밀번호 찾기 메일은 쓰지 않습니다. 잊은 비밀번호는 관리자가 초기화합니다.

1. 본인인지 확인합니다(사내 절차).
2. 신뢰할 수 있는 터미널에서 실행합니다. 임시 비밀번호를 두 번 입력합니다. 화면에 보이지 않습니다.

   ```powershell
   .\.venv\Scripts\python.exe -m database.db.directory.cli reset-password 00012
   ```

   예상 결과: `처리 완료`. 비밀번호는 해시로 바뀌고 `must_change_password`가 `true`가 되며 기존 세션이 끊깁니다.

3. 임시 비밀번호를 본인에게만 안전하게 전달합니다.
4. 사원이 로그인하면 화면이 새 비밀번호를 두 번 받습니다. 이 처리는 서버(백엔드) 담당입니다.

서버 관리자가 화면(회원 관리)에서 초기화하면 `account_admin_logs`에 `password_reset`과 사유가 남습니다. CLI로 한 작업은 처리한 계정이 없으므로 기록되지 않습니다.

## 9. 콘텐츠 종류별 저장 방식

생성 요청 한 번(`generations`)에 영상, 미니게임, 퀴즈가 한 묶음으로 나옵니다. 종류마다 `contents`에 한 줄씩(종류별 최대 하나) 저장합니다.

| 종류 | 파일 | DB |
| --- | --- | --- |
| `video` 동영상 | `WISYNC_CONTENT_DIR` 아래 mp4 | `content_videos`(상대 경로, 재생 시간) + `video_scenes`(장면별 제목·자막·주의사항) |
| `game` 미니게임 | `WISYNC_CONTENT_DIR` 아래 HTML 등 | `content_games`(상대 경로). 카드는 장면 제목 사용 |
| `quiz` 퀴즈 | 없음 | `quiz_questions`(문항) → `quiz_choices`(보기, `is_correct`로 정답 하나) |

규칙:
- 경로는 `contents/12/lesson.mp4`처럼 기준 폴더부터 씁니다. `/`, `\`, `C:`로 시작하거나 `..`이 들어간 경로는 DB가 거부합니다.
- 실제 파일 위치는 `WISYNC_CONTENT_DIR`과 상대 경로를 합친 곳입니다. 서버를 옮겨도 기준 폴더만 바꾸면 됩니다.
- 영상 행은 `video` 콘텐츠에만, 문항은 `quiz` 콘텐츠에만 붙일 수 있습니다. FK (content_id, content_kind)가 막습니다.
- 생성 상태:
  - `waiting` → `generating` → `ready` 또는 `failed` 순서로 바뀝니다.
  - `ready`와 `failed`일 때는 `finished_at`을 꼭 넣어야 합니다.
  - 게시하면 `published_at`을 넣습니다(`ready`일 때만 가능). 매뉴얼당 게시본은 하나이고, 교체는 한 트랜잭션 안에서 합니다(3.5절 끝).
  - 생성을 만들 때 `manual_revision`에 승인 내용의 `revision`을 넣습니다(빠지면 0 = 모름).
- 점수(`content_results`)는 퀴즈와 미니게임만 저장합니다. 문항별 결과는 `details`(목록)에 넣습니다.
- 영상 시청 기록과 시청 위치는 `video_watches`(008)에 사람·영상마다 한 줄로 저장합니다(9.4절). 2026-12-24 owner 요청으로 `wisync_server.video_views`에 두던 결정을 바꿨고, 백엔드는 2026-12-28 PR #60(`9ccbbaa`)부터 이 표를 씁니다.

예시(가짜 값):

```sql
INSERT INTO wisync.generations(manual_id, manual_revision) VALUES (1, 4) RETURNING generation_id;  -- 예: 7
INSERT INTO wisync.contents(generation_id, content_kind) VALUES (7, 'quiz') RETURNING content_id;  -- 예: 21
INSERT INTO wisync.quiz_questions(content_id, question_no, prompt) VALUES (21, 1, '가짜 문제?') RETURNING question_id;  -- 예: 40
INSERT INTO wisync.quiz_choices(question_id, choice_no, label, is_correct)
VALUES (40, 1, '가', false), (40, 2, '나', true);
UPDATE wisync.generations SET status='ready', finished_at=now() WHERE generation_id=7;
```

### 9.1 내용 확인 저장 번호 (`manuals.revision`)

두 사람이 같은 매뉴얼을 동시에 고칠 때, 나중에 저장한 옛 화면이 먼저 저장한 내용을 덮어쓰지 않게 하는 번호입니다. DB 트리거는 없고 **서버가 저장할 때 1씩 올립니다.**

1. 화면이 매뉴얼을 읽을 때 `revision`도 함께 받습니다(예: 3).
2. 저장할 때 화면이 받은 번호를 같이 보냅니다. 서버는 번호가 같을 때만 저장하고 번호를 올립니다.

   ```sql
   UPDATE wisync.manuals SET outline = '[...]'::jsonb, revision = revision + 1
   WHERE manual_id = 1 AND revision = 3
   RETURNING revision;
   ```

   예상 결과: 한 줄(`4`). 다른 창이 먼저 저장해 번호가 바뀌었으면 0줄이 나옵니다. 이때 서버는 저장하지 않고 화면에 다시 불러오라고 알립니다(현재 백엔드 `back-end/reviews.py`는 409 응답, 다른 팀원 담당).

3. 기존 매뉴얼은 005를 적용할 때 모두 0에서 시작합니다. 번호는 0 이상만 들어갑니다.

### 9.2 승인 내용과 검토 기록 (007)

내용 확인을 저장할 때 서버는 한 트랜잭션에서 다음을 합니다(현재 백엔드 `back-end/reviews.py`와 같은 순서. 2026-12-24 PR #41부터 백엔드도 2·3번을 이 wisync 표에 씁니다).

1. 9.1처럼 `revision`을 올립니다.
2. 승인일 때만 `approved_outlines`에 올라간 번호와 outline을 넣습니다. 영상·퀴즈는 이 내용으로 만들고, 생성의 `manual_revision`에도 같은 번호를 넣습니다.
3. 바뀐 내용을 `review_logs`에 한 줄씩 넣습니다. 승인 줄은 `step`이 비어 있습니다.

예시(가짜 값, 관리자 계정 번호 2가 3번 내용을 승인해 4가 된 경우):

```sql
UPDATE wisync.manuals SET outline = '[...]'::jsonb, status = 'approved', revision = revision + 1
WHERE manual_id = 1 AND revision = 3 RETURNING revision;                 -- 4
INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (1, 4, '[...]'::jsonb);
INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action, step, title, item, old_value, new_value)
VALUES (1, 4, 2, '수정', 2, '가짜 단계', '설명', '옛 값', '새 값'),
       (1, 4, 2, '승인', NULL, '', '', '', '');
```

- 승인 내용과 검토 기록은 고치지 않습니다. 앱 역할은 이 두 표에 SELECT·INSERT만 있어 **직접** 고치거나 지울 수 없습니다(백엔드도 UPDATE·DELETE를 하지 않음). FK가 CASCADE라서 매뉴얼 행을 지우면 그 매뉴얼의 승인 내용·검토 기록(그리고 생성, 콘텐츠, 점수, 시청 기록)도 함께 지워지므로, **2026-12-29부터 앱 역할에서 `manuals` DELETE를 회수했습니다**(3.1의 4번, `check_postgres_app_manuals`로 확인). 앱이 매뉴얼을 지우려 하면 42501(권한 없음)로 막히고 기록은 남습니다. 지금 백엔드의 작업 삭제는 매뉴얼 행을 지우지 않고 표시만 하므로 영향이 없습니다(5장). 정말 지울 때는 백업과 승인 뒤 스키마 소유자로 지웁니다.
- 검토 기록을 남긴 계정은 지울 수 없습니다. 계정은 이용 정지로 처리합니다.
- `action`은 정해진 여섯 낱말만 받습니다. 백엔드가 낱말을 바꾸면 새 마이그레이션이 필요합니다.

**단계 지우기·순서 바꾸기 기록 (2026-12-29 PR #94 `380f05c`부터).** 직접 수정 화면(`edit.js`)에서 단계를 지우거나 차례를 바꿔 저장하면, 백엔드(`back-end/reviews.py`, origin/develop `7ba1b0c`, 다른 팀원 담당)가 같은 저장 번호로 아래 줄을 넣습니다. DB 구조는 바뀌지 않았습니다(새 칸·새 낱말 없음, `manuals.outline` UPDATE와 `review_logs` INSERT만, 둘 다 기존 앱 권한).

| 한 일 | `action` | `step` | `item` | `old_value` | `new_value` | `reason` |
| --- | --- | --- | --- | --- | --- | --- |
| 단계 지우기 (`reviews.py:78-86`) | `수정` | **지우기 전** 번호 | `단계 지우기` | 지운 단계의 글 전체(`제목: …`, `작업 설명: …`, `원문 근거: …`, `원문 위치: …`처럼 칸 이름과 값을 줄마다) | 빈 글자 | 지우는 이유(필수) |
| 순서 바꾸기 (`reviews.py:126-127`) | `수정` | **저장 뒤** 번호 | `단계 순서` | 예: `3단계`(옮기기 전 번호) | 예: `1단계`(옮긴 뒤 번호) | 빈 글자 |
| 지운 단계에 남아 있던 확인할 항목 (2026-12-31 `eb1f4ac`부터, `6d94267` `reviews.py:240`) | `수정` | **지우기 전** 번호 | `지운 단계의 확인할 항목` | 확인할 항목 하나(예: `토크 값 확인`). 항목마다 한 줄 | 빈 글자 | 그 항목을 보류했으면 보류한 까닭, 아니면 빈 글자 |
| 지운 단계의 그림 번호 (2026-12-31 `73e3c2d`부터, origin/develop `db46b51` `reviews.py:251-252`) | `수정` | **지우기 전** 번호 | `지운 단계의 그림 번호` | 지운 단계의 그림 번호를 `, `로 이은 글(예: `12, 15`). 2026-12-31 `04b2e9c`부터, 관리자가 그림을 일부러 모두 뺀 단계(`no_pictures`가 참)를 지우면 `그림을 모두 뺌`(`reviews.py:31` `ALL_OUT`). 그림이 없고 일부러 뺀 것도 아니던 단계는 이 줄이 없음 | 빈 글자 | 빈 글자 |
| 그림 번호 바꾸기 (`30fb20b`부터, `db46b51` `reviews.py:332-333`) | `수정` | **저장 뒤** 번호 | `그림 번호` | 바꾸기 전 번호들(예: `4, 1`, 없었으면 빈 글자) | 바꾼 뒤 번호들(모두 뺐으면 빈 글자) | 빈 글자 |
| 되살리지 못한 그림 번호 (2026-12-31 `04b2e9c`부터, `db46b51` `reviews.py:32`, `:330-331`) | `수정` | **저장 뒤** 번호 | `되살리지 못한 그림 번호` | 지운 단계들에서 돌아온 번호가 50개를 넘어 넣지 못한 번호들을 `, `로 이은 글 | 빈 글자 | 빈 글자 |

단계를 지울 때의 새 두 줄은 같은 저장 번호에서 `단계 지우기` 줄 **바로 다음**에 `지운 단계의 확인할 항목` 줄들, 그다음 `지운 단계의 그림 번호` 줄 순서로 들어갑니다(그림 번호 바꾸기 줄은 그 단계의 다른 고침 줄과 함께 들어감)(2026-12-31 임시 PostgreSQL 19, `9d4a325` 사본, 앱 계정으로 확인).

**지운 단계의 그림 번호 기록 이름이 바뀌었습니다(2026-12-31 `73e3c2d`).** 그 전(`30fb20b`~`6d94267`)에는 단계를 지울 때도 `item`을 `그림 번호`로 적었습니다. 그래서 **같은 `그림 번호`라도 옛 기록에는 "지운 단계의 번호"와 "번호 바꾸기"가 섞여 있습니다.** 옛 기록에서 지운 단계의 번호를 찾으려면 같은 저장 번호(`revision`)·같은 `step`의 `단계 지우기` 줄 뒤에 오고 `new_value`가 빈 글자인 `그림 번호` 줄을 봅니다. 기록은 고치지 않으므로(앱은 SELECT·INSERT만) 옛 줄의 이름은 그대로 남습니다. DB 변경은 필요 없습니다(`item`은 자유 글). 2026-12-31 `04b2e9c`에서 더해진 값 `그림을 모두 뺌`과 기록 이름 `되살리지 못한 그림 번호`도 같은 자유 글이라 DB 변경이 없습니다(코드 읽기). `action`은 007의 여섯 낱말 가운데 `수정`이고, `item`·`old_value`·`new_value`·`reason`은 길이 제한이 없는 글이라 DB 변경은 필요 없습니다(007의 CHECK는 `action`·`revision`·`step`에만 있음).

읽는 법:
1. **단계 삭제는 `action`이 `수정`으로 기록됩니다.** 007의 CHECK(`단계 추가`, `수정`, `확인`, `보류`, `원문과 다른 값 확정`, `승인`)에 `단계 삭제`가 없어, 백엔드가 `수정`으로 적고 `item`으로 구분합니다(`reviews.py:84` 주석). 지우기만 찾으려면 `action = '수정' AND item = '단계 지우기'`로 고릅니다. `단계 삭제`를 바로 넣으면 SQLSTATE 23514 `review_logs_action_check`로 막힙니다(2026-12-29 임시 PostgreSQL 19에서 확인).
2. **같은 저장 번호 안에서 지운 줄의 `step`은 옛 번호, 다른 줄의 `step`은 새 번호입니다.** 예: 4단계 중 2단계를 지우고 3단계를 맨 앞으로 옮기면, `('수정', 2, '나', '단계 지우기')`의 2는 지우기 전 번호이고, `('수정', 1, '다', '단계 순서', '3단계', '1단계')`의 1은 저장 뒤 번호입니다(같은 revision). 검수기록.csv의 "단계" 칸도 같으므로, 지운 줄의 번호를 저장 뒤 단계와 맞춰 보지 마세요. 지운 단계의 원래 내용은 그 줄의 `old_value`에 있습니다.
3. 앞 단계를 지우거나 새로 넣어 번호만 밀린 단계는 `단계 순서` 줄을 남기지 않고, 실제로 다른 단계와 앞뒤가 바뀐 단계만 남깁니다(`reviews.py:63-67`의 `moved`).
4. 저장 요청에서 빠졌는데 지운다고 하지 않은 단계가 있으면 저장하지 않습니다(409 `…단계를 찾지 못했어요.`, `reviews.py:59`). 모든 단계를 지우거나(400) 이유 없이 지우면(400) 저장하지 않습니다(origin/develop `9f94761` 기준 `reviews.py:90·82`). 2026-12-29 PR #101(`533b24c`)부터는 **지운다고 보낸 단계 번호를 같은 요청의 저장할 단계에 다시 쓰면** 400 `지운 단계가 저장할 내용에 그대로 있어요. 화면을 새로 고친 뒤 다시 해 주세요.`로 저장하지 않습니다(`reviews.py:87-88`. 전에는 그 단계가 새 단계로 저장되며 확인할 항목이 빠졌음). 2026-12-29 `1434069`(develop PR #108)부터는 **확인할 항목(`issues`)이 남은 단계를 지우면서, 같은 요청에서 원문 위치(`locator`)와 원문 근거(`quote`)가 같은 새 단계(번호 0 등 옛 단계와 짝이 없는 단계)를 넣으면** 400 `지운 N단계에 확인할 항목이 남아 있어서 같은 원문으로 새 단계를 넣을 수 없어요. "지운 단계 되돌리기"를 눌러 그 단계를 고치고, 새로 넣은 단계는 지워 주세요.`로 저장하지 않습니다(`reviews.py:92-98`). 원문 근거는 `values.flat`으로 맞춰 비교하므로 띄어쓰기·줄바꿈·`|`·대소문자·전각/반각(NFKC)·토크 단위 표기(`N·m`과 `Nm` 등)만 다른 것도 같은 원문으로 봅니다. 원문 위치는 앞뒤 공백만 빼고 비교합니다. 확인할 항목이 없던 단계는 지우고 같은 글을 새로 넣어도 되며, 이때는 `단계 지우기`와 `단계 추가` 두 줄이 남습니다. 확인할 항목 검사는 한 번의 저장 요청 안뿐입니다. 2026-12-30 `5f4040d`(develop PR #109)부터는 **지운 뒤 저장하고 다음 저장에서 같은 원문(지운 글자 단계와 원문 줄이 겹치는 근거)을 새 단계로 넣으면, 제목과 주의사항이 지운 단계와 같을 때만 저장됩니다.** 다르면 400 `N단계는 지운 단계와 같은 원문을 써요. 제목과 주의사항은 지운 단계와 똑같이 적어 주세요. …`로 저장하지 않습니다(`check_returned`, `reviews.py:141-154`. 지운 단계는 아래 6번처럼 `review_logs`에서 읽음). 같을 때 저장되면 `단계 추가` 줄의 `reason`이 `있던 단계의 제목으로 같은 원문을 다시 넣음`입니다(`reviews.py:27·251`). 2026-12-31 `eb1f4ac`부터는 **이때 지운 단계에 남아 있던 확인할 항목과 보류도 다시 붙습니다.** 지울 때 `지운 단계의 확인할 항목` 줄(위 표)을 남기고, 다음 저장에서 같은 원문을 쓰는 단계를 넣으면 그 줄을 읽어 항목을 되돌립니다(`gone_checks`·`returned_checks`, `6d94267` `reviews.py:135-166`, `:278-281`). 되돌린 항목은 그 저장에서 풀 수 없고, 확인하기 전에는 승인되지 않습니다. 2026-12-31 임시 PostgreSQL 19(`6d94267` 사본, 앱 계정)에서 확인: `토크 값 확인`이 남은 단계를 지워 저장 → 다음 저장에서 같은 제목·원문으로 다시 넣음 → 그 단계의 `issues`가 `['토크 값 확인']`, 승인 → 409 `아직 확인하지 않은 항목이 1개 있어요.`(9차 검토의 "확인 없이 승인" 문제가 고쳐짐). 2026-12-31 `73e3c2d`부터는 **지운 단계의 그림 번호도 같은 방법으로 돌아옵니다.** 지울 때 남긴 `지운 단계의 그림 번호` 줄을 읽어, 같은 원문으로 다시 넣은 단계의 `pictures`에 더합니다. 화면이 번호를 보내지 않으면 돌아온 번호만, 새로 고른 번호를 보내면 그 **뒤에** 돌아온 번호를 붙이고 겹친 번호는 하나만 남깁니다(`returned_checks`, `9d4a325` `reviews.py:154-170`, `:281-283`). 같은 단계를 여러 번 지웠으면 마지막에 지운 때의 번호만 봅니다(그때 번호가 없었으면 아무것도 돌아오지 않음). 2026-12-31 `04b2e9c`부터는 돌아올 번호를 읽을 때 **이 매뉴얼의 그림 번호만** 남기고, 숫자가 아니거나 다른 매뉴얼의 번호는 말없이 건너뜁니다(`db46b51` `reviews.py:138-158`, 특히 `:154`. 그 전에는 다른 매뉴얼 번호면 400, 숫자가 아니면 500). 기록 한 줄 때문에 저장이 막히지 않게 한 것이고, 건너뛴 번호를 관리자에게 알리지는 않습니다(다른 팀원 담당, 확인 필요). **`73e3c2d` 전에 지운 단계(기록이 `그림 번호`인 것)의 번호는 돌아오지 않습니다.** 백엔드가 `그림 번호` 줄은 읽지 않기 때문이고, 그런 단계는 번호를 다시 골라야 합니다. **50개 넘음(2026-12-31 `04b2e9c`부터, `reviews.py:288-294`, 코드 읽기)**: 돌아온 번호만으로 50개를 넘으면 앞의 50개만 돌아오고 나머지는 `되살리지 못한 그림 번호` 기록(위 표)으로 남습니다. 돌아온 번호와 화면이 보낸 번호를 합쳐 50개를 넘으면 400 `N단계에 지운 단계의 그림 M개가 돌아와서 그림이 모두 K개예요. 한 단계에는 50개까지 넣을 수 있어요. 이 단계의 원문 그림에서 J개를 빼고 다시 저장해 주세요.`로 저장하지 않습니다(그 전에는 앞의 50개만 남겨 돌아온 번호가 알림 없이 빠졌음). 또 그림이 모두 빠진 단계의 `no_pictures`는 서버가 정합니다: 있던 그림이 있었거나, 전에 일부러 뺐거나, 돌아온 지운 단계가 `그림을 모두 뺌`이면 참(`:296`). 위 400·409는 모두 저장 전에 막히므로 아무 기록도 남지 않습니다(검사 뒤 `reviews.py:309`의 `store.tx()`로 저장). 표의 줄 번호는 `7ba1b0c` 기준이며, origin/develop `9f640c5`에서는 단계 지우기 `reviews.py:185-192`, 순서 바꾸기 `reviews.py:252-253`, 이 4번의 검사는 409 `reviews.py:67`, 모두 지우기 400 `:196`, 이유 없음 400 `:189`, 같은 번호 재전송 400 `:193-194`, 확인할 항목 400 `:200-205`입니다.
5. 지운 단계의 글은 `review_logs`에만 남고 `manuals.outline`에서는 사라집니다. 그 전에 승인한 적이 있으면 승인 내용(`approved_outlines`)의 예전 저장 번호 행에는 지우기 전 내용이 그대로 있습니다(쌓기만 하는 표).
6. **`review_logs`는 감사 기록이면서 저장 검사의 입력입니다(2026-12-30 `5f4040d`부터).** 백엔드는 저장할 때마다 그 매뉴얼의 `action = '단계 추가'` 줄과 `item`이 `단계 지우기`·`원문 근거`·`원문 위치`인 줄을 읽습니다(`reviews.py:288-289`, 인덱스 `review_logs_by_manual`이 이 조회에 맞음). 2026-12-31 `eb1f4ac`부터는 `지운 단계의 확인할 항목` 줄도 읽어, `단계 지우기` 줄 **바로 뒤에 이어진** 이 줄들을 그 지운 단계의 확인할 항목(`old_value`)과 보류 까닭(`reason`)으로 봅니다(`6d94267` `reviews.py:135-148`, 조회 `:346-347`). 2026-12-31 `73e3c2d`부터는 `지운 단계의 그림 번호` 줄도 읽어, 바로 앞 `단계 지우기` 줄의 그림 번호로 봅니다(`db46b51` `reviews.py:138-158`, 조회 `:366-367`). 이 줄의 `old_value` 형식(`12, 15` 또는 `그림을 모두 뺌`)도 백엔드와의 약속입니다. `73e3c2d`~`9d4a325`에서는 손으로 다른 글(예: `12,x`)을 넣으면 그 매뉴얼은 저장할 때마다 서버 오류(500, `ValueError`)가 났습니다(임시 PostgreSQL 19에서 재현). 2026-12-31 `04b2e9c`부터는 글 안에서 앞뒤가 글자·`.`·`-`로 이어지지 않은 1~19자리 숫자만 골라 이 매뉴얼의 그림 번호인 것만 쓰므로 500이 나지 않습니다(2026-12-31 임시 PostgreSQL 19, `60bfc3f` 사본, 앱 계정으로 `gone_checks`를 직접 불러 확인: `1, 망가진 값, 99999999999999999999, 4`(4는 다른 매뉴얼의 번호) → `[1]`, 오류 없음). `그림 번호` 줄은 읽지 않으므로 그 사이에 끼어도 결과가 바뀌지 않습니다. 그리고 `old_value`·`new_value`를 다시 칸으로 나눠(`read_fields`, `reviews.py:83-93`) 지운 단계의 제목·주의사항·원문을 알아냅니다(`gone_steps`, `:117-138`). 그래서 `old_value`·`new_value`의 형식이 백엔드와의 약속입니다. 형식은 칸마다 한 줄씩 `칸 이름: 값`(칸 이름은 `제목`, `작업 설명`, `부품`, `공구`, `규격`, `적용 조건`, `방향`, `주의사항`, `원문 근거`, `원문 위치` 순서, 빈 칸은 뺌)이고, 값 안의 줄바꿈은 다음 줄을 두 칸 들여써서 적습니다(`fields_text`, `:78-80`). **기록 줄을 손으로 고치거나 지우지 마세요.** 지우면(소유자 권한이 있어야 가능) 지운 단계의 제목 검사가 빠지고, 고치면 다른 제목을 요구하는 400이 날 수 있습니다. 앱 역할은 SELECT·INSERT만 있어 서버가 기록을 고치지는 않습니다.
7. **글자로 읽은 단계의 제목과 주의사항은 고칠 수 없습니다(2026-12-30 `5f4040d`부터).** 고치면 400 `N단계의 제목은(주의사항은) 원문 글자를 그대로 가져온 것이라 고칠 수 없어요. …`입니다. 그림에서 읽은 단계(원문 위치가 `PDF n쪽 이미지 판독`으로 끝나고 같은 쪽의 글자로 읽은 글에 근거가 없는 단계)는 화면의 "판독 고치기"(요청의 `fix_reading`)로만 고칠 수 있습니다. 판독 고치기 없이 고치면 400이고, 판독을 고치면서 원문 위치·근거를 함께 바꿔도 400, 글자 단계와 그림 단계 사이에서 원문 위치를 옮겨도 400입니다(`check_locked`, `reviews.py:157-173`). 판독을 고쳐 저장하면 `('수정', 단계, 제목, '제목' 또는 '주의사항', 옛 값, 새 값)` 줄의 `reason`이 `이미지 판독 오류 정정`입니다(`reviews.py:255`). DB 구조는 바뀌지 않았습니다(새 칸 없음, `action`은 007의 여섯 낱말 그대로, `reason`은 자유 글).

2026-12-31 임시 PostgreSQL 19(저장소 밖, origin/DB `9d4a325` = develop `2dc5aa8`의 `back-end/` 사본, 앱 계정, 가짜 매뉴얼, `reviews.review`를 직접 부름)에서 그림 번호 되살리기 19개를 확인했습니다: 지우면 `('수정', '지운 단계의 그림 번호', '12, 11', '')` 한 줄, 번호를 보내지 않고 다시 넣으면 `[12, 11]`이 돌아오고 기록 `('수정', '그림 번호', '', '12, 11')`, 새 번호 13을 보내며 다시 넣으면 `[13, 11, 12]`. 옛 이름 `그림 번호`로 바꿔 둔 기록은 돌아오지 않고(`[]`), 그 뒤 새 이름으로 지운 것은 돌아옴. 여러 번 지우고 넣으면 마지막 것만, 번호를 모두 뺀 뒤 지우면 `[]`, 되살아난 단계에서 번호를 바꾸고 다시 저장해도 옛 번호가 다시 붙지 않음, 두 단계를 함께 지우고 함께 넣으면 각자 자기 번호. 보낸 50개 + 돌아온 3개 → 50개(돌아온 3개가 빠짐, 오류 없음), 보낸 1개 + 돌아온 50개 → 50개(돌아온 것 중 마지막 하나가 빠짐). 다른 매뉴얼의 번호로 바꿔 둔 기록 → 400 `1단계의 그림이 이 매뉴얼에 없어요. …`, 저장 번호 그대로. **이 세 결과는 `9d4a325` 때의 것이고 `04b2e9c`부터 바뀌었습니다**(위 4번: 50개 넘음은 400 또는 `되살리지 못한 그림 번호` 기록, 다른 매뉴얼의 번호는 건너뜀). 새 동작 가운데 다른 매뉴얼 번호 건너뛰기는 시험했고(6번), 50개 넘음은 코드만 읽었습니다(백엔드 시험 `back-end/tests/test_pictures.py`의 `test_too_many_returned_pictures`·`test_returned_pictures_alone_over_the_limit`가 있으나 실행하지 않음, **미검증**).

2026-12-30 9차 검토에서 임시 PostgreSQL 19(origin/develop `41216a7` 사본, 백엔드는 `9f640c5`와 같음, 앱 계정, 가짜 단계)에서 `reviews.py` 원문으로 확인: 글자 단계 제목·주의사항 고침 → 400, 그림 단계 제목을 판독 고치기 없이 → 400, 판독 고치기로 → 저장, 기록 `('수정', 5, '마 고침', '제목', '이미지 판독 오류 정정')`. 1차 저장에서 2단계를 지우고 2차 저장에서 다른 제목으로 같은 원문을 넣음 → 400, 같은 제목 → 저장, 기록 `('단계 추가', 2, '나', '', '있던 단계의 제목으로 같은 원문을 다시 넣음')`. 권한 오류·제약 위반 없음.

2026-12-29 임시 PostgreSQL 19(origin/develop `7ba1b0c` 사본, 앱 계정, 가짜 단계)에서 `reviews.py`의 함수와 SQL 원문으로 확인: 지우기(2)+순서 [3,1,4] 저장 → `UPDATE 1`, 기록 `('수정', 2, '나', '단계 지우기', 43자, '', '중복 단계')`, `('수정', 1, '다', '단계 순서', '3단계', '1단계', '')`, 단계 수 3. 화면 동작과 앞으로의 낱말 변경(`단계 삭제`를 새 마이그레이션으로 더할지)은 다른 팀원 담당, 확인 필요입니다.

### 9.3 백엔드의 `wisync_server` 표 (2026-12-28 PR #60 `9ccbbaa` 기준)

백엔드(`back-end/tables.sql`, 다른 팀원 담당)는 켤 때 `wisync_server` 스키마를 만들고, wisync에 자리가 없는 값만 둡니다. 예전에 `wisync_server`에 두던 값은 PR #41(`854a71f`)부터 007의 자리로 옮겨 직접 씁니다.

**상태(2026-12-24 확인): 옮기기 끝남.** `tables.sql`은 켤 때 예전 표·칼럼이 남아 있으면 한 번만 wisync로 복사하고 예전 것을 지웁니다(한 묶음이라 하나라도 못 옮기면 아무것도 지우지 않음). 이미 옮겼으면 아무것도 하지 않습니다. wisync에 표나 칼럼을 새로 만들지는 않습니다. 임시 PostgreSQL 19에서 예전 모양의 값을 넣고 켜 보니 다섯 가지 모두 옮겨졌고, 두 번째로 켜도 그대로였습니다.

| 예전 `wisync_server` 자리 | 지금 쓰는 자리 |
| --- | --- |
| `approved_outlines` | `wisync.approved_outlines` (예전 표는 지움) |
| `review_logs` | `wisync.review_logs` (`review_log_id` 순서대로 복사, 새 번호. 예전 표는 지움) |
| `generation_work.revision` | `wisync.generations.manual_revision` (예전 칼럼은 지움) |
| `generation_work.scene_times` (`{"장면 번호": [시작, 끝]}`) | `wisync.video_scenes.start_seconds`, `end_seconds` (예전 칼럼은 지움) |
| `result_details` | `wisync.content_results.details` (예전 표는 지움) |
| `video_views` (2026-12-28 PR #60부터) | `wisync.video_watches` (008. 예전 표는 지움, 9.4절) |

지금 `wisync_server`에 남는 표(앱 역할은 SELECT·INSERT·UPDATE, `tables.sql`이 줌. DELETE는 2026-12-29 PR #83 `47aaa28`부터 `tables.sql:106`이 회수, 3.1의 4번):

| 표 | 칼럼 | 쓰는 곳 |
| --- | --- | --- |
| `manual_work` | `manual_id`(PK, FK manuals CASCADE), `mode`(llm·sample), `sections`(원문 글. 2026-12-30 `5f4040d`부터 스캔한 쪽을 AI가 그림으로 읽은 글도 `{locator: 'PDF n쪽 이미지 판독', text}`로 들어감, `back-end/manuals.py:345`, 문서 하나에 300쪽까지 `:19`), `deleted_at`, `deleted_by`(FK user_accounts RESTRICT) | 변환, 내용 확인 대조(그림에서 읽은 단계인지도 이 글로 판단, `manuals.py:82-87`의 `read_from_image`), 작업 삭제(행은 지우지 않고 표시만) |
| `generation_work` | `generation_id`(PK, FK generations CASCADE), `replaced` | 새 게시본에 밀린 자료 표시(owner 결정으로 wisync에 두지 않음) |
| `step_embeddings` | `manual_id`(FK manuals CASCADE), `step_no`(1 이상), `text_hash`, `model_digest`, `embedding`(`real[]`, 1개 이상), PK `manual_id`+`step_no` | AI 검색용 단계 임베딩 캐시(AI `hybrid.py:55,73`이 읽고 씀, 9.5절) |

주의:
- 예전 값이 007 제약에 맞지 않으면(예: 여섯 낱말이 아닌 검토 동작, 끝이 시작보다 앞선 장면 시간) 켤 때 `tables.sql`이 CHECK 위반으로 멈추고 아무것도 옮기지 않습니다(임시 DB에서 확인). 서버도 켜지지 않으므로 백엔드 담당과 값을 고친 뒤 다시 켭니다(12장).
- 운영 DB는 2.3절 결정대로 `WISYNC_MIGRATION_DATABASE_URL`을 비워 두므로 `tables.sql`도 자동으로 실행되지 않습니다. 그러면 `wisync_server` 표(`step_embeddings`, `deleted_at` 칼럼 포함)가 만들어지지 않거나 예전 `video_views`가 옮겨지지 않은 채 남아 백엔드가 동작하지 않습니다. 운영 DB에서는 3.7절 순서대로 백업과 승인 뒤 `migrate`·권한 파일 다음에 스키마 소유자로 `back-end/tables.sql`을 실행해야 합니다(실행 절차는 다른 팀원 담당, 확인 필요).
- 결정(2026-12-24 owner): 작업 삭제 표시(`deleted_at`, `deleted_by`)는 `wisync_server.manual_work`에 그대로 두고 wisync로 옮기지 않습니다.
- ~~결정(2026-12-24 owner): 영상 시청 기록(`video_views`)은 퀴즈 조건 확인용으로 `wisync_server`에 두는 것을 인정합니다.~~ → **같은 날 바뀜(owner 요청 "기록과 시청 위치를 저장할 자리가 필요")**: 시청 기록과 시청 위치를 wisync의 `video_watches`(008)에 둡니다. 백엔드는 2026-12-28 PR #60(`9ccbbaa`)에서 값을 옮기고 새 표를 쓰도록 바뀌었습니다(9.4절).
- 결정(2026-12-28 owner "임베딩 표만 지우게 고치기"): AI 검색용 임베딩은 `wisync_server.step_embeddings`에 그대로 두고, 009가 wisync에 만든 같은 뜻의 빈 표는 010에서 지웁니다(9.5절).

### 9.4 영상 시청 기록과 시청 위치 (`video_watches`, 008)

직원이 교육영상을 열면 한 줄이 생기고, 보는 동안 위치가 바뀌며, 끝까지 보면 끝까지 본 때가 적힙니다. **사람 한 명 × 영상 하나 = 한 줄**입니다. 볼 때마다 줄을 쌓지 않습니다(화면에 시청 횟수나 시청 목록이 없어서. 확인 필요). 2026-12-28 PR #60(`9ccbbaa`)부터 백엔드(`back-end/courses.py`, 다른 팀원 담당)가 이 표를 읽고 씁니다. 관리자의 시청은 기록하지 않습니다.

| 칼럼 | 뜻 | 누가 언제 바꾸나 |
| --- | --- | --- |
| `account_id`, `content_id` | 누가(계정), 어느 영상(`content_videos`) | 처음 열 때만 넣음. 앱 역할은 바꿀 수 없음 |
| `opened_at` | 처음 연 때 | 처음 열 때만(넣을 때 기본값 지금). 앱 역할은 바꿀 수 없음. 지금 백엔드는 끝까지 봤는지 판단할 때 이 값을 쓰지 않음(아래 "끝까지 봤다고 인정하는 조건") |
| `position_seconds` | 이어 볼 위치(마지막으로 보던 곳, 초). 다시 열면 화면이 여기부터 틂 | 보는 동안(화면이 재생할 때, 5초마다, 창을 닫을 때 보냄). 끝까지 보면 0 |
| `seen_seconds` | 본 곳의 끝(초). 처음 볼 때 이보다 뒤로 건너뛰지 못함 | 보는 동안. 백엔드가 줄어들지 않게 계산해 저장 |
| `watched_at` | 끝까지 본 때. 이 값이 있어야 퀴즈를 풂 | 끝까지 봤을 때 한 번(`coalesce`로 처음 값 유지) |

**왜 이렇게 정했나**
- 주된 부모를 `content_videos`로 했습니다. 시청은 영상에 대한 기록이고, 퀴즈·게임 콘텐츠에는 붙을 수 없어야 하기 때문입니다(FK로 막음). 영상을 지우면 시청 기록도 함께 지워집니다(CASCADE). 백엔드는 생성 번호(`generation_id`)로 찾으므로 `contents`를 거쳐 찾습니다(아래 SQL).
- 계정은 '참조'이고 RESTRICT입니다. 계정은 지우지 않고 정지하는 규칙(5장)과 점수(`content_results`)와 같습니다. 백엔드의 예전 표(`video_views`)는 CASCADE였습니다.
- 위치 칸을 둘로 나눴습니다. 되감아 다시 보면 이어 볼 위치는 앞으로 가지만, 이미 본 곳까지는 계속 건너뛸 수 있어야 하기 때문입니다(`pkg.js`의 `seen`).
- 위치가 영상 길이(`content_videos.duration_seconds`)보다 큰지는 다른 테이블 값이라 DB가 검사하지 않습니다. 백엔드가 넣을 때 영상 길이와 실제로 볼 수 있었던 곳까지로 줄입니다(`courses.py`의 `position`).
- 매뉴얼의 생성을 새로 만들 때 백엔드가 지우는 예전 생성(`courses.py:160-175`(origin/develop `7ba1b0c`)의 `clean_old`: 게시되지 않았고, 밀린 자료도 아니고, 점수가 없는 생성)의 시청 기록은 영상과 함께 지워집니다(CASCADE, 임시 DB에서 확인). 점수는 지켜집니다. 이 동작이 맞는지는 다른 팀원 담당, 확인 필요.

백엔드가 쓰는 SQL(`origin/develop` `9ccbbaa`의 `back-end/courses.py`, 앱 역할. 요약):

```sql
-- 1) 영상을 열 때: 처음이면 한 줄, 이미 있으면 그대로
INSERT INTO wisync.video_watches(account_id, content_id)
SELECT %s, content_id FROM wisync.contents WHERE generation_id=%s AND content_kind='video'
ON CONFLICT DO NOTHING;

-- 2) 보는 동안(POST /courses/{key}/position): 줄을 잠그고 읽은 뒤, 백엔드가 계산한 위치와 본 곳의 끝을 저장
SELECT ... FROM wisync.video_watches w JOIN wisync.contents c ... JOIN wisync.content_videos v ... FOR UPDATE OF w;
UPDATE wisync.video_watches SET position_seconds=%s, seen_seconds=%s WHERE account_id=%s AND content_id=%s;

-- 3) 끝까지 봤을 때(POST /courses/{key}/watched): 본 곳의 끝이 영상 길이의 95% − 2초 이상일 때만. 처음 값 유지, 위치는 0
UPDATE wisync.video_watches w SET watched_at=coalesce(w.watched_at, now()), position_seconds=0
FROM wisync.contents c JOIN wisync.content_videos v ON v.content_id = c.content_id
WHERE c.content_id = w.content_id AND w.account_id=%s AND c.generation_id=%s
  AND (w.watched_at IS NOT NULL OR w.seen_seconds >= coalesce(v.duration_seconds, 0) * 0.95 - 2);

-- 4) 이 사람이 끝까지 본 생성 목록(퀴즈 잠금 풀기)
SELECT c.generation_id AS id FROM wisync.video_watches w JOIN wisync.contents c ON c.content_id = w.content_id
WHERE w.account_id=%s AND w.watched_at IS NOT NULL;
```

예상 결과: 1)은 처음에 `INSERT 0 1`, 다시 열면 `INSERT 0 0`. 2)는 `UPDATE 1`. 3)은 끝까지 보지 않았으면 `UPDATE 0`(백엔드가 "영상을 끝까지 본 뒤에 퀴즈를 풀 수 있어요."로 거절), 보았으면 `UPDATE 1`. 4)는 끝까지 본 생성 번호 목록. `check_postgres_010`이 이 SQL을 그대로 복사해 010 적용 뒤 DB에서 앱 역할로 시험합니다.

**끝까지 봤다고 인정하는 조건(2026-12-28 고침, 2026-12-29 줄 번호를 origin/develop `f0d9420`의 `back-end/courses.py`에 맞춤, 다른 팀원 담당. 조건 자체는 `a567e57` 때와 같음).** 백엔드는 `opened_at`(처음 연 때)이 아니라 **`seen_seconds`(본 곳의 끝)** 로 판단합니다.

1. 보는 동안(`position`, 428~448줄): 아직 끝까지 본 적이 없으면, 저장할 위치를 "이번에 보기 시작할 때 저장돼 있던 `seen_seconds`(435줄) + 그 뒤 실제로 흐른 시간 × 2(가장 빠른 재생 속도 `FASTEST`, 401줄) + 2초"까지로 줄입니다(`reachable`, 414~421줄, 444줄). 시간은 DB가 아니라 서버 메모리에서 재고, 위치 소식이 60초(`GAP`, 402줄) 넘게 없으면 그 사이는 본 것으로 치지 않습니다. 서버를 다시 켜면 저장된 `seen_seconds`부터 다시 잽니다. `seen_seconds`는 줄어들지 않습니다.
2. 끝까지 봤을 때(`watched`, 451~465줄): `seen_seconds`가 영상 길이의 95% − 2초 이상일 때만 `watched_at`을 적습니다(위 3번 SQL). 그래서 영상을 열자마자 "끝까지 봤다"고 보내도 `seen_seconds`가 모자라 `UPDATE 0`이 되고 거절됩니다. 이 조건에는 예외가 두 가지 있습니다(461줄 `w.watched_at IS NOT NULL OR w.seen_seconds >= coalesce(v.duration_seconds, 0) * 0.95 - 2`, 코드 읽기만 함).
   - **이미 끝까지 본 적이 있으면**(`watched_at`이 있으면) `seen_seconds`와 상관없이 다시 받습니다(`UPDATE 1`). `watched_at`은 처음 값 그대로 두고(`coalesce`), 위치만 0으로 바꿉니다. 끝까지 본 뒤에는 1번의 위치 제한도 하지 않습니다(443줄).
   - **영상 길이(`content_videos.duration_seconds`)가 비어 있으면**(NULL, 004에서 허용) 길이를 0으로 쳐서 기준이 −2초가 되므로, 열기만 해도 바로 끝까지 본 것으로 받습니다. 같은 이유로 길이가 약 2.1초 이하인 영상도 바로 받습니다. 지금 백엔드는 영상을 만들 때 길이를 늘 넣으므로(`back-end/llm.py` 66줄 `ge=0.01`. `courses.py` 94줄은 mp4 파일에서 읽은 실제 길이를 쓰고, 읽지 못하면 `llm.py` 값을 씀. 134줄에서 저장) 실제로는 생기지 않습니다. 손으로 넣은 데이터나 다른 프로그램이 길이를 비우면 생길 수 있습니다.
   - 관리자 계정은 시청을 기록하지 않습니다(432~433줄, 455~456줄).

예전 설명("`opened_at`으로 연 지 얼마 안 된 요청을 거름")은 지금 코드와 다릅니다. `opened_at`은 지금 기록으로만 남습니다(`back-end/tables.sql`이 예전 값을 옮길 때 이른 쪽을 남기는 데에만 씀).

**예전 값 옮기기(끝남)**: 백엔드 `tables.sql`(`9ccbbaa`, 33~55줄)은 켤 때 `wisync_server.video_views`가 남아 있으면 한 묶음으로 `video_watches`에 옮기고 예전 표를 지웁니다. 영상을 찾을 수 없는 기록이 있으면 `영상이 없는 생성의 시청 기록이 N줄 있어 아무것도 옮기지 않았습니다.`로 멈추고 아무것도 옮기거나 지우지 않습니다. 이미 같은 사람·영상 줄이 있으면 처음 연 때와 끝까지 본 때는 이른 쪽, 본 곳의 끝은 큰 쪽을 남기고, 끝까지 본 기록의 본 곳의 끝은 영상 길이로 채웁니다(예전 표에는 위치가 없음). 예전 표가 없으면 아무것도 하지 않습니다. 2026-12-28 임시 PostgreSQL 19에서 예전 백엔드(`f2dc585`)로 만든 `video_views`에 가짜 기록을 넣고 010이 든 코드로 켜 보니, 기록이 `video_watches`로 옮겨지고(본 곳의 끝 = 영상 길이, 끝까지 본 때 그대로) `video_views`가 지워졌습니다.

### 9.5 AI 검색용 단계 임베딩 (`wisync_server.step_embeddings`)

관리자의 질문하기(`ask.js`)에서 AI 코드(`ai/ai/hybrid.py`, AI 담당)는 키워드 검색과 함께 **의미 검색**을 합니다. 단계 글마다 **임베딩**(뜻을 1024개쯤의 숫자로 바꾼 목록)을 만들어 질문의 임베딩과 비교합니다. 만드는 데 시간이 걸리므로 한 번 만든 값을 표에 저장해 두고 다시 씁니다(**캐시**). 화면에는 보이지 않습니다.

**어디에 두나(2026-12-28 owner 결정 "임베딩 표만 지우게 고치기")**: 백엔드 `tables.sql`(93줄)이 만드는 `wisync_server.step_embeddings`에 둡니다. AI는 이 표를 읽고(`hybrid.py:55`) 저장합니다(`hybrid.py:73`, 같은 매뉴얼·단계면 덮어씀). `check_db`도 이 표를 확인합니다. 009가 wisync에 만든 같은 뜻의 표(`wisync.step_embeddings`)는 어떤 코드도 쓰지 않아 늘 비어 있었으므로 010에서 지웠습니다. 백엔드·AI 코드는 바꾸지 않아도 되고, 값을 옮길 일도 없습니다.

| 칼럼 | 뜻 |
| --- | --- |
| `manual_id`, `step_no` | 어느 매뉴얼의 몇 번째 단계(지금 outline 순서, 1부터). PK. 매뉴얼을 지우면 함께 지워짐(CASCADE) |
| `text_hash` | 단계 글의 SHA-256(16진수). 글이 바뀌면 값이 달라져 AI가 다시 계산함 |
| `model_digest` | 임베딩 모델 파일의 지문(Ollama `/api/tags`의 `digest`). 모델을 바꾸면 예전 값을 쓰지 않음 |
| `embedding` | 숫자 목록 `real[]`(4바이트 실수, 1개 이상) |

참고:
- `wisync_server` 표의 CHECK는 `step_no > 0`과 `cardinality(embedding) > 0` 두 가지뿐입니다(009의 표에 있던 해시·지문 모양, 1~4096개, NaN 검사는 없음). 더 엄격하게 할지는 백엔드·AI 담당이 정합니다(다른 팀원 담당, 확인 필요).
- 임베딩은 다시 계산되는 값이라, 백업에서 복구하지 못해도 AI가 첫 검색 때 다시 만듭니다(그동안 첫 검색이 느려질 수 있음).
- pgvector 대신 기본 자료형 `real[]`을 쓰는 이유(2026-12-24 owner 결정 "real[]로 다시 짜기"): 설계 원칙 2(기본 포함 확장만), MSVC 설치 보류로 pgvector 빌드 불가, 비교(내적)는 Python에서 함.
- 009의 표 설계(칼럼 뜻, CHECK 이유)는 `database/migrations/postgresql/009_step_embeddings.sql`과 `docs/changelog.md`의 2026-12-24·2026-12-28 기록에 남아 있습니다.

### 9.6 백엔드의 켤 때 점검(`check_db`)이 보는 범위

백엔드 `back-end/check_db.py`(다른 팀원 담당, origin/develop `7ba1b0c` 20~36줄 `NEEDED`, 39~53줄 `USES`, 55줄부터 `OLD`, 69~90줄 `not_ready`, 160줄부터 `main`에서 확인. 2026-12-28 PR #72(`dbac949`)에서 권한 보는 방법이 바뀜)는 값을 바꾸지 않고 읽기만 합니다. `store.prepare`도 켤 때 같은 `not_ready`를 앱 계정으로 실행합니다. 2026-12-31 origin/develop `d9b6029`(`3d318ab` 포함) 기준 줄 번호: `NEEDED` 21줄, `USES` 41줄, `files`·`applied`·`not_applied` 72~87줄, `not_ready` 89~121줄, `main` 191줄부터.

- **적용 기록과 직원 관리 권한(2026-12-31 `d99bd7a`부터)**: `applied`(77~82줄)는 접속한 계정이 `wisync` 스키마 USAGE와 `schema_migrations.name` 칼럼 SELECT를 가졌을 때만 적용한 번호의 이름을 읽고, 아니면 "모름"으로 둡니다. 서버(`store.py`)는 소유자 주소가 있으면 `prepare`에서 소유자로 읽고, 없으면(회사 운영 방식) 앱 계정으로 읽어 코드가 모르는 번호(`refuse_unknown`)와 적용하지 않은 번호(`not_applied`)가 있으면 켜지지 않습니다. 앱 계정이 읽지 못하면 경고(`… 확인하지 못했어요.`)만 남기고 켜집니다. 그래서 앱 역할에 `name` 칼럼 SELECT를 줍니다(`grants/app.sql`, 3.1의 4번). `after`는 소유자로 접속하므로 늘 읽고, 모르는 번호를 `- <파일>을 이 코드가 몰라요. 최신 코드를 받아 주세요.`로 알립니다. `not_ready`는 앱 계정이 `wisync_directory_operator`를 `SET`으로 쓸 수 있는지(`pg_has_role(…, 'SET')`, 110~120줄)도 봅니다. 서버는 접속한 그 로그인을 보고, `after`(소유자 접속)는 `wisync_app_runtime`의 구성원인 로그인(`LOGIN`이 있고 슈퍼유저가 아닌 역할)을 **모두** 봅니다. 이 권한이 없는 로그인이 **하나라도 있으면** 로그인마다 `- 앱 서버 계정 <로그인>에 직원 관리 권한(wisync_directory_operator)이 없어요. (front-end/README.md의 "회사의 PostgreSQL 쓰기"에 있는 GRANT 한 줄)`을 알리고 1로 끝납니다. 서버를 켤 때도 같은 문구입니다. 앱 역할에 든 로그인이 하나도 없으면 `- wisync_app_runtime로 접속하는 앱 서버 계정이 없어요. (database/docs/manual 2.2절)`을 알립니다(develop `3d318ab`부터. 그 전 `d99bd7a`는 권한 있는 로그인이 하나라도 있으면 통과했고 문구에 이름이 없었음). 2026-12-31 임시 PostgreSQL 19에서 `d9b6029` 사본으로 확인한 것(`check_postgres_app_manuals` 9단계): 로그인 하나에 권한이 없음 → 그 이름을 알림, 로그인 둘 가운데 `wisync_app_b`에만 없음 → 그 이름만 알림(`문제가 1개 있어요.`), 직원 관리 역할을 `INHERIT TRUE, SET FALSE`로만 받은 로그인 → 권한 없음으로 알림, 둘 모두 `SET` 있음 → 통과, 앱 역할에 든 NOLOGIN 역할과 슈퍼유저 로그인 → 보지 않음(통과), 앱 역할에 든 로그인이 없음 → 위 문구로 멈춤.

- **보는 것**: `NEEDED`에 적힌 표·칼럼 16개(007의 다섯 자리, `manuals.revision`, `wisync_server`의 `manual_work`·`generation_work`·`step_embeddings`, 008의 `video_watches`의 `position_seconds`·`seen_seconds`·`watched_at`(앞의 둘은 `4f65561`부터), 011의 `video_scenes.caution`, 2026-12-31 `30fb20b`부터 013의 `manual_pictures.label`. `30fb20b` 전에는 15개. origin/develop `60bfc3f` `check_db.py:20-37`에서 16개 확인)가 있는지, `OLD`에 적힌 예전 자리(`video_views` 등)가 남아 있지 않은지, `USES`에 적힌 표 13개(`4f65561`부터 `contents`·`content_videos`, `30fb20b`부터 `manual_pictures` 포함, `:40-55`)의 스키마 USAGE와 권한이 있는지. `after`일 때는 마이그레이션 파일이 모두 적용됐는지도 봅니다.
- **권한을 보는 방법**: `USES`에 표마다 "표 전체에 필요한 권한"과 "UPDATE로 고치는 칼럼"을 적어 둡니다. 예: `generations`는 SELECT·INSERT·DELETE와 `status`·`finished_at`·`error_message`·`published_at`의 UPDATE, `contents`·`content_videos`는 SELECT·INSERT·UPDATE(표 전체, `clean_old`의 `FOR UPDATE` 잠금용), `video_watches`는 SELECT·INSERT와 `position_seconds`·`seen_seconds`·`watched_at`의 UPDATE, `video_scenes`·`content_results`·`approved_outlines`·`review_logs`·`manual_pictures`는 SELECT·INSERT만. `manual_pictures`의 자동 번호 시퀀스 USAGE는 보지 않지만, 번호는 `GENERATED ALWAYS AS IDENTITY`라 시퀀스 USAGE 없이도 넣을 수 있습니다(2026-12-31 임시 PostgreSQL 19에서 USAGE를 회수하고 앱 계정으로 `INSERT 0 1` 확인. `grants/app.sql`은 그래도 USAGE를 줌). 2026-12-31 `73e3c2d`는 `check_db.py`를 바꾸지 않았습니다(`NEEDED` 16개·`USES` 13개 그대로. `pictures.add`가 새로 원문 PDF를 읽지만 DB 권한은 그대로 `manuals` SELECT와 `manual_pictures` SELECT·INSERT). origin/DB `9d4a325` 사본으로 `store.prepare` 두 번(`not_ready` `[]`)과 `check_db.py after`(`표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.`, 결과 코드 0)를 확인했습니다. 2026-12-31 `6d0ce32`·`b66df62`·`04b2e9c`·`77d225b`(develop `db46b51`까지)도 `check_db.py`·`store.py`를 바꾸지 않았습니다. 새로 쓰는 SQL(`pictures.of_manual`·`ids`·`image`, `courses.removed_steps`의 `review_logs` SELECT)은 모두 이미 있는 SELECT·INSERT 권한 안이고, `db46b51` 사본으로 두 번 켜기와 `check_db.py after`를 다시 확인했습니다(3.3절 시험의 백엔드 사본). 표 권한은 `has_table_privilege`, 칼럼 UPDATE는 `has_column_privilege`로 **칼럼마다** 봅니다. 그래서 고치는 칼럼 하나의 UPDATE만 빠져도 `- wisync.video_watches 표를 쓸 권한이 없어요. (UPDATE position_seconds, UPDATE seen_seconds)`처럼 알리고 서버가 켜지지 않습니다(2026-12-29 임시 PostgreSQL 19에서 두 칼럼 UPDATE를 회수해 확인).
- **보지 않는 것**: `USES`에 없는 표(`user_accounts`, `employees`, `departments`, `account_sessions`, `content_games`, 퀴즈 표 등)의 권한, CHECK·FK·인덱스 모양. 그래서 이 점검이 통과해도 다른 표의 권한이 모자라면 그 기능을 쓸 때 오류가 납니다. 권한은 3.1의 4번 권한 파일로 줍니다. 운영자 역할의 권한(4.2절 사원 DELETE 포함)도 보지 않습니다. 권한을 늘리는 바꿈이라 점검 결과에는 영향이 없습니다(2026-12-29 develop `df89cb0` 사본 `check_db.py after` 통과).
- **매뉴얼·콘텐츠 표 DELETE 회수(2026-12-29)와의 관계**: 콘텐츠 표 여섯(`contents`~`quiz_choices`) 가운데 `contents`·`content_videos`만 `USES`에 있고(`4f65561`부터, SELECT·INSERT·UPDATE), 여섯 모두 DELETE는 요구하지 않습니다. DELETE를 요구하는 것은 `generations`뿐입니다(그래서 남김). `USES`의 `manuals`는 SELECT·INSERT와 `outline`·`status`·`error_message`·`revision`의 UPDATE만 요구하고 DELETE는 요구하지 않습니다(`f0d9420` `check_db.py:38`). 백엔드·AI 코드에도 `wisync.manuals`를 지우는 SQL이 없습니다(`git grep origin/develop`, AI 시험 파일이 스키마 소유자 `wisync_owner`로 지우는 것만 있음). 그래서 `grants/app.sql`에서 DELETE를 회수해도 서버는 켜집니다(임시 PostgreSQL 19에서 `f0d9420` 사본 `store.prepare` 두 번 `[]`, `check_db.py after` `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.` 확인). 예전 점검(모든 표에 SELECT·INSERT·UPDATE·DELETE 요구)이었다면 서버가 켜지지 않았을 것입니다.
- **`contents`·`content_videos`의 UPDATE 점검(2026-12-29 PR #89 `4f65561`부터)**: 백엔드 `clean_old`(`courses.py:160-175`, origin/develop `7ba1b0c`)는 예전 자료를 지우기 전에 이 두 표를 `FOR UPDATE`로 잠그고(167~169줄), PostgreSQL에서 `FOR UPDATE`는 UPDATE 권한이 필요합니다. 이 두 표는 지금 `USES`(`check_db.py:42-44`)에 있어, UPDATE가 빠지면 점검이 알리고 서버가 켜지지 않습니다. 임시 PostgreSQL 19(`7ba1b0c` 사본)에서 확인한 결과:
  - `REVOKE UPDATE ON wisync.contents FROM wisync_app_runtime` 뒤 `check_db.py after` → 결과 코드 1, `문제가 1개 있어요.` `- wisync.contents 표를 쓸 권한이 없어요. (UPDATE)`
  - `content_videos`도 같은 방법으로 → `- wisync.content_videos 표를 쓸 권한이 없어요. (UPDATE)`
  - 되돌린 뒤 → 결과 코드 0, `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.`

  그 전 코드(`010fe42`)는 이 두 표를 보지 않아, UPDATE를 빼도 점검은 통과하고 `clean_old`만 `ERROR:  permission denied for table contents`로 실패했습니다(6차 검토). `grants/app.sql`이 UPDATE를 주므로 지금 DB에서는 생기지 않습니다. 앞으로 앱 권한을 줄일 때도 이 두 표의 UPDATE는 남겨야 합니다(3.1의 4번).

### 9.7 장면 주의사항 (`video_scenes.caution`, 011)

AI가 매뉴얼을 단계로 정리할 때 안전 **주의사항**(예: "이미 조인 볼트는 다시 조이지 않는다.")을 작업 내용(`detail`)과 따로 `caution`에 담습니다(`back-end/llm.py:52`, `ai/README.md:214`, 다른 팀원 담당). 관리자는 내용 확인·직접 수정 화면에서 이 값을 보고 고칩니다. 그런데 장면(`video_scenes`)에는 제목·자막(`caption` = 작업 내용)만 있어, 승인한 단계가 영상 장면이 되면 주의사항이 사라졌습니다. 011이 장면마다 주의사항 칸을 더했습니다.

| 항목 | 값 |
| --- | --- |
| 칼럼 | `wisync.video_scenes.caution` |
| 자료형·제약 | `text NOT NULL DEFAULT ''`. CHECK 없음 |
| 빈 글 | "주의사항 없음". 예전 장면과 `caution` 없이 저장한 장면은 빈 글 |
| 길이 | DB는 제한하지 않음. 백엔드가 단계를 받을 때 4000자까지만 받음(`9d4a325` `llm.py:58`), 화면 입력도 4000자(`edit.js:245`) |
| 앱 권한 | 앱 역할 `wisync_app_runtime`(앱 계정 `wisync_app`)의 `video_scenes` 표 전체 권한(SELECT, INSERT, UPDATE)에 포함. 011 때 권한 파일 변경 없음(DELETE는 2026-12-29에 회수, 3.1의 4번) |
| 키 | 바뀌지 않음: PK `video_scene_id`, FK `content_id` → `content_videos.content_id`(ON DELETE CASCADE), UQ (`content_id`, `scene_no`) |

CHECK를 두지 않은 이유: 같은 표의 글 칸 `caption`(작업 내용)도 NOT NULL만 있고 빈 글·길이 검사가 없습니다. 주의사항은 없을 때가 많아 빈 글을 막을 수 없고, 길이는 이미 백엔드와 화면이 4000자로 막습니다. 공백만 있는 값은 백엔드가 저장할 때 `strip()`으로 빈 글로 바꾸기를 권합니다. 관리자가 내용 확인에서 저장하는 단계는 `strip()`을 거칩니다(origin/develop `f0d9420` `reviews.py:60`, `TEXTS`에 `caution` 포함, 19줄). AI가 정리한 단계를 그대로 장면으로 넣을 때도 같은지는 다른 팀원 담당, 확인 필요입니다.

SQL 예(가짜 값). 저장·읽기는 백엔드 `back-end/courses.py`의 `save_content`(135~138줄)와 `body_of`(235줄)가 쓰는 SQL과 같은 모양입니다(origin/develop `f0d9420`, 2026-12-28 PR #76 `124a25f`부터). 고치기는 지금 백엔드에 없는 예시입니다(`git grep video_scenes` 결과 UPDATE는 `tables.sql:80`의 장면 시간 옮기기뿐):

```sql
-- 저장: 승인한 단계의 caution을 장면에 함께 넣는다
INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, caution, locator, start_seconds, end_seconds)
VALUES (12, 3, '토크 체결', 'M10 볼트를 토크 렌치로 조인다.', '이미 조인 볼트는 다시 조이지 않는다.', 'PDF 3쪽', 20, 30);

-- 읽기: 화면에 줄 장면에 caution을 더한다
SELECT s.scene_no AS id, s.title, s.caption AS detail, s.caution, s.locator,
       s.start_seconds::float8 AS start, s.end_seconds::float8 AS end
FROM wisync.contents c JOIN wisync.video_scenes s ON s.content_id = c.content_id
WHERE c.generation_id = 7 ORDER BY s.scene_no;

-- 고치기(미리보기에서 장면을 고칠 때)
UPDATE wisync.video_scenes SET caution = '장갑을 낀다.' WHERE content_id = 12 AND scene_no = 1;
```

예상 결과: 각각 `INSERT 0 1`, 장면 줄 목록(`caution` 칸 포함), `UPDATE 1`. `caution`에 `NULL`을 넣으면 SQLSTATE 23502(NOT NULL 위반)로 거부됩니다. 주의사항이 없으면 `''`를 넣거나 칼럼을 빼면 됩니다.

지금 쓰는 곳(origin/develop `f0d9420`, 2026-12-29 `git show`로 확인, 코드는 다른 팀원 담당):
- 백엔드: 장면을 저장할 때 승인한 단계의 `caution`을 넣고(`courses.py:135-138`), 화면에 주는 장면에 `caution`을 보냅니다(`courses.py:235`). 자동 점검은 011 전에 만든 장면(빈 글)이면 주의사항을 견주지 않습니다(`courses.py:316-319`). 켤 때 점검 `NEEDED`에 `('wisync', 'video_scenes', 'caution', '011')`이 있어(`check_db.py:32`), 011을 적용하지 않은 DB에서는 서버가 켜지지 않고 `wisync.video_scenes의 caution 칼럼이 없어요. (011)`을 알립니다.
- 작업 설명 없이 주의사항만 있는 단계도 받습니다(`manuals.py:374`, `9d4a325` `reviews.py:272-273`, 화면 `edit.js:206`, `:242`). 이때 장면의 `caption`은 빈 글로 저장됩니다(`caption`은 NOT NULL만 있어 빈 글을 받음, 2026-12-29 임시 PostgreSQL 19에서 앱 계정으로 `INSERT 0 1` 확인).
- 화면: 학습 화면 `live-course.js:70`과 미리보기 `preview.js:19,88`이 장면의 "주의사항"을 보여 주고, 직원 영상 화면은 주의사항만 모아 보여 줍니다(`pkg.js:23-26` `lessonCautions`). 예전 자료처럼 작업 설명에 이미 적힌 주의사항은 다시 보여 주지 않습니다(`pkg.js:17-21` `sceneCaution`). 단계의 `caution`은 내용 확인·직접 수정(`review.js`, `edit.js`)이 보여 주고, 질문하기는 백엔드가 답에 단계의 주의사항을 붙여 보내며(`questions.py:135`) `ask.js:52,64`가 보여 줍니다.
- 예전 장면(011 전에 만든 영상)은 빈 글로 남습니다(owner 결정). 승인 내용(`approved_outlines.outline`)의 `caution`으로 다시 채울지는 정하지 않았습니다.
- **줄 번호 다시 맞춤(2026-12-31, origin/develop `db46b51`)**: 위 `f0d9420` 기준 줄은 지금 `courses.py`의 `save_content` 143~162줄(장면 INSERT 152~155줄), `body_of` 253줄(장면 읽기 259줄), 자동 점검의 주의사항 견주기 346~348줄, 예전 생성 지우기 `clean_old` 175~190줄입니다. SQL과 뜻은 같습니다.
- **영상·퀴즈를 실제로 만듦(2026-12-31 `6d0ce32`, develop `60bfc3f`부터)**: AI의 `make_content`(`ai/ai/connect.py:29`)가 생겨 "AI 연결 대기"가 아니라 실제 영상(mp4)과 퀴즈를 만듭니다. 저장 SQL은 위와 같고 바뀌지 않았습니다. 2026-12-31 임시 PostgreSQL 19(`60bfc3f` 백엔드 사본, 앱 계정, AI 부분만 대역)에서 `courses.make_next`로 확인: 정상이면 `ready`, `contents` 2줄(영상·퀴즈), 장면 2줄, 문항 2줄, 보기 6줄, 정답은 문항마다 하나. 장면 시각이 거꾸로이거나 보기가 공백뿐이거나 길이가 0.005초보다 짧아(반올림하면 0.00) DB 제약에 걸리면 `failed`(`교육 자료를 만들지 못했어요. 다시 만들어 주세요.`)가 되고 **콘텐츠 줄·새 영상 파일·만들던 파일이 하나도 남지 않습니다**(한 트랜잭션, `build`가 파일을 지움). AI 코드 자체는 실행하지 않았습니다(**미검증**).

### 9.8 매뉴얼 그림 목록 (`manual_pictures`, 013)

작업지침서에는 단계마다 작업 위치 사진 같은 그림이 있습니다. 013은 그 그림이 원문 PDF의 **몇 쪽, 어느 자리**에 있는지를 그림 하나 = 한 줄로 적는 표를 만듭니다(2026-12-31 팀원 요청). 관리자는 이 목록을 보고 어떤 그림이 어느 단계 것인지 확인하고 고칩니다. **그림 파일은 DB에 넣지 않고 파일 경로 칸도 없습니다.** 화면에 보여 줄 때는 원문 PDF(`manuals.source_path`)의 그 쪽에서 이 자리만 잘라 보여 줍니다.

| 항목 | 값 |
| --- | --- |
| 표 | `wisync.manual_pictures` (트리에서 `manuals` 아래, 5장) |
| 키 | PK `picture_id`(자동 번호). FK `manual_id` → `manuals.manual_id`(ON DELETE CASCADE: 매뉴얼 행을 지우면 그 그림 줄도 지움). UQ (`manual_id`, `page_no`, `x0`, `y0`, `x1`, `y1`, `label`) |
| 자리 | `page_no` 1 이상. `x0`·`y0`·`x1`·`y1`은 `numeric(7,2)`: 쪽의 **왼쪽 위**에서 잰 pt(1/72인치). (x0, y0)이 그림의 왼쪽 위, (x1, y1)이 오른쪽 아래(pdfplumber의 `x0`·`top`·`x1`·`bottom`과 같은 방향). 0 이상, x0 < x1, y0 < y1. 소수 셋째 자리는 저장할 때 반올림(`10.004` → `10.00`, `10.005` → `10.01`)하고, 검사와 중복 판단도 반올림한 값으로 합니다(반올림하면 폭이 0이 되는 `5.001`~`5.004`는 막힘, `-0.004`는 `0.00`으로 들어감). NaN은 CHECK가, `Infinity`와 100000 이상은 자료형이 막습니다(SQLSTATE 22003). 쪽 크기를 넘는지는 DB가 모르므로 저장하는 쪽이 확인합니다 |
| 이름 | `label`: 원문에 적힌 그림 이름(예: `작업 위치`). 없으면 빈 글 `''`(칸을 빼면 기본값), NULL 불가. 200자까지(`manuals.title`·백엔드 단계의 `image`와 같은 한도. UNIQUE 인덱스 한 줄의 한도 약 2.7KB보다 작음. 한글 200자·4바이트 글자 200자도 들어가는 것을 확인). 앞뒤 공백은 DB가 다듬지 않습니다(` 작업 위치`와 `작업 위치`는 다른 줄로 들어감). 저장하는 쪽이 `strip()`하기를 권합니다 |
| 앱 권한 | SELECT, INSERT, 시퀀스 USAGE만(`grants/app.sql`, 3.1의 4번). **UPDATE·DELETE·TRUNCATE 없음**. 그래서 `SELECT … FOR UPDATE`와 `ON CONFLICT … DO UPDATE`도 42501로 거절됩니다. `ON CONFLICT … DO NOTHING`은 됩니다 |
| 인덱스 | PK와 UNIQUE 둘뿐. UNIQUE가 `manual_id`로 시작하므로 매뉴얼별 그림 목록과 매뉴얼 삭제(CASCADE)가 이 인덱스를 씁니다(임시 DB에서 실행 계획으로 확인) |

**고치는 법(줄을 고치지 않고 더함).** 승인한 내용이 가리키는 그림이 나중에 바뀌면 안 되므로 앱은 줄을 고치거나 지우지 못합니다(요청 3). 자리나 이름을 고칠 때는 **새 줄을 더하고, outline의 그 단계가 새 그림 번호를 가리키게** 바꿉니다. 예전 줄은 그대로 남으므로 예전에 승인한 내용(`approved_outlines`)은 여전히 예전 그림을 가리킵니다.

- **이름만 고치기**: 같은 자리에 다른 `label`로 새 줄을 넣습니다. UNIQUE에 `label`이 들어 있어 들어갑니다(owner 결정 2026-12-31 "이름도 고칠 수 있게 중복 기준에 label 넣어줘"). 그래서 **같은 자리에 이름이 다른 줄이 여러 개** 있을 수 있고, **어느 줄을 쓰는지는 outline의 그림 번호가 정합니다**(목록 화면에서 "같은 자리 = 같은 그림"으로 묶지 마세요).
- **같은 자리·같은 이름은 한 줄만**: 이름 없는 그림(`''`)도 같은 자리에 두 번 들어가지 않습니다.
- **이름을 A → B → A로 되돌릴 때**: A 줄이 이미 있으므로 새 줄은 막힙니다(23505). 예전 A 줄의 `picture_id`를 찾아 다시 쓰면 됩니다. `ON CONFLICT DO NOTHING`은 이때 **오류 없이 0줄을 돌려주고 번호를 알려 주지 않으므로**, 백엔드가 이어서 SELECT로 찾아야 합니다. 건너뛴 넣기도 자동 번호를 하나 쓰므로 번호가 비어도 정상입니다.

SQL 예(가짜 값, 앱 계정. 임시 PostgreSQL 19에서 확인):

```sql
-- 1. 넣기(없으면 넣고 번호를 받음, 이미 있으면 0줄)
INSERT INTO wisync.manual_pictures(manual_id, page_no, x0, y0, x1, y1, label)
VALUES (12, 3, 36, 72.5, 300.25, 400, '작업 위치')
ON CONFLICT (manual_id, page_no, x0, y0, x1, y1, label) DO NOTHING
RETURNING picture_id;

-- 2. 1이 0줄이면 같은 줄의 번호를 찾음. 자리는 저장 형식(numeric(7,2))으로 맞춰 비교한다
SELECT picture_id FROM wisync.manual_pictures
WHERE manual_id = 12 AND page_no = 3
  AND x0 = 36::numeric(7,2) AND y0 = 72.5::numeric(7,2) AND x1 = 300.25::numeric(7,2) AND y1 = 400::numeric(7,2)
  AND label = '작업 위치';

-- 3. 매뉴얼의 그림 목록(관리자 확인 화면용)
SELECT picture_id, page_no, x0, y0, x1, y1, label, created_at
FROM wisync.manual_pictures WHERE manual_id = 12 ORDER BY page_no, y0, x0, picture_id;
```

예상 결과: 1은 처음이면 `picture_id` 한 줄과 `INSERT 0 1`, 이미 있으면 0줄과 `INSERT 0 0`. 2는 그 번호 한 줄. 3은 그림 줄 목록. 2에서 자리를 반올림하지 않은 값(예: `10.004`)으로 비교하면 저장된 `10.00`과 같지 않아 0줄이 나오므로, 소수 둘째 자리로 반올림하거나 `::numeric(7,2)`로 바꿔 비교합니다.

**outline의 그림 번호는 FK가 아닙니다(백엔드가 확인).** outline은 `manuals.outline`·`approved_outlines.outline`의 JSON 배열이라 그 안의 번호를 DB가 검사하지 못합니다. 2026-12-31 `30fb20b`(develop `6d94267`)부터 백엔드가 단계마다 그림 번호를 적고 확인합니다(코드는 다른 팀원 담당). `6d94267` 코드와 임시 PostgreSQL 19(저장소 밖 사본, 앱 계정 `wisync_app`, 가짜 매뉴얼 두 개)로 확인한 내용(2026-12-31 `73e3c2d`에서 바뀐 줄은 origin/DB `9d4a325` 사본으로 다시 확인. **줄 번호는 2026-12-31 origin/develop `db46b51` 기준으로 다시 맞춤**):

| 항목 | 지금 동작 | 근거·확인 |
| --- | --- | --- |
| 칸 | 단계마다 `pictures`: 그림 번호(`picture_id`, 1 이상 정수)의 목록, 50개까지, 없으면 `[]`. 작업 사진 이름 `image`(글)와 다른 칸 | `llm.py:48-50`(`MAX_PICTURES`, `PictureIds`), `:64-66`. `0`, `-1`, 글자, 51개는 저장 요청을 받지 않음(검증 오류. 같은 번호 51개도 겹침을 빼기 전에 50개 넘음으로 거절) |
| 저장·승인 | 단계 번호 하나라도 **같은 매뉴얼의 그림 줄이 아니면**(다른 매뉴얼의 번호, 없는 번호, bigint보다 큰 수) 400 `N단계의 그림이 이 매뉴얼에 없어요. 그림을 다시 골라 주세요.`로 저장하지 않음. 저장 번호(`revision`)·기록도 그대로 | `pictures.py:103-110` `wrong_step`, `reviews.py:371-372`. 저장·승인 각각 4가지 모두 400 확인 |
| 이미 저장된 번호 | DB를 손으로 고쳐 남의 번호가 들어간 outline도 다음 저장·승인에서 걸림(화면이 `pictures`를 보내지 않는 저장 포함) | 같은 `wrong_step`이 저장할 outline 전체를 봄. 확인 |
| AI가 정리한 단계 | 처음 넣을 때도 같은 확인. 맞지 않으면 그 정리를 실패로 처리(`llm.broken`, 화면에는 `AI가 정리한 N단계에 빠지거나 잘못된 내용이 있어요. 다시 시도해 주세요.`) | `manuals.py:475-476`, `llm.py:121`(`broken`). 코드 읽기와 `wrong_step` 직접 시험만(AI 코드를 실행하지 않아 이 경로 자체는 미검증) |
| 같은 번호 두 번 | 거절하지 않고 한 번만 남김(`[4, 1, 4]` → `[4, 1]`). 2026-12-31 `73e3c2d`부터 AI가 정리한 단계도 처음 넣을 때 같음(단계 모양 검사에서 겹친 것을 뺌) | `llm.py:50`(`Step`·`Outline`과 화면 저장의 `Known`이 함께 씀). 내용 확인 저장으로 확인, AI 쪽은 `Outline` 검사에 `[3, 3, 2, 3]`을 넣어 `[3, 2]` 확인(AI 코드는 실행하지 않음) |
| 화면이 `pictures`를 보내지 않을 때 | 있던 번호를 그대로 둠. 2026-12-31 `04b2e9c`부터 직접 수정 화면(`edit.js`, `pictures.js`)은 `pictures`를 보냄. 내용 확인 화면(`review.js`)은 그림을 보여 주기만 함(`review.js:29`, 코드 읽기) | `reviews.py:38`, `:288`. 확인 |
| 기록 | 번호가 바뀌면 `review_logs`에 `('수정', 단계, 제목, '그림 번호', 전 번호들, 새 번호들)`. 단계를 지우면 그 단계의 번호를 `지운 단계의 그림 번호` 줄로 남김(`73e3c2d` 전에는 `그림 번호`, 9.2절 표) | `reviews.py:251-252`, `:332-333`. 검수기록.csv에도 나옴. 확인 |
| 승인 풀림 | 그림 번호만 바꿔 저장해도 승인한 매뉴얼은 `draft`로 돌아감(다시 승인해야 함) | 확인 |
| 예전 outline·승인본 | `pictures` 칸이 없는 예전 단계는 읽을 때 `[]`로 채움. 바꾼 것 없이 저장하면 승인이 그대로 유지되고, 다시 승인하면 승인본에 `pictures: []`가 적힘. 예전 승인본은 `analysis.json`으로 그대로 읽힘 | `llm.py:188-190` `divided`. 확인 |
| 지운 단계를 다시 넣을 때 | 2026-12-31 `73e3c2d`부터 지울 때의 번호가 돌아와 보낸 번호 뒤에 붙음. 그 전에 지운 단계는 돌아오지 않음. 2026-12-31 `04b2e9c`부터: 돌아온 번호만 50개를 넘으면 50개 + `되살리지 못한 그림 번호` 기록, 보낸 번호와 합쳐 넘으면 400, 기록의 번호가 이 매뉴얼 것이 아니거나 숫자가 아니면 건너뜀 | `reviews.py:138-176`, `:287-296`. 9.2절 "읽는 법" 4번. 되살리기 시험 19개는 `9d4a325` 때, 건너뛰기는 `60bfc3f`로 시험, 50개 넘음은 코드 읽기 |
| 일부러 모두 뺌 | 단계마다 `no_pictures`(참/거짓, 2026-12-31 `04b2e9c`부터). 있던 그림을 관리자가 모두 빼면 참, AI가 그림을 아직 찾지 못한 단계는 거짓. 서버가 정하고 화면이 보낸 값은 쓰지 않음. 예전 단계는 읽을 때 거짓으로 채움. AI가 정리를 새로 하면 거짓으로 돌아감 | `llm.py:66`, `reviews.py:296`, `llm.py:190`, `manuals.py:420`. 코드 읽기 |
| 영상 만들기에 넘김 | 2026-12-31 `77d225b`(develop `db46b51`)부터 영상을 만들 때 단계마다 `picture_places` = 그 단계 그림 번호의 `(쪽, (x0, y0, x1, y1), 이름)` 목록을 붙여 AI 기능에 넘김. 일부러 모두 뺀 단계는 `[]`, 그림이 없고 일부러 뺀 것도 아니면 이 칸을 붙이지 않음(AI가 찾음). **AI의 영상 코드는 아직 이 칸을 읽지 않고 원문 PDF에서 그림을 스스로 찾음**(`ai/ai/video.py:341` `pictures.find`, `git grep picture_places origin/develop -- ai` 0건) → 관리자가 고른 그림이 영상에 들어가는지는 **다른 팀원 담당, 확인 필요** | `pictures.py:93-100` `with_places`, `courses.py:102`. 아래 시험 |
| 켤 때 점검 | `NEEDED`에 `('wisync', 'manual_pictures', 'label', '013')`, `USES`에 SELECT·INSERT | `check_db.py:35`, `:50`. 3.9절 표 |

영상 만들기에 넘기는 그림 자리(`with_places`)는 2026-12-31 임시 PostgreSQL 19(저장소 밖 origin/develop `db46b51` 백엔드 사본, 앱 계정, AI 부분은 대역)에서 확인했습니다: 그림 `[2, 1]`인 단계 → `[(2, (0.0, 0.0, 50.0, 60.0), ''), (1, (10.0, 20.0, 100.0, 200.0), '작업 위치')]`(단계의 번호 순서, 자리는 저장된 반올림 값), 일부러 모두 뺀 단계 → `[]`, 그림이 없는 단계와 두 칸이 없는 예전 단계 → 칸 없음. 승인본의 번호가 **이 매뉴얼의 그림 줄에 없으면**(예: 손으로 고친 승인본, 013을 되돌린 뒤 다시 적용한 DB, 3.2절) `KeyError`로 영상 만들기가 `failed`(`교육 자료를 만들지 못했어요. 다시 만들어 주세요.`)가 되고 콘텐츠 줄과 영상 파일은 남지 않았습니다. 이때는 그 매뉴얼의 그림을 다시 골라 승인한 뒤 다시 만듭니다.

줄은 지워지지 않으므로(앱 DELETE 없음) 저장 때 확인한 번호는 매뉴얼 행이 남아 있는 동안 계속 있습니다. 그래서 확인(`wrong_step`)과 저장 사이에 번호가 사라지는 일은 매뉴얼 행을 지울 때(CASCADE)뿐이고, 그때는 저장 자체가 0줄이 됩니다.

**그림 줄 넣기(`back-end/pictures.py`의 `add`).** 같은 줄이 있으면 그 줄의 번호를 돌려줍니다. 위 "SQL 예" 1·2와 같은 일을 한 트랜잭션에서 합니다(`INSERT … ON CONFLICT DO NOTHING RETURNING`이 0줄이면 같은 조건의 `SELECT`). 2026-12-31 `73e3c2d`부터는 **DB에 넣기 전에 값을 확인하고, 잘못되면 `PictureError`**(화면에 그대로 보여 줘도 되는 쉬운 문구)를 냅니다(`9d4a325` `pictures.py:11-68`, `db46b51`에서도 같은 줄):

1. 이름: NUL 글자와 앞뒤 공백을 뺀 뒤(`store.clean`, `strip()`) 200자를 넘으면 `그림 이름은 200자까지 쓸 수 있어요. 지금은 N자예요.`(013의 CHECK와 같은 한도).
2. 매뉴얼: 없으면 `그림을 넣을 매뉴얼을 찾지 못했어요.`. 원문 PDF 파일이 없으면 `매뉴얼의 원문 PDF 파일이 없어요.`.
3. 쪽: 원문 PDF의 쪽 수를 직접 세어(`pdf.page_sizes`, 같은 PDF는 기억해 둠) 1~마지막 쪽의 정수가 아니면 `원문에 N쪽이 없어요. 이 매뉴얼은 M쪽까지예요.`.
4. 자리: 넷 모두 숫자이고 소수 둘째 자리로 반올림(0.5는 올림, `Decimal`)한 뒤 `0 ≤ x0 < x1`, `0 ≤ y0 < y1`이 아니면 `그림의 자리가 잘못됐어요. …`(NaN·무한대·셋뿐인 자리·글자 포함).
5. 쪽 크기: 반올림한 `x1`·`y1`이 그 쪽의 너비·높이(pt, 원문 PDF에서 잼, 반올림해 견줌)를 넘으면 `그림의 자리가 N쪽을 벗어났어요. 쪽의 크기는 W × H예요. …`.

반올림한 값을 그대로 넣고 견주므로 DB의 `numeric(7,2)` 반올림과 같은 줄이 됩니다. 반올림은 숫자를 글자로 적은 값(`str`) 기준이라 `1.005` → `1.01`, `2.675` → `2.68`로 Python `round()`(`1.0`, `2.67`)와 다를 수 있으니, **자리를 먼저 `round()`하지 말고 그대로 넘기세요.** 2026-12-31 임시 PostgreSQL 19(`9d4a325` 사본, 앱 계정, 원문 PDF는 쪽 크기만 주는 대역)에서 확인한 결과:

| 넣은 것 | 결과 |
| --- | --- |
| 반올림하면 같은 자리(`300.004` ↔ `300`) | 같은 번호 |
| 새 줄 / 똑같은 줄 / 이름 앞뒤 공백만 다름 / 이름만 다름 / 이름을 A → B → A로 되돌림 | 새 번호 / 같은 번호 / 같은 번호 / 새 번호 / 처음 A의 번호(`6d94267`에서 확인. 같은 줄을 찾는 SQL은 `73e3c2d`에서 자리를 미리 반올림해 넘기는 것만 바뀜) |
| 200자 이름, 쪽 크기에 꼭 맞는 자리(300 × 400쪽에 `(0, 0, 300, 400)`), `Decimal` 자리 | 들어감 |
| 201자(앞뒤 공백을 빼고 201자 포함) | `PictureError` `그림 이름은 200자까지 …`, DB에 안 들어감 |
| 0쪽, 3쪽(2쪽짜리), `'1'`(글자), `1.0` | `PictureError` `원문에 N쪽이 없어요. …`(글자 `'1'`도 `1쪽이 없어요`로 나옴) |
| 음수, 반올림하면 폭 0(`5.001`~`5.004`), 셋뿐인 자리, NaN, 무한대 | `PictureError` `그림의 자리가 잘못됐어요. …` |
| 쪽보다 넓거나 높은 자리(`300.01`, `400.005`, 100000) | `PictureError` `그림의 자리가 N쪽을 벗어났어요. …` |
| 없는 매뉴얼 / 원문 PDF 파일 없음 | `PictureError` 위 2번 문구 |
| 쪽에 `True`(파이썬 참/거짓 값) | `9d4a325`에서는 `PictureError`가 아니라 DB 오류 `DatatypeMismatch`(파이썬에서 `True`도 정수로 보기 때문). 2026-12-31 `04b2e9c`부터 `PictureError` `원문에 True쪽이 없어요. …`(`pictures.py:38` `type(page) is not int`. `60bfc3f` 사본으로 확인) |

전에(`6d94267`) DB 오류(`CheckViolation`·`NumericValueOutOfRange`·`ForeignKeyViolation`)로 올라가던 값은 이제 모두 넣기 전에 `PictureError`로 걸립니다. 동시 넣기(늦은 쪽이 기다렸다가 같은 번호)는 SQL이 바뀌지 않아 `6d94267` 확인 그대로입니다. 실제 PDF로 쪽 크기를 재는 `pdf.page_sizes`(`pypdfium2`)는 실행하지 않았습니다(미검증, 대역으로 대신함).

**같은 매뉴얼의 원문 PDF는 바뀌지 않습니다(지금 코드 기준).** 자리는 그 매뉴얼의 원문 PDF를 기준으로 하므로 PDF가 바뀌면 예전 자리가 엉뚱한 곳을 가리킵니다. origin/develop `7b83699`에서 확인: 업로드는 늘 새 `manual_id`와 새 파일 이름(`store.new_path`의 `uuid4`)으로 저장하고(`manuals.py:124-130`, `store.py:120-121`), 백엔드·AI 코드 어디에도 `source_path`를 바꾸는 UPDATE나 저장된 PDF를 덮어쓰는 코드가 없습니다(`git grep`). "다시 시도"(`manuals.py` `retry`)도 저장된 같은 PDF를 다시 읽습니다. 새 판은 새 매뉴얼로 올라갑니다. 다만 **DB가 막지는 않습니다**: 앱 역할은 `manuals` 표 전체 UPDATE 권한이 있어 `source_path`도 바꿀 수 있고, 파일을 서버 폴더에서 직접 바꾸는 것도 막지 못합니다. 막으려면 `manuals`의 UPDATE를 백엔드가 고치는 칼럼(`check_db.py`의 `USES`: `outline`, `status`, `error_message`, `revision`)으로 좁히는 방법이 있습니다(제안, 다른 표·백엔드와 함께 확인 필요, 이번에 바꾸지 않음).

**그림 줄을 넣고 보여 주는 곳(2026-12-31 `04b2e9c`부터, origin/develop `db46b51` 기준, 코드는 다른 팀원 담당).** `add`를 부르는 곳은 두 군데입니다(`git grep`, 시험 파일 제외).

1. **관리자가 화면에서 고른 그림**: 직접 수정 화면의 "원문 그림"(`front-end/pages/prototype/screens/pictures.js`)에서 쪽을 골라 네모를 그리면 `POST /api/manuals/{id}/pictures` `{page, box, label}`(`manuals.py:218-232`, origin/develop `6fab2d3`)이 `add`를 불러 줄을 넣고 그 줄(`{id, page, box, label}`)을 돌려줍니다. 단계의 `pictures`에는 내용 확인을 **저장할 때** 들어갑니다(9.2절, 저장 전에 `wrong_step` 확인). 2026-12-31 develop `d99bd7a`부터 요청의 이름 칸은 입력 모델에서 200자까지만 받고(`max_length=pictures.MAX_LABEL`, 013의 CHECK와 같은 200), 쪽(`page`)은 정수만 받습니다(`StrictInt`). 그래서 JSON `true`, `"2"`, `1.0`은 `add`에 닿기 전에 입력 오류로 거절됩니다(그 전에는 이름 1000자까지 받고 `add`가 막았으며, `true`·`"2"`를 1·2로 바꿔 받았음). 2026-12-31 같은 정의의 입력 모델로 `true`·`"2"`·`1.0` → `int_type` 거절, `2` → 받음, 이름 200자 → 받음, 201자 → `string_too_long` 거절을 확인했습니다(백엔드 서버는 켜지 않고 모델 정의만 따라 해 봄. 실제 API 응답 코드는 미검증).
2. **AI가 PDF를 정리할 때 저절로**: `manuals.convert` → `find_pictures`(`manuals.py:425-445`, `:477-479`) → AI 기능의 `find_pictures(pdf, steps)`(`llm.py:254-262`). **지금 `ai/ai/connect.py`에는 `find_pictures`가 없어 이 길은 돌지 않습니다**(`make_steps`, `make_content`, `ask`만 있음. 다른 팀원 담당, 확인 필요). 생기면 그림 한 개마다 `add`를 따로 부르므로(각자 트랜잭션) 정리 결과 저장(`UPDATE manuals … WHERE status='converting'`)과 따로 들어갑니다. 정리가 그 뒤에 실패하면 어느 단계도 가리키지 않는 그림 줄이 남을 수 있습니다(앱은 지우지 못함. 같은 자리·이름은 다시 시도해도 같은 번호라 늘어나지는 않음, 코드 읽기). 한 단계에 찾은 그림이 50개를 넘으면 앞의 50개만 넣고 알림 글을 남깁니다(`:442-444`, 코드 읽기).

보여 주는 곳(모두 관리자만, `Depends(admin_user)`): 매뉴얼 상세의 `pictures` 목록(`manuals.py:96`, `pictures.of_manual` `:71-75`, `ORDER BY page_no, y0, x0, picture_id`), 쪽 크기 `GET …/pages`(`:195-202`), 그림 한 개를 원문 PDF에서 잘라 낸 JPEG `GET …/pictures/{번호}`(`:205-215`, `pictures.image` `:86-90`: `WHERE p.manual_id=%s AND p.picture_id=%s`라 다른 매뉴얼의 번호는 404). 지운 매뉴얼(`manual_work.deleted_at`)은 세 경로와 그림 넣기 모두 404 `매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.`입니다(`get_manual`이 지운 매뉴얼을 빼고 찾음). 다만 `pictures.add`를 직접 부르면 지운 매뉴얼에도 줄이 들어갑니다(화면으로는 막히고, 직접 부르는 길은 위 2번뿐이라 지금은 영향 없음).

2026-12-31 임시 PostgreSQL 19(저장소 밖 `60bfc3f` 백엔드 사본, 앱 계정 `wisync_app`, 원문 PDF는 쪽 크기만 주는 대역, AI 코드는 불러오지 않음)에서 확인한 결과:

| 해 본 것 | 결과 |
| --- | --- |
| `add` 새 줄 → 같은 줄 → 이름 앞뒤에만 공백을 더한 같은 줄 | 세 번 모두 같은 번호(1) |
| `add` 쪽 `True`, `1.0` | `PictureError` `원문에 True쪽이 없어요. …`, `원문에 1.0쪽이 없어요. …` |
| 그림 넣기 경로에 이름 300자 | 400 `그림 이름은 200자까지 쓸 수 있어요. 지금은 300자예요.` |
| 그림 넣기 경로 정상 | `{'id': 6, 'page': 3, 'box': [5.0, 5.0, 6.0, 6.0], 'label': '새 그림'}` |
| 그림 보기 경로에 다른 매뉴얼의 번호 | 404 `그림을 찾지 못했어요.` |
| 지운 매뉴얼의 그림 보기·넣기·상세 | 모두 404 `매뉴얼을 찾지 못했어요. 이미 지웠을 수 있어요.` |
| 관리자가 아닌 사용자(`admin_user`) | 403 `관리자만 할 수 있어요.` |
| 앱 계정 `UPDATE`·`DELETE wisync.manual_pictures` | `permission denied for table manual_pictures`(42501) |

**아직 없는 것**(다른 팀원 담당, 확인 필요):

1. AI가 PDF를 정리할 때 그림을 저절로 찾아 넣는 기능(`ai/ai/connect.py`의 `find_pictures`). 백엔드 쪽 연결(`manuals.py:425-445`)은 있습니다. 그림을 고르는 화면과 잘라 보여 주는 경로는 2026-12-31 `04b2e9c`에서 생겼습니다(위).
2. **영상이 관리자가 고른 그림을 쓰는 것.** 백엔드는 2026-12-31 `77d225b`부터 단계의 그림 자리(`picture_places`)를 영상 만들기에 넘기지만, AI의 영상 코드(`ai/ai/video.py:341`, `ai/ai/pictures.py:376` `find`)는 아직 그 칸을 읽지 않고 원문 PDF에서 그림을 스스로 찾습니다. 지운·보류한 단계(`left_out`)만 받아 그 그림이 옆 단계에 붙지 않게 합니다(코드 읽기, AI 코드는 실행하지 않음).
3. 지금 화면의 사진 주소 `/api/manuals/{id}/photos/{name}`(`prototype-api.js:125`)과 `doc.assets`(`manuals.py:96`, 늘 빈 목록)를 이 표로 바꿀지 정하기.
4. 지운 단계의 그림 번호 되살리기에서 `73e3c2d` 전에 지운 단계는 되살아나지 않습니다(옛 `그림 번호` 기록에서 찾아 다시 골라야 함). 50개를 넘을 때 말없이 빠지던 문제는 2026-12-31 `04b2e9c`에서 고쳐졌습니다(9.2절 "읽는 법" 4번, 코드 읽기). 대신 기록에 적힌 번호가 이 매뉴얼의 것이 아니면 알림 없이 건너뜁니다.

마이그레이션·권한 파일의 사본은 필요 없습니다. 백엔드는 켤 때 이 저장소의 `database/migrations/postgresql/`과 `grants/`를 그대로 씁니다(`store.py:32`, `:47-53`).

## 10. 관리자 ID 생성 절차

서버 관리자 ID는 프로그램(웹 화면) 로그인용입니다. PostgreSQL 관리자 계정과 다릅니다. 사원 번호 없이 만들며, 가입 화면으로는 만들 수 없습니다. 지금은 실제 계정을 만들지 않았습니다.

1. 관리자 ID를 정합니다. 영문 소문자로 시작하는 3~64자(영문 소문자, 숫자, `.`, `_`, `-`)여야 하고 사원 번호와 겹치면 안 됩니다(대소문자 무시: 사원 번호 `Site-Admin`이 있으면 `site-admin`을 쓸 수 없음). 대문자로 입력해도 앞뒤 공백을 빼고 소문자로 저장합니다. 예(가짜): `site-admin`. 같은 값의 사원 번호가 같은 순간에 등록되고 있으면 012부터는 그 등록이 끝날 때까지 기다렸다가 판정합니다(3.8절).
2. 스키마 소유자 접속으로 실행합니다. 비밀번호(영문+숫자 12자 이상)를 두 번 입력합니다.

   ```powershell
   $env:WISYNC_MIGRATION_DATABASE_URL = 'host=127.0.0.1 port=5432 dbname=wisync user=wisync_owner'
   .\.venv\Scripts\python.exe -m database.db.directory.cli create-admin site-admin
   ```

   예상 결과: `처리 완료`

3. 확인합니다.

   ```sql
   SELECT account_id, admin_login_id, role_code, must_change_password
   FROM wisync.user_accounts WHERE role_code = 'server_admin';
   ```

   예상 결과: 한 줄. `account_id`는 DB마다 다른 번호입니다(2026-12-30 임시 PostgreSQL 19, 가짜 관리자 ID로 확인한 psql 출력).

   ```text
    account_id | admin_login_id |  role_code   | must_change_password
   ------------+----------------+--------------+----------------------
             1 | site-admin     | server_admin | t
   (1개 행)
   ```

4. 첫 로그인 때 비밀번호를 바꿉니다(`must_change_password = true`).

관리자 ID는 몇 개든 만들 수 있지만 계획은 1개입니다. 관리자 ID는 일반 사용자로 바꿀 수 없습니다(CHECK). 그만 쓰려면 `disable site-admin`으로 정지합니다.

## 11. 백업과 복구 (DB와 콘텐츠 파일 함께)

DB에는 파일 경로만 있으므로 **DB와 콘텐츠 폴더를 같은 시점에 함께** 백업해야 합니다. 백업할 것은 세 가지입니다.

| 무엇 | 왜 | 명령 |
| --- | --- | --- |
| 프로젝트 DB 전체(`wisync` DB) | `wisync` 스키마(마이그레이션 기록 `schema_migrations` 포함)와 백엔드의 `wisync_server` 스키마(원문 글, 작업 삭제 표시, 새 자료로 바뀜 표시, 예전 시청 기록 등)가 한 DB에 있고, `wisync_server` 표가 `wisync` 표를 FK로 가리킵니다. 권한(GRANT)도 함께 담깁니다 | `pg_dump` |
| 역할 정보(비밀번호 없이) | 역할(`wisync_owner`, `wisync_app_runtime`, `wisync_app` 등)은 DB 밖(클러스터)에 있어 `pg_dump`에 담기지 않습니다. 새 서버에 복구할 때 필요합니다 | `pg_dumpall --roles-only --no-role-passwords` |
| 콘텐츠 파일 기준 폴더 | 동영상, 미니게임, 원본 PDF | `robocopy` |

2026-12-24 바뀐 점: 예전 절차는 `pg_dump -n wisync`로 `wisync` 스키마만 떠서 `wisync_server`의 표가 빠졌고, 복구할 때 스키마 이름을 바꾸게 해 `wisync_server`의 FK가 옛 스키마를 가리키게 됐습니다. 이제 **DB 전체**를 뜨고, 복구는 **새 DB**에 하며 **스키마 이름을 바꾸지 않습니다.**

**자동 백업이 있는 경우와 없는 경우(2026-12-31 추가):** 회사 PostgreSQL 없이 서버가 자료 폴더 안의 PostgreSQL을 직접 켜는 **한 PC 내장 서버**는, 서버가 켜져 있는 동안 하루에 한 번 DB와 콘텐츠 파일을 함께 **자동 백업**하고 `python back-end/start.py restore`로 되살립니다(11.3의 가, 2026-12-30 `370b595`부터, `back-end/backup.py:1-5`, `back-end/main.py:165-166`). **회사 PostgreSQL**(`DATABASE_URL`을 적어 쓰는 경우)에는 자동 백업이 없으므로, DB 담당자가 아래 11.1·11.2대로 합니다. 이때 `start.py restore`는 `회사의 데이터베이스를 쓰고 있어요. 되살리기는 데이터베이스 담당에게 요청해 주세요(database/docs/manual 11.2절).`를 보이고 아무것도 바꾸지 않습니다(`backup.py:209-210`).

준비:
- `pg_dump`, `pg_dumpall`, `pg_restore`, `psql`은 PostgreSQL 프로그램 폴더의 `bin`에 있습니다(예: `C:\Program Files\PostgreSQL\<버전>\bin`. 한 PC 내장 서버는 자료 폴더의 `postgres\bin`). 서버와 **같거나 더 높은 버전**의 프로그램을 씁니다. 인터넷은 필요 없습니다.
- 비밀번호는 명령에 적지 않습니다. 둘 중 하나로 넣습니다.
  - 비밀번호 파일: `%APPDATA%\postgresql\pgpass.conf`(Windows) 또는 `~/.pgpass`(Linux, 권한 `600`). 한 줄 형식은 `호스트:포트:DB:사용자:비밀번호`입니다. 다른 위치의 파일은 `$env:PGPASSFILE = 'D:\secure\pgpass.conf'`로 알려 줍니다.
  - 환경 변수: 그 창에서만 `$env:PGPASSWORD`를 설정하고 끝나면 `Remove-Item Env:PGPASSWORD`로 지웁니다. 화면 기록이나 스크립트 파일에 남지 않게 주의하세요.
  - 아무것도 없으면 명령이 비밀번호를 물어봅니다(화면에 보이지 않음).
- 아래 예시의 경로(`E:\backup\20261224`), 포트, DB 이름은 가짜 값입니다.
- 나중에 pgvector 확장을 쓰게 되면 새 서버에도 같은 확장을 먼저 설치해야 복구됩니다(**보류 중**: MSVC 설치 보류로 pgvector를 쓰지 않음).
- 단계 임베딩(`wisync_server.step_embeddings`)도 DB 전체 백업에 들어갑니다. 다시 계산되는 값이라, 복구하지 못해도 AI가 첫 검색 때 다시 만듭니다(그동안 첫 검색이 느려질 수 있음).
- **전체 복구하면 백업 뒤의 변경은 사라집니다.** 백업을 뜬 뒤에 생긴 가입, 자료, 점수, 시청 기록, 콘텐츠 파일은 복구한 DB에 없습니다. 복구 전에 지금 DB도 따로 백업해 두고, 복구할지는 승인을 받아 정합니다. 마이그레이션을 거꾸로 돌릴 때도 표에 행이 있으면 007·008·009 되돌리기가 멈추므로(3.2절) 복구가 필요할 수 있습니다.

### 11.1 백업

1. 앱 서버와 예약 작업을 멈춥니다. 파일과 DB가 어긋나지 않게 하려는 것입니다.
2. 백업 폴더를 새로 만듭니다(날짜별). 이미 있는 백업 폴더를 덮어쓰지 마세요.

   ```powershell
   New-Item -ItemType Directory E:\backup\20261224
   ```

3. 백업 직전 원본의 **행 수**(표에 든 줄 수)를 파일로 적어 둡니다. 복구한 뒤 같은지 비교합니다(11.2의 5번). 표가 있어도 안이 비어 있는 복구나 다른 날짜의 백업을 복원한 실수를 잡아내려는 것입니다. 1번에서 앱을 멈췄으므로 이 수와 백업 내용은 같아야 합니다. 스키마 소유자로 실행합니다. 세는 표는 사람(사원·계정), 자료(매뉴얼·생성·퀴즈 문항), 이용 결과(퀴즈 응답·시청 기록)에서 하나 이상씩 고른 핵심 표 8개입니다.

   | 표 | 무엇 | 담당 |
   | --- | --- | --- |
   | `wisync.employees` | 사원 정보(사원 번호) | DB |
   | `wisync.user_accounts` | 계정(가입한 사원, 관리자 ID) | DB |
   | `wisync.manuals` | 매뉴얼(올린 PDF) | DB |
   | `wisync_server.manual_work` | 매뉴얼별 작업 정보(분석 방식 `mode`, 나눈 부분 `sections`, 삭제 표시 `deleted_at`) | 백엔드(`back-end/tables.sql`), 다른 팀원 담당 |
   | `wisync.generations` | 생성 요청(교육 자료 한 묶음) | DB |
   | `wisync.quiz_questions` | 퀴즈 문항 | DB |
   | `wisync.content_results` | 퀴즈 응답·점수 | DB |
   | `wisync.video_watches` | 영상 시청 기록과 이어 볼 위치(008) | DB(백엔드가 씀) |

   ```powershell
   psql -X -At -h 127.0.0.1 -p 5432 -U wisync_owner -d wisync -o E:\backup\20261224\row_counts.txt -c "SELECT 'wisync.employees', count(*) FROM wisync.employees UNION ALL SELECT 'wisync.user_accounts', count(*) FROM wisync.user_accounts UNION ALL SELECT 'wisync.manuals', count(*) FROM wisync.manuals UNION ALL SELECT 'wisync_server.manual_work', count(*) FROM wisync_server.manual_work UNION ALL SELECT 'wisync.generations', count(*) FROM wisync.generations UNION ALL SELECT 'wisync.quiz_questions', count(*) FROM wisync.quiz_questions UNION ALL SELECT 'wisync.content_results', count(*) FROM wisync.content_results UNION ALL SELECT 'wisync.video_watches', count(*) FROM wisync.video_watches"
   "psql 종료 코드: $LASTEXITCODE"
   (Get-Content E:\backup\20261224\row_counts.txt).Count
   Get-Content E:\backup\20261224\row_counts.txt
   ```

   예상 결과(숫자는 DB마다 다름): `psql 종료 코드: 0`, 줄 수 `8`, 그리고 여덟 줄이 `표 이름|행 수` 모양으로 나옵니다. **종료 코드가 0이 아니거나 줄 수가 8이 아니면** 명령이 실패한 것입니다(실패하면 종료 코드 1, 파일은 빈 채로 남음). 아래 오류 안내를 보고 다시 실행하고, 그 전에는 백업을 계속하지 마세요.

   ```text
   wisync.employees|12
   wisync.user_accounts|10
   wisync.manuals|3
   wisync_server.manual_work|3
   wisync.generations|4
   wisync.quiz_questions|20
   wisync.content_results|7
   wisync.video_watches|5
   ```

   - `relation "wisync_server.manual_work" does not exist`: 백엔드를 한 번도 켜지 않은 DB입니다. 명령에서 `UNION ALL SELECT 'wisync_server.manual_work', … manual_work` 부분을 빼고 다시 실행하고, 11.2의 5번에서도 같은 명령(뺀 것)을 씁니다. 기대하는 줄 수도 하나 줄어듭니다(7).
   - `relation "wisync.video_watches" does not exist`: 두 경우가 있습니다. **먼저** `SELECT name, sha256 FROM wisync.schema_migrations WHERE name >= '008' ORDER BY name;`으로 확인합니다.
     - `010_drop_watches_and_embeddings.sql`이 나오면 **옛 010이 적용된 DB**입니다(옛 010이 `video_watches`를 지웠음). 이 백업에서는 그 부분을 빼고(줄 수 7) 11.2의 5번에서도 똑같이 뺍니다. 백업(4번~)을 마친 뒤 3.6절 "옛 010이 적용된 DB"대로 복구하고, 그 뒤의 백업부터는 8줄 그대로 씁니다.
     - `008_video_watches.sql`이 없으면 008 전 DB입니다. 같은 방법으로 그 부분을 빼고(줄 수 7), 11.2의 5번에서도 똑같이 뺍니다.
   - `permission denied`: PostgreSQL 관리자(`postgres`)로 같은 명령을 실행합니다.
   - 0인 줄이 있어도 원본이 실제로 비어 있으면 정상입니다. 복구 뒤 같은 0이 나오면 됩니다.
   - **한계**: 행 수만 비교하므로, 행 수는 같은데 내용이 다른 경우(예: 같은 수의 다른 행, 칼럼 값이 바뀐 행)나 8개 밖의 표(보기 `quiz_choices`, 검토 기록 `review_logs` 등)만 빠진 경우는 잡지 못합니다. 복원 중 오류는 11.2의 4번 `--exit-on-error --single-transaction`이 전부 취소하므로, 이 비교는 주로 "빈 복원", "다른 백업 파일" 같은 사람 실수를 잡는 용도입니다.

4. DB 전체를 백업합니다. 스키마 소유자로 실행합니다. `-n`(스키마 고르기)을 **붙이지 않습니다.**

   ```powershell
   pg_dump -Fc -h 127.0.0.1 -p 5432 -U wisync_owner -d wisync -f E:\backup\20261224\wisync.dump
   ```

   예상 결과: 아무것도 출력하지 않고 끝나며 `wisync.dump` 파일이 생깁니다. `permission denied`가 나오면 스키마 소유자가 읽을 수 없는 객체가 있는 것이니 PostgreSQL 관리자(`postgres`)로 같은 명령을 실행합니다.

5. 백업에 두 스키마가 모두 들어갔는지 확인합니다.

   ```powershell
   pg_restore -l E:\backup\20261224\wisync.dump | Select-String 'TABLE DATA'
   ```

   예상 결과: `TABLE DATA wisync schema_migrations`, `TABLE DATA wisync video_watches`, `TABLE DATA wisync_server manual_work` 같은 줄이 나옵니다. 백엔드를 한 번도 켜지 않은 DB에는 `wisync_server` 줄이 없습니다.

6. 역할 정보를 비밀번호 없이 백업합니다. PostgreSQL 관리자로 실행합니다(역할 정보를 읽으려면 관리자 권한이 필요).

   ```powershell
   pg_dumpall -h 127.0.0.1 -p 5432 -U postgres --roles-only --no-role-passwords -f E:\backup\20261224\roles.sql
   ```

   예상 결과: `roles.sql`에 아래 같은 줄이 있고 `PASSWORD`는 없습니다. 이 PC의 다른 역할도 함께 들어갑니다(2026-12-30 임시 PostgreSQL 19에서 2.2절 역할로 확인한 실제 줄).

   ```text
   CREATE ROLE wisync_owner;
   GRANT wisync_app_runtime TO wisync_app WITH INHERIT TRUE GRANTED BY postgres;
   GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE GRANTED BY postgres;
   GRANT wisync_directory_operator TO wisync_operator WITH INHERIT TRUE GRANTED BY postgres;
   ```

   2.2절에서 준 `WITH INHERIT FALSE, SET TRUE`의 `SET TRUE`는 기본값이라 줄에 적히지 않습니다. 이 파일로 새 서버에 역할을 만들면 `wisync_app`의 운영자 역할은 `inherit=false`, `set=true` 그대로입니다(`pg_auth_members`로 확인).

7. 콘텐츠 폴더를 복사합니다. 원본은 `WISYNC_CONTENT_DIR`입니다(비어 있으면 백엔드는 자료 폴더의 `files`, 기본 `%USERPROFILE%\WI-Sync\files`를 씁니다. 다른 팀원 담당, 확인 필요).

   ```powershell
   robocopy $env:WISYNC_CONTENT_DIR E:\backup\20261224\content /E /COPY:DAT /R:1 /W:1
   ```

   예상 결과: 마지막 요약의 `실패`(Failed)가 0이고 결과 코드(`$LASTEXITCODE`)가 0~7입니다(8 이상이면 실패).

8. 앱을 다시 시작합니다. 백업 폴더는 권한이 제한된 별도 저장 장치에 둡니다. `roles.sql`에는 비밀번호가 없지만 역할 이름이 있으므로 함께 보호합니다.

### 11.2 복구 (새 DB에)

기존 DB를 고치지 않고 **새 DB**(예: `wisync_restore`)에 복원한 뒤 확인하고 넘깁니다. **`ALTER SCHEMA … RENAME`으로 스키마 이름을 바꾸지 마세요.** 바꾸면 `wisync_server`의 FK가 이름이 바뀐 옛 스키마를 계속 가리킵니다.

1. 앱과 예약 작업을 멈춥니다.
2. (새 서버에 복구할 때만) 역할을 만들고 비밀번호를 다시 정합니다. PostgreSQL 관리자로 실행합니다. 같은 서버라면 건너뜁니다.

   ```powershell
   psql -h 127.0.0.1 -p 5432 -U postgres -d postgres -f E:\backup\20261224\roles.sql
   psql -h 127.0.0.1 -p 5432 -U postgres -d postgres -c "\password wisync_owner"
   ```

   예상 결과: `CREATE ROLE`, `ALTER ROLE`, `GRANT ROLE` 여러 줄. `role "postgres" already exists`처럼 이미 있는 역할의 오류는 무시해도 됩니다. `\password`는 새 비밀번호를 두 번 묻습니다. 로그인하는 역할(`wisync_owner`, `wisync_app`, `wisync_operator`)마다 하고, 비밀번호는 비밀번호 파일이나 앱 서버의 환경 변수에만 넣습니다.

3. 새 DB를 만들고 접속 권한을 줍니다(2.2의 5번과 같음).

   ```sql
   CREATE DATABASE wisync_restore OWNER wisync_owner;
   REVOKE CONNECT ON DATABASE wisync_restore FROM PUBLIC;
   GRANT CONNECT ON DATABASE wisync_restore TO wisync_app, wisync_operator;
   ```

   예상 결과: `CREATE DATABASE`, `REVOKE`, `GRANT`. **한 PC 내장 서버**에는 운영자 로그인 `wisync_operator`가 없어 마지막 줄이 `ERROR:  role "wisync_operator" does not exist`로 실패합니다(앞의 두 줄은 이미 실행됨). 내장 서버는 11.3절의 3번처럼 `TO wisync_app`만 씁니다. 회사 PostgreSQL에서도 운영자 로그인 이름을 다르게 만들었다면 그 이름으로 바꿉니다.

4. 새 DB에 복원합니다. 스키마 소유자로 실행합니다. 오류가 하나라도 나면 전체를 취소합니다.

   ```powershell
   pg_restore --exit-on-error --single-transaction -h 127.0.0.1 -p 5432 -U wisync_owner -d wisync_restore E:\backup\20261224\wisync.dump
   ```

   예상 결과: 아무것도 출력하지 않고 끝납니다. `role "…" does not exist`가 나오면 2번(역할)을 먼저 합니다. 아무것도 복원되지 않았으므로 DB를 지우고 3번부터 다시 합니다.

5. 확인합니다. 새 DB에 접속해 마이그레이션 기록과 표 수를 봅니다.

   ```sql
   SELECT name FROM wisync.schema_migrations ORDER BY name;
   SELECT table_schema, count(*) FROM information_schema.tables
   WHERE table_schema IN ('wisync', 'wisync_server') GROUP BY 1 ORDER BY 1;
   ```

   예상 결과: 백업 시점의 마이그레이션 목록(3.1의 5번), `wisync`와 `wisync_server`의 표 수가 백업한 DB와 같습니다.

   표 수만 같으면 표 안이 비어 있어도 알 수 없으므로 **행 수도 비교합니다.** 11.1의 3번과 같은 명령을 `-d wisync_restore`로 실행해 다른 파일에 적고, 백업 때 적은 파일과 비교합니다. 11.1의 3번에서 뺀 표가 있으면 여기서도 똑같이 뺍니다.

   ```powershell
   psql -X -At -h 127.0.0.1 -p 5432 -U wisync_owner -d wisync_restore -o E:\backup\20261224\row_counts_restore.txt -c "SELECT 'wisync.employees', count(*) FROM wisync.employees UNION ALL SELECT 'wisync.user_accounts', count(*) FROM wisync.user_accounts UNION ALL SELECT 'wisync.manuals', count(*) FROM wisync.manuals UNION ALL SELECT 'wisync_server.manual_work', count(*) FROM wisync_server.manual_work UNION ALL SELECT 'wisync.generations', count(*) FROM wisync.generations UNION ALL SELECT 'wisync.quiz_questions', count(*) FROM wisync.quiz_questions UNION ALL SELECT 'wisync.content_results', count(*) FROM wisync.content_results UNION ALL SELECT 'wisync.video_watches', count(*) FROM wisync.video_watches"
   "psql 종료 코드: $LASTEXITCODE"
   Get-Content E:\backup\20261224\row_counts_restore.txt
   Compare-Object (Get-Content E:\backup\20261224\row_counts.txt) (Get-Content E:\backup\20261224\row_counts_restore.txt)
   ```

   예상 결과: `psql 종료 코드: 0`, `Get-Content`가 백업 때와 같은 여덟 줄(예: `wisync.employees|12` … `wisync.video_watches|5`)을 보여 주고, `Compare-Object`는 **아무것도 출력하지 않습니다**(두 파일이 같음).

   종료 코드가 0이 아니면 psql 오류 문구(예: `relation "…" does not exist`)를 보고, 11.1의 3번에서 뺀 표를 여기서도 뺐는지 확인한 뒤 다시 실행합니다. 이때 복원 파일이 비어 있어 `Compare-Object`가 `매개 변수 'DifferenceObject'이(가) null이어서 인수를 바인딩할 수 없습니다.`(영어 Windows는 `… because it is null`) 오류를 냅니다. 이것도 "다름"으로 보고 아래 순서를 따릅니다. 행 수 비교의 한계(내용이 다르거나 8개 밖의 표)는 11.1의 3번에 적었습니다.

   다르면(`Compare-Object`가 `=>`, `<=`가 붙은 줄을 출력하면. `<=`는 백업 때 값, `=>`는 복원한 값):
   1. **6번(넘기기)으로 가지 마세요.** 지금 쓰는 `wisync` DB는 아직 그대로이므로 앱은 원래 DB로 다시 켤 수 있습니다.
   2. 원인을 확인합니다. 백업 때 앱을 멈추지 않았는지(11.1의 1번), 다른 날짜의 `wisync.dump`를 복원했는지, 4번에서 오류가 났는데 넘어갔는지 봅니다. `wisync_server.manual_work`만 다르면 백엔드 표이므로 백엔드 담당과도 확인합니다(다른 팀원 담당).
   3. 새 DB를 지우고(`DROP DATABASE wisync_restore;`, PostgreSQL 관리자) 3번부터 다시 합니다. 이 DB는 방금 만든 복원용이라 지워도 원본에 영향이 없습니다.
   4. 다시 해도 다르면 복구를 멈추고, 두 파일(`row_counts.txt`, `row_counts_restore.txt`)과 함께 DB 담당에게 알립니다.

6. 새 DB로 넘깁니다. PostgreSQL 관리자로, 두 DB에 아무도 접속하지 않은 상태에서 이름을 바꿉니다. 앱의 접속 설정(`dbname=wisync`)은 그대로 둡니다.

   ```sql
   ALTER DATABASE wisync RENAME TO wisync_before_restore;
   ALTER DATABASE wisync_restore RENAME TO wisync;
   ```

   예상 결과: `ALTER DATABASE` 두 줄. `is being accessed by other users`가 나오면 접속한 프로그램(앱, pgAdmin 등)을 닫고 다시 합니다.

7. 콘텐츠 폴더를 되돌립니다. 지금 폴더는 이름만 바꿔 남기고, 백업을 원래 위치로 복사합니다.

   ```powershell
   Rename-Item $env:WISYNC_CONTENT_DIR "$($env:WISYNC_CONTENT_DIR)_before_restore"
   robocopy E:\backup\20261224\content $env:WISYNC_CONTENT_DIR /E /COPY:DAT /R:1 /W:1
   ```

8. 백업 시점과 맞는 코드로 앱을 시작합니다. 권한은 백업에 들어 있어 다시 줄 필요가 없습니다.
9. 확인한 뒤 `wisync_before_restore` DB와 `_before_restore` 폴더를 정리합니다. 지우기 전에 승인을 받으세요.

2026-12-24 임시 PostgreSQL 19 두 대에서 이 절차를 시험했습니다(`origin/develop`의 `back-end/tables.sql`로 만든 `wisync_server` 표와 가짜 데이터): 예전 `-n wisync` 백업에는 `wisync_server` 표가 없음, 새 백업을 같은 서버의 새 DB와 역할 파일을 실행한 새 서버에 각각 복원해 표 목록·행 수·행 내용·제약·FK 대상 스키마(`wisync`)·권한·마이그레이션 기록이 원본과 같음, 새 서버의 `wisync_app`으로 두 스키마를 읽음, DB 이름 바꿔 넘기기. `robocopy`는 가짜 파일로만 해 봤습니다. PostgreSQL 17은 이 PC에 없어 **미검증**입니다.

2026-12-28(4차 검토 뒤) 표 8개로 늘린 행 수 비교를 임시 PostgreSQL 19(저장소 밖, trust)에서 이 문서의 명령을 그대로(포트와 폴더만 바꿔) 시험했습니다(001~010과 `tables.sql`, 가짜 데이터: 사원 3, 계정 2, 매뉴얼 1, `manual_work` 1, 생성 1, 퀴즈 문항 2, 퀴즈 응답 1, 시청 기록 1). 백업 때 `psql 종료 코드: 0`, 줄 수 `8` → 새 DB에 복원 뒤 같은 여덟 줄, `Compare-Object` 출력 없음. `--schema-only` 복원은 열여섯 줄(`=>` 0 여덟, `<=` 원본 여덟)로 잡아냄. `wisync_server`가 없는 DB는 `psql 종료 코드: 1`, 빈 파일, `Compare-Object`의 `DifferenceObject … null` 오류. 옛 010 DB는 `relation "wisync.video_watches" does not exist`(rc 1)이고 `schema_migrations` 확인에서 `010_drop_watches_and_embeddings.sql`이 보임.

2026-12-28 행 수 비교(11.1의 3번, 11.2의 5번, 그때는 표 3개)를 임시 PostgreSQL 19(저장소 밖, `127.0.0.1`, trust)에서 이 문서의 명령 그대로 시험했습니다(001~010과 `back-end/tables.sql`, 가짜 데이터: 매뉴얼 3, `manual_work` 3, 시청 기록 5). `pg_dump` → 새 DB에 `pg_restore` 뒤 두 파일이 같아 `Compare-Object` 출력 없음. 표만 복원하고 행은 빈 DB(`pg_restore --schema-only`)는 5번의 표 수가 원본과 같았지만(`wisync|23`, `wisync_server|3`) 행 수 비교에서 여섯 줄(`=>` 0, `<=` 원본 값)이 나와 잡아냈습니다. `wisync_server` 스키마가 없는 DB에서는 `relation "wisync_server.manual_work" does not exist`가 나오고, 그 부분을 뺀 명령은 두 줄을 출력했습니다.

### 11.3 한 PC 내장 서버일 때 (`back-end/local_db.py`)

**내장 서버**는 회사 PostgreSQL 없이, 서버(앱)가 자료 폴더 안의 PostgreSQL을 직접 켜고 끄는 방식입니다. 자료 폴더의 `.env`나 서버를 켜는 창에 `DATABASE_URL`이 없으면 이 방식이 됩니다(`back-end/local_db.py:3`, `:98`). 서버 상태 화면의 데이터베이스 칸에 "이 서버 PC에 저장해요."라고 나오고 "자동 백업" 칸이 보이면 내장 서버입니다(`front-end/pages/prototype/screens/admin.js:348-352`). 11.1·11.2절은 2.2절 역할(회사 PostgreSQL)을 기준으로 썼으므로, 내장 서버는 아래 차이를 보고 이 절대로 합니다.

origin/develop `c1aa9a0` 코드로 확인한 내장 서버의 구성(백엔드 파일, 다른 팀원 담당. 2026-12-31 `6d94267`에서 다시 봄: `local_db.py`·`main.py`는 같고 `store.py`만 한 줄 밀림):

| 항목 | 내장 서버 | 근거 |
| --- | --- | --- |
| 자료 폴더 | `WISYNC_DATA_DIR`, 없으면 `%USERPROFILE%\WI-Sync`. 서버를 켤 때 창에 나옴 | `local_db.py:17`, `front-end/README.md` |
| PostgreSQL 프로그램 | `<자료 폴더>\postgres\bin` (사용자가 넣은 zip의 `pgsql` 폴더) | `local_db.py:18` |
| DB 파일(클러스터) | `<자료 폴더>\postgres-data` | `local_db.py:19` |
| 비밀번호 | `<자료 폴더>\postgres-password.txt` 한 파일. `postgres`, `wisync_owner`, `wisync_app`이 모두 이 값을 씀(`scram-sha-256`). **파일 내용을 문서·화면 기록에 옮기지 마세요** | `local_db.py:20`, `:39`, `:62-67` |
| 접속 | `127.0.0.1`만. 포트는 55432, 쓰고 있으면 빈 포트. 켜져 있는 동안은 `postgres-data\postmaster.pid`의 넷째 줄이 포트 | `local_db.py:45`, `:107`, `:110` |
| 역할 | `wisync_owner`(로그인), `wisync_app_runtime`, `wisync_directory_operator`, `wisync_app`(로그인, 운영자 역할을 `INHERIT FALSE, SET TRUE`로 받음). **운영자 로그인 `wisync_operator`는 없음** | `local_db.py:64-68` |
| DB 접속 권한 | `wisync`의 CONNECT는 `wisync_app`에만. 서버를 켤 때마다 다시 줌 | `local_db.py:71-73` |
| 콘텐츠 폴더 | `WISYNC_CONTENT_DIR`, 없으면 `<자료 폴더>\files` | `back-end/store.py:25` |
| 켜고 끄기 | 서버와 함께 켜고, 서버 창에서 Ctrl+C로 끄면 DB도 끔. 창을 그냥 닫으면 DB만 켜진 채 남을 수 있음 | `back-end/main.py:167-171`, `local_db.py:109-110` |
| 마이그레이션 | 소유자 접속을 스스로 넣어 켤 때마다 `migrate`·권한 파일·`tables.sql`을 실행(2.3절 "개발·시험 DB"와 같음). develop `3d318ab`부터 `tables.sql`을 실행한 뒤, 그 내용이 지난번과 달랐으면 해시(SHA-256)를 `<자료 폴더>\tables-applied.txt`에 적습니다. `tables.sql`이 실패하면 적지 않습니다 | `local_db.py:112-113`, `back-end/store.py:55-56`; `tables-applied.txt`는 origin/develop `d9b6029` `store.py:36-37`, `:72-84` |
| 자동 백업 | 서버가 켜져 있는 동안 하루에 한 번. 백업 폴더는 `WISYNC_BACKUP_DIR`, 없으면 `<자료 폴더>\backups`. 최근 14개만 남김 | `back-end/backup.py:25-26`, `main.py:165-166` |

방법은 세 가지입니다. 평소에는 **가. 자동 백업**이 저절로 되므로 따로 할 일이 없고, 되살릴 때 `start.py restore`를 씁니다. 자동 백업과 별도로 한 벌 더 남기고 싶으면 **나. 자료 폴더 통째 복사**를, 11.1·11.2와 같은 백업 파일(`wisync.dump`)과 역할 파일이 필요하면(회사 PostgreSQL로 옮길 때, 표 단위로 확인하고 싶을 때) **다. `pg_dump`** 방법을 씁니다. 세 방법 모두 DB와 콘텐츠를 같은 시점에 함께 백업합니다. (2026-12-30 이전 화면에 있던 "자동 백업은 아직 없으니, 서버를 끈 뒤 자료 폴더를 통째로 복사해 두세요" 문구는 `370b595`에서 빠졌습니다.)

아래 예시의 자료 폴더(`%USERPROFILE%\WI-Sync`), 백업 폴더(`E:\backup\20261230`), 날짜·시각이 붙은 이름은 가짜 값입니다. PowerShell에서 실행합니다.

#### 가. 자동 백업과 되살리기 (기본, `back-end/backup.py`)

**자동 백업이 하는 일** (코드로 확인, 백엔드 파일이라 다른 팀원 담당. 아래 표의 줄 번호는 2026-12-31 `6d94267` 기준, `eb1f4ac`에서 바뀐 것 포함. `73e3c2d`(origin/DB `9d4a325`)에서는 import 한 줄이 늘어 17~191줄은 1줄씩, 되살리기(192줄)부터는 14줄씩 뒤로 밀림. 되살리기 단계의 줄 번호는 `9d4a325` 기준):

| 항목 | 내용 | 근거 |
| --- | --- | --- |
| 언제 | 서버가 켜져 있는 동안 10분마다 보고, 마지막 백업 뒤 24시간이 지났으면 만듭니다. 하루 넘게 꺼져 있었으면 켤 때 바로 합니다. 계정이 하나도 없는 새 DB(첫 관리자를 만들기 전)는 건너뜁니다. 실패하면 1시간 10분쯤 뒤에 다시 합니다 | `backup.py:26`, `:154-172` |
| 새 판으로 바꾸기 전(2026-12-31 develop `d99bd7a`부터) | 켤 때 코드에 아직 적용하지 않은 마이그레이션 번호가 있고 계정이 하나라도 있으면, 적용하기 **전에** 같은 방식의 백업을 하나 만듭니다(서버 창 `데이터베이스를 새 판으로 바꾸기 전에 백업하고 있어요. …`). develop `3d318ab`부터는 `tables.sql`의 해시가 `tables-applied.txt`와 다를 때와 그 파일이 없을 때(이 코드로 처음 켜는 쓰던 서버)도 같은 백업을 합니다. 백업하지 못하면 마이그레이션도 `tables.sql`도 실행하지 않고 멈추며, 해시 기록도 그대로입니다(12장). 적용한 번호가 없는 처음 설치는 백업하지 않고, 계정이 없으면 백업 없이 지나갑니다. 회사 PostgreSQL은 하지 않습니다. 2026-12-31 임시 PostgreSQL 19에서 확인(3.9절 적용 순서 1번, 아래 "tables.sql 해시 기록") | origin/develop `d9b6029` `back-end/store.py:49-57`, `:72-76` |
| 누가 | 내장 서버일 때만(`main.py:165-166`). 회사 PostgreSQL에서는 하지 않습니다 | `backup.py:1-5` |
| 어디에 | `.env`의 `WISYNC_BACKUP_DIR`, 비어 있으면 `<자료 폴더>\backups`. 같은 디스크면 디스크가 고장 날 때 함께 사라지므로 USB나 다른 디스크의 폴더를 권합니다(서버 상태 화면에도 경고) | `backup.py:25`, `:184`, `back-end/.env.example` |
| 무엇을 | 백업 하나가 `WI-Sync 2026-12-31 094855` 같은 폴더 하나입니다. 안에 `wisync.dump`(`pg_dump -Fc`, 스키마 소유자 접속, `wisync` DB 전체), `files\`(콘텐츠 폴더. 지난 백업과 같은 파일은 자리를 더 쓰지 않게 하드 링크로 이어 붙임, 만드는 중인 `making-` 영상은 뺌), `info.json`(만든 시각, 표마다 행 수, 찾지 못한 파일 수)이 있습니다. 역할(`roles.sql`)은 담지 않습니다. 내장 서버는 켤 때 역할을 스스로 만들기 때문입니다(`local_db.py:58-73`) | `backup.py:29-30`, `:88-151` |
| 같은 시점 | DB 스냅숏(같은 순간의 DB 모습)을 잡아 행 수, 파일 목록, `pg_dump`가 모두 같은 시점이 되게 하고, 파일은 그 앞뒤로 두 번 복사합니다 | `backup.py:130-137` |
| 몇 개 | 최근 14개만 남기고 오래된 것은 지웁니다. 다만 2026-12-31 `eb1f4ac`부터 **파일이 빠진 백업(`info.json`의 `missing`이 0이 아님)이 이어져 14개를 넘어도, 빠진 것이 없는 마지막 백업 하나는 지우지 않습니다.** 만들다 멈춘 `making-WI-Sync …` 폴더는 다음 백업 때 지웁니다 | `backup.py:26`, `:117-118`, `:146-150` |
| 공간 | DB 크기 + 새로 복사할 파일 + 500MB가 남아 있지 않으면 만들지 않고 `백업할 디스크에 남은 공간이 모자라요.`를 서버 상태 화면에 보입니다 | `backup.py:28`, `:123-127` |
| 확인 | 서버 상태 화면의 "자동 백업" 칸: 마지막 백업 시각, 보관 개수, 폴더, 찾지 못한 PDF·영상 수(이때 `빠진 것이 없는 백업은 <시각> 것이고, 지우지 않고 남겨 둬요.` 또는 `빠진 것이 없는 백업은 아직 없어요.`), 같은 디스크 경고 | `admin.js:349-352`, `back-end/status.py:61`, `backup.py:179-188` |

**`tables.sql` 해시 기록(`tables-applied.txt`, 2026-12-31 develop `3d318ab`부터)**: **해시**는 파일 내용으로 계산한 짧은 지문으로, 내용이 한 글자라도 바뀌면 달라집니다. 내장 서버는 마지막으로 실행한 `back-end/tables.sql`(백엔드 담당 파일)의 SHA-256 해시를 `<자료 폴더>\tables-applied.txt`에 적고, 켤 때 지금 파일의 해시와 견줍니다(origin/develop `d9b6029` `store.py:36-37`, `:72-84`, 코드 읽기와 아래 시험). `tables.sql`은 해시와 상관없이 **켤 때마다 실행**하고, 해시는 그 전에 백업할지만 정합니다.

| 켤 때 | 백업 | `tables-applied.txt` |
| --- | --- | --- |
| 해시가 같음, 새 번호 없음 | 하지 않음 | 그대로 |
| 해시가 다름(새 코드의 `tables.sql`이 바뀜) | 실행하기 전에 함 | 실행에 성공하면 새 해시 |
| 파일이 없음(`3d318ab` 이후 코드로 처음 켜는 쓰던 서버, 또는 사람이 지움) | 한 번 함 | 실행에 성공하면 새로 적음 |
| 적용한 번호가 없는 새 DB | 하지 않음 | 새로 적음 |
| 백업 실패 | — | 그대로(마이그레이션·`tables.sql` 모두 실행하지 않고 멈춤, 12장) |
| `tables.sql` 실행 실패 | 실행 전에 이미 함 | 그대로. 이 파일은 한 묶음이라 전부 취소되고, 고친 뒤 켜면 다시 백업하고 실행 |

2026-12-31 임시 PostgreSQL 19(저장소 밖, `127.0.0.1` trust)에서 origin/develop `d9b6029`의 `back-end/` 사본을 내장 방식처럼(`local_db.make_database`로 역할·DB를 만들고 `local_db.running`을 켜고, `pg_dump`·`pg_restore`는 PostgreSQL 19 프로그램) 켜며 위 여섯 경우를 모두 확인했습니다(가짜 사원 1명 가입, `tables.sql` 끝에 빈 표 하나를 만드는 줄을 더해 "바뀜"을 만들고, `SELECT 1/0;`을 더해 "실행 실패"를 만듦, 아래 되살린 뒤 경우까지 20개 통과). 이어서 `check_db.py before`·`after`도 통과했습니다.

**되살린 뒤에는 해시 기록이 DB와 어긋날 수 있습니다.** `start.py restore`는 DB와 `files`만 바꾸고 `tables-applied.txt`는 그대로 둡니다(`backup.py`의 `restore`, 코드 읽기). 그래서 `tables.sql`이 바뀌기 전의 백업으로 되살리면, DB는 예전 `tables.sql` 상태인데 기록은 지금 해시라서 다음에 켤 때 **백업 없이** 지금 `tables.sql`을 실행합니다(위 시험에서 확인: 가장 오래된 백업으로 되살린 뒤 켜기 → 백업 수 그대로, 지금 `tables.sql`의 내용은 다시 생김). 되살리는 데 쓴 백업과 `wisync_before_…` DB가 남아 있으므로 잃는 자료는 없지만, 켜기 전에 한 벌 더 남기고 싶으면 되살린 뒤 서버를 켜기 전에 `<자료 폴더>\tables-applied.txt`를 지웁니다. 그러면 위 표의 "파일이 없음"대로 실행하기 전에 한 번 백업합니다(위 시험에서 되살린 직후 지우고 켜 확인: 백업 1개 생김, 해시 다시 적음). `restore`가 이 파일을 지우면 이 일을 손으로 하지 않아도 되므로 백엔드 담당과 맞출 일로 남깁니다(다른 팀원 담당, 확인 필요).

백업 폴더에는 직원 이름, 비밀번호 해시(원문이 아닌 변환 값), 점수가 들어 있습니다. 아무나 볼 수 없는 곳에 두세요. 자료 폴더의 `postgres-password.txt`와 `.env`는 담기지 않습니다.

**되살리기** (같은 PC):

1. 서버 창에서 Ctrl+C로 서버를 끕니다. 서버가 켜져 있으면 되살리기는 `WI-Sync 서버가 이미 켜져 있어요. 켜져 있는 서버 창을 그대로 쓰거나, 그 창을 닫은 뒤 다시 켜 주세요.`를 보이고 멈춥니다(`local_db.py:76-88`).
2. 저장소 폴더에서 아래를 실행합니다. 서버를 켤 때와 같이 먼저 자료 폴더의 가상 환경을 준비한 뒤 `back-end/backup.py`를 실행합니다(`back-end/start.py:57`).

   ```powershell
   python back-end/start.py restore
   ```

   예상 결과(새것부터 번호가 붙습니다):

   ```text
   백업 폴더: C:\Users\<사용자>\WI-Sync\backups
   1. 2026-12-31 09:48 · 직원 12명, 매뉴얼 1개

   고른 백업 뒤에 생긴 가입, 매뉴얼, 점수는 되살린 뒤에 보이지 않아요. 지금 자료는 지우지 않고 따로 남겨 둬요.
   따로 남겨 둔 자료는 최근 3번 것까지만 두고, 더 오래된 것은 되살린 뒤에 지워요.
   되살릴 번호 (그만두려면 그냥 Enter):
   ```

   파일이 빠진 백업은 줄 끝에 ` · 파일이 빠진 백업`이 붙습니다(2026-12-31 `eb1f4ac`부터, `9d4a325` `backup.py:277-280`).

   백업이 없으면 `백업이 없어요. 찾은 곳: <백업 폴더>`로 끝납니다. 그냥 Enter를 누르면 `그만뒀어요. 바뀐 것은 없어요.`로 끝납니다.

3. 되살릴 번호를 넣고 Enter를 누릅니다. 프로그램이 하는 일(`9d4a325` `backup.py:193-244`):
   0. 전에 되살리다 남은 `wisync_restore` DB와 `files_restoring` 폴더가 있으면 지웁니다(`:216-217`).
   1. 새 DB `wisync_restore`를 만들고, 바로 PUBLIC의 접속 권한을 빼고 `wisync_app`에만 줍니다(2026-12-31 `eb1f4ac`부터. 이름을 바꿔도 권한은 그대로 따라감). 그다음 `wisync.dump`를 한 묶음(`--single-transaction`)으로 복원합니다.
   2. 표마다 행 수를 `info.json`과 견줍니다. 다르면 `되살린 줄 수가 백업할 때와 달라요. 지금 자료는 그대로예요. 다른 날짜의 백업으로 해 보세요.`로 멈춥니다.
   3. 되살린 DB가 쓰는 PDF·영상·게임 파일(`manuals.source_path`, `content_videos.file_path`, `content_games.file_path`)이 백업의 `files`에 모두 있는지 봅니다(`eb1f4ac`부터). 빠졌으면 아무것도 바꾸지 않고 `이 백업에는 PDF나 영상 n개가 빠져 있어서 멈췄어요. 지금 자료는 그대로예요.`와 빠진 파일(10개까지)을 보인 뒤 `빠진 채로 되살리려면 "빠진 채로"라고 적어 주세요 (그만두려면 그냥 Enter):`를 묻습니다. 그냥 Enter면 `그만뒀어요. 바뀐 것은 없어요.`로 끝나고, `빠진 채로`를 적으면 처음부터 다시 되살리되 파일 검사를 건너뜁니다(그 PDF와 영상은 볼 수 없음). 다른 날짜의 온전한 백업이 있으면 그것을 고르세요.
   4. 로그인 세션(`account_sessions`)을 모두 지웁니다. 모든 사람이 다시 로그인합니다.
   5. 콘텐츠 폴더를 백업의 `files`로 바꾸고, 지금 폴더는 `files_before_<날짜_시각>`으로 이름만 바꿔 남깁니다.
   6. 지금 DB `wisync`를 `wisync_before_<날짜_시각>`으로, `wisync_restore`를 `wisync`로 이름을 바꿉니다.
   7. 되살리기에 성공하면 `wisync_before_<날짜_시각>` DB와 `files_before_<날짜_시각>` 폴더를 최근 3번 것만 남기고 지웁니다(`eb1f4ac`부터, `9d4a325` `backup.py:247-266`, `:296-301`). 지우지 못한 것이 있으면 `오래된 자료 가운데 지우지 못한 것이 있어요. 그대로 써도 돼요.`와 그 이름을 보입니다.

   예상 결과:

   ```text
   되살렸어요. 이제 서버를 켜고 다시 로그인해 주세요.
   되살리기 전 자료는 데이터베이스 wisync_before_20261231_094934와 폴더 C:\Users\<사용자>\WI-Sync\files_before_20261231_094934에 남아 있어요.
   ```

   어느 단계에서든 실패하면 `되살리지 못했어요. 지금 자료는 그대로예요.`와 까닭이 나옵니다(예: 백업 파일이 깨졌으면 `pg_restore 실패: … 입력 파일을 읽을 수 없음: 파일 끝`).

   **중간에 그만두면(2026-12-31 `73e3c2d`부터).** 1~6번 사이에 오류가 나거나 Ctrl+C로 그만두면, 그 되살리기가 만든 `wisync_restore` DB(붙어 있는 접속도 끊고 지움, `WITH (FORCE)`)와 파일 사본 `files_restoring`을 **바로** 지웁니다(`making_database`, `backup.py:193-203`). 지금 DB `wisync`, 콘텐츠 폴더, 전에 남긴 `wisync_before_*`·`files_before_*`는 건드리지 않습니다. 6번의 이름 바꾸기가 실패하면 콘텐츠 폴더를 먼저 원래대로 돌린 뒤 지웁니다(`:233-243`). 다만 창을 닫거나 PC가 꺼지면 지울 틈이 없어 남을 수 있고, 그것은 다음 되살리기가 0번에서 지웁니다. 파일이 빠져 멈춘 뒤(3번) `빠진 채로`를 묻는 동안에도 `wisync_restore`는 이미 지워져 있습니다.

4. 서버를 다시 켭니다(`python back-end/start.py`). 켤 때 `wisync`의 접속 권한을 `wisync_app`에만 다시 주고, 백업 뒤에 나온 새 마이그레이션이 있으면 적용합니다(위 표 "DB 접속 권한", "마이그레이션").

**되살린 뒤 남는 것** (자동 백업의 14개 정리 대상이 아닙니다. 2026-12-31 `eb1f4ac`부터는 되살리기에 성공할 때마다 최근 3번 것만 남깁니다):

| 남는 것 | 위치 | 언제 지워지나 |
| --- | --- | --- |
| `wisync_before_<날짜_시각>` | 내장 서버의 DB(되살리기 전 DB) | 되살리기에 성공할 때 최근 3번 것만 남기고 프로그램이 지움. 이름이 `wisync_before_` + 날짜 8자리 + `_` + 시각 6자리일 때만(손으로 만든 다른 이름은 그대로) |
| `files_before_<날짜_시각>` | 콘텐츠 폴더 옆(기본 `<자료 폴더>\files_before_…`) | 위와 같음(같은 시각의 DB와 폴더를 한 번으로 셈) |
| `wisync_restore`, `files_restoring` | 내장 서버의 DB와 콘텐츠 폴더 옆(되살리다 멈춘 것) | 2026-12-31 `73e3c2d`부터 오류·Ctrl+C로 멈추면 그 자리에서 지움. 창 닫기·PC 꺼짐으로 남은 것은 다음 되살리기를 시작할 때 지움(`9d4a325` `backup.py:216-217`). 위의 3번 정리 대상은 아님 |

더 빨리 지우거나 3번보다 적게 남기려면, 되살린 자료가 맞는지 확인한 뒤 **승인을 받고** 지웁니다. 서버를 끈 상태에서 DB만 켜고(아래 "다. `pg_dump`"의 1번과 같은 명령) 실행합니다.

```powershell
& "$bin\psql.exe" -h 127.0.0.1 -p $port -U postgres -d postgres -c "SELECT datname, pg_size_pretty(pg_database_size(datname)) AS size FROM pg_database WHERE datname LIKE 'wisync\_%' ORDER BY 1"
& "$bin\psql.exe" -h 127.0.0.1 -p $port -U postgres -d postgres -c "DROP DATABASE wisync_before_20261231_094934" -c "DROP DATABASE IF EXISTS wisync_restore"
Remove-Item "$data\files_before_20261231_094934" -Recurse -Confirm:$false
& "$bin\pg_ctl.exe" stop -m fast -w -D "$data\postgres-data"
Remove-Item Env:PGPASSWORD
```

예상 결과: 첫 줄은 남은 DB와 크기 목록(`wisync`는 `\_` 때문에 나오지 않음), 그다음 `DROP DATABASE` 두 줄, `서버 멈추었음`. 이름은 첫 줄에 나온 실제 이름으로 바꿔 씁니다.

**다른 PC로 되살리기:** 새 PC의 자료 폴더 `postgres`에 PostgreSQL 프로그램을 넣고, `.env`의 `WISYNC_BACKUP_DIR`에 백업 폴더(예: USB의 폴더)를 적은 뒤 `python back-end/start.py restore`를 실행합니다. 서버를 한 번도 켜지 않은 PC여도 되살리기가 DB와 역할을 먼저 만듭니다(`local_db.py:94-115`). 이때 PostgreSQL은 **백업을 만든 PC와 같거나 더 높은 주 버전**(예: 백업이 19면 19 이상)이어야 합니다. `pg_restore`는 더 높은 버전의 `pg_dump`가 만든 파일을 읽지 못할 수 있기 때문입니다(11장 "준비"와 같은 규칙). 원래 PC의 버전은 서버 상태 화면의 "PostgreSQL …" 또는 `& "$data\postgres\bin\postgres.exe" --version`(예: `postgres (PostgreSQL) 19.0`)으로 봅니다. 같은 19끼리만 시험했고, 더 높은 버전으로 옮기는 것은 **미검증**입니다.

**전에 적었던 주의 세 가지는 2026-12-31 `eb1f4ac`(develop에 들어감)로 고쳐졌습니다** (백엔드 동작, 다른 팀원 담당. 아래 시험으로 확인):
- 콘텐츠 파일 일부를 찾지 못한 백업도 완료본으로 남는 것은 같지만(`info.json`의 `missing`, 서버 상태 화면 경고), 이제 되살리기가 파일을 다시 확인하고 빠졌으면 멈춥니다(위 3번의 3). 빠진 백업이 이어져도 마지막 온전한 백업은 지우지 않습니다.
- 서버는 잠겨서 못 지운 파일을 `<자료 폴더>\files-to-delete.txt`에 적어 두었다가 다음에 켤 때 지웁니다. 이제 지우기 전에 DB가 그 파일을 아직 쓰는지(`manuals.source_path`, `content_videos.file_path`, `content_games.file_path`) 보고, 쓰는 파일은 남깁니다(`store.py:133-142`, `backup.py:32-33`). 그래서 되살린 DB가 다시 가리키는 파일은 지워지지 않습니다.
- 되살린 직후의 `wisync`도 PUBLIC 접속 권한이 없고 `wisync_app`만 접속할 수 있습니다(위 3번의 1).

전에 적었던 "파일이 빠져 멈춘 뒤 그만두면 `wisync_restore`가 다음 되살리기 전까지 남는다"는 2026-12-31 `73e3c2d`로 고쳐졌습니다(위 "중간에 그만두면"). 회사 PostgreSQL은 자동 백업과 `start.py restore`를 쓰지 않습니다(11.1·11.2절).

2026-12-31 `73e3c2d` 확인(임시 PostgreSQL 19, 저장소 밖, origin/DB `9d4a325`의 `back-end/` 사본, `backup.make()`·`restore()`를 직접 부름, `pg_dump`·`pg_restore`는 PostgreSQL 19 프로그램을 실행만, 24개 통과): `pg_restore` 뒤 Ctrl+C, `pg_restore` 중 Ctrl+C(그 DB에 접속이 남은 채), 줄 수 다름, 파일 복사 뒤 Ctrl+C, 지금 DB에 다른 접속이 있어 이름 바꾸기 실패, 파일 빠진 백업 — 여섯 경우 모두 `wisync_restore`와 `files_restoring`이 바로 없어지고, DB 목록(`wisync`, 전에 남긴 `wisync_before_*` 둘)·지금 DB의 값·콘텐츠 폴더가 그대로. 손으로 만든 `wisync_restore`와 `files_restoring`(창 닫기 흉내)은 다음 되살리기가 지우고 성공. Ctrl+C는 파이썬에 `KeyboardInterrupt`를 일으켜 흉내 냈고, 실제 창에서 Ctrl+C와 창 닫기는 하지 않았습니다(미검증).

2026-12-31 임시 PostgreSQL 19(저장소 밖, 포트 55941)에서 origin/DB `4bdef60`(develop `c1aa9a0`과 같은 내용)의 `back-end/local_db.py`·`store.py`·`backup.py`를 그대로 불러(자료 폴더만 임시 폴더, 포트만 고정) 시험했습니다(가짜 데이터: 사원 12, 관리자 1, 매뉴얼 1). `backup.make()` → 위 폴더 구성, `backup.py` 직접 실행(가상 환경 준비를 거치는 `start.py`는 설치가 필요해 실행하지 않음)으로 위 출력 원문(Enter → 그만둠, 종료 코드 1; `1` → 되살림, 종료 코드 0; 서버 잠금 중·`DATABASE_URL` 있음 → 위 문구, 종료 코드 1), 되살린 뒤 서버 켜기와 앱 계정 접속(사원 12), 남은 DB 목록·`DROP DATABASE` 두 줄. 2026-12-31 11차 검토에서는 같은 방식으로 같은 PC·새 클러스터(다른 PC 흉내) 되살리기 뒤 표·칼럼·함수·스키마 권한과 제약·인덱스·트리거(1715줄)가 원본과 같음, 깨진 백업에서 지금 DB가 그대로임, 위 "지울 파일 목록" 문제를 확인했습니다. 2026-12-31 `eb1f4ac` 반영 뒤에는 develop `6d94267` 사본(저장소 밖, 임시 PostgreSQL 19, `pg_dump`·`pg_restore`는 PostgreSQL 19 프로그램을 실행만)으로 `backup.make()`·`restore()`·`clean_before()`·`store.remove_leftovers()`를 직접 불러 확인했습니다(가짜 매뉴얼 2개, 그중 PDF 하나를 뺌): 빠진 백업 `missing=1`, 가짜 백업 15개 + 새 백업에서 가장 오래된 온전한 백업은 남고 그다음 것이 지워짐, 서버 상태 `whole`이 그 시각, 빠진 백업으로 되살리기 → 멈춤(`wisync` 그대로, `wisync_before_*` 없음, `wisync_restore`만 남음, 그 DB의 PUBLIC 접속 권한 없음), 온전한 백업으로 되살리기 → 새 `wisync`의 권한 `{=T/wisync_owner,wisync_owner=CTc/wisync_owner,wisync_app=c/wisync_owner}`(PUBLIC은 임시 표만), 오래된 `wisync_before_*`·`files_before_*` 4번 중 최근 3번만 남고 규칙에 맞지 않는 이름(`wisync_before_keepme`)은 그대로, 지울 파일 목록에 DB가 쓰는 PDF와 쓰지 않는 파일을 적고 `remove_leftovers()` → 쓰는 PDF만 남음. CLI 입력(`빠진 채로`)은 실행하지 않았습니다(미검증).

#### 나. 자료 폴더 통째 복사

자료 폴더에는 DB 파일, PostgreSQL 프로그램, 콘텐츠(`files`), 비밀번호 파일, `.env`, 가상 환경(`venv`), 마지막으로 실행한 `tables.sql`의 해시 `tables-applied.txt`(develop `3d318ab`부터, 위 가)가 함께 있습니다. 폴더째 복사하고 되돌리면 이 해시도 DB와 같은 때의 것이 됩니다. 서버와 DB를 모두 끈 뒤 폴더째 복사하면 같은 PC에서 그대로 되돌릴 수 있습니다. **기본 위치의 자동 백업 폴더 `backups`(최대 14개)와 되살린 뒤 남은 `files_before_…`, DB 안의 `wisync_before_…`도 함께 복사**되므로 크기를 먼저 확인하세요. 자동 백업 폴더를 빼려면 3번 명령 끝에 `/XD "$data\backups"`를 붙입니다(되돌릴 때 백업 목록이 그때 것으로 돌아가지 않게 하려는 경우에도 같음).

1. 서버 창에서 Ctrl+C로 서버를 끕니다.
2. DB가 꺼졌는지 확인합니다.

   ```powershell
   $data = "$env:USERPROFILE\WI-Sync"
   $bin = "$data\postgres\bin"
   & "$bin\pg_ctl.exe" status -D "$data\postgres-data"
   "pg_ctl status 종료 코드: $LASTEXITCODE"
   ```

   예상 결과: `pg_ctl: 가동 중인 서버가 없음`(영문 `no server running`), 종료 코드 `3`. `서버가 실행 중임`이 나오면(창을 그냥 닫은 경우) 먼저 끕니다: `& "$bin\pg_ctl.exe" stop -m fast -w -D "$data\postgres-data"` → `서버 멈추었음`.

3. 폴더를 복사합니다. 이미 있는 백업 폴더를 덮어쓰지 마세요.

   ```powershell
   robocopy $data E:\backup\20261230\WI-Sync /E /COPY:DAT /R:1 /W:1
   "robocopy 결과 코드: $LASTEXITCODE"
   ```

   예상 결과: 요약의 `실패`(Failed)가 0이고 결과 코드가 0~7(새로 복사하면 보통 1). 백업 폴더에는 비밀번호 파일과 `.env`가 들어 있으므로 권한이 제한된 저장 장치에 둡니다.

4. 되돌릴 때: 서버와 DB를 끈 상태(1~2번)에서, 지금 폴더는 이름만 바꿔 남기고 백업을 원래 위치로 복사한 뒤 서버를 켭니다.

   ```powershell
   Rename-Item $data "${data}_before_restore"
   robocopy E:\backup\20261230\WI-Sync $data /E /COPY:DAT /R:1 /W:1
   "robocopy 결과 코드: $LASTEXITCODE"
   ```

   예상 결과: 결과 코드 0~7. 서버를 켜면 백업 때의 DB와 파일로 돌아갑니다. 백업 뒤에 나온 새 코드로 켜면 켤 때 새 마이그레이션이 적용됩니다(위 표 "마이그레이션"). 확인한 뒤 `_before_restore` 폴더를 지우기 전에 승인을 받습니다.

- 같은 PC·같은 자료 폴더 위치로 되돌리는 것만 시험했습니다. **다른 PC나 다른 위치로 옮기는 것은 미검증**입니다(가상 환경 `venv`는 만든 위치를 기억하므로, 옮긴 뒤 서버가 다시 만드는지는 백엔드 `start.py` 동작이라 다른 팀원 담당, 확인 필요).

#### 다. `pg_dump`로 백업 파일 만들기

1. 서버 창에서 Ctrl+C로 서버를 끄고(1번 이유는 11.1의 1번과 같음), DB만 켭니다. 포트 55432를 다른 프로그램이 쓰고 있으면 다른 빈 포트를 넣습니다.

   ```powershell
   $data = "$env:USERPROFILE\WI-Sync"
   $bin = "$data\postgres\bin"
   & "$bin\pg_ctl.exe" start -w -D "$data\postgres-data" -l "$data\postgres-server.log" -o "-p 55432 -c listen_addresses=127.0.0.1"
   $port = (Get-Content "$data\postgres-data\postmaster.pid")[3]
   $env:PGPASSWORD = Get-Content "$data\postgres-password.txt"
   ```

   예상 결과: `서버 시작됨`. `$port`는 넣은 포트. `PGPASSWORD`는 이 창에서만 쓰고 5번에서 지웁니다(`front-end/README.md`의 "관리자가 비밀번호를 잊었을 때"와 같은 방법).

2. 11.1의 3~7번을 그대로 하되 명령을 `& "$bin\psql.exe"`, `& "$bin\pg_dump.exe"`, `& "$bin\pg_dumpall.exe"`로, `-p 5432`를 `-p $port`로 바꿉니다. 콘텐츠 폴더는 `"$data\files"`입니다(`WISYNC_CONTENT_DIR`을 따로 정하지 않았을 때).

   ```powershell
   & "$bin\pg_dump.exe" -Fc -h 127.0.0.1 -p $port -U wisync_owner -d wisync -f E:\backup\20261230\wisync.dump
   & "$bin\pg_dumpall.exe" -h 127.0.0.1 -p $port -U postgres --roles-only --no-role-passwords -f E:\backup\20261230\roles.sql
   robocopy "$data\files" E:\backup\20261230\content /E /COPY:DAT /R:1 /W:1
   ```

   예상 결과: 행 수 파일 8줄(`psql 종료 코드: 0`), `pg_dump`·`pg_dumpall` 출력 없음(종료 코드 0). `roles.sql`의 역할 줄은 아래처럼 `wisync_operator`가 없습니다.

   ```text
   CREATE ROLE postgres;
   CREATE ROLE wisync_app;
   CREATE ROLE wisync_app_runtime;
   CREATE ROLE wisync_directory_operator;
   CREATE ROLE wisync_owner;
   GRANT wisync_app_runtime TO wisync_app WITH INHERIT TRUE GRANTED BY postgres;
   GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE GRANTED BY postgres;
   ```

3. 같은 PC에서 복구할 때는 11.2의 3~6번을 하되, **3번의 접속 권한은 `wisync_app`에만** 줍니다(내장 서버에는 `wisync_operator`가 없음). 2번(역할 만들기)은 같은 서버라 건너뜁니다. psql은 `& "$bin\psql.exe" -h 127.0.0.1 -p $port -U postgres -d postgres`로 엽니다.

   ```sql
   CREATE DATABASE wisync_restore OWNER wisync_owner;
   REVOKE CONNECT ON DATABASE wisync_restore FROM PUBLIC;
   GRANT CONNECT ON DATABASE wisync_restore TO wisync_app;
   ```

   예상 결과: `CREATE DATABASE`, `REVOKE`, `GRANT`. 11.2의 3번을 그대로 실행해 `role "wisync_operator" does not exist`가 났다면, 이 `GRANT` 한 줄만 다시 실행하면 됩니다(앞의 두 줄은 이미 됨). 6번에서 이름을 `wisync`로 바꾼 뒤에는 서버가 켤 때마다 `wisync`의 CONNECT를 `wisync_app`에 다시 주므로(`local_db.py:72-73`) 접속 권한이 빠진 채로 남지는 않습니다.

4. 11.2의 4~6번(복원, 행 수 비교, 이름 바꿔 넘기기)과 7번(콘텐츠 폴더를 `"$data\files"`로 되돌리기)을 `-p $port`로 합니다.
5. DB를 끄고 비밀번호 변수를 지운 뒤 서버를 켭니다.

   ```powershell
   & "$bin\pg_ctl.exe" stop -m fast -w -D "$data\postgres-data"
   Remove-Item Env:PGPASSWORD
   ```

   예상 결과: `서버 멈추었음`.

- 다른 PC의 새 내장 서버로 옮길 때는 그 PC에서 서버를 한 번 켜서 역할과 빈 `wisync`를 만들게 한 뒤(`local_db.py:58-73`), 서버를 끄고 위 1번부터 합니다. 역할은 이미 있으므로 `roles.sql`은 실행하지 않습니다. 이 경우는 같은 역할 구성의 새 클러스터에 `pg_restore`까지만 시험했고(2026-12-30, 종료 코드 0, 행 수 같음), 새 PC에서 서버를 켜는 전체 과정은 **미검증**입니다. 새 PC의 PostgreSQL은 백업을 만든 PC와 **같거나 더 높은 주 버전**이어야 합니다(11장 "준비", 위 가의 "다른 PC로 되살리기"). 자동 백업 폴더가 있으면 가의 "다른 PC로 되살리기"가 더 간단합니다.

2026-12-30 임시 PostgreSQL 19(저장소 밖, 포트 55922)에서 `local_db.py`와 같게 만든 자료 폴더(`initdb -U postgres -A scram-sha-256 --pwfile=<비밀번호 파일>`, 위 표의 역할 네 개와 DB, 001~012·권한 파일·`tables.sql`, 가짜 데이터: 사원 12, 계정 10, 매뉴얼 1, 퀴즈 문항 3, 응답 1, 시청 5)로 이 절의 명령을 그대로(자료·백업 폴더, 프로그램 폴더를 설치된 19의 `bin`으로, 포트만 바꿔) 실행했습니다.
- 나(통째 복사, 당시 이름 "가"): `pg_ctl status` → `pg_ctl: 가동 중인 서버가 없음`(종료 코드 3), `robocopy` 결과 코드 1(복사·되돌리기 두 번), 되돌린 폴더로 DB를 켜니 `postmaster.pid` 넷째 줄이 포트, `wisync_app`으로 매뉴얼 1개 읽음.
- 다(`pg_dump`, 당시 이름 "나"): 행 수 8줄(`psql 종료 코드: 0`), `pg_dump`·`pg_dumpall` 종료 코드 0, 위 역할 줄, 3번 SQL → `CREATE DATABASE`·`REVOKE`·`GRANT`, (참고로 11.2의 3번 그대로 → `ERROR:  role "wisync_operator" does not exist`), `pg_restore` 종료 코드 0, 행 수 `Compare-Object` 출력 없음, `ALTER DATABASE` 두 줄, 넘긴 `wisync`에 `wisync_app`으로 접속해 시청 기록 5줄 읽음.

## 12. 오류 해결

| 증상 | 원인 | 해결 |
| --- | --- | --- |
| `DATABASE_URL 환경변수를 설정하세요.` | 접속 변수 없음 | 2.3장대로 설정 |
| 직원 관리 화면의 "지우기"가 `이 서버에서는 화면에서 지울 수 없어요.`(503) | 이 DB에 2026-12-28 이후 `grants/directory_004.sql`을 실행하지 않아 명단 담당 역할 `wisync_directory_operator`에 `DELETE ON wisync.employees`가 없음(4.2절) | 스키마 소유자가 `grants/directory_004.sql` 실행(3.1의 4번). 그 전까지는 퇴사 처리나 고치기 |
| SQLSTATE 42501 `permission denied for table employees`(사원 지우기) | 운영자 역할로 바꾸지 않았거나, 이 DB에 2026-12-28 이후 `grants/directory_004.sql`을 실행하지 않음 | `SET LOCAL ROLE wisync_directory_operator` 확인. 스키마 소유자가 `grants/directory_004.sql` 실행(3.1의 4번) |
| SQLSTATE 23001 `user_accounts_employee_id_fkey`(사원 지우기) | 가입한 사원 | 지우지 않음. 그만둔 사원이면 퇴사 처리(4.1절) |
| SQLSTATE 23503 `exchange_identity_employee_id_fkey`(사원 지우기) | 기업 파일로 반입한 사원(다음 반입 때 같은 사람을 찾는 연결) | 지우지 않음. 그만둔 사원이면 퇴사 처리 |
| `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.` | 적용한 SQL 파일이 바뀜(줄바꿈 변환 포함), DB보다 오래된 코드로 켬(예: 010~013을 적용한 DB를 그 파일이 없는 브랜치로 켬, 3.6·3.8절), 또는 옛 010(`010_drop_watches_and_embeddings.sql`, `d31f5b7`)이 적용된 DB | 파일을 저장소 원본으로 되돌림(`database/.gitattributes`가 SQL 줄바꿈 변환을 막음). 오래된 코드면 develop을 받아 켬. **옛 010이 적용된 DB면 3.6절의 복구 순서**(`SELECT name FROM wisync.schema_migrations WHERE name LIKE '010%'`로 확인) |
| 서버를 켤 때 `이 서버의 코드가 데이터베이스와 맞지 않아 켜지 않았어요. 바꾼 것은 없어요. …` 아래 `- 이 코드에 없는 번호: 014_….sql` | (develop `d99bd7a`부터) 서버 코드보다 새 마이그레이션 번호가 적용된 DB. 다른 서버나 사람이 새 코드로 먼저 적용했거나, 예전 폴더의 코드로 켬. 이름이 바뀐 옛 번호(예: 옛 010 `010_drop_watches_and_embeddings.sql`)가 기록된 DB에서도 나옴 | 바꾼 것이 없으므로 서버 폴더에서 최신 코드를 받아 다시 켭니다(3.7절 7번). 최신 코드인데도 나오면 `SELECT name FROM wisync.schema_migrations ORDER BY name;`(스키마 소유자)과 `database/migrations/postgresql`의 파일 이름을 견줍니다. 옛 010이면 3.6절 |
| 서버를 켤 때 `데이터베이스에 서버가 쓸 표나 권한이 없어요.` 아래 `- 013_manual_pictures.sql을 적용하지 않았어요.` | (develop `d99bd7a`부터, 회사 운영 방식) 서버 코드에 있는 번호를 DB에 아직 적용하지 않음 | 3.7절 1~6번(백업 → `migrate` → 권한 파일 세 개 → `tables.sql` → `check_db.py after`)으로 반영한 뒤 켭니다 |
| 서버를 켤 때 `- 앱 서버 계정 wisync_app에 직원 관리 권한(wisync_directory_operator)이 없어요. …`, 또는 `check_db.py after`에 같은 줄(`wisync_app` 자리에 로그인 이름) | (develop `3d318ab`부터 이름이 나옴. `d99bd7a`~`3d318ab` 전에는 `- 앱 서버 계정에 직원 관리 권한(…)이 없어요.`) 그 로그인에 2.2의 5번 마지막 줄을 주지 않았거나, `INHERIT`로만 주고 `SET`을 주지 않음. `after`는 `wisync_app_runtime`에 든 로그인(슈퍼유저 제외)을 모두 보므로, 쓰지 않는 예전 로그인이 앱 역할에 남아 있어도 나옵니다(9.6절) | PostgreSQL 관리자가 그 로그인에 `GRANT wisync_directory_operator TO <앱 로그인> WITH INHERIT FALSE, SET TRUE;`(PostgreSQL 16 이상)를 실행하거나, 쓰지 않는 로그인이면 `REVOKE wisync_app_runtime FROM <앱 로그인>;`으로 앱 역할에서 뺀 뒤 `check_db.py after`를 다시 실행하고 켭니다. 바꾼 것은 없습니다 |
| `check_db.py after`에 `- wisync_app_runtime로 접속하는 앱 서버 계정이 없어요. (database/docs/manual 2.2절)` | (develop `3d318ab`부터) `wisync_app_runtime`에 든 로그인(슈퍼유저 제외)이 하나도 없음. 2.2의 5번 `CREATE ROLE wisync_app … IN ROLE wisync_app_runtime`을 하지 않았거나 앱 역할에서 뺌 | 2.2의 5번대로 앱 로그인을 앱 역할에 넣고(`GRANT wisync_app_runtime TO wisync_app;`) 직원 관리 권한 줄도 준 뒤 다시 실행합니다 |
| 서버 창 경고 `적용한 번호의 기록(wisync.schema_migrations)을 읽을 권한이 없어, 서버의 코드와 데이터베이스가 맞는지 확인하지 못했어요. …` (서버는 켜짐) | 2026-12-31 이후 `grants/app.sql`을 다시 실행하지 않아 앱 역할에 `schema_migrations.name` SELECT가 없음(회사 운영 방식). 이대로면 예전 코드나 빠진 번호를 막지 못함 | 스키마 소유자가 `grants/app.sql`을 실행합니다(3.1의 4번, 다시 실행해도 같은 결과). 3.9절 3번의 확인 SQL로 `name \| SELECT` 한 줄을 봅니다 |
| 서버를 켤 때 `데이터베이스를 새 판으로 바꾸기 전에 백업해야 하는데 백업하지 못했어요. 그래서 바꾸지 않고 멈췄어요. …` | (develop `d99bd7a`부터, 내장 서버) 새 번호를 적용하기 전 백업 실패. develop `3d318ab`부터는 `tables.sql`이 바뀌었거나 `tables-applied.txt`가 없을 때(이 코드로 처음 켤 때)도 먼저 백업하므로 같은 문구가 나올 수 있음. 백업 폴더(`WISYNC_BACKUP_DIR`)의 디스크가 빠졌거나 공간이 모자람, 그 자리에 같은 이름의 파일이 있음 등. 아래 `까닭:` 줄에 원인 | DB는 바뀌지 않았습니다. 백업 폴더 디스크를 연결하거나 공간을 비운 뒤 다시 켭니다. 백업 폴더를 바꾸려면 `.env`의 `WISYNC_BACKUP_DIR`(11.3절 가) |
| `준비하지 못했어요. <자료 폴더>\wheelhouse 폴더에 필요한 설치 파일이 없거나 이 PC의 Python 3.x과 맞지 않아요. …` | (develop `d99bd7a`부터) 자료 폴더의 `wheelhouse`에 목록의 패키지가 빠졌거나, 다른 Python 판·운영체제에서 받음 | 서버와 같은 Python 판의 PC에서 2.1의 3번을 다시 하고 폴더를 통째로 바꿉니다. 인터넷이 되는 서버면 `wheelhouse` 폴더를 지우고 켜도 됩니다(2.2의 4번) |
| 서버를 켤 때 `데이터베이스에 서버가 쓸 표나 권한이 없어요.` 아래 `- wisync.video_watches의 watched_at 칼럼이 없어요. (008)` | 소유자 접속 주소를 비워 둔 DB에 `video_watches`가 없음. 옛 010이 적용됐거나 008을 아직 적용하지 않음 | `SELECT name FROM wisync.schema_migrations WHERE name >= '008'`로 확인. 옛 010이면 3.6절 복구(3-나), 008 전이면 3.7절 순서로 반영 |
| psql `-f`에서 `ERROR:  invalid byte sequence for encoding "UTF8": 0xff` | Windows PowerShell 5.1의 `>`(예: `git show … > 파일`)로 저장해 SQL 파일이 UTF-16이 됨 | `cmd /c "git show <커밋>:<경로> > <파일>"`로 다시 저장(3.6절). 아무것도 바뀌지 않았으므로 그대로 다시 실행 |
| psql `-f`에서 `ERROR:  character with byte sequence … in encoding "UHC" has no equivalent in encoding "UTF8"` | 한국어 글자 설정(코드 페이지 949) PC에서 psql이 UTF-8 파일을 UHC로 읽음(파일 안 한글 문구) | 같은 창에서 `$env:PGCLIENTENCODING = 'UTF8'`을 실행한 뒤 다시 실행(3.6절). `ON_ERROR_STOP=1`과 한 트랜잭션 파일이면 아무것도 바뀌지 않음 |
| `등록된 재직 사원만 가입할 수 있습니다.` | 미등록 번호 또는 퇴사자 | 사원 정보와 재직 상태 확인. 앞자리 0이 빠졌는지 확인 |
| SQLSTATE 23505 `user_accounts_employee_id_key` | 이미 가입한 사원 | 비밀번호를 잊었다면 8장 |
| `관리자 ID가 사원 번호와 같습니다.` / `사원 번호가 관리자 ID와 같습니다.` (SQLSTATE 23505) | 로그인 칸 하나에서 구분할 수 없음(대소문자 무시). 012부터는 같은 값을 동시에 넣었을 때 뒤에 온 쪽도 이 오류 | 다른 관리자 ID 사용 |
| `migrate` 중 또는 백엔드를 켤 때 `사원 번호와 같은 관리자 ID가 있어 아무것도 바꾸지 않았습니다: <관리자 ID>. …` (SQLSTATE P0001) | 012 적용 전 검사. 012 전에 동시 등록으로 겹친 값이 이미 있음. 아무것도 바뀌지 않음(같이 적용하던 번호도 취소) | 3.8절대로 겹친 값을 확인하고 백업·승인 뒤 한쪽을 정리한 다음 다시 적용 |
| 미리보기 `사원 번호는 한글, 영문, 숫자와 . _ - 만 쓸 수 있어요. 띄어쓰기는 빼 주세요.` 또는 `사원 번호에 가운데 공백이나 전각 숫자·영문 같은 글자가 있습니다. …` | 새 사원 번호가 웹과 같은 글자 규칙에 맞지 않음(`/`, 공백, 전각, 자모, 첫 글자 `.` `_` `-` 등). 이미 등록된 번호의 줄에는 나오지 않음 | 엑셀에서 그 칸을 텍스트로 고쳐 다시 저장하고 미리보기를 다시 함(4.3절). 값은 자동으로 고치지 않음 |
| 사원 등록·관리자 ID 생성이 잠깐 멈춘 듯 기다림 | 012: 같은 로그인 값을 넣는 다른 트랜잭션이 아직 끝나지 않음 | 앞 트랜잭션이 끝나면 저절로 진행. 오래 걸리면 `SELECT pid, state, query FROM pg_stat_activity WHERE wait_event = 'advisory';`로 기다리는 연결 확인 |
| SQLSTATE 40P01 `deadlock detected` (사원 여러 명 등록 중) | 여러 사원을 넣는 등록 두 개가 동시에 돌아 서로 기다림. 한쪽만 취소됨 | 취소된 쪽을 다시 실행(3.8절) |
| SQLSTATE 42501 `permission denied for table manuals`(또는 `contents`, `content_videos`, `video_scenes`, `content_games`, `quiz_questions`, `quiz_choices`)(앱 계정으로 DELETE·TRUNCATE) | 2026-12-29부터 앱 역할에는 이 표들의 DELETE가 없음(지우면 학습 결과·시청 기록·검토 기록 등이 함께 사라짐) | 정상 동작입니다. 작업 삭제는 백엔드처럼 `wisync_server.manual_work.deleted_at` 표시로, 콘텐츠는 `generations` 행을 지워 CASCADE로 지웁니다. 장면·문항을 지우고 다시 넣는 코드라면 그 표의 DELETE를 `app.sql`에 다시 넣어야 합니다(3.1의 4번). 행을 정말 지워야 하면 백업(11장)·승인 뒤 스키마 소유자로 지웁니다(3.1의 4번) |
| SQLSTATE 42501 permission denied | 권한 파일 미실행, 앱 역할을 마이그레이션 뒤에 만듦, 또는 다른 접속 계정 | 3.1의 4번(권한 파일 세 개, 특히 `grants/app.sql`) 다시 실행, 접속 변수 확인 |
| `CSV 헤더를 양식과 맞추고 ...` | `login_id` 등 추가 열 | 004부터 `login_id` 열 삭제 |
| 되돌리기 중 `관리자 ID 계정이 있어 되돌릴 수 없습니다.` | 003 구조에 담을 수 없음 | 백업 후 해당 계정을 정리하거나 백업 복원(11.2) |
| `퇴사한 사원의 계정은 다시 사용할 수 없습니다.` (SQLSTATE 23514) | 퇴사자 계정에 `enable` 또는 `active`로 수정 (006) | 정지 상태로 둡니다. 퇴사 기록이 잘못됐다면 인사 원본을 먼저 바로잡습니다 |
| `퇴사한 사원의 계정 N개가 아직 사용 중(active)입니다. ...` (SQLSTATE P0001) | 006 적용 전 검사. 아무것도 적용되지 않음 | 3.4절대로 정지한 뒤 `migrate` 다시 실행 |
| 되돌리기 중 `00N 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.` (N = 3~9) 또는 `010 다음 …`·`011 다음 …`·`012 다음 …`·`013 다음 …` | 더 높은 번호가 남아 있음. 아무것도 바뀌지 않음 | 3.2절대로 가장 높은 번호부터 실행 |
| 되돌리기 중 `주의사항(video_scenes.caution)이 적힌 장면이 N개 있어 되돌리지 않았습니다. …` | 011 되돌리기 전 검사. 아무것도 지우지 않음 | 주의사항을 남길지 먼저 결정. 지우려면 백업(11장)과 별도 승인 뒤 빈 글로 비우고 다시 실행(3.2절) |
| 되돌리기 중 `012 다음 마이그레이션이 적용되어 있습니다.` | 013이 남아 있음 | 3.2절대로 013부터 되돌림 |
| 되돌리기 중 `그림 줄(manual_pictures)이 N개 있어 되돌리지 않았습니다. …` | 013 되돌리기 전 검사. 아무것도 지우지 않음 | 그림 줄을 비우고(`TRUNCATE`) 다시 실행하지 마세요(다시 적용하면 번호가 1부터 다시 시작해 옛 번호가 다른 그림을 가리킴). 013 적용 전에 뜬 백업으로 복원합니다(3.2절 "013 되돌리기 주의", 11.2절·11.3절) |
| SQLSTATE 23505 `manual_pictures_place_key` | 같은 매뉴얼·쪽·자리(반올림 뒤)·이름의 그림 줄이 이미 있음 | 그 줄의 `picture_id`를 SELECT로 찾아 씀. 넣을 때 `ON CONFLICT … DO NOTHING`을 쓰면 오류 대신 0줄(9.8절) |
| SQLSTATE 23514 `manual_pictures_box_check` / `manual_pictures_page_no_check` / `manual_pictures_label_check` | 자리가 음수·NaN이거나 x0 ≥ x1·y0 ≥ y1(반올림 뒤 폭·높이 0 포함), 쪽 번호 0 이하, 이름 200자 넘음 | 값을 확인. 자리는 왼쪽 위(x0, y0)·오른쪽 아래(x1, y1) 순서(9.8절) |
| SQLSTATE 22003 `numeric field overflow` (`manual_pictures`) | 자리에 `Infinity`나 100000 이상 | 쪽 안의 pt 값인지 확인 |
| SQLSTATE 42501 permission denied (`manual_pictures`의 UPDATE·DELETE·TRUNCATE, `FOR UPDATE`, `ON CONFLICT DO UPDATE`) | 앱은 그림 줄을 고치거나 지울 수 없음(013) | 새 줄을 더하고 outline의 그림 번호를 바꿈(9.8절). 읽기·넣기가 42501이면 `grants/app.sql` 다시 실행 |
| 서버가 켜지지 않음: `- wisync.manual_pictures의 label 칼럼이 없어요. (013)` | `6d94267` 이후 백엔드를 013이 없는 DB(소유자 접속 주소 없음)로 켬 | 013을 반영(3.7·3.9절)하고 다시 켬 |
| 서버가 켜지지 않음: `- wisync.manual_pictures 표를 쓸 권한이 없어요. (SELECT, INSERT)` | 013은 있지만 `grants/app.sql`을 실행하지 않음 | `grants/app.sql`을 스키마 소유자로 실행(3.1의 4번)하고 다시 켬 |
| 내용 확인 저장·승인 400 `N단계의 그림이 이 매뉴얼에 없어요. 그림을 다시 골라 주세요.` | 그 단계의 `pictures`에 다른 매뉴얼의 번호나 없는 번호가 있음(백엔드 확인, 9.8절) | 그 매뉴얼의 그림 목록(9.8절 SQL 3)에서 번호를 다시 고름. 저장된 것은 바뀌지 않음 |
| 되돌리기 중 `011 다음 마이그레이션이 적용되어 있습니다.` | 012가 남아 있음 | 3.2절대로 012부터 되돌림 |
| 되돌리기 중 `010 다음 마이그레이션이 적용되어 있습니다.` | 011이 남아 있음 | 3.2절대로 011부터 되돌림 |
| SQLSTATE 23502 NOT NULL 위반 `caution` (장면 저장·수정 때) | `video_scenes.caution`에 `NULL`을 넣음 | 주의사항이 없으면 빈 글 `''`을 넣거나 칼럼을 뺌(9.7절) |
| 되돌리기 중 `003이 적용되지 않은 DB입니다.` / `005가 …` / `008이 …` / `011이 …` / `012가 …` / `013이 …` 등(003~013) | 이미 되돌렸거나 미적용 | `SELECT name FROM wisync.schema_migrations`로 확인 |
| `게시본이 둘 이상인 매뉴얼이 N개 있습니다. ...` (SQLSTATE P0001) | 007 적용 전 검사. 아무것도 적용되지 않음 | 3.5절대로 게시본을 하나만 남긴 뒤 `migrate` 다시 실행 |
| SQLSTATE 23P01 `generations_one_published` (커밋할 때) | 트랜잭션이 끝났을 때 한 매뉴얼에 게시본이 둘 | 같은 트랜잭션에서 이전 게시본 `published_at`을 `NULL`로 |
| 되돌리기 중 `승인 내용 또는 검토 기록이 남아 있어 되돌리지 않았습니다.` | 007 되돌리기 전 검사. 아무것도 지우지 않음 | 기록을 남길지 먼저 결정. 지우려면 백업과 별도 승인 |
| SQLSTATE 23514 `review_logs_action_check` | 정해지지 않은 검토 동작 낱말 | 9.2절의 여섯 낱말 사용 |
| `No module named 'database.db.directory.sync_training'` | 004 이후 실행할 수 없던 도구라 2026-12-28에 지움 | 쓰지 않음. 옛 내용은 `git show 0d352e7:database/db/directory/sync_training.py` |
| 파일 경로 CHECK 위반 | 절대 경로나 `..` | 기준 폴더부터의 상대 경로로 저장 |
| 004 되돌리기 중 `다른 스키마의 표가 wisync 표를 참조하고 있어 되돌리지 않았습니다(아무것도 바뀌지 않음): wisync_server.manual_work → wisync.manuals, …` | 백엔드의 `wisync_server` 표(또는 다른 스키마의 표)가 wisync 표를 FK로 참조 | 아무것도 바뀌지 않음. 11장대로 백업하고, 백엔드 담당과 정리 방법을 정해 별도 승인 뒤 정리하고 다시 실행(3.2절) |
| 003 되돌리기 중 `003 다음 마이그레이션이 적용되어 있습니다. …` | 004 이후가 남아 있음 | 3.2절대로 높은 번호부터 되돌린 뒤 실행 |
| 되돌리기 중 `단계 임베딩이 남아 있어 되돌리지 않았습니다.` | 009 되돌리기 전 검사. 아무것도 지우지 않음 | 지울지 먼저 결정(다시 계산되는 값). 지우려면 백업과 별도 승인 |
| 되돌리기 중 `008 다음 마이그레이션이 적용되어 있습니다.` | 009가 남아 있음 | 3.2절대로 009부터 되돌림 |
| 되돌리기 중 `009 다음 마이그레이션이 적용되어 있습니다.` | 010이 남아 있음 | 3.2절대로 010부터 되돌림(010 → 009 → 008) |
| 백엔드를 켤 때 또는 `migrate` 중 `단계 임베딩(wisync.step_embeddings)에 N줄이 남아 있어 아무것도 바꾸지 않았습니다. …` | 010 적용 전 검사. 아무것도 바뀌지 않음(같이 적용하던 번호도 취소) | 3.6절대로 백업과 승인 뒤 행을 지우고 다시 켬 |
| `009가 만든 표 wisync.step_embeddings가 없습니다. …` | 009의 표를 손으로 지운 DB. 아무것도 바뀌지 않음 | 누가 왜 지웠는지 확인. 010 되돌리기 파일의 `CREATE TABLE`로 빈 표를 다시 만든 뒤 `migrate` |
| 010 되돌리기 중 `다시 만들 표 wisync.step_embeddings가 이미 있습니다. …` | 손으로 만든 같은 이름의 표. 아무것도 바뀌지 않음 | 그 표를 누가 만들었는지 확인하고, 백업과 승인 뒤 정리 |
| 관리자 질문하기가 늘 키워드 검색으로만 답함(AI 기록에 `임베딩 사용 불가, 키워드 검색 유지`), 또는 질문할 때 DB 오류(`wisync_server.step_embeddings`) | 키워드 검색으로만 답함: 임베딩 모델이 없거나 꺼짐(AI 담당). DB 오류: 표가 없음(백엔드 `tables.sql` 미실행), 권한 없음, CHECK 위반(빈 목록 등) | AI 기록과 DB 기록에서 원인 확인. 표·권한은 백엔드 `tables.sql`이 만들고 줌(9.3·9.5절, 다른 팀원 담당) |
| 되돌리기 중 `시청 기록이 남아 있어 되돌리지 않았습니다.` | 008 되돌리기 전 검사. 아무것도 지우지 않음 | 기록을 남길지 먼저 결정. 지우려면 백업(11장)과 별도 승인 |
| 되돌리기 중 `007 다음 마이그레이션이 적용되어 있습니다.` | 008이 남아 있음 | 3.2절대로 008부터 되돌림 |
| SQLSTATE 23514 `video_watches_watched_check` | 끝까지 본 때가 처음 연 때보다 앞섬 | 서버 시각을 확인하고 `coalesce(watched_at, now())`로 넣음(9.4절) |
| SQLSTATE 23503 `video_watches_content_id_fkey` | 영상이 아닌 콘텐츠(퀴즈·게임)나 없는 영상의 시청 기록 | `content_kind = 'video'`인 `content_id`를 찾아 넣음(9.4절 SQL 1) |
| SQLSTATE 23001 `video_watches_account_id_fkey` (계정 삭제 때) | 시청 기록이 있는 계정 | 계정은 지우지 않고 이용 정지(`disable`) |
| SQLSTATE 42501 permission denied (`video_watches`) | 앱 역할을 008 뒤에 만들었거나 `opened_at`·계정 수정, 삭제를 시도 | `grants/app.sql` 다시 실행(3.1의 4번). 연 때·계정 수정과 삭제는 허용하지 않음. `check_db`는 칼럼 하나만 고칠 수 있어도 통과하므로(9.6절) 켤 때 점검이 통과해도 이 오류가 날 수 있음 |
| 백엔드를 켤 때 `영상이 없는 생성의 시청 기록이 N줄 있어 아무것도 옮기지 않았습니다.`로 멈춤 | 백엔드 `tables.sql`이 예전 `video_views`를 옮기다 영상 파일 정보가 없는 생성의 기록을 만남(9.4절). 아무것도 옮기거나 지우지 않음 | 백엔드 담당과 해당 줄을 확인. 지울지는 백업과 승인 뒤 결정 |
| 백업한 DB에 `wisync_server` 표가 없음 | 예전 절차(`pg_dump -n wisync`)로 백업함 | 11.1대로 `-n` 없이 DB 전체를 다시 백업 |
| 복구 중 `role "…" does not exist` | 새 서버에 역할이 없음. `--single-transaction`이라 아무것도 복원되지 않음 | 11.2의 2번(역할 파일) 뒤 DB를 새로 만들어 다시 복원 |
| 복구 중 `unsupported version` / `aborting because of server version mismatch` | `pg_restore`·`pg_dump`가 서버보다 낮은 버전 | 서버와 같거나 높은 버전의 프로그램 사용 |
| `ALTER DATABASE … RENAME` 중 `is being accessed by other users` | 앱이나 pgAdmin이 접속 중 | 접속한 프로그램을 닫고 다시 실행 |
| 백엔드를 켤 때 `review_logs_action_check`, `video_scenes_seconds_check` 등 CHECK 위반으로 멈춤 | `tables.sql`이 예전 `wisync_server` 값을 옮기다 007 제약에 걸림 | 아무것도 옮기거나 지우지 않음. 백엔드 담당과 맞지 않는 값을 확인해 고친 뒤 다시 켬(9.3절) |
