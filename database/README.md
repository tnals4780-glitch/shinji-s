# database

> **이 폴더 사용법 (shinji-s 공유본)**
> - 원본: GitHub `tnals4780-glitch/New_shingi`의 `database/` 폴더 (main `773ea05` 기준)를 그대로 복사했습니다. 문서 `docs/EMPLOYEE_DIRECTORY.md`는 원본의 `PM/docs/EMPLOYEE_DIRECTORY.md`입니다.
> - SQL만 쓰려면: SQLite는 `migrations/sqlite/001`~`012`를 번호순으로, PostgreSQL은 `migrations/postgresql/001`~`003` 다음 `grants/*.sql`을 적용합니다.
> - Python 명령(`python -m database.db.directory.cli` 등)은 저장소 최상위 폴더(`database/`의 상위)에서 실행합니다. 필요한 패키지는 `pip install -r database/requirements.txt`입니다.
> - `db/directory/sync_training.py`는 원본 저장소의 `Back_end`(비밀번호 해시)가 있어야 동작합니다.

담당 브랜치: `DB` / 담당자: (이름을 적어 주세요)

> **PostgreSQL 004 (2026-12-23, 미커밋)**
> - 사원 번호 가입 계정과 콘텐츠(동영상·미니게임·퀴즈) 저장 테이블을 추가했습니다.
> - 사용법은 [매뉴얼](docs/manual/README.md), 변경 내용은 [changelog](docs/changelog.md)를 보세요.
> - 004는 기존 칼럼과 테이블을 지웁니다. 운영 DB에 적용하기 전 데이터 백업과 별도 승인이 필요합니다.
> - 004 이후 `sync_training`과 `grants/directory.sql`은 쓰지 않습니다.
> - 아래 SQLite·교육 계정 동기화 설명은 004 이전 기록이며, SQLite 파일은 보존만 합니다.

| 폴더 | 내용 |
| --- | --- |
| `db/` | DB 연결, 트랜잭션, 조회·저장 (`training.py`) |
| `db/directory/` | PostgreSQL 사원·부서·계정, 기업별 사원 CSV·JSON 반입 (CLI) |
| `migrations/sqlite/` | SQLite 교육 DB 변경 이력 (`001`~`012`) |
| `migrations/postgresql/` | PostgreSQL 사원 디렉터리 변경 이력과 권한 SQL |
| `requirements.txt` | PostgreSQL 연결(`psycopg`)과 비밀번호 해시(`argon2-cffi`) |

교육 화면 저장소는 SQLite(`training.sqlite`)를 사용합니다. 사원 디렉터리만 PostgreSQL(`wisync` 스키마)을 쓰며 발급 계정은 CLI로 동기화합니다. 실행 방법과 보존·복구 기준은 [사원 디렉터리 문서](docs/EMPLOYEE_DIRECTORY.md)를 참고하세요.

DB 구조를 바꿀 때는 기존 데이터 보존과 복구 방법을 확인합니다.

## 파일 구조

~~~text
database/
├─ README.md, requirements.txt
├─ db/
│  ├─ training.py (SQLite Repository)
│  └─ directory/
│     ├─ postgres.py, cli.py
│     ├─ accounts.py, roster.py, exchange.py
│     └─ sync_training.py (사원 계정 → 교육 계정)
├─ rollback/ (012·003 무손실 되돌리기 SQL, 이관 번호에 포함하지 않음)
└─ migrations/
   ├─ sqlite/ (교육 서버가 번호순 적용, 012_key_names.sql까지)
   └─ postgresql/
      ├─ 001_employee_directory.sql, 002_directory_exchange.sql, 003_key_names.sql
      └─ grants/directory.sql, grants/exchange.sql
~~~

### 부모 → 자식 FK 관계

여러 부모를 둔 표는 반복 표시했습니다. 괄호 안은 자식 표의 FK 칼럼이며 SQLite 012, PostgreSQL 003 이후 이름입니다.
FK 칼럼은 참조하는 PK와 같은 이름을 쓰고, 같은 표를 역할로 참조하면 `requester_username`처럼 역할을 앞에 붙입니다.

~~~text
SQLite 교육 9표
users (PK username)
├─ results (username)
├─ password_resets (username, 사용자 삭제 시 CASCADE)
└─ publication_requests (requester_username)
manuals (PK manual_id)
├─ courses (manual_id)
│  ├─ results (course_id)
│  └─ publication_requests (course_id)
├─ approved_snapshots (manual_id, PK manual_id·revision)
│  └─ publication_requests (manual_id, revision)
├─ publication_requests (manual_id)
└─ review_log (manual_id)
FK 제약 없는 사용자 기록: manuals.owner_username, review_log.actor_username
media_cleanup (PK asset, 독립)

PostgreSQL wisync 업무 11표 + 이력 1표
departments (PK department_id)
└─ employees (department_id, PK employee_id)
   ├─ user_accounts (employee_id, PK account_id)
   │  ├─ account_roles (account_id)
   │  ├─ account_activation_tokens (account_id)
   │  └─ account_sessions (account_id)
   └─ exchange_identity (employee_id)
roles (PK role_code) → account_roles (role_code)
exchange_installation
├─ exchange_identity (company, source_system)
└─ exchange_receipt (company, source_system)
employee_import_batches (PK import_batch_id) → exchange_receipt (import_batch_id)
schema_migrations (독립)
~~~

user_accounts.account_id와 users.directory_account_id는 서로 다른 DB의 논리적 연결입니다. PostgreSQL bigint와 SQLite INTEGER의 정수 범위는 호환됩니다. SQLite 008의 protect_directory_user는 연결된 사용자의 DELETE를 차단합니다. PostgreSQL 업무 SQL에는 별도 사용자 정의 트리거가 없습니다.

## 교육 계정 동기화

서버와 동기화 작업을 멈추고 WISYNC_DATA_DIR 전체(training.sqlite, WAL, 미디어 포함)를 보호된 별도 경로에 백업합니다. 교육 서버 첫 기동 시 007이 users에 고유 directory_account_id, enabled, session_version을 추가합니다. 기존 행은 각각 NULL, 1, 0으로 보존됩니다. 복구할 때는 두 작업을 중지하고 현재 폴더를 따로 보존한 뒤 백업 전체와 이전 코드를 함께 복원합니다. 백업 이후 변경분은 별도 대조하세요. 이전 코드로 새 DB를 열면 차단이 적용되지 않습니다.

두 requirements.txt 의존성을 설치하고 서버와 같은 WISYNC_DATA_DIR 및 해당 사업장 DATABASE_URL로 저장소 루트에서 실행합니다.

```powershell
python -m database.db.directory.sync_training sync
python -m database.db.directory.sync_training init-password
```

sync는 5분마다 예약하고 퇴사·비활성화·권한 변경 직후 즉시 실행하세요. 자동 일정은 포함되지 않습니다. 다음 성공한 동기화까지 기존 접근과 권한이 유지됩니다. init-password는 운영자가 본인 확인 후 신뢰할 수 있는 터미널에서 활성 사원의 사번과 최초 교육 암호를 입력할 때만 실행합니다. PG 암호와 별도로 문자와 숫자를 포함한 12~180자를 설정합니다.

### 008 적용과 메일 미등록 사원 복구

위 백업 후 서버를 먼저 기동하세요. 008은 users.must_change와 사원 삭제 방지 트리거를 추가합니다. 기존 로컬 사용자의 암호와 교육 기록은 유지합니다. 이미 연결한 사원도 적용 후 한 번 암호를 변경합니다. 이전 버전으로 복구할 때는 위의 전체 백업 복원 절차를 따릅니다.

- 운영자는 본인 확인 후 sync로 재직 상태를 갱신합니다. 메일을 등록하지 않았거나 임시 암호를 잃어버린 활성 사원은 서버의 SQLite 쓰기 권한이 있는 운영자가 `python -m database.db.directory.sync_training reset-password`를 실행합니다. 사번을 입력하고 새 임시 암호를 두 번 입력한 후 본인에게만 안전하게 전달합니다.
- init-password와 reset-password는 기존 세션과 재설정 링크를 무효화합니다. 사원은 로그인 화면에서 사번과 임시 암호를 입력한 후 다른 새 암호를 두 번 입력합니다. 변경이 완료되어야 세션이 발급됩니다. 재설정 후에도 첫 로그인 변경 규칙이 적용됩니다.
- 사원은 자가 탈퇴할 수 없습니다. 디렉터리 CLI로 계정을 비활성화하거나 퇴사 처리한 후 즉시 sync를 실행합니다. 같은 사람이 쓰던 별도 로컬 계정은 자동 차단되지 않으므로 별도로 점검합니다.
- 동기화 작업은 겹치지 않게 예약합니다. PG 조회가 완료된 뒤 SQLite에 반영하므로 오래된 조회 결과가 나중에 적용되지 않도록 합니다. 전용 PG 계정에는 wisync 스키마 USAGE와 user_accounts(account_id, employee_id, status), employees(employee_id, employee_number, employment_status), account_roles(account_id, role_code) 열의 SELECT만 필요합니다. 003 이전에 준 열 권한은 이름 변경 후에도 같은 열에 남습니다. PG 암호 해시는 조회하지 않습니다.

### 009 조회 인덱스와 010 이메일 키

009는 results(course), publication_requests(manual), publication_requests(requester), password_resets(username)에 조회 인덱스를 추가합니다. 010은 개발판 v9의 이메일 표현식 인덱스를 제거하고 users.email_key를 추가합니다. 서버의 Repository로 이관하면 한 트랜잭션에서 기존 주소를 보존하고 Python strip().lower()로 키를 채웁니다. 빈 주소와 공백뿐인 주소의 키는 NULL입니다. 고유 인덱스 users_unique_email은 NULL이 아닌 키만 검사합니다. SQLite 사용자 정의 함수 등록은 필요 없습니다.

교육 서버는 DB 하나당 한 프로세스로 기동합니다. 시작 시 중단 작업을 복구하므로 다른 서버가 같은 DB에서 실행 중이면 먼저 종료하세요. 이관 전에 서버와 동기화를 중지하고 데이터 폴더 전체를 백업합니다. 이전 코드로 되돌릴 때는 그 버전의 백업을 함께 복원합니다.

외부 도구에서는 email_key를 직접 수정하지 말고 email만 입력합니다. 외부 INSERT에서는 키가 NULL로 시작하고, 주소만 바꾸면 트리거가 기존 키를 비웁니다. 앱은 키가 없는 주소도 직접 정규화해 검사합니다. 외부 쓰기 자체는 중복 주소를 허용하므로 변경 후 서버를 다시 시작해 키와 중복 검사를 갱신한 다음 아래 SQL로 확인하세요.

~~~sql
SELECT dense_rank() OVER (ORDER BY email_key) AS duplicate_group, username
FROM users WHERE email_key IN (
  SELECT email_key FROM users WHERE email_key IS NOT NULL
  GROUP BY email_key HAVING count(*) > 1
);
~~~

중복이 있으면 버전 10은 기록하고 고유 인덱스만 보류합니다. 로그에는 중복 그룹 수만 남깁니다. 중복 주소는 기존 재설정 링크를 무효화하고 새 링크도 발급하지 않습니다. 메일 알림 설정을 바꾸려면 먼저 주소를 정정하거나 비우세요. 계정별 주소를 정정한 후 재기동하면 고유 인덱스를 다시 생성합니다.

### 012 키 칼럼 이름 (PostgreSQL 003 포함)

멘토링 결과에 따라 PK `id`와 이름이 PK와 다른 FK를 테이블별로 구분되는 이름으로 바꿨습니다. 012와 003은 `ALTER TABLE ... RENAME COLUMN`만 실행하므로 행을 복사하거나 지우지 않습니다. SQLite는 FK(복합 FK 포함), 인덱스와 부분 인덱스 조건, 트리거 본문의 칼럼 이름을 함께 고칩니다. 인덱스와 트리거 이름(`courses_by_manual`, `protect_directory_user` 등)은 그대로입니다.

| 표 | 이전 칼럼 | 새 칼럼 | 논리명 |
| --- | --- | --- | --- |
| manuals | id / owner | manual_id / owner_username | 매뉴얼 순번 / 등록자 아이디 |
| courses | id / manual | course_id / manual_id | 강좌 순번 / 매뉴얼 순번 |
| results | id / course | result_id / course_id | 평가결과 순번 / 강좌 순번 |
| approved_snapshots | manual | manual_id | 매뉴얼 순번 |
| publication_requests | id / manual / course / requester | publication_request_id / manual_id / course_id / requester_username | 게시요청 순번 / 매뉴얼 순번 / 강좌 순번 / 요청자 아이디 |
| review_log | id / manual / username | review_log_id / manual_id / actor_username | 검수기록 순번 / 매뉴얼 순번 / 처리자 아이디 |
| wisync.departments | id | department_id | 부서 순번 |
| wisync.employees | id | employee_id | 사원 순번 |
| wisync.user_accounts | id | account_id | 사원계정 순번 |
| wisync.employee_import_batches | id | import_batch_id | 반입배치 순번 |
| wisync.exchange_receipt | import_id | import_batch_id | 반입배치 순번 |
| wisync.roles | code | role_code | 역할 코드 |

- 유지한 이름: users.username, password_resets.token, media_cleanup.asset, users.directory_account_id, 공통 칼럼(`created`, `created_at`, `status`, `revision`, `error`, `digest`, `name`, `code`). 같은 이름의 공통 칼럼은 테이블명세서에서 "<표> 상태"처럼 논리명으로 구분합니다.
- API 응답 키는 바꾸지 않았습니다. 저장소 SQL은 `manual_id AS id`, `course_id AS course`처럼 별칭을 써서 이전 키와 순서를 돌려줍니다(`database/db/training.py`의 `*_COLUMNS`). `tests/integration/test_api_contract.py`가 main(bcdca4f)에서 만든 키 스냅숏과 비교합니다.
- 적용 순서(SQLite 012와 PostgreSQL 003을 같은 점검 시간에 함께 적용)
  1. 같은 데이터 폴더를 여는 **모든 이전 버전 프로세스**를 멈추고 멈춘 것을 확인합니다. 교육 서버(모든 인스턴스), 예약된 `sync_training`, `scripts.migrate_scenes`, 디렉터리 CLI가 해당됩니다. 새 코드의 프로세스(`migrate_scenes`, 두 번째 서버 등)가 Repository를 여는 순간 012가 적용되므로, 이전 서버가 살아 있으면 그 서버의 모든 조회가 `no such column` 오류로 멈춥니다(데이터는 손상되지 않음).
  2. 두 저장소를 백업합니다. `WISYNC_DATA_DIR` 전체(training.sqlite, WAL, 미디어)와 `pg_dump -n wisync`입니다.
  3. PostgreSQL: 스키마 소유자로 `python -m database.db.directory.cli migrate`를 실행해 003을 적용합니다. 운영자 역할을 쓰면 새 `grants/directory.sql`, `grants/exchange.sql`을 다시 실행합니다(기존 열 권한은 이름 변경을 따라가므로 선택 사항입니다).
  4. 새 코드로 교육 서버를 기동합니다. 한 트랜잭션에서 012를 적용하고 `user_version`을 12로 올립니다. 반복 기동해도 다시 적용하지 않습니다. 아래 확인 SQL을 실행합니다.
  5. 새 코드로 `sync_training` 예약과 디렉터리 CLI 사용을 재개합니다.
- 되돌리기 1순위(무손실 역방향 이름 변경): 012와 003은 이름만 바꿨으므로 이름을 되돌리면 **행을 하나도 잃지 않고** 업그레이드 뒤에 쌓인 업로드·검수·학습 기록도 그대로 남습니다. 012 이후 다른 스키마 변경(013 등)을 적용하지 않은 경우에만 씁니다.
  1. 위 1번처럼 새 코드의 모든 프로세스를 멈추고 2번처럼 현재 상태를 한 번 더 백업합니다.
  2. SQLite: `PRAGMA user_version`이 12인지 확인한 뒤 저장소 루트에서 `python -c "import sqlite3,sys; db=sqlite3.connect(sys.argv[1]); db.executescript(open(sys.argv[2],encoding='utf-8').read()); db.close()" "<WISYNC_DATA_DIR>\training.sqlite" database\rollback\sqlite_012_down.sql`을 실행합니다. 스크립트는 한 트랜잭션에서 14개 칼럼 이름을 되돌리고 `user_version`을 11로 낮춥니다. 중간에 실패하면 아무것도 바뀌지 않습니다. 결과는 v11과 CREATE 문까지 같습니다(`tests/integration/test_key_rename.py`가 검증).
  3. PostgreSQL: 스키마 소유자로 `psql -v ON_ERROR_STOP=1 -f database/rollback/postgresql_003_down.sql`을 실행합니다. 6개 칼럼 이름을 되돌리고 `schema_migrations`의 003 기록 한 줄만 지웁니다. 업무 행, 열 권한, 시퀀스는 그대로입니다.
  4. 확인 SQL로 `user_version` 11, integrity_check ok, foreign_key_check 빈 결과를 확인하고 이전 코드(bcdca4f)로 서버·동기화·CLI를 전환합니다.
- 되돌리기 2순위(백업 복원): 역방향 스크립트를 쓸 수 없을 때만 씁니다. 백업 이후 변경분은 잃으므로 현재 폴더와 현재 DB를 따로 보존해 대조합니다. SQLite는 데이터 폴더 전체를 백업으로 바꾸고, PostgreSQL은 [사원 디렉터리 문서](docs/EMPLOYEE_DIRECTORY.md)의 백업 복원 절차를 따릅니다. 이전 코드는 버전 12 DB를 열지 않습니다(`지원하지 않는 SQLite 버전`).
- `scripts.check_scenes`는 읽기 전용이라 업그레이드 전(v11)과 후(v12) DB를 모두 읽습니다.
- 외부 SQL 도구나 보고서 쿼리가 이전 칼럼 이름을 쓰면 새 이름으로 바꿔야 합니다.
- 확인 SQL: `PRAGMA user_version;`(12), `PRAGMA integrity_check;`(ok), `PRAGMA foreign_key_check;`(빈 결과)

#### 테이블명세서 반영 목록

1. 위 표의 12개 표·칼럼의 컬럼 ID를 새 이름으로 고칩니다. PK의 한글 컬럼명은 "<표> 순번", FK는 참조 PK의 한글명(역할 참조는 "요청자 아이디"처럼 역할 + 참조명)으로 적습니다.
2. FK 열의 참조 대상 칼럼을 새 PK 이름으로 고칩니다(예: courses.manual_id → manuals.manual_id, publication_requests(manual_id, revision) → approved_snapshots).
3. manuals.owner_username, review_log.actor_username은 FK 제약이 없는 사용자 아이디라고 비고에 적습니다.
4. 인덱스 열 구성: courses_by_manual(manual_id), results_by_course(course_id), one_open_request(manual_id, revision, requester_username, 조건 status='pending'), requests_by_manual(manual_id), requests_by_requester(requester_username), review_log_by_manual(manual_id, review_log_id).
5. PostgreSQL 열 권한: wisync_auth_runtime은 employees(employee_id, employment_status), user_accounts(account_id, employee_id, login_id, password_hash, status)를 읽습니다. 시퀀스 이름은 `departments_id_seq` 등 그대로입니다.
6. 이번에 바꾸지 않은 공통 칼럼(`created`, `status` 등)은 표 이름을 붙인 논리명으로 구분합니다. 물리 이름 변경과 멘토링의 구조 제안(매뉴얼 버전 분리, 작업단계·평가문항·파일 자산 표)은 별도 작업입니다.

다음 이관은 013부터 작성하고 LATEST_VERSION을 올립니다. 고유 인덱스 보류 상태와 users 재작성 시 키 갱신 및 트리거 보존을 검증하세요.
