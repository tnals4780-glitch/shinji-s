# 사원 디렉터리와 기업별 사원 파일 반입 (001~012 기준, 2026-12-29)

PostgreSQL(스키마 `wisync`)에 부서와 사원을 두고, 기업마다 다른 인사 시스템 파일(CSV·JSON)을 하나의 표준 형식으로 바꿔 반입합니다. 계정 관리(가입, 비밀번호 초기화, 이용 정지, 퇴사 처리, 관리자 ID)는 [매뉴얼](manual/README.md)을 보세요.

> 004 이후 달라진 점: 로그인 ID는 사원 번호입니다. `login_id` 열, 활성화 코드, `issue`·`activate`·`grant` 명령, `grants/directory.sql`은 004 이전 DB에만 해당합니다. `sync_training`은 004 이후 실행할 수 없어 2026-12-28에 파일을 지웠습니다. 012(2026-12-28)는 사원 번호를 넣거나 바꿀 때 같은 값의 관리자 ID와 겹치지 않도록 잠금을 더했습니다(매뉴얼 3.8절). 명단 담당 역할 `wisync_directory_operator`는 2026-12-29부터 잘못 등록한 미가입 사원을 지울 수 있습니다(`grants/directory_004.sql`, 매뉴얼 4.2절).

## 범위와 제한

- 인사 원본이 사번·이름·부서 배치를 관리합니다. 반입 파일은 계정을 만들거나 권한을 바꾸거나 퇴사 처리를 하지 않습니다. 퇴사 처리는 CLI `terminate`로 합니다.
- 합성(가짜) 데이터로만 검증했습니다. 실제 고객 인사 시스템, 사내 로그인·폴더 권한(ACL)은 시험하지 않았습니다.

## 파일 위치

| 경로 | 내용 |
| --- | --- |
| `database/db/directory/postgres.py` | 접속, 마이그레이션 적용(SHA-256 고정) |
| `database/db/directory/roster.py` | 표준 CSV 미리보기 → 승인 → 반영 |
| `database/db/directory/exchange.py` | 기업별(A·B) CSV·JSON 변환과 반입, 재반입 차단 |
| `database/db/directory/cli.py` | 운영 명령 |
| `database/migrations/postgresql/` | `001`~`012`, `grants/` |

## 관련 테이블

| 테이블 | 용도 |
| --- | --- |
| `departments`, `employees` | 부서 코드, 사번(문자열, 앞자리 0 보존), 이름, 재직 상태(`employed`·`terminated`) |
| `employee_import_batches` | 반입 이력(파일 SHA-256, 건수, 적용·거절) |
| `exchange_installation` | 설치(DB) 하나에 인사 원본 하나. 기업, 프로필, 수신 폴더, 사번·부서 코드 길이 |
| `exchange_identity` | 기업·원본 시스템·원본 ID ↔ 사원 대응표 |
| `exchange_receipt` | 완료 배치와 파일 SHA-256. 같은 배치나 같은 파일은 다시 반영하지 않음 |

- 반영은 배치 전체를 한 트랜잭션으로 처리합니다. 오류가 한 행이라도 있으면 아무 행도 반영하지 않고 거절 이력만 남깁니다.
- 잘못 반영한 배치는 자동으로 되돌리지 않습니다. 정정 배치를 만들거나 백업을 격리된 DB에 복원해 대조합니다(매뉴얼 11장).
- 원본 WI-sync에서는 교환 파일이 `003_directory_exchange.sql`이었습니다. 이 저장소에서는 `002`입니다. 원본 번호로 이미 적용한 DB에는 이 폴더를 그대로 적용하지 마세요.

## 기업별 파일 형식 (교환 버전 1)

| A사 | B사 | 표준 | 규칙 |
| --- | --- | --- | --- |
| `EMP_NO` | `사번` | `employee_number` | 필수, 1~64자 문자열 |
| `DEPT_CD` | `부서코드` | `department_code` | 필수, 등록된 활성 부서 |
| `EMP_NM` | `성명` | `name` | 필수, 1~120자 |

- UTF-8(BOM 허용), 최대 5,000,000바이트·10,000행. CSV는 첫 행이 머리글, JSON은 객체 배열입니다.
- 거절: 중복 키·열, 정의되지 않은 열(비밀번호, 004 이전의 `LOGIN_ID`·`로그인ID` 등), 다른 기업 양식, NULL, 숫자형 값, 제어 문자·줄바꿈, 양끝 공백. 앞자리 0을 복구하거나 숫자로 바꾸지 않습니다.
- 같은 사번이라도 대응표(`exchange_identity`)가 없는 기존 사원과 자동 연결하지 않습니다. 파일 반입으로 퇴사자를 재입사 처리하는 것도 보류합니다(직원 관리 화면의 퇴사 취소는 매뉴얼 4.1절).

## 실행 (PowerShell, 저장소 최상위 폴더)

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\database\requirements.txt
# 스키마 소유자 접속은 WISYNC_MIGRATION_DATABASE_URL, 운영자 접속은 DATABASE_URL (값은 파일에 적지 않음)
.\.venv\Scripts\python.exe -m database.db.directory.cli migrate
.\.venv\Scripts\python.exe -m database.db.directory.cli department 001 "가짜 부서 A"
# 표준 CSV: 미리보기 → 출력된 approval 값으로 승인
.\.venv\Scripts\python.exe -m database.db.directory.cli import .\fake.csv --employee-width 5 --department-width 3
.\.venv\Scripts\python.exe -m database.db.directory.cli import .\fake.csv --employee-width 5 --department-width 3 --approve <approval>
# 기업별 파일: exchange_installation에 등록한 수신 폴더 안의 파일 이름만 받습니다
.\.venv\Scripts\python.exe -m database.db.directory.cli exchange employees.csv --version 1 --batch hr_001
.\.venv\Scripts\python.exe -m database.db.directory.cli exchange employees.csv --version 1 --batch hr_001 --approve <approval>
```

운영자 역할은 DBA가 먼저 만들고(NOLOGIN `wisync_directory_operator`), 마이그레이션 뒤 스키마 소유자가 `grants/exchange.sql`, `grants/directory_004.sql`을 실행합니다. 기업마다 DB, 수신 폴더, 운영자 로그인을 분리하고 PUBLIC의 CONNECT 권한을 회수합니다.

## 검증

PostgreSQL 시험은 `database/tests/check_postgres_004.py`(004~007), `check_postgres_012.py`(사원 번호·관리자 ID 동시 등록), `check_postgres_remove_employee.py`(미가입 사원 지우기 권한)를 씁니다. 실행 방법은 매뉴얼 3.3절입니다. 반입 기능만 따로 시험하는 스크립트는 이 저장소에 없습니다(확인 필요).
