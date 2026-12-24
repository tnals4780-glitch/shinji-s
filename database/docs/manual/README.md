# WI-Sync 데이터베이스 사용 매뉴얼 (PostgreSQL, 마이그레이션 006 기준)

- 대상: 서버를 설치하고 운영하는 담당자
- 기준 파일: `database/migrations/postgresql/001`~`006`, `database/rollback/postgresql_006_down.sql`, `database/rollback/postgresql_005_down.sql`, `database/rollback/postgresql_004_down.sql`, `database/migrations/postgresql/grants/`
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
- **SQLite 저장소**(`migrations/sqlite/001`~`012`, `db/training.py`, `training.sqlite`): 처음 설계에서는 PostgreSQL로 옮기고 보존만 하기로 했습니다. 하지만 **현재 백엔드(`back-end/store.py`)가 이 SQLite를 사용 중**입니다(이메일 가입 방식이라 이 매뉴얼의 사원 번호 계정과 다릅니다). 다른 팀원 담당이라 **확인 필요**입니다. SQLite 파일은 고치거나 지우지 마세요. 데이터 이관 스크립트는 없습니다.

## 2. 설치와 환경 설정

인터넷이 없는 서버를 기준으로 설명합니다. 설치 파일은 인터넷이 되는 PC에서 미리 받아 USB 등으로 옮깁니다.

### 2.1 준비물 (인터넷이 되는 PC에서)

1. PostgreSQL 설치 파일을 받습니다. Windows 서버는 PostgreSQL 공식 사이트에서 안내하는 Windows 설치 파일(16 이상 권장)을 받습니다. 시험은 PostgreSQL 17.12에서 했습니다.
2. Python 3.12 이상 설치 파일을 받습니다.
3. 저장소 최상위 폴더에서 Python 패키지를 내려받아 둡니다. 서버와 같은 운영체제와 Python 버전에서 실행하세요.

   ```powershell
   python -m pip download -r database\requirements.txt -d wheelhouse
   ```

   예상 결과: `wheelhouse` 폴더에 `psycopg`, `psycopg_binary`, `argon2_cffi` 등의 `.whl` 파일이 생깁니다.

### 2.2 서버에 설치

1. PostgreSQL을 설치합니다. 접속은 서버 자신(`127.0.0.1`)이나 사내망에서만 받게 하세요.
2. 저장소 최상위 폴더에서 가상 환경을 만들고, 내려받은 패키지를 인터넷 없이 설치합니다.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r database\requirements.txt
   ```

   예상 결과: `Successfully installed ...`

3. PostgreSQL 관리자(DBA)가 DB와 역할을 만듭니다. **역할(role)** 은 PostgreSQL의 사용자 또는 권한 묶음입니다. 비밀번호는 예시이므로 반드시 바꾸고 파일에 적지 마세요.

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
   ```

   예상 결과: `CREATE ROLE`, `CREATE DATABASE` 등이 차례로 출력됩니다.

   PostgreSQL 관리자 계정(`postgres`)과 프로그램의 서버 관리자 ID(10장)는 서로 다른 것입니다.

### 2.3 환경 변수

**환경 변수**는 프로그램이 실행될 때 읽는 설정값입니다. 접속 정보와 비밀번호는 파일이 아니라 환경 변수로만 넘깁니다. `.env` 파일을 쓰면 저장소에 커밋하지 마세요.

| 이름 | 쓰는 곳 | 예시(가짜 값) |
| --- | --- | --- |
| `WISYNC_MIGRATION_DATABASE_URL` | 스키마 소유자. `migrate`, `create-admin` | `host=127.0.0.1 port=5432 dbname=wisync user=wisync_owner` |
| `DATABASE_URL` (운영자 창) | 운영자 CLI(`department`, `import`, `reset-password`, `disable` 등) | `host=127.0.0.1 port=5432 dbname=wisync user=wisync_operator` |
| `DATABASE_URL` (앱 서버) | 앱 서버(가입·로그인·콘텐츠 저장) | `host=127.0.0.1 port=5432 dbname=wisync user=wisync_app` |
| `WISYNC_CONTENT_DIR` | 앱 서버. 콘텐츠 파일 기준 폴더 | `D:\wisync\content` |
| `PGPASSWORD` | 비밀번호 (대화형으로 넣지 않을 때만) | 화면 기록에 남지 않게 주의 |

`DATABASE_URL`은 이름은 같지만 **프로그램마다 다른 계정**으로 접속합니다. 운영자 CLI는 `wisync_operator`(운영자 권한), 앱 서버는 `wisync_app`(앱 권한)을 씁니다. 앱 서버를 운영자 계정이나 스키마 소유자 계정으로 띄우지 마세요. 권한이 필요 이상으로 넓어집니다. 앱 서버가 실제로 어떤 변수를 읽는지는 백엔드 담당과 **확인 필요**입니다(현재 백엔드는 PostgreSQL을 쓰지 않습니다).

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

   004 이후에는 `grants/directory.sql`을 다시 실행하지 마세요. 지운 테이블과 칼럼을 가리켜 실패합니다. 005와 006은 새 테이블이 없어 권한 파일을 바꾸지 않았습니다. 005의 새 칼럼 `manuals.revision`은 앱 역할이 이미 가진 `manuals` 표 전체 권한(SELECT, INSERT, UPDATE, DELETE)으로 읽고 쓸 수 있습니다.

5. 확인합니다.

   ```sql
   SELECT name FROM wisync.schema_migrations ORDER BY name;
   ```

   예상 결과: 6줄.

   ```text
   001_employee_directory.sql
   002_directory_exchange.sql
   003_key_names.sql
   004_accounts_and_contents.sql
   005_manual_revision.sql
   006_block_terminated_reactivation.sql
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

### 3.2 되돌리기

되돌리기는 **높은 번호부터** 합니다(006 → 005 → 004). 004·005 되돌리기는 더 높은 번호가 남아 있으면 `004 다음 마이그레이션이 적용되어 있습니다.` 또는 `005 다음 마이그레이션이 적용되어 있습니다.`라는 오류로 멈추고 아무것도 바꾸지 않습니다.

| 파일 | 무손실 여부 | 하는 일 |
| --- | --- | --- |
| `database/rollback/postgresql_006_down.sql` | 무손실 | 트리거·함수와 006 적용 기록만 지움. 업무 행은 그대로 |
| `database/rollback/postgresql_005_down.sql` | `revision` 값만 잃음 | `manuals.revision` 칼럼과 005 적용 기록만 지움. 다른 칼럼과 행은 그대로. 다시 적용하면 모든 행이 0에서 시작 |
| `database/rollback/postgresql_004_down.sql` | **무손실 아님** | 구조를 003으로 되돌림 (아래 주의) |

004 되돌리기 주의:
- 004 이후 저장한 매뉴얼, 콘텐츠, 점수, 관리자 처리 기록이 지워집니다.
- 004가 지운 데이터는 돌아오지 않습니다. 계정의 `login_id`는 `account-<번호>`, 역할은 `learner`로 채워집니다.
- 관리자 ID 계정이 있으면 중단합니다. 003 구조에는 사원 없는 계정을 담을 수 없기 때문입니다.

1. 앱과 예약 작업을 멈추고 11장대로 현재 상태를 백업합니다.
2. 스키마 소유자로 006을 먼저 되돌립니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_006_down.sql
   ```

   예상 결과: `BEGIN` … `DROP TRIGGER`, `DROP FUNCTION`, `DELETE 1`, `COMMIT`. 006만 되돌릴 때는 여기서 끝납니다. 되돌린 뒤에는 퇴사자 계정도 다시 `active`로 바꿀 수 있으니 주의하세요.

3. 005까지 되돌릴 때 이어서 실행합니다. 앱 서버가 `revision`을 쓰고 있다면 먼저 그 코드도 되돌려야 합니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_005_down.sql
   ```

   예상 결과: `BEGIN` … `ALTER TABLE`, `DELETE 1`, `COMMIT`.

4. 004까지 되돌릴 때만 이어서 실행합니다.

   ```powershell
   psql -v ON_ERROR_STOP=1 -d wisync -U wisync_owner -f database/rollback/postgresql_004_down.sql
   ```

   예상 결과: `BEGIN` … `COMMIT`. 오류가 나면 전체가 취소되고 아무것도 바뀌지 않습니다.

5. 004까지 되돌렸다면 이전 코드와 `grants/directory.sql`로 돌아갑니다.
6. 데이터까지 되돌리려면 11장의 복구 절차로 004 적용 전 백업을 복원합니다.

### 3.3 시험 (테스트용 PostgreSQL)

1. 시험 전용 클러스터를 만듭니다. **클러스터**는 PostgreSQL 데이터 폴더 하나와 그 서버 프로세스입니다. 저장소 밖의 임시 폴더에 만들고, 운영 서버와 겹치지 않는 포트(예: 55433)에서 `127.0.0.1`로만 받게 합니다. trust(비밀번호 없이 접속)는 시험 전용입니다.

   ```powershell
   initdb -D $env:TEMP\wisync_pgtest -U wisync_test_owner -A trust -E UTF8 --locale=C
   pg_ctl -D $env:TEMP\wisync_pgtest -o "-p 55433 -c listen_addresses=127.0.0.1" -l $env:TEMP\wisync_pgtest.log start
   ```

   예상 결과: `서버 시작됨`(영문 환경은 `server started`).

2. 시험을 실행합니다. 임시 DB 2개와 역할을 만들고, 끝나면 지웁니다.

   ```powershell
   $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=wisync_test_owner dbname=postgres'
   .\.venv\Scripts\python.exe -m database.tests.check_postgres_004
   ```

   예상 결과: 항목마다 `[통과]`가 나오고 마지막 줄에 `모두 통과: 71개`가 나옵니다.

   시험하는 내용:
   - 003 → 004 적용, 005 적용(004 때 넣은 매뉴얼 행은 그대로, `revision`만 0), `revision` 음수·NULL 차단, 저장 번호 올리기
   - 006 사전 검사(퇴사자인데 active면 멈추고 데이터 그대로), 006 적용
   - 006이 남아 있을 때 004·005 되돌리기 차단, 006 되돌리기(005 구조와 일치), 005 되돌리기(004 구조와 일치), 004 되돌리기(003 구조와 일치), 재적용
   - 사원 번호 가입, 미등록·이미 가입·퇴사자 차단, 앞자리 0 보존
   - 퇴사자 계정 정지 해제 차단, 재직자·관리자 ID 정지 해제 허용
   - 세 종류 콘텐츠 저장과 삭제
   - 권한(앱·운영자 역할도 퇴사자 계정 재활성화 차단)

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
- `database/db/directory/sync_training.py`(PostgreSQL → SQLite 교육 계정 동기화)는 004 이후 실행할 수 없습니다. 삭제된 `account_roles`를 읽고, 이 저장소에 없는 `Back_end` 모듈을 불러옵니다. 파일 정리 여부는 정하지 않았습니다.

005·006에서 바뀐 점:
- 퇴사한 사원의 계정에 `enable`을 실행하면 `퇴사한 사원의 계정은 다시 사용할 수 없습니다.`라는 오류와 함께 결과 코드 `2`로 끝나고, 계정은 정지 상태 그대로입니다. 재입사한 경우는 인사 원본에서 재직 상태를 먼저 바로잡아야 합니다(재입사 반입은 보류 항목이라 **확인 필요**).
- DB 오류 중 트리거·제약이 정한 안내 문구(SQLSTATE `P0001`, `23505`, `23514`)는 SQLSTATE 줄 다음에 한 줄 더 표시합니다. 행 값이 담긴 상세 내용(DETAIL)은 표시하지 않습니다.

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
         └─ generations (PK generation_id)                  FK manual_id  CASCADE
            └─ contents (PK content_id, UQ generation_id+content_kind, UQ content_id+content_kind)
               │                                            FK generation_id  CASCADE
               ├─ content_videos (PK·FK content_id, UQ file_path)      CASCADE
               │  └─ video_scenes (PK video_scene_id, UQ content_id+scene_no)  CASCADE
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

삭제 동작:
- **RESTRICT**: 자식이 있으면 부모를 지울 수 없습니다. 사원과 계정은 지우지 않고 퇴사·이용 정지로 처리합니다.
- **CASCADE**: 부모를 지우면 자식도 함께 지워집니다. 작업(매뉴얼)을 지우면 생성 기록, 콘텐츠 정보, 점수가 함께 지워집니다. 서버 폴더의 파일은 앱이 따로 지워야 합니다.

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
| manuals | downloaded_at, retention_extended | timestamptz, boolean | 7일 보관 기준, 한 번 연장 |
| generations | status | text | `waiting`(대기), `generating`(생성 중), `ready`(완료), `failed`(실패) |
| generations | finished_at, published_at | timestamptz | 완료·실패 시각(그 상태일 때만 값), 게시 시각(완료일 때만) |
| contents | content_kind | text | `video`, `game`, `quiz` |
| content_videos | file_path, duration_seconds | text, numeric(8,2) | 상대 경로, 재생 시간(초) |
| video_scenes | scene_no, title, caption, locator | integer, text, text, text | 장면 순서, 제목, 자막, 원문 위치 |
| content_games | file_path | text | 상대 경로 |
| quiz_questions | question_no, prompt, step_label, explanation | integer, text, text, text | 문항 순서, 문제, 단계, 해설 |
| quiz_choices | choice_no, label, is_correct | integer, text, boolean | 보기 순서, 보기, 정답 |
| content_results | content_kind, score, total | text, integer, integer | `quiz`·`game`, 0 ≤ score ≤ total |

시각 칼럼은 모두 `timestamptz`(시간대 포함 시각)입니다.

## 6. 화면과 테이블 대응표

화면 파일은 `front-end/pages/prototype/screens/`에 있으며 다른 팀원 담당입니다.

| 화면 | 화면 이름 | 테이블.칼럼 |
| --- | --- | --- |
| 회원가입 `signup.js` | 이메일(아이디) | employees.employee_number (**불일치**: 화면은 이메일) |
| 회원가입 | 비밀번호 | user_accounts.password_hash |
| 로그인 `login.js` | 아이디, 비밀번호 | employee_number 또는 admin_login_id, password_hash |
| 로그인 | 새 비밀번호(첫 로그인) | user_accounts.must_change_password |
| 홈 `home.js` | `id`, `process`, `version`, `revision_date`, `filename`, `status`, `error`, `created` | manuals.manual_id, title, version_label, revision_date, source_filename, status, error_message, created_at |
| 홈 | `days_left`, `can_extend` | manuals.created_at, downloaded_at, retention_extended로 계산 |
| 업로드 `upload.js` | 매뉴얼 이름, 판, 개정일, PDF | manuals.title, version_label, revision_date, source_path |
| 내용 확인 `review.js`, 직접 수정 `edit.js` | `outline` | manuals.outline |
| 내용 확인, 직접 수정 (저장 요청의 `revision`) | `revision` | manuals.revision |
| 미리보기 `preview.js` | course `id`, `status` | generations.generation_id, status (+ published_at → `published`) |
| 미리보기 | 영상, 재생 시간, 장면 자막 | content_videos.file_path, duration_seconds, video_scenes |
| 미리보기, 작업자 화면 | 퀴즈 `prompt`, `choices`, 정답, `explanation` | quiz_questions.prompt, quiz_choices.label·is_correct, quiz_questions.explanation |
| 작업자 화면 `pkg.js` | 게임 카드 | video_scenes.title (장면 제목을 카드로 사용) |
| 작업자 화면 | 퀴즈·게임 점수 `score`, `total` | content_results |
| 다운로드 `download.js` | 받은 날 | manuals.downloaded_at |
| 회원 관리 `admin.js` | 이름, 가입일, 마지막 로그인, 상태 | employees.name, user_accounts.created_at, last_login_at, status |
| 회원 관리 | 처리 기록(일시, 처리한 사람, 한 일, 대상, 사유) | account_admin_logs |
| 변환 작업 현황 | 작업 이름, 회원, 올린 때, 상태, 실패 이유 | manuals + generations |

DB에 저장하지 않는 것:
- 이메일, 이메일 인증, 알림 메일 설정, 약관 동의, 업로드 권한 확인
- 학습 결과 CSV(브라우저에서만 처리), 서버 상태 화면의 값

## 7. 신입 사원 번호 등록과 회원가입

### 7.1 사원 번호 등록 (운영자)

1. 표준 CSV를 UTF-8로 준비합니다. 사원 번호 칸은 엑셀이 숫자로 바꾸지 않도록 **텍스트 형식**으로 저장하세요.

   ```text
   employee_number,department_code,name
   00012,001,가짜 사원 하나
   ```

2. 미리보기를 실행합니다. `--employee-width`는 사원 번호 자릿수입니다. 자릿수가 다르면 오류로 알려 앞자리 0이 빠진 것을 찾게 해 줍니다. 실제 자릿수는 **확인 필요**입니다.

   ```powershell
   .\.venv\Scripts\python.exe -m database.db.directory.cli import new.csv --employee-width 5
   ```

   예상 결과: `"status": "preview"`, `"approval": "<64자리 값>"`, `"insert": 1`

3. 내용을 확인하고 같은 명령에 승인 값을 붙여 반영합니다.

   ```powershell
   .\.venv\Scripts\python.exe -m database.db.directory.cli import new.csv --employee-width 5 --approve <approval 값>
   ```

   예상 결과: `"status": "applied"`, `"batch_id": <번호>`

### 7.2 회원가입 (사원 본인, 화면)

> 현재 develop의 화면(`signup.js`)과 백엔드(`back-end/auth.py`)는 이메일 가입·이메일 인증·관리자 승인 방식이라 아래 절차와 다릅니다. 다른 팀원 담당, 확인 필요.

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
| `video` 동영상 | `WISYNC_CONTENT_DIR` 아래 mp4 | `content_videos`(상대 경로, 재생 시간) + `video_scenes`(장면별 제목·자막) |
| `game` 미니게임 | `WISYNC_CONTENT_DIR` 아래 HTML 등 | `content_games`(상대 경로). 카드는 장면 제목 사용 |
| `quiz` 퀴즈 | 없음 | `quiz_questions`(문항) → `quiz_choices`(보기, `is_correct`로 정답 하나) |

규칙:
- 경로는 `contents/12/lesson.mp4`처럼 기준 폴더부터 씁니다. `/`, `\`, `C:`로 시작하거나 `..`이 들어간 경로는 DB가 거부합니다.
- 실제 파일 위치는 `WISYNC_CONTENT_DIR`과 상대 경로를 합친 곳입니다. 서버를 옮겨도 기준 폴더만 바꾸면 됩니다.
- 영상 행은 `video` 콘텐츠에만, 문항은 `quiz` 콘텐츠에만 붙일 수 있습니다. FK (content_id, content_kind)가 막습니다.
- 생성 상태:
  - `waiting` → `generating` → `ready` 또는 `failed` 순서로 바뀝니다.
  - `ready`와 `failed`일 때는 `finished_at`을 꼭 넣어야 합니다.
  - 게시하면 `published_at`을 넣습니다(`ready`일 때만 가능).
- 점수(`content_results`)는 퀴즈와 미니게임만 저장합니다. 시청 기록과 응답 상세는 저장하지 않습니다.

예시(가짜 값):

```sql
INSERT INTO wisync.generations(manual_id) VALUES (1) RETURNING generation_id;      -- 예: 7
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

## 10. 관리자 ID 생성 절차

서버 관리자 ID는 프로그램(웹 화면) 로그인용입니다. PostgreSQL 관리자 계정과 다릅니다. 사원 번호 없이 만들며, 가입 화면으로는 만들 수 없습니다. 지금은 실제 계정을 만들지 않았습니다.

1. 관리자 ID를 정합니다. 영문 소문자로 시작하는 3~64자(영문 소문자, 숫자, `.`, `_`, `-`)여야 하고 사원 번호와 겹치면 안 됩니다. 예(가짜): `site-admin`.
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

   예상 결과: `site-admin | server_admin | t` 한 줄

4. 첫 로그인 때 비밀번호를 바꿉니다(`must_change_password = true`).

관리자 ID는 몇 개든 만들 수 있지만 계획은 1개입니다. 관리자 ID는 일반 사용자로 바꿀 수 없습니다(CHECK). 그만 쓰려면 `disable site-admin`으로 정지합니다.

## 11. 백업과 복구 (DB와 콘텐츠 파일 함께)

DB에는 파일 경로만 있으므로 **DB와 `WISYNC_CONTENT_DIR` 폴더를 같은 시점에 함께** 백업해야 합니다.

### 11.1 백업

1. 앱 서버와 예약 작업을 멈춥니다. 파일과 DB가 어긋나지 않게 하려는 것입니다.
2. DB를 백업합니다. 스키마 소유자로 실행합니다.

   ```powershell
   pg_dump -Fc -n wisync -d wisync -U wisync_owner -f E:\backup\wisync_20261223.dump
   ```

   예상 결과: 오류 없이 끝나고 `.dump` 파일이 생깁니다.

3. 콘텐츠 폴더를 복사합니다.

   ```powershell
   robocopy D:\wisync\content E:\backup\content_20261223 /MIR
   ```

   예상 결과: 마지막 요약의 `실패`(Failed)가 0입니다.

4. 앱을 다시 시작합니다. 백업은 권한이 제한된 별도 저장 장치에 둡니다.

### 11.2 복구

1. 앱과 예약 작업을 멈춥니다.
2. 현재 상태를 따로 보존합니다. 스키마 이름을 바꾸고 현재 콘텐츠 폴더 이름도 바꿉니다.

   ```sql
   ALTER SCHEMA wisync RENAME TO wisync_before_restore;
   ```

3. DB를 복원합니다.

   ```powershell
   pg_restore -d wisync -U wisync_owner E:\backup\wisync_20261223.dump
   ```

   예상 결과: 오류 없이 끝납니다.

4. 같은 날짜의 콘텐츠 폴더 백업을 `WISYNC_CONTENT_DIR` 위치로 복사합니다.
5. 권한 파일(3.1의 4번)을 다시 실행하고, 백업 시점과 맞는 코드로 앱을 시작합니다.
6. 확인한 뒤 `wisync_before_restore`와 옛 폴더를 정리합니다. 지우기 전에 승인을 받으세요.

## 12. 오류 해결

| 증상 | 원인 | 해결 |
| --- | --- | --- |
| `DATABASE_URL 환경변수를 설정하세요.` | 접속 변수 없음 | 2.3장대로 설정 |
| `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.` | 적용한 SQL 파일이 바뀜(줄바꿈 변환 포함) | 파일을 저장소 원본으로 되돌림. `database/.gitattributes`가 SQL 줄바꿈 변환을 막음 |
| `등록된 재직 사원만 가입할 수 있습니다.` | 미등록 번호 또는 퇴사자 | 사원 정보와 재직 상태 확인. 앞자리 0이 빠졌는지 확인 |
| SQLSTATE 23505 `user_accounts_employee_id_key` | 이미 가입한 사원 | 비밀번호를 잊었다면 8장 |
| `관리자 ID가 사원 번호와 같습니다.` / `사원 번호가 관리자 ID와 같습니다.` | 로그인 칸 하나에서 구분할 수 없음 | 다른 관리자 ID 사용 |
| SQLSTATE 42501 permission denied | 권한 파일 미실행 또는 다른 접속 계정 | 3.1의 4번 실행, 접속 변수 확인 |
| `CSV 헤더를 양식과 맞추고 ...` | `login_id` 등 추가 열 | 004부터 `login_id` 열 삭제 |
| 되돌리기 중 `관리자 ID 계정이 있어 되돌릴 수 없습니다.` | 003 구조에 담을 수 없음 | 백업 후 해당 계정을 정리하거나 백업 복원(11.2) |
| `퇴사한 사원의 계정은 다시 사용할 수 없습니다.` (SQLSTATE 23514) | 퇴사자 계정에 `enable` 또는 `active`로 수정 (006) | 정지 상태로 둡니다. 퇴사 기록이 잘못됐다면 인사 원본을 먼저 바로잡습니다 |
| `퇴사한 사원의 계정 N개가 아직 사용 중(active)입니다. ...` (SQLSTATE P0001) | 006 적용 전 검사. 아무것도 적용되지 않음 | 3.4절대로 정지한 뒤 `migrate` 다시 실행 |
| 되돌리기 중 `004 다음 마이그레이션이 적용되어 있습니다.` / `005 다음 마이그레이션이 적용되어 있습니다.` | 더 높은 번호가 남아 있음 | 3.2절대로 006 → 005 → 004 순서로 실행 |
| 되돌리기 중 `005가 적용되지 않은 DB입니다.` / `006이 적용되지 않은 DB입니다.` | 이미 되돌렸거나 미적용 | `SELECT name FROM wisync.schema_migrations`로 확인 |
| `sync_training` 실행 실패(`account_roles` 없음, `Back_end` 없음) | 004 이후 실행할 수 없는 도구 | 실행하지 않음. 정리 여부 미정 |
| 파일 경로 CHECK 위반 | 절대 경로나 `..` | 기준 폴더부터의 상대 경로로 저장 |
