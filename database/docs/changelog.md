# 변경 기록 (database/)

## 2026-12-24 — PR #41 백엔드 확인(007 자리 사용), 문서를 현재 상태로

상태: 커밋(문서만, DB 브랜치). owner 요청: develop이 PR #41(`63b60a5`)로 DB 브랜치에 병합돼 확인 후 반영. 마이그레이션·권한 파일은 바꾸지 않았습니다(008 없음). 테스트용 PostgreSQL 19(임시 서버)에서만 확인했습니다.

### 확인한 사실 (다른 팀원 담당, 확인 필요)

- 백엔드(`854a71f`)가 007의 자리(`approved_outlines`, `review_logs`, `generations.manual_revision`, `video_scenes.start_seconds`·`end_seconds`, `content_results.details`)에 직접 씁니다. 값은 007 제약과 맞습니다(검토 동작 여섯 낱말, revision 1 이상, step 1 이상 또는 비움, details 목록, 새 게시본을 먼저 게시하고 같은 트랜잭션에서 예전 것을 내림).
- `back-end/tables.sql`은 켤 때 예전 `wisync_server` 표·칼럼의 값을 한 번 wisync로 복사하고 예전 것을 지웁니다(한 묶음, 멱등). wisync에 객체를 만들지 않습니다. 남는 `wisync_server` 표: `manual_work`(+`deleted_at`, `deleted_by`), `generation_work`(`replaced`), 새 `video_views`.
- 백엔드는 `approved_outlines`·`review_logs`에 UPDATE·DELETE를 하지 않으므로 007의 SELECT·INSERT 권한으로 충분합니다.
- 작업 삭제는 매뉴얼 행을 지우지 않고 `wisync_server.manual_work.deleted_at`·`deleted_by`만 적습니다(학습 기록과 자료는 남음). 로그인 5회 실패 막기는 메모리에만 둡니다.
- 임시 DB 실행: 001~007·권한 파일 적용, 예전 모양 값 넣고 새 `prepare()` 두 번, 앱 역할(`wisync_app`)로 가입·업로드·내용 확인 저장·승인·생성·게시 두 번·영상 시청·퀴즈 결과·작업 삭제·서버 상태 48/48 통과. 장면 끝이 시작보다 앞서면 007 CHECK로 생성이 실패로 끝남(값 안 들어감). 예전 값이 007 제약에 맞지 않으면 `prepare()`가 멈추고 아무것도 옮기지 않음. `database/tests/check_postgres_004.py` 102/102 통과.

### 변경

- `docs/manual/README.md`: 1장 백엔드 현황, 5장 삭제 동작(백엔드는 행을 지우지 않음), 6장 대응표(007 자리 직접 사용, 작업 삭제·영상 시청 행 추가, 메모리에만 두는 값), 9장 시청 기록, 9.2 백엔드가 wisync 표에 씀, 9.3 "옮기기 전까지 새 자리는 비어 있음"을 "옮기기 끝남"과 남은 `wisync_server` 표로 고침, 12장 `tables.sql` CHECK 위반 행.
- `README.md`, `docs/design-draft.md`: 백엔드 관계와 확인한 점을 PR #41 기준으로.
- 이전 두 기록의 "상태: 미커밋"을 커밋 번호로 정정.

### 결정 (2026-12-24 owner, 추천안대로)

- 작업 삭제 표시(`deleted_at`, `deleted_by`)는 `wisync_server.manual_work`에 그대로 둔다. wisync로 옮기지 않는다(매뉴얼 9.3).
- 영상 시청 기록(`video_views`)은 퀴즈 조건 확인용으로 `wisync_server`에 두는 것을 인정한다. 설계 0장 4번을 "퀴즈 조건용 시청 기록은 백엔드 스키마(wisync_server)에 둠"으로 고침(매뉴얼 9.3).

## 2026-12-24 — PostgreSQL 007 백엔드 자리 맞춤, 되돌리기 순서 검사

상태: 커밋 `1c715a3`(DB 브랜치). owner 요청: develop → DB 병합(PR #34, #36) 뒤 팀원 작업에 맞춰 DB 정리, 직전 테이블 점검 추천안 승인("진행해줘"). PR #36(`310c6a9`)에서 백엔드가 PostgreSQL로 바뀌어 같은 날 007을 다시 맞췄습니다. 테스트용 PostgreSQL 19(임시 서버)에서만 확인했고 운영 DB에는 적용하지 않았습니다.

### 추가

- `migrations/postgresql/007_backend_alignment.sql`: 데이터를 지우거나 옮기지 않음. 지금 백엔드 SQL은 그대로 동작
  - 사전 검사: 한 매뉴얼에 게시본(`published_at`)이 둘 이상이면 아무것도 바꾸지 않고 멈춤(P0001, 매뉴얼 3.5절).
  - 칼럼: `generations.manual_revision`(NN, 0 이상, 기본 0), `video_scenes.start_seconds`·`end_seconds`(둘 다 비거나 둘 다, 0 ≤ 시작 ≤ 끝), `content_results.details`(jsonb 배열, 기본 `[]`).
  - 제약: `generations_one_published`(매뉴얼당 게시본 하나, EXCLUDE, 커밋 때 검사). `replaced` 상태는 두지 않음.
  - 테이블: `approved_outlines`(PK manual_id+revision, FK manuals CASCADE), `review_logs`(FK manuals CASCADE, actor_account_id → user_accounts RESTRICT, action은 백엔드 낱말 여섯 개 CHECK). 백엔드 `wisync_server`의 같은 이름 표와 칼럼이 같음.
  - 제약 이름: `generations_check`·`generations_check1` → `generations_finished_check`·`generations_published_check`, `exchange_receipt_import_id_fkey`·`_key` → `exchange_receipt_import_batch_id_fkey`·`_key`.
  - 권한: 역할 `wisync_app_runtime`이 있으면 새 테이블 SELECT·INSERT와 시퀀스 USAGE(백엔드가 실행하는 grants 파일 목록이 고정이라 007 안에 둠).
- `rollback/postgresql_007_down.sql`: 007을 되돌림. 승인 내용·검토 기록에 행이 있으면 멈춤. 새 칼럼 값은 사라짐.

### 변경

- `rollback/postgresql_006_down.sql`: 006 다음 마이그레이션이 남아 있으면 멈추는 검사와 머리말 한 줄.
- `rollback/postgresql_004_down.sql`, `postgresql_005_down.sql`: 오류 문구와 머리말의 되돌리기 순서를 `(007 → 006 → 005 → 004)`로(동작은 같음).
- `tests/check_postgres_004.py`: 004~007 시험(71 → 102개). 007 사전 검사, 006 칼럼의 모든 행이 007 적용·되돌리기 뒤 그대로인지, 007이 남아 있을 때 004·005·006 되돌리기 차단, 기록이 있으면 007 되돌리기 차단, 새 칼럼·테이블 제약, 지금 백엔드처럼 `manual_revision` 없이 생성·새 게시본 먼저 게시, 앱 역할 권한.
- `docs/manual/README.md`: 007 기준. 1장 백엔드 현황, 2.1 PostgreSQL 16 이상 필요, 2.2 `GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE`(백엔드 요구)와 내장 서버, 2.3 백엔드의 `WISYNC_MIGRATION_DATABASE_URL`과 켤 때 자동 적용, 3.1~3.5, 5장 트리·칼럼, 6장 새 화면(사원 번호 가입, 관리자 ID 첫 관리자·추가·넘기기, 직원 관리, 서버 상태)과 상태·역할 대응, 7.2 화면과 일치, 9.2 승인 내용·검토 기록, 9.3 `wisync_server` ↔ wisync 대응, 12장 오류(23P01, 004 되돌리기 의존성).
- `README.md`, `docs/design-draft.md`: 백엔드가 PostgreSQL을 쓰고 SQLite는 쓰지 않는다는 현황, 007 반영, 커밋 상태 정정.

### 결정 (2026-12-24 owner, 추천안대로)

- 운영 DB에서는 앱 서버 환경에 `WISYNC_MIGRATION_DATABASE_URL`을 비워 자동 migrate를 끄고, 백업·승인 뒤 CLI로만 적용한다. 개발·시험 DB는 자동 적용 가능(매뉴얼 2.3, 3.1).
- `wisync_server` 값을 wisync로 옮기는 일은 백엔드 담당에게 요청한다. 옮기기 전까지 007의 새 자리는 비어 있다(매뉴얼 9.3).
- 퇴사 취소는 재직 상태만 되돌리고 계정은 정지 그대로 둔다. 다시 쓰게 하려면 관리자가 정지 해제(`enable`)한다(매뉴얼 4.1, 보류 표시 삭제).

### 확인한 사실 (다른 팀원 담당, 확인 필요)

- 백엔드(`back-end/store.py`)는 `WISYNC_MIGRATION_DATABASE_URL`이 있으면 켤 때마다 `migrate`, `grants/exchange.sql`·`app.sql`·`directory_004.sql`, `back-end/tables.sql`을 실행합니다. 004 이전 DB면 멈춥니다.
- 백엔드는 `wisync_server` 스키마에 `manual_work`, `approved_outlines`, `review_logs`, `generation_work`, `result_details`를 둡니다. 007과 이름이 겹치는 표는 스키마가 달라 충돌하지 않습니다(임시 DB에서 확인).
- `wisync_server` 표가 wisync 표를 참조하므로 004 되돌리기는 의존성 오류로 멈춥니다(아무것도 바뀌지 않음).
- 사원 번호 가입, 관리자 ID(첫 관리자는 한 번용 주소, 추가는 스키마 소유자 접속), 관리자 넘기기(넘기는 관리자 계정 정지)는 승인된 설계와 맞습니다. 사원 계정을 관리자로 바꾸는 코드는 없습니다.
- 001~006 마이그레이션, 기존 grants 4개, SQLite 001~012, `db/training.py`는 바꾸지 않았습니다(`git diff`로 확인).

## 2026-12-23 — PostgreSQL 005 매뉴얼 revision, 006 퇴사자 계정 재활성화 차단, database/ 정리

상태: 커밋 `d3b4437`(DB 브랜치). owner 승인: 묶음 A, 묶음 B(I2), 팀원 요청(manuals.revision). owner 결정으로 처음 005로 만든 퇴사자 차단을 006으로, revision을 005로 번호를 바꿨습니다. 테스트용 PostgreSQL 19(임시 서버)에서만 확인했고 운영 DB에는 적용하지 않았습니다.

### 추가

- `migrations/postgresql/005_manual_revision.sql` (팀원 요청)
  - `manuals.revision integer NOT NULL DEFAULT 0`, CHECK `manuals_revision_check (revision >= 0)`.
  - 내용 확인(outline)을 저장할 때마다 서버가 1씩 올리는 번호입니다. 화면이 옛 내용으로 덮어쓰지 않게 합니다. 트리거는 없습니다.
  - 칼럼 하나만 더하므로 기존 행과 권한은 그대로이고 기존 행은 0에서 시작합니다. 앱 역할은 이미 `manuals` 표 전체 권한이 있어 grants를 바꾸지 않았습니다.
- `rollback/postgresql_005_down.sql`: `revision` 칼럼과 005 기록만 지웁니다. 005가 적용되지 않았거나 006이 남아 있으면 멈춥니다(순서 006 → 005 → 004). 지운 `revision` 값은 돌아오지 않습니다.
- `migrations/postgresql/006_block_terminated_reactivation.sql`
  - 사전 검사: "퇴사자인데 active"인 계정이 있으면 데이터를 바꾸지 않고 오류(P0001)로 멈춥니다. 운영자가 `disable`로 먼저 정지합니다(매뉴얼 3.4절).
  - 트리거 `user_accounts_active_guard`(함수 같은 이름): 퇴사한 사원의 계정을 `active`로 바꾸면 거부합니다(23514). `disabled`로 바꾸기와 관리자 ID 계정은 허용합니다.
  - 새 테이블·칼럼이 없어 grants 파일은 바꾸지 않았습니다.
- `rollback/postgresql_006_down.sql`: 트리거·함수와 006 기록만 지웁니다(무손실).
- `.gitignore`: `__pycache__/`, `*.pyc`

### 변경

- `rollback/postgresql_004_down.sql`: 004 다음 마이그레이션(005·006)이 남아 있으면 멈추는 검사 한 개를 더했습니다(그 밖의 줄은 그대로).
- `db/directory/cli.py`: DB 오류 때 트리거·제약이 정한 안내 문구(P0001, 23505, 23514)를 한 줄 더 표시합니다. 행 값이 담긴 상세는 표시하지 않습니다.
- `db/directory/accounts.py`: `set_account_status` 설명에 006 차단을 적었습니다.
- `db/directory/postgres.py`: 쓰지 않는 `GRANTS` 변수를 지웠습니다.
- `db/directory/roster.py`: 빈 `OPTIONAL` 집합을 지웠습니다(동작 같음).
- `tests/check_postgres_004.py`: 004~006 시험으로 넓혔습니다(48 → 71개). 005 적용 전후 기존 매뉴얼 행 비교, `revision` 0 시작·음수·NULL 차단·저장 번호 올리기(앱 역할 포함), 006 사전 검사, 되돌리기 순서 006 → 005 → 004와 각 구조 비교, 재적용, 퇴사자 enable 차단, 재직자·관리자 ID enable 허용, 앱·운영자 역할 차단.
- `README.md`: 004~006 기준으로 다시 썼습니다(파일 구조, 테이블 트리, 작업 규칙, `grants/directory.sql`은 004 이전 전용이라는 안내). 옛 SQLite·동기화 절차는 git 기록으로 안내합니다.
- `docs/EMPLOYEE_DIRECTORY.md`: 004 이후와 맞지 않는 내용(계정 발급, `LOGIN_ID` 열, 없는 `Back_end`·`tests/unit` 경로, 교육 계정 동기화)을 지웠습니다.
- `docs/manual/README.md`: 005(3.1, 3.2, 5.1, 6장, 9.1절), 006(3.1, 3.2, 3.4, 4장, 5.1, 12장), 적용 결과 6줄, 되돌리기 순서 006 → 005 → 004, SQLite 현황(1장), `DATABASE_URL`을 운영자·앱 서버로 나눔(2.3), 시험 서버를 저장소 밖에 만들고 끝나면 끄고 지우는 절차(3.3).
- `docs/design-draft.md`: 7장 질문을 "결정됨"으로 표시하고, 0장에 SQLite 현황, 005, 006을 적었습니다.
- 004 항목의 상태를 "커밋됨(883c2ca), develop 병합(PR #24)"으로 고쳤습니다.
- 처음에 `grants/directory.sql`에 넣었던 머리말 주석은 되돌렸습니다(883c2ca와 같음). 같은 안내는 README에만 둡니다.

### 삭제

- 추적되지 않던 `db/directory/__pycache__/`, `tests/__pycache__/` (실행 부산물). DB 데이터는 지우지 않았습니다.

### 확인한 사실 (다른 팀원 담당, 확인 필요)

- develop의 백엔드(`back-end/store.py`)가 현재 SQLite(`db/training.py`, `training.sqlite`)를 사용합니다. 이메일 가입·이메일 인증·관리자 승인 방식이라 004 구조(사원 번호, `member`·`server_admin`, `active`·`disabled`)와 다릅니다. 그래서 SQLite 파일과 `training.py`는 고치거나 지우지 않았습니다.
- 백엔드·화면의 `revision`(origin/develop `9abae2c` 기준): `back-end/reviews.py`는 저장 요청의 `revision`(정수)이 DB 값과 같을 때만 `revision = revision + 1`로 저장하고, 다르면 409를 돌려줍니다. 화면(`review.js`, `edit.js`, `prototype-api.js`)은 받은 `revision`을 그대로 돌려보냅니다. SQLite의 `manuals.revision`도 `INTEGER NOT NULL DEFAULT 0`이라 005의 형식·0 시작과 맞습니다.
- `db/directory/sync_training.py`는 004 이후 실행할 수 없습니다. 정리 여부는 정하지 않았습니다(그대로 둠).

### 남은 문제 (이번 범위 밖)

- I1: 백엔드·화면(이메일·승인, SQLite)과 004(사원 번호, PostgreSQL) 중 어느 쪽을 기준으로 할지 owner 결정과 백엔드 담당 협의가 필요합니다.
- 백엔드는 `revision`을 매뉴얼뿐 아니라 생성 결과(`courses.revision`), 승인본(`approved_snapshots`, PK `manual_id`·`revision`), 검수 기록(`review_log.revision`)에도 씁니다. "만든 뒤에 내용을 고쳤어요" 판단에 `courses.revision`이 필요합니다. PostgreSQL에는 이에 해당하는 칸(`generations`의 원본 revision 등)이 없습니다. 백엔드를 PostgreSQL로 옮길 때 006 다음 번호로 설계해야 합니다(확인 필요).
- I6: `account_admin_logs.actor_account_id`가 서버 관리자인지 DB가 확인하지 않습니다. CLI 작업은 처리 기록이 남지 않습니다.
- I7: 비밀번호 최대 길이가 CLI(128자)와 백엔드(180자)에서 다릅니다.
- I8: 관리자 ID·사원 번호 겹침 검사 트리거에 잠금이 없어, 동시에 등록하면 둘 다 통과할 수 있습니다(관리자 ID는 1개 계획이라 가능성 낮음).
- 006은 계정을 `active`로 바꾸는 것만 막습니다. 사원의 재직 상태를 SQL로 직접 `terminated`로 바꾸면 계정은 `active`로 남습니다. 퇴사 처리는 계정도 함께 정지하는 CLI `terminate`로만 하세요.

### 검증 (테스트용 PostgreSQL 19 임시 서버, 127.0.0.1, 저장소 밖 임시 폴더, 끝난 뒤 끄고 지움)

- `python -m database.tests.check_postgres_004`: **71개 모두 통과**(`모두 통과: 71개`).
- 005 적용 전후 가짜 매뉴얼 행(004 상태에서 넣음): `revision`을 뺀 모든 칸이 같고, 적용 뒤 `revision`은 `[{'revision': 0}]`.
- 005 되돌리기 = 004 구조: 시험의 `catalog()`(칼럼·제약·인덱스·트리거·함수) 비교가 같음. 따로 `pg_dump -s -n wisync`로 "004까지 적용한 DB"와 "005 적용 후 되돌린 DB"를 비교해 무작위 `\restrict` 줄 말고는 차이가 없음을 확인.
- `psql -f` 순서 확인: 006이 남은 상태에서 004·005 되돌리기는 멈춤 → 006 → 005 → 004 순서로 모두 `COMMIT` → `cli migrate` 재적용 시 001~006 6줄, 오류 없음.
- `git diff 883c2ca --exit-code`: 001~004, `grants/`, SQLite 파일, `db/training.py` 변경 없음.
- 미검증: 운영 DB 적용, 매뉴얼 11장의 `pg_dump`·`pg_restore`·`robocopy` 전체 복구 절차.

### 검토와 반영

이전 작업(006을 005로 만들었을 때):
1. **1회차**: `accounts.set_account_status` 설명, `cli.py`의 23505 표시, 매뉴얼 5장 트리의 `exchange_receipt` 참조, "퇴사 처리는 `terminate`로만" 안내를 고쳤습니다. 61개 통과.
2. **2회차**: 새 문제 없음. 61개 통과.

이번 작업(005 revision, 006으로 번호 변경):
1. **1회차**
   - 검토 범위: 팀원 요청의 형식과 백엔드·화면 사용 방식, 번호 변경 뒤 남은 005 표현, 001~004·grants 무변경, 줄바꿈, 되돌리기 순서
   - 고친 것: `postgresql_005_down.sql`에 "005 미적용이면 멈춤"과 "006이 남아 있으면 멈춤" 검사를 넣었습니다(요청 원문에는 없음). 시험에 `revision` 음수·NULL 차단, 저장 번호 올리기(앱 역할 포함), 006이 남았을 때 005 되돌리기 차단을 더했습니다. 매뉴얼 9.1절의 충돌 안내 문구를 실제 백엔드(409 응답)에 맞게 고쳤습니다.
   - 시험 결과: 71개 통과
2. **2회차**: 다시 시험(71개 통과)하고 무변경 확인을 반복했습니다. 새 문제가 없어 반복을 끝냈습니다.

## 2026-12-23 — PostgreSQL 004: 사원 번호 가입 계정과 콘텐츠 저장

상태: 커밋됨(`883c2ca`), develop에 병합됨(PR #24). 테스트용 PostgreSQL 17.12와 19에서만 확인했습니다. **운영 DB에 적용하기 전에 데이터 백업과 별도 승인이 필요합니다.**

### 추가

- `migrations/postgresql/004_accounts_and_contents.sql`
  - 계정: 사원 번호로 로그인하고, 서버 관리자는 사원 번호 없는 관리자 ID(`admin_login_id`)를 씁니다. 역할은 `member`와 `server_admin` 두 개입니다.
  - 가입 차단: 트리거 `user_accounts_guard`가 미등록 번호와 퇴사자를 막습니다. 이미 가입한 번호는 UQ가 막습니다.
  - 관리자 ID와 사원 번호가 겹치지 않게 트리거 두 개를 두었습니다.
  - 새 테이블: `account_admin_logs`, `manuals`, `generations`, `contents`, `content_videos`, `video_scenes`, `content_games`, `quiz_questions`, `quiz_choices`, `content_results`, 함수 `is_relative_path`
- `rollback/postgresql_004_down.sql`: 구조를 003으로 되돌립니다. 무손실이 아닙니다.
- `migrations/postgresql/grants/app.sql`: 앱 역할 `wisync_app_runtime`에 가입은 `INSERT (employee_id, password_hash)`만 허용합니다.
- `migrations/postgresql/grants/directory_004.sql`: 004 이후의 운영자 권한입니다. 이전 `user_accounts` 전체 쓰기 권한과 `wisync_auth_runtime` 권한을 회수합니다.
- `tests/check_postgres_004.py`: 적용, 되돌리기, 재적용, 가입·차단, 앞자리 0, 세 종류 콘텐츠, 권한을 시험합니다(48개).
- `docs/manual/README.md`: 사용 매뉴얼입니다.
- `.gitattributes`: PostgreSQL 마이그레이션 SQL의 줄바꿈 변환을 끕니다(체크섬 고정).

### 변경

- `db/directory/accounts.py`
  - 활성화 코드, 별도 아이디, 다중 역할, 세션 함수를 없앴습니다.
  - 관리자 ID 생성, 비밀번호 초기화, 이용 정지·해제, 퇴사 처리만 남겼습니다.
- `db/directory/cli.py`
  - 없앤 명령: `issue`, `issue-admin`, `activate`, `grant`
  - 추가한 명령: `create-admin`, `reset-password`, `enable`
  - `disable`은 사원 번호나 관리자 ID를 받습니다.
- `db/directory/roster.py`, `exchange.py`
  - `login_id`·`LOGIN_ID`·`로그인ID` 열을 받지 않습니다.
  - 반입할 때 `user_accounts`를 잠그지 않습니다.
- `README.md`
  - 담당 브랜치를 `DB`로 고쳤습니다.
  - 004 안내를 추가했습니다.
- `docs/design-draft.md`: 승인된 결정을 반영했습니다.

### 삭제 (004 적용 시 DB에서)

- 테이블: `account_activation_tokens`, `account_roles`
- 칼럼: `user_accounts.login_id`
- 행: 활성화 대기 계정, 역할 `admin`·`educator`·`learner`
- 기존 계정은 모두 `member`가 됩니다.

### 그대로 둔 것

- SQLite `migrations/sqlite/001`~`012`, `db/training.py`: 보존만 합니다(PostgreSQL로 옮김, 이관 스크립트는 아직 없음). → 2026-12-23 이후 확인: 현재 백엔드가 사용 중(위 005·006 항목 참고).
- `db/directory/sync_training.py`: 004 이후 사용하지 않습니다. 삭제된 `account_roles`를 읽으므로 실행하면 실패합니다.
- `grants/directory.sql`: 004 이전 DB 전용입니다.

### 검토 기록

검토 회차와 결과는 아래 "검토와 반영" 절에 적습니다.

### 검토와 반영

1. **1회차**
   - 검토 범위: 설계 원칙, 회원가입·콘텐츠 규칙, SQL, 프론트엔드 호환, 문서와 SQL의 일치, 비밀 정보 포함 여부
   - 고친 것:
     - `grants/directory_004.sql`: `wisync_auth_runtime` 권한 회수를 역할이 있을 때만 하도록 바꿨습니다(새 설치에서 실패하던 문제).
     - 시험: 앱 역할로 콘텐츠 저장, 처리 기록, 작업 삭제(CASCADE)를 확인하는 항목을 추가했습니다(47 → 48개).
     - 매뉴얼 7.2: 미등록 번호를 막는 곳(CHECK와 트리거)을 정확히 적었습니다. 2.2의 불필요한 역할 생성을 지웠습니다.
     - `EMPLOYEE_DIRECTORY.md`: 004 이후 달라진 점 안내를 추가했습니다.
   - 시험 결과: 48개 통과
2. **2회차**
   - 검토 결과: 다시 검토해 SQL 오류, 문서 불일치, 비밀 정보(실제 번호·이름·이메일·비밀번호)를 찾지 못했습니다. 남은 항목은 확인 필요로 표시했습니다.
   - 아래 미검증 항목은 남아 있습니다.
   - 반복을 끝냈습니다.

### 미검증

- 매뉴얼 11장의 `pg_dump`·`pg_restore`·`robocopy`, 3.1장의 `psql` 명령: 시험 환경에 해당 도구가 없어 실행하지 못했습니다. 권한 SQL은 시험 스크립트가 같은 파일을 실행해 확인했습니다.
- `create-admin`, `reset-password`의 대화형 입력(getpass): 함수는 시험했고 CLI 입력 과정은 실행하지 못했습니다.
- 운영 DB 적용: 하지 않았습니다.
