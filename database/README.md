# database

담당 브랜치: `DB` / 담당자: (이름을 적어 주세요)

콘텐츠(동영상, 미니게임, 퀴즈) 생성 프로그램의 데이터베이스 폴더입니다. 기준은 **PostgreSQL 마이그레이션 001~007**(스키마 `wisync`)입니다.

- 사용법: [매뉴얼](docs/manual/README.md) (설치, 마이그레이션 적용·되돌리기, CLI, 테이블 트리, 백업·복구)
- 변경 기록: [changelog](docs/changelog.md) / 설계 근거: [design-draft](docs/design-draft.md) / 사원 파일 반입: [EMPLOYEE_DIRECTORY](docs/EMPLOYEE_DIRECTORY.md)
- 상태: 004는 커밋(`883c2ca`), 005·006은 커밋(`d3b4437`)되어 develop에 병합(PR #31)되었습니다. 007은 2026-12-24 작업분입니다(커밋 전).
- 테스트용 PostgreSQL(17.12, 19)에서만 확인했습니다. 004는 기존 데이터를 지우므로 **운영 DB에 적용하기 전에 백업과 별도 승인**이 필요합니다.

> **백엔드와의 관계 (2026-12-24 기준, 백엔드는 다른 팀원 담당)**
> - 백엔드(`back-end/`)는 PostgreSQL `wisync`를 씁니다. `WISYNC_MIGRATION_DATABASE_URL`이 있으면 켤 때마다 이 폴더의 `migrate`와 `grants/exchange.sql`·`app.sql`·`directory_004.sql`을 실행하고, wisync에 자리가 없는 값(원문 글, 예시 표시, 작업 삭제 표시, 새 자료로 바뀜, 영상 시청)만 자기 스키마 `wisync_server`(`back-end/tables.sql`)에 둡니다.
> - 007은 예전에 `wisync_server`에 두던 값의 자리를 wisync에 만든 것입니다. PR #41(2026-12-24)부터 백엔드가 그 자리에 직접 쓰고, 켤 때 예전 값을 한 번 옮깁니다. 대응표는 매뉴얼 9.3절에 있습니다.
> - SQLite(`migrations/sqlite/001`~`012`, `db/training.py`)는 이제 백엔드가 쓰지 않습니다. 고치거나 지우지 않고 보존만 합니다.
> - `db/directory/sync_training.py`(PostgreSQL → SQLite 계정 동기화)는 004 이후 실행할 수 없습니다. 정리 여부는 정하지 않았습니다.

## 파일 구조

~~~text
database/
├─ README.md, requirements.txt (psycopg, argon2-cffi), .gitattributes, .gitignore
├─ db/
│  ├─ training.py              SQLite Repository (현재 쓰지 않음, 보존)
│  └─ directory/
│     ├─ postgres.py           PostgreSQL 접속, 마이그레이션 적용(SHA-256 고정)
│     ├─ cli.py                운영 명령 (migrate, import, exchange, create-admin, reset-password, disable, enable, terminate)
│     ├─ accounts.py           관리자 ID 생성, 비밀번호 초기화, 이용 정지·해제, 퇴사 처리
│     ├─ roster.py, exchange.py 사원 명단 CSV·기업별 파일 반입
│     └─ sync_training.py      004 이후 실행 불가, 정리 여부 미정
├─ migrations/
│  ├─ postgresql/
│  │  ├─ 001_employee_directory.sql, 002_directory_exchange.sql, 003_key_names.sql
│  │  ├─ 004_accounts_and_contents.sql (사원 번호 계정, 콘텐츠 저장)
│  │  ├─ 005_manual_revision.sql (manuals.revision: 내용 확인 저장 번호)
│  │  ├─ 006_block_terminated_reactivation.sql (퇴사자 계정 재활성화 차단)
│  │  ├─ 007_backend_alignment.sql (승인 내용·검토 기록, 게시본 하나, 백엔드 wisync_server 값의 자리, 새 표 권한)
│  │  └─ grants/ app.sql, directory_004.sql, exchange.sql (004 이후) / directory.sql (004 이전 전용)
│  └─ sqlite/ 001~012 (현재 쓰지 않음, 보존)
├─ rollback/  postgresql_007_down.sql, postgresql_006_down.sql, postgresql_005_down.sql, postgresql_004_down.sql, postgresql_003_down.sql, sqlite_012_down.sql
├─ tests/check_postgres_004.py (004~007 시험, 테스트용 PostgreSQL 전용)
└─ docs/ manual/README.md, changelog.md, design-draft.md, EMPLOYEE_DIRECTORY.md
~~~

## PostgreSQL 테이블 트리 (007 기준)

주된 부모 → 자식(FK)으로 그렸습니다. `참조`는 주된 부모가 아닌 FK입니다. 자세한 PK·FK·UQ와 삭제 동작은 매뉴얼 5장을 보세요.

~~~text
departments
└─ employees
   ├─ exchange_identity            참조: exchange_installation
   └─ user_accounts                참조: roles
      ├─ account_sessions
      ├─ account_admin_logs        참조: user_accounts(처리자)
      └─ manuals (revision: 005)
         ├─ approved_outlines      (007)
         ├─ review_logs            참조: user_accounts(저장한 관리자) (007)
         └─ generations            매뉴얼당 게시본 하나 (007)
            └─ contents (video·game·quiz)
               ├─ content_videos
               │  └─ video_scenes
               ├─ content_games
               ├─ quiz_questions
               │  └─ quiz_choices
               └─ content_results  참조: user_accounts(응시자)
roles
exchange_installation
employee_import_batches
└─ exchange_receipt               참조: exchange_installation
schema_migrations
~~~

## 작업 규칙

- 이미 적용·커밋한 마이그레이션은 고치지 않습니다. 다음 변경은 `008_*.sql`부터 쓰고 짝이 되는 `rollback/postgresql_008_down.sql`을 만듭니다.
- 되돌리기는 높은 번호부터 합니다(007 → 006 → 005 → 004). 004·005·006 되돌리기는 더 높은 번호가 남아 있으면 멈춥니다. 007 되돌리기는 승인본·검토 기록에 행이 있으면 멈춥니다.
- `grants/directory.sql`은 004 이전 DB 또는 004를 되돌린 뒤에만 씁니다. 004 이후에 실행하면 지운 표와 칼럼을 가리켜 실패합니다. 004 이후 권한은 `grants/exchange.sql`, `grants/app.sql`, `grants/directory_004.sql`입니다. 007의 새 테이블 권한은 007 안에서 줍니다(백엔드가 실행하는 권한 파일 목록이 정해져 있어서).
- 백엔드는 켤 때 새 마이그레이션을 자동 적용합니다. 운영 DB에서는 코드를 바꾸기 전에 백업하세요.
- `.gitattributes`가 `migrations/postgresql/*.sql`의 줄바꿈 변환을 끕니다. 적용한 파일의 바이트가 바뀌면 `migrate`가 멈춥니다.
- 접속 정보와 비밀번호는 환경 변수로만 넘기고 파일에 적지 않습니다. 예시는 가짜 값으로 씁니다.

## 이전 기록

SQLite 007~012, PostgreSQL 003, 교육 계정 동기화(`sync_training`)의 적용·복구 절차는 004 이전 내용입니다. 필요하면 git 기록(`git show 883c2ca:database/README.md`)에서 볼 수 있습니다.
