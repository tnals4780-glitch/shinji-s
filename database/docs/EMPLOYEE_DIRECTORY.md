# 사원 디렉터리와 기업별 사원 파일 반입

> **2026-12-23 마이그레이션 004 이후 달라진 점**
> - 로그인 ID는 사원 번호입니다. `login_id`, 활성화 코드, `issue`·`activate`·`grant` 명령, `sync_training`, `grants/directory.sql`은 004 이전 DB에만 해당합니다.
> - 004 이후 사용법은 [매뉴얼](manual/README.md)을 따르세요. 사원 반입(`department`, `import`, `exchange`)은 `login_id` 열이 없어진 것 말고는 같습니다.

PostgreSQL에 사원·부서·계정을 두고, 기업마다 다른 인사 시스템 파일(CSV·JSON)을 하나의 표준 형식으로 바꿔 반입합니다. WI-sync 저장소 통합 작업본(2026-12-21, 미커밋)의 사원 모듈을 New_shingi 구조에 맞게 옮긴 것입니다.

## 현재 범위와 제한

- 교육 화면은 SQLite로 인증합니다. 발급 계정은 아래 동기화 CLI로 연결합니다.
- 인사 원본이 사번·이름·부서 배치를 관리합니다. 반입 파일은 계정 발급, 권한 변경, 퇴사 처리를 하지 않습니다.
- 합성 데이터로만 검증했습니다. 실제 고객 인사 시스템, 사내 로그인·폴더 권한(ACL)은 시험하지 않았습니다.

## 파일 위치

| 경로 | 내용 |
| --- | --- |
| `database/db/directory/postgres.py` | 접속, 마이그레이션 적용(SHA-256 고정) |
| `database/db/directory/roster.py` | 표준 CSV 미리보기 → 승인 → 반영 |
| `database/db/directory/exchange.py` | 기업별(A·B) CSV·JSON 변환과 반입, 재반입 차단 |
| `database/db/directory/accounts.py` | 계정 발급·활성화(Argon2id)·세션·권한·비활성화·퇴사 |
| `database/db/directory/cli.py` | 운영 명령 |
| `database/migrations/postgresql/` | `001_employee_directory.sql`, `002_directory_exchange.sql`, `grants/` |
| `database/requirements.txt` | `psycopg`, `argon2-cffi` |
| `tests/fixtures/exchange/` | A사·B사·표준 합성 예시 |

## DB 구조와 데이터 보존

모든 객체는 새 스키마 `wisync`에만 만듭니다. 교육 서버가 SQLite에 별도로 `database/migrations/sqlite/`의 사원 연결 007과 보호 008을 적용합니다.

| 테이블 | 용도 |
| --- | --- |
| `departments`, `employees` | 부서 코드, 사번(문자열, 앞자리 0 보존), 이름, 재직 상태 |
| `user_accounts`, `roles`, `account_roles` | 로그인 아이디, Argon2id 해시, `admin`·`educator`·`learner` 역할 |
| `account_activation_tokens`, `account_sessions` | 토큰은 SHA-256만 저장 |
| `employee_import_batches` | 반입 이력(파일 SHA-256, 건수, 적용·거절) |
| `exchange_installation` | 설치(DB) 하나에 인사 원본 하나. 기업, 프로필, 수신 폴더, 사번·부서 코드 길이 |
| `exchange_identity` | 기업·원본 시스템·원본 ID ↔ 사원 대응표 |
| `exchange_receipt` | 완료 배치와 파일 SHA-256. 같은 배치나 같은 파일은 다시 반영하지 않음 |

- 마이그레이션은 앞으로만 진행합니다. 적용한 파일을 고치면 `migrate`가 중단합니다. 그래서 `.gitattributes`에서 이 폴더의 `.sql`은 줄바꿈 변환을 끕니다.
- 반영은 배치 전체를 한 트랜잭션으로 처리합니다. 중간에 실패하면 모두 취소되고, 오류가 한 행이라도 있으면 아무 행도 반영하지 않습니다.
- 최초 설치 취소: 001을 처음 적용했고 아직 사원·계정 데이터를 넣지 않은 **빈 DB에서만** `DROP SCHEMA wisync CASCADE`로 설치를 취소할 수 있습니다. 운영 중인 DB에서 실행하면 사원·계정·반입 이력이 모두 지워지므로 실행하지 않습니다.
- 운영 중 복구: 잘못 반영한 배치는 자동으로 되돌리지 않습니다. 정정 배치를 만들거나 백업(`pg_dump -n wisync`)을 격리된 DB에 복원해 대조합니다. 백업으로 전환해야 하면 쓰기 작업(교육 서버의 동기화, 디렉터리 CLI)을 모두 멈추고, 격리 DB에서 백업의 데이터와 권한을 확인하고, 백업 이후 변경분을 대조한 뒤 현재 스키마를 이름을 바꿔 보존(`ALTER SCHEMA wisync RENAME TO wisync_before_restore`)하고 백업을 복원합니다. 그다음 그 백업과 맞는 코드·SQLite 백업과 함께 전환합니다.
- `003_key_names.sql`은 PK·FK 칼럼 이름만 바꿉니다(`departments.department_id`, `employees.employee_id`, `user_accounts.account_id`, `employee_import_batches.import_batch_id`, `exchange_receipt.import_batch_id`, `roles.role_code`). 행, FK, 열 권한, IDENTITY 시퀀스 이름(`*_id_seq`)은 그대로입니다. 적용 전에 `pg_dump -n wisync` 백업을 받습니다. 되돌릴 때는 무손실 역방향 스크립트 `database/rollback/postgresql_003_down.sql`을 1순위로 씁니다. 이 스크립트는 이름만 되돌리고 `schema_migrations`의 003 기록 한 줄만 지워 업무 행을 잃지 않습니다. 백업 복원은 위 운영 중 복구 절차를 따르는 2순위입니다. 003을 `DROP SCHEMA`로 되돌리지 않습니다. 적용·되돌리기 순서는 SQLite 012와 함께 [database/README.md](../README.md)의 012 절을 따릅니다. 적용 후 `grants/directory.sql`을 다시 실행해도 됩니다. 이 파일은 새 열 이름을 씁니다. 디렉터리 CLI와 교육 동기화(`sync_training`)는 003을 적용한 코드와 함께 배포합니다.
- 원본 WI-sync에서는 같은 파일이 `003_directory_exchange.sql`이었습니다. New_shingi에서는 교육 테이블(원본 002)을 옮기지 않아 `002`로 번호를 바꿨습니다. 원본 번호로 이미 적용한 DB에는 이 폴더를 그대로 적용하지 마세요.

## 기업별 파일 형식 (교환 버전 1)

| A사 | B사 | 표준 | 규칙 |
| --- | --- | --- | --- |
| `EMP_NO` | `사번` | `employee_number` | 필수, 1~64자 문자열 |
| `DEPT_CD` | `부서코드` | `department_code` | 필수, 등록된 활성 부서 |
| `EMP_NM` | `성명` | `name` | 필수, 1~120자 |
| `LOGIN_ID` | `로그인ID` | `login_id` | 선택, 로그인 아이디 규칙 적용 |

- UTF-8(BOM 허용), 최대 5,000,000바이트·10,000행. CSV는 첫 행이 머리글, JSON은 객체 배열입니다.
- 거절: 중복 키·열, 정의되지 않은 열(비밀번호 등), 다른 기업 양식, NULL, 숫자형 값, 제어 문자·줄바꿈, 양끝 공백. 앞자리 0을 복구하거나 숫자로 바꾸지 않습니다.
- 같은 사번이라도 대응표(`exchange_identity`)가 없는 기존 사원과 자동 연결하지 않습니다. 퇴사자 재입사도 보류합니다.

## 실행 (PowerShell, 저장소 루트)

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\Back_end\requirements.txt -r .\database\requirements.txt
# 스키마 소유자 접속은 WISYNC_MIGRATION_DATABASE_URL, 운영자 접속은 DATABASE_URL (값은 .env에만, 커밋 금지)
.\.venv\Scripts\python.exe -m database.db.directory.cli migrate
.\.venv\Scripts\python.exe -m database.db.directory.cli department 001 "합성 부서 A"
# 표준 CSV: 미리보기 → 출력된 approval 값으로 승인
.\.venv\Scripts\python.exe -m database.db.directory.cli import .\tests\fixtures\exchange\standard.csv --employee-width 4 --department-width 3
.\.venv\Scripts\python.exe -m database.db.directory.cli import .\tests\fixtures\exchange\standard.csv --employee-width 4 --department-width 3 --approve <approval>
# 기업별 파일: exchange_installation에 등록한 수신 폴더 안의 파일 이름만 받습니다
.\.venv\Scripts\python.exe -m database.db.directory.cli exchange employees.csv --version 1 --batch hr_001
.\.venv\Scripts\python.exe -m database.db.directory.cli exchange employees.csv --version 1 --batch hr_001 --approve <approval>
```

운영자 역할을 분리할 때는 마이그레이션 후 스키마 소유자가 `grants/directory.sql`, `grants/exchange.sql`을 실행합니다. `wisync_directory_operator`, `wisync_auth_runtime` 역할(NOLOGIN)은 DBA가 먼저 만듭니다. 기업마다 DB, 수신 폴더, 운영자 로그인을 분리하고 PUBLIC의 CONNECT 권한을 회수합니다.

## 검증

```powershell
# PostgreSQL 없이 항상 실행: A사·B사 CSV·JSON 변환, 거절 규칙
.\.venv\Scripts\python.exe -m pytest tests/unit/test_employee_exchange.py
# 격리 시험 클러스터의 관리자 접속을 줄 때만 실행. 임시 DB·역할을 만들고 끝나면 지웁니다.
$env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
.\.venv\Scripts\python.exe -m pytest tests/integration/test_employee_directory.py
```

시험용 클러스터는 `initdb`로 git 제외 폴더(`data/pgdata/`)에 따로 만들고 `127.0.0.1`에서만 받게 합니다. 운영·개발 DB 주소를 넣지 마세요.

## 보류한 항목

WI-sync 통합 작업본의 아래 기능은 New_shingi의 7일 보관·다운로드 기록·메일·내 정보·비밀번호 재설정 기능과 DB 구조, 로그인 방식이 충돌해 옮기지 않았습니다.

- PostgreSQL 교육 저장소(`WISYNC_DB_ENGINE=postgresql`), 교육 화면 사용자 대응표(`legacy_account_map`), DB 세션 로그인
- 영상 파일 중복 제거 저장(`media_assets`, `video_renders`)과 SQLite → PostgreSQL 이관 스크립트

이 기능을 옮기려면 PostgreSQL 스키마에 `revision_date`, `kept_from`·`downloaded`·`extended`·`warned`, 사용자 `email`·`mail_prefs`, `password_resets`를 더하고 계정 API를 다시 설계해야 합니다.

## 교육 계정 동기화

서버와 동기화 작업을 멈추고 WISYNC_DATA_DIR 전체(training.sqlite, WAL, 미디어 포함)를 보호된 별도 경로에 백업합니다. 교육 서버 첫 기동 시 007이 users에 고유 directory_account_id, enabled, session_version을 추가합니다. 기존 행은 각각 NULL, 1, 0으로 보존됩니다. 복구할 때는 두 작업을 중지하고 현재 폴더를 따로 보존한 뒤 백업 전체와 이전 코드를 함께 복원합니다. 백업 이후 변경분은 별도 대조하세요. 이전 코드로 새 DB를 열면 차단이 적용되지 않습니다.

두 requirements.txt 의존성을 설치하고 서버와 같은 WISYNC_DATA_DIR 및 해당 사업장 DATABASE_URL로 저장소 루트에서 실행합니다.

```powershell
python -m database.db.directory.sync_training sync
python -m database.db.directory.sync_training init-password
```

sync는 5분마다 예약하고 퇴사·비활성화·권한 변경 직후 즉시 실행하세요. 자동 일정은 포함되지 않습니다. 다음 성공한 동기화까지 기존 접근과 권한이 유지됩니다. init-password는 운영자가 본인 확인 후 신뢰할 수 있는 터미널에서 활성 사원의 사번과 최초 교육 암호를 입력할 때만 실행합니다. PG 암호와 별도로 문자와 숫자를 포함한 12~180자를 설정합니다.

교육 아이디는 PG login_id 대신 앞자리 0을 포함한 사번입니다. 발급 계정만 조회하고 PG 계정 ID로 연결합니다. 영문·숫자·점·밑줄·하이픈 2~40자 외 사번, admin, 대소문자를 무시한 기존 사용자 충돌은 제외합니다. 연결된 ID의 사번 변경은 기존 연결을 차단합니다. 이름이나 이메일로 병합하지 않습니다. 동일한 디렉터리와 고정된 사번을 사용하고 DB 교체 시 ID 재사용 여부를 검토하세요. 조회 실패 시 변경은 취소됩니다. 충돌 시 나머지는 반영하고 제외 건수와 비정상 종료 코드로 알립니다.

재직 중인 active 계정에 admin > educator > learner 순으로 한 역할만 적용합니다. 미활성·무권한·퇴사·원본 누락은 차단하며 기존 세션도 다음 요청부터 거부합니다. 교육용 scrypt 암호는 최초 로그인 때 변경하며 내 정보에 이메일을 등록하면 메일 재설정을 사용할 수 있습니다. 재동기화는 암호·메일 설정·학습 기록을 유지합니다.

### 008 적용과 메일 미등록 사원 복구

위 백업 후 서버를 먼저 기동하세요. 008은 users.must_change와 사원 삭제 방지 트리거를 추가합니다. 기존 로컬 사용자의 암호와 교육 기록은 유지합니다. 이미 연결한 사원도 적용 후 한 번 암호를 변경합니다. 이전 버전으로 복구할 때는 위의 전체 백업 복원 절차를 따릅니다.

- 운영자는 본인 확인 후 sync로 재직 상태를 갱신합니다. 메일을 등록하지 않았거나 임시 암호를 잃어버린 활성 사원은 서버의 SQLite 쓰기 권한이 있는 운영자가 `python -m database.db.directory.sync_training reset-password`를 실행합니다. 사번을 입력하고 새 임시 암호를 두 번 입력한 후 본인에게만 안전하게 전달합니다.
- init-password와 reset-password는 기존 세션과 재설정 링크를 무효화합니다. 사원은 로그인 화면에서 사번과 임시 암호를 입력한 후 다른 새 암호를 두 번 입력합니다. 변경이 완료되어야 세션이 발급됩니다. 재설정 후에도 첫 로그인 변경 규칙이 적용됩니다.
- 사원은 자가 탈퇴할 수 없습니다. 디렉터리 CLI로 계정을 비활성화하거나 퇴사 처리한 후 즉시 sync를 실행합니다. 같은 사람이 쓰던 별도 로컬 계정은 자동 차단되지 않으므로 별도로 점검합니다.
- 동기화 작업은 겹치지 않게 예약합니다. PG 조회가 완료된 뒤 SQLite에 반영하므로 오래된 조회 결과가 나중에 적용되지 않도록 합니다. 전용 PG 계정에는 wisync 스키마 USAGE와 user_accounts(account_id, employee_id, status), employees(employee_id, employee_number, employment_status), account_roles(account_id, role_code) 열의 SELECT만 필요합니다. PG 암호 해시는 조회하지 않습니다.
