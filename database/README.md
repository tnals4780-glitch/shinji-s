# database

담당 브랜치: `DB` / 담당자: (이름을 적어 주세요)

콘텐츠(동영상, 미니게임, 퀴즈) 생성 프로그램의 데이터베이스 폴더입니다. 기준은 **PostgreSQL 마이그레이션 001~013**(스키마 `wisync`)입니다. 확장 기능은 쓰지 않습니다.

- 사용법: [매뉴얼](docs/manual/README.md) (설치, 마이그레이션 적용·되돌리기, CLI, 테이블 트리, 백업·복구)
- 백업은 `wisync_server`를 포함한 **DB 전체**(`pg_dump`, `-n` 없이)와 역할 정보(`pg_dumpall --roles-only --no-role-passwords`), 콘텐츠 폴더를 함께 하고, 복구는 **새 DB**에 합니다. 스키마 이름을 바꾸지 않습니다(매뉴얼 11장, 2026-12-24 고침).
- 변경 기록: [changelog](docs/changelog.md) / 설계 근거: [design-draft](docs/design-draft.md) / 사원 파일 반입: [EMPLOYEE_DIRECTORY](docs/EMPLOYEE_DIRECTORY.md)
- 상태: 004는 커밋(`883c2ca`), 005·006은 커밋(`d3b4437`)되어 develop에 병합(PR #31)되었습니다. 007은 커밋(`1c715a3`)되어 develop에 병합(PR #37)되었습니다. 008·009는 커밋(`d62269f`)되어 develop에 병합(PR #57)되었습니다. 010(009의 임베딩 표 지우기)은 커밋(`c66f592`)되어 2026-12-28 develop에 병합(PR #61)되었고, QA에도 들어갔습니다(PR #67). 모든 팀원이 develop을 받아야 합니다(010이 없는 코드로는 010을 적용한 DB를 켤 수 없음, 매뉴얼 3.6절). 011(장면 주의사항 칸 `video_scenes.caution`, 2026-12-28)은 커밋(`21a1cae`)되어 develop에 병합(PR #74)되었습니다. 012(사원 번호·관리자 ID 동시 등록 막기, 2026-12-28)는 커밋(`0d352e7`)되고, 명단 담당 역할의 미가입 사원 지우기 권한(`grants/directory_004.sql`, 커밋 `00742ae`)과 함께 2026-12-29 develop에 병합(PR #78, `f0d9420`)되었습니다. 모든 팀원이 같은 날 develop을 받아야 합니다(012가 없는 코드로는 012를 적용한 DB를 켤 수 없음, 매뉴얼 3.8절). QA 브랜치에는 2026-12-29 develop 병합(`a2216d3`)으로 011·012와 권한 파일까지 들어가, `database/` 내용이 develop(`7ba1b0c`)과 같습니다(2026-12-29 `git fetch` 뒤 `git diff --stat origin/QA origin/develop -- database` 0줄로 확인. 그 전 QA `cbd3d2d`에는 011·012가 없었음). 013(매뉴얼 그림 목록 표 `manual_pictures`, 2026-12-31)은 DB 브랜치에 커밋·푸시한 뒤 PR #130으로 develop에 들어갔습니다. 같은 날 백엔드가 이 표를 쓰기 시작해(`30fb20b`, develop `6d94267`), 그 뒤의 백엔드는 013과 `grants/app.sql`의 권한이 없는 DB에서 켜지지 않습니다. 013을 적용한 DB는 013이 없는 코드로도 켤 수 없으므로 모든 팀원이 같은 날 develop을 받습니다(매뉴얼 3.9절).
- **PostgreSQL 16 이상이 필요하고, 시험은 19에서 했습니다**(16 이상인 이유: 앱 계정에 명단 담당 역할을 주는 `GRANT … WITH INHERIT FALSE, SET TRUE` 문법, 매뉴얼 2.1·2.2절).
- 테스트용 PostgreSQL에서만 확인했습니다. 시험 결과가 기록으로 남은 것은 PostgreSQL 19입니다(004 무렵 17.12에서도 했다고 적혀 있으나, 지금 이 PC에는 17 실행 파일이 없어 다시 확인하지 못함). 004는 기존 데이터를 지우므로 **운영 DB에 적용하기 전에 백업과 별도 승인**이 필요합니다.

> **백엔드와의 관계 (2026-12-28 origin/develop `9ccbbaa` 기준, 백엔드는 다른 팀원 담당)**
> - 백엔드(`back-end/`)는 PostgreSQL `wisync`를 씁니다. `WISYNC_MIGRATION_DATABASE_URL`이 있으면 켤 때마다 이 폴더의 `migrate`와 `grants/exchange.sql`·`app.sql`·`directory_004.sql`을 실행하고, wisync에 자리가 없는 값(원문 글, 예시 표시, 작업 삭제 표시, 새 자료로 바뀜, AI 검색용 단계 임베딩)만 자기 스키마 `wisync_server`(`back-end/tables.sql`)에 둡니다.
> - 007은 예전에 `wisync_server`에 두던 값의 자리를 wisync에 만든 것입니다. PR #41(2026-12-24)부터 백엔드가 그 자리에 직접 쓰고, 켤 때 예전 값을 한 번 옮깁니다. 대응표는 매뉴얼 9.3절에 있습니다.
> - 008은 영상 시청 기록과 시청 위치의 자리 `video_watches`를 만듭니다. PR #60(2026-12-28, `9ccbbaa`)부터 백엔드가 이 표를 쓰고(이어 보기 포함), 켤 때 예전 `wisync_server.video_views`의 값을 한 번 옮긴 뒤 지웁니다(매뉴얼 9.4절).
> - 009는 AI 검색용 단계 임베딩 `step_embeddings`를 wisync에 `real[]`로 만들었지만, AI 코드(`ai/ai/hybrid.py:55,73`)와 백엔드는 `wisync_server.step_embeddings`(PR #52)를 계속 써서 이 표는 늘 비어 있었습니다. owner 결정(2026-12-28 "임베딩 표만 지우게 고치기")으로 **010이 wisync의 이 표만 지웁니다.** `video_watches`는 그대로 둡니다. 백엔드·AI 코드는 바꿀 것이 없습니다(매뉴얼 9.5절).
> - 2026-12-28 DB 브랜치에 잠시 있던 옛 010(`d31f5b7`, `video_watches`도 지움)은 같은 날 새 커밋(`c66f592`)으로 고쳤습니다. 두 커밋이 함께 PR #61로 develop에 들어가서 옛 010 커밋은 develop의 커밋 기록에는 있지만, 병합 결과(`b2ddc38`)와 그 뒤의 develop에는 옛 010 파일이 없고 새 010만 있습니다. 옛 010을 적용한 DB의 복구는 매뉴얼 3.6절에 있습니다.
> - 013은 작업지침서 그림이 원문 PDF의 몇 쪽 어느 자리에 있는지 적는 `manual_pictures`를 만듭니다(그림 파일·경로는 저장하지 않음, 앱은 SELECT·INSERT만). 2026-12-31 백엔드(`30fb20b`, develop `6d94267`)가 outline 단계마다 그림 번호(`pictures`)를 적고 저장·승인 때 같은 매뉴얼의 그림인지 확인합니다. 이 백엔드는 013과 `grants/app.sql`의 권한이 없는 DB에서는 켜지지 않습니다(매뉴얼 3.9절). 2026-12-31 `04b2e9c`(develop `60bfc3f`)부터 관리자가 화면(`pictures.js`)에서 원문 그림을 골라 이 표에 줄을 넣고 잘라 보며, `77d225b`(develop `db46b51`)부터 영상을 만들 때 단계의 그림 자리를 AI 기능에 넘깁니다. AI가 PDF를 정리할 때 그림을 저절로 찾는 기능(`find_pictures`)은 아직 없고, AI의 영상 코드는 넘겨받은 그림 자리를 아직 쓰지 않습니다(다른 팀원 담당, 확인 필요, 매뉴얼 9.8절). DB 구조와 권한은 바뀌지 않았습니다.
> - SQLite(`migrations/sqlite/001`~`012`, `db/training.py`)는 이제 백엔드가 쓰지 않습니다. 고치거나 지우지 않고 보존만 합니다.
> - `db/directory/sync_training.py`(PostgreSQL → SQLite 계정 동기화)는 004 이후 실행할 수 없어(지운 `account_roles` 표, 저장소에 없는 `Back_end` 모듈) owner 결정(2026-12-28)으로 지웠습니다. 옛 내용은 git 기록(`git show 0d352e7:database/db/directory/sync_training.py`)에서 볼 수 있습니다.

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
│     └─ roster.py, exchange.py 사원 명단 CSV·기업별 파일 반입(미리보기 검사, 매뉴얼 4.3절)
├─ migrations/
│  ├─ postgresql/
│  │  ├─ 001_employee_directory.sql, 002_directory_exchange.sql, 003_key_names.sql
│  │  ├─ 004_accounts_and_contents.sql (사원 번호 계정, 콘텐츠 저장)
│  │  ├─ 005_manual_revision.sql (manuals.revision: 내용 확인 저장 번호)
│  │  ├─ 006_block_terminated_reactivation.sql (퇴사자 계정 재활성화 차단)
│  │  ├─ 007_backend_alignment.sql (승인 내용·검토 기록, 게시본 하나, 백엔드 wisync_server 값의 자리, 새 표 권한)
│  │  ├─ 008_video_watches.sql (영상 시청 기록·시청 위치 video_watches, 새 표 권한)
│  │  ├─ 009_step_embeddings.sql (AI 검색용 단계 임베딩 step_embeddings, real[], 새 표 권한)
│  │  ├─ 010_drop_step_embeddings.sql (009의 step_embeddings 지우기. 행이 있으면 멈춤, GRANT 없음)
│  │  ├─ 011_video_scene_caution.sql (장면 주의사항 video_scenes.caution text NOT NULL DEFAULT '', GRANT 없음: 표 단위 권한)
│  │  ├─ 012_login_id_lock.sql (사원 번호·관리자 ID 동시 등록 막기: 004 트리거 함수 두 개에 로그인 값 잠금, 표·권한 변경 없음, 이미 겹친 값이 있으면 멈춤)
│  │  ├─ 013_manual_pictures.sql (매뉴얼 그림 목록 manual_pictures: 쪽·자리 numeric(7,2)·이름, UQ 자리+이름, GRANT 없음: 권한은 grants/app.sql에 SELECT·INSERT만)
│  │  └─ grants/ app.sql, directory_004.sql, exchange.sql (004 이후) / directory.sql (004 이전 전용)
│  └─ sqlite/ 001~012 (현재 쓰지 않음, 보존)
├─ rollback/  postgresql_013_down.sql, postgresql_012_down.sql, postgresql_011_down.sql, postgresql_010_down.sql, postgresql_009_down.sql, postgresql_008_down.sql, postgresql_007_down.sql, postgresql_006_down.sql, postgresql_005_down.sql, postgresql_004_down.sql, postgresql_003_down.sql, sqlite_012_down.sql
├─ tests/check_postgres_004.py (003~007 시험), check_postgres_008.py (008 시험), check_postgres_009.py (009 시험), check_postgres_010.py (010 시험, 백엔드 시청 SQL 포함), check_postgres_011.py (011 시험, 앱 계정 직접 접속, 백엔드 사본 켜기), check_postgres_012.py (012 시험, 두 연결 동시 등록 재현·차단, 백엔드 사본 켜기), check_postgres_013.py (013 시험, 앱 계정 직접 접속, 막히는 값·중복·고치기 거절·ON CONFLICT, 백엔드 사본 켜기), check_postgres_remove_employee.py (운영자 역할의 미가입 사원 지우기 권한, 백엔드 사본 켜기), check_postgres_roster.py (사원 CSV 미리보기의 관리자 ID 겹침·이상한 번호 검사, 새 사원 번호 규칙이 웹 `back-end/members.py`와 같은지) — 테스트용 PostgreSQL 전용
├─ drafts/   pgvector 시절 단계 임베딩 초안·옮기기 SQL·옛 시험·패치(MSVC 설치 보류로 보류 중, 커밋 대상 아님)
└─ docs/ manual/README.md, changelog.md, design-draft.md, EMPLOYEE_DIRECTORY.md
~~~

## PostgreSQL 테이블 트리 (013 기준)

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
         ├─ manual_pictures        그림 하나 = 한 줄, 쪽·자리·이름 (013)
         └─ generations            매뉴얼당 게시본 하나 (007)
            └─ contents (video·game·quiz)
               ├─ content_videos
               │  ├─ video_scenes (011: caution 칼럼)
               │  └─ video_watches 참조: user_accounts(시청자) (008)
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

outline(JSON) 안의 그림 번호는 FK가 아니라서 `manual_pictures`와 선으로 잇지 않았습니다(매뉴얼 9.8절). 009의 `step_embeddings`(manuals 아래)는 010에서 지웠습니다. AI 검색용 임베딩은 백엔드의 `wisync_server.step_embeddings`에 있습니다.

## 작업 규칙

- 이미 적용·커밋한 마이그레이션은 고치지 않습니다. 다음 변경은 `014_*.sql`부터 쓰고 짝이 되는 `rollback/postgresql_014_down.sql`을 만듭니다(013은 2026-12-31 DB 브랜치에 커밋. 010은 develop에 들어가기 전이라 owner 승인으로 고쳤던 예외). 멈췄던 "사원 번호·관리자 ID 동시 등록 막기" 초안(옛 011)은 012로 다시 썼습니다(2026-12-28).
- 되돌리기는 높은 번호부터 합니다. 003~013 되돌리기는 더 높은 번호가 남아 있으면 멈춥니다. 013 되돌리기는 그림 줄이 하나라도 있으면 멈춥니다. 그림을 한 번이라도 넣었거나 단계·승인 내용에 그림 번호가 있으면 되돌리지 말고 013 적용 전 백업으로 복원합니다(다시 적용하면 번호가 1부터 다시 시작해 옛 번호가 다른 그림을 가리킴, 매뉴얼 3.2절, 2026-12-31 owner 결정). 012 되돌리기는 함수 본문만 011 상태로 되돌립니다(데이터 검사 없음). 011 되돌리기는 빈 글이 아닌 주의사항이 적힌 장면이 있으면 멈춥니다. 004 되돌리기는 다른 스키마(백엔드의 `wisync_server` 등)의 표가 wisync 표를 참조하면 아무것도 바꾸지 않고 멈춥니다. 007 되돌리기는 승인본·검토 기록에, 008 되돌리기는 시청 기록에, 009 되돌리기는 임베딩에 행이 있으면 멈춥니다. 백엔드가 시청 기록을 쓰므로 008 아래로는 보통 백업 복구로 내려갑니다(백업 뒤 변경은 사라짐, 매뉴얼 3.2절·11장). 010 되돌리기는 빈 `step_embeddings`를 다시 만듭니다.
- `grants/directory.sql`은 004 이전 DB 또는 004를 되돌린 뒤에만 씁니다. 004 이후에 실행하면 지운 표와 칼럼을 가리켜 실패합니다. 004 이후 권한은 `grants/exchange.sql`, `grants/app.sql`, `grants/directory_004.sql`입니다. 007의 새 테이블 권한은 007 안에서 줍니다(백엔드가 실행하는 권한 파일 목록이 정해져 있어서). 007·008·009의 새 테이블 권한은 마이그레이션 안(역할이 있을 때만)과 `grants/app.sql`(표가 있을 때만) 두 곳에서 같은 범위로 줍니다. 010부터는 새 표 권한을 `grants/app.sql`에만 둡니다. 011의 새 칼럼은 `video_scenes` 표 단위 권한으로 쓰므로 권한 파일을 바꾸지 않았습니다. 013의 `manual_pictures`는 `grants/app.sql`에서 앱 역할에 SELECT·INSERT·시퀀스 USAGE만 주고, 다시 실행할 때 UPDATE·DELETE·TRUNCATE를 회수합니다. 2026-12-31부터 `grants/app.sql`은 앱 역할에 적용 기록 `schema_migrations`의 `name` 칼럼 SELECT 하나만 줍니다(`sha256`·`applied_at` 읽기, 넣기·고치기·지우기 없음. 다시 실행하면 이 표의 다른 앱 권한은 회수). 백엔드(develop `d99bd7a`부터)가 운영 방식에서도 켤 때 적용한 번호를 코드와 견주는 데 씁니다(매뉴얼 3.1의 4번, 3.7절 7번). 앱 역할을 나중에 만들면 `grants/app.sql`을 다시 실행합니다. 2026-12-28부터 `grants/directory_004.sql`은 운영자 역할에 `DELETE ON wisync.employees`(미가입 사원 지우기, 매뉴얼 4.2절)를 줍니다. 가입한 사원·반입한 사원은 FK가 막습니다.
- 백엔드는 소유자 주소가 있으면 켤 때 새 마이그레이션을 자동 적용합니다. develop `d99bd7a`부터 내장 서버는 적용하기 전에 스스로 백업하고, 백업하지 못하면 적용하지 않고 멈춥니다(계정이 없는 처음 설치와 회사 PostgreSQL은 백업하지 않음, 매뉴얼 3.9절·11.3절). develop `3d318ab`부터는 `back-end/tables.sql`이 바뀌었을 때와 그 해시 기록(자료 폴더의 `tables-applied.txt`)이 없을 때도 먼저 백업합니다. 되살린 뒤에는 이 기록이 DB와 어긋날 수 있습니다(매뉴얼 11.3절 가). 공유·운영 DB는 쓰기 중지 → 백업(두 스키마, 역할, 콘텐츠 파일) → 한 버전의 코드로 migrate → 권한 파일 → `tables.sql` → 기동 검사 → 모든 앱 서버의 코드 확인 순서로 반영합니다(매뉴얼 3.7절). `d99bd7a`부터 서버는 코드가 모르는 번호나 적용하지 않은 번호가 있거나, 앱 계정이 직원 관리 역할을 `SET`으로 쓸 수 없으면 켜지지 않습니다. `3d318ab`부터 `check_db.py after`는 앱 역할에 든 로그인(슈퍼유저 제외)을 모두 보아, 직원 관리 권한이 없는 로그인이 하나라도 있으면 그 이름을 알리고 멈춥니다(매뉴얼 9.6절). 번호 견주기는 2026-12-31 이후 `grants/app.sql`을 실행한 DB에서만 작동합니다(안 하면 경고만 하고 켜짐, 매뉴얼 12장).
- `.gitattributes`가 `migrations/postgresql/*.sql`의 줄바꿈 변환을 끕니다. 적용한 파일의 바이트가 바뀌면 `migrate`가 멈춥니다.
- 접속 정보와 비밀번호는 환경 변수로만 넘기고 파일에 적지 않습니다. 예시는 가짜 값으로 씁니다.

## 이전 기록

SQLite 007~012, PostgreSQL 003, 교육 계정 동기화(`sync_training`, 2026-12-28 파일 삭제)의 적용·복구 절차는 004 이전 내용입니다. 필요하면 git 기록(`git show 883c2ca:database/README.md`)에서 볼 수 있습니다.
