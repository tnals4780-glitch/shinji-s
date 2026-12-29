# 새 PostgreSQL 테이블 트리 설계안 (승인됨)

- 작성일: 2026-12-23 / 브랜치: `DB` (origin/DB `5207f47` 기준)
- 상태: **2026-12-23 owner 승인("추천안대로 진행")**. `migrations/postgresql/004_accounts_and_contents.sql`로 구현했습니다. 테스트용 PostgreSQL에서만 검증했습니다.
- 승인 후 달라진 점은 아래 "0. 승인된 결정"이 우선합니다. 그 아래 1~7장은 승인 전 초안 기록입니다.
- 읽은 자료: `database/` 전체, `front-end/` (현재 DB 브랜치와 `origin/front-end`의 front-end/ 내용이 같음을 `git diff`로 확인)
- 표기: **PK** 기본 키, **FK** 외래 키, **UQ** 고유, **NN** NOT NULL. 트리에서 `참조`는 주된 부모가 아닌 FK입니다.
- 이 문서의 SQL 조각은 설계 설명용이며 승인 후 `migrations/postgresql/004_*.sql`부터 새 번호로 작성합니다. 이미 커밋된 001~003은 고치지 않습니다.

## 0. 승인된 결정 (2026-12-23)

| 번호 | 질문 | 결정 |
| --- | --- | --- |
| 1 | 관리자 ID | 안 A: `user_accounts.admin_login_id`, 사원 번호 없이. 역할은 `member`·`server_admin` 두 개. `server_admin` ⇔ 관리자 ID(사원 계정은 항상 member, CHECK). 관리자 ID와 사원 번호가 겹치지 않게 트리거 두 개 |
| 2 | 한 번 생성에 여러 종류 | 예. generations → contents(종류별 하나) |
| 3 | 생성 상태 | `waiting/generating/ready/failed` + `finished_at` + `published_at` |
| 4 | 이용 결과 | `content_results`(퀴즈·게임 점수)만 저장. 시청 기록·응답 상세 없음 → **2026-12-24 변경**: 문항별 결과 `details` 추가(007). 퀴즈 조건용 시청 기록은 백엔드 스키마(`wisync_server.video_views`)에 둠(owner 결정) → **2026-12-24 다시 변경(13번)**: 시청 기록·시청 위치는 wisync의 `video_watches`(008). 2026-12-28 PR #60(`9ccbbaa`)부터 백엔드가 씀 |
| 5 | 관리자 처리 기록 | `account_admin_logs` 생성 |
| 6 | 내용 확인 데이터 | `manuals.outline` jsonb 한 칸. `video_scenes` 생성, 게임 카드는 장면 제목 사용. review_log(검수기록.csv)는 만들지 않음(**확인 필요**, 백엔드와 협의) → **2026-12-24 변경**: `review_logs`, `approved_outlines` 추가(007) |
| 7 | 파일 기준 폴더 | 환경 변수 `WISYNC_CONTENT_DIR` |
| 8 | 약관 동의·업로드 권한 확인 | 저장하지 않음 |
| 9 | 기존 SQLite | PostgreSQL로 옮기고 SQLite 파일은 보존만(지우거나 고치지 않음). 이관 스크립트는 아직 없음. 2026-12-24 PR #36부터 백엔드도 PostgreSQL을 씀 |
| 10 | 운영 DB | 확인되지 않음 → 테스트용 PostgreSQL에만 적용. 004의 삭제 SQL은 그대로 두고 문서에 "운영 DB 적용 전 백업과 별도 승인 필요" 표시 |
| 11 | 사원 번호 형식 | **확인 필요**. TEXT + UNIQUE + 앞자리 0 보존만 적용(자릿수 CHECK 없음) |
| 12 | 퇴사자 계정 | 운영자 CLI `terminate`가 이용 정지(트리거 자동 처리 없음). 퇴사자의 새 가입은 트리거로 차단 |
| 13 | 시청 기록·시청 위치 저장 (2026-12-24 owner 요청 "기록과 시청 위치를 저장할 자리가 필요") | 008 `video_watches`: 주된 부모 `content_videos`(CASCADE), 참조 `user_accounts`(RESTRICT), PK (account_id, content_id) = 사람·영상마다 한 줄. 칼럼 `opened_at`, `position_seconds`(이어 볼 위치), `seen_seconds`(본 곳의 끝), `watched_at`. 앱 역할 SELECT·INSERT·UPDATE(위치·끝까지 본 때), DELETE 없음, 008 안과 `grants/app.sql` 두 곳. 값 옮기기와 전환은 백엔드가 함 → 2026-12-28 PR #60(`9ccbbaa`)에서 끝남(이어 보기 포함, 매뉴얼 9.4). 17번 결정에서도 지우지 않고 유지. 볼 때마다 쌓는 기록과 마지막 시청 시각은 화면에 없어 두지 않음(확인 필요) |
| 14 | MSVC 설치 (2026-12-24 owner "MSVC 설치를 잠시 보류") | 보류. 그래서 pgvector 빌드도 보류. pgvector 단계 임베딩 초안은 `drafts/`에 그대로 두고 내용을 고치지 않음(나중에 009로). 백업 절차에는 "pgvector를 쓰면 확장도 챙김"을 보류 중으로 한 줄만 둠 |
| 15 | 백업·복구 (2026-12-24 owner "백업 명령에 빠진 것이 있음") | `wisync`만 뜨던 백업을 DB 전체(`wisync_server`, `schema_migrations` 포함) + 역할 정보(비밀번호 없이) + 콘텐츠 폴더로 바꿈. 복구는 새 DB에 하고 스키마 이름을 바꾸지 않음(매뉴얼 11장) |
| 16 | AI 단계 임베딩 저장 (2026-12-24 owner "real[]로 다시 짜기") | pgvector 대신 기본 자료형 `real[]`. 009 `step_embeddings`: 주된 부모 `manuals`(CASCADE), PK (manual_id, step_no), `text_hash`(소문자 16진수 64자), `model_digest`(16진수 64자, `sha256:` 붙어도 받음. Ollama는 소문자 16진수 64자를 줌, 2026-12-28 확인), `embedding real[]`(1차원, 1~4096개, NULL·NaN·무한대·모두 0 금지). 인덱스는 PK만. 앱 역할 SELECT·INSERT·UPDATE(text_hash, model_digest, embedding), 009 안과 `grants/app.sql`. DELETE는 주지 않음(2026-12-28 owner 결정: AI 코드가 지우지 않음. 필요해지면 `grants/app.sql`로 다시 줌). 값은 복사하지 않음(AI가 첫 검색 때 다시 계산). 이유: 설계 원칙 2, MSVC 보류, AI가 DB를 캐시로만 쓰고 검색은 Python에서 함. 나중에 pgvector로 바꾸려면 새 마이그레이션이 필요. 14번의 "pgvector 초안은 나중에 009로"는 이 결정으로 바뀜(초안은 `drafts/`에 보존만) → **2026-12-28 010에서 지움(17번)** |
| 17 | 같은 뜻의 표 정리 (2026-12-28 owner "푸시된 010을 어떻게 고칠까요? → 임베딩 표만 지우게 고치기") | 010은 009의 `wisync.step_embeddings`만 지움(AI·백엔드는 `wisync_server.step_embeddings`를 쓰고 이 표는 늘 비어 있음). 행이 있으면 아무것도 바꾸지 않고 멈춤. `video_watches`(008)는 PR #60부터 백엔드가 쓰므로 유지. 같은 날 DB 브랜치에 푸시된 옛 010(`d31f5b7`, 두 표 모두 지움)은 새 커밋(`c66f592`)으로 고치고 파일 이름을 `010_drop_step_embeddings.sql`로 바꿈(develop 전이라 예외로 고침). 두 커밋은 함께 PR #61로 develop에 들어가, 옛 010 커밋은 develop 커밋 기록에는 있지만 병합 결과(`b2ddc38`)와 그 뒤 develop에는 옛 010 파일이 없고 새 010만 있음. 010부터 새 표 권한은 `grants/app.sql`에만 둠 |
| 18 | 장면 주의사항 칸 (2026-12-28 owner "주의사항 칸 추가") | 011이 `video_scenes`에 `caution text NOT NULL DEFAULT ''`을 더함. 이유: AI가 정리한 단계는 주의사항(`caution`)을 작업 내용(`detail`)과 따로 두는데(`back-end/llm.py:34`), 장면에는 자리가 없어 학습 화면으로 넘어가며 사라짐. 예전 장면은 빈 글. CHECK 없음(같은 표의 `caption`도 NOT NULL만, 길이는 백엔드·화면이 4000자로 막음). 권한은 표 단위라 `grants/app.sql` 변경 없음. 되돌리기는 빈 글이 아닌 주의사항이 있으면 멈춤. 백엔드 저장·화면 표시는 다른 팀원 담당(확인 필요). 같은 날 멈춘 '사원 번호·관리자 ID 동시 등록 막기' 초안은 012로 미룸 |
| 19 | 사원 번호·관리자 ID 동시 등록 막기 (2026-12-28 owner item 43 "표를 늘리지 않는 잠금 방식", 레드팀 4차 ③로 다시 요청) | 012가 004의 트리거 함수 `user_accounts_guard`(관리자 ID가 있을 때)와 `employees_admin_id_guard`(사원 번호를 넣거나 고칠 때)의 본문만 `CREATE OR REPLACE`로 바꿔, 검사 전에 `pg_advisory_xact_lock(824178411, hashtext(lower(값)))`을 잡음. 이유: 두 트리거가 다른 표의 커밋된 행만 보아 동시에 넣으면 같은 로그인 값(`Admin7`/`admin7`)이 둘 생겼음(임시 DB에서 재현). 표·칼럼·권한·오류 문구·SQLSTATE 그대로, 대소문자 정책 그대로(관리자 ID 소문자 저장, 사원 번호 입력 그대로, 비교는 `lower(사원 번호)`). 이미 겹친 값이 있으면 아무것도 바꾸지 않고 멈춤. 되돌리기는 004 본문으로. 쓰기 트랜잭션은 READ COMMITTED 전제(매뉴얼 3.8절) |

2026-12-23 이후 확인한 점:
- (2026-12-23) 백엔드가 SQLite와 이메일 가입을 쓰고 있었습니다. → (2026-12-24, PR #36 `310c6a9`) 백엔드가 PostgreSQL `wisync`, 사원 번호 가입, 관리자 ID로 바뀌어 9번과 1번 결정에 맞게 됐습니다. 백엔드는 wisync에 자리가 없는 값을 `wisync_server` 스키마(`back-end/tables.sql`)에 둡니다.
- 12번 보완: 퇴사자 계정을 다시 `active`로 바꾸지 못하게 006(`006_block_terminated_reactivation.sql`) 트리거로 막았습니다. (2026-12-24 확인한 실제 동작: SET에 `status`가 들어 있는 UPDATE에서 새 값이 `active`일 때만 검사. 비밀번호 등 다른 칼럼만 바꾸는 수정과 사원의 재직 상태만 바꾸는 수정은 막지 않음. 006 파일 주석의 "active로 둔 채 수정할 때"는 실제와 다름. 006은 고치지 않고 매뉴얼 3.1절에 바르게 적음)
- 팀원 요청: 내용 확인(outline) 저장 때 옛 화면이 덮어쓰지 않도록 `manuals.revision`(integer, 기본 0)을 005(`005_manual_revision.sql`)로 추가했습니다. 번호는 서버가 저장할 때 1씩 올립니다(트리거 없음).

2026-12-24 결정(owner "진행해줘", 직전 테이블 점검의 추천안 승인) → 007(`007_backend_alignment.sql`, PR #36 백엔드 기준으로 다시 맞춤):
- `back-end/`(store.py, tables.sql, local_db.py, auth.py, members.py, courses.py, reviews.py, manuals.py, status.py)와 `front-end/`를 읽고 맞췄습니다. 다른 팀원 담당이라 코드는 고치지 않았습니다.
- 007은 백엔드가 `wisync_server`에 두는 값의 자리만 wisync에 만들고 값은 옮기지 않음(옮기는 일은 백엔드가 쓰는 곳을 바꿀 때 함께). 지금 백엔드의 SQL이 007 뒤에도 그대로 동작해야 함.
- 새 테이블 `approved_outlines`(승인 내용, 백엔드 표와 같은 이름), `review_logs`(검토 기록). 007 되돌리기는 두 표에 행이 있으면 멈춤.
- `replaced` 상태는 wisync에 두지 않고 "매뉴얼당 게시본 하나" 제약만 둠. 백엔드가 새 게시본을 먼저 게시하므로 커밋 때 검사하는 제약(EXCLUDE … DEFERRABLE INITIALLY DEFERRED)으로 함. 중복 게시가 있으면 007이 데이터를 바꾸지 않고 멈춤.
- `generations.manual_revision`은 기본값 0(지금 백엔드가 이 칼럼 없이 INSERT함).
- 그 밖의 칼럼: `video_scenes.start_seconds`·`end_seconds`, `content_results.details`. 백엔드가 쓰지 않는 `manuals.reviewed_at`, `quiz_questions.locator`는 넣지 않음.
- `manuals.downloaded_at`, `retention_extended`는 그대로 둠(현재 화면·백엔드는 쓰지 않음).
- 예시 자료 표시(`mode`), 원문 글(`sections`)은 백엔드 내부 값이라 `wisync_server`에 둠.
- 제약 이름 정리(`generations_finished_check`·`generations_published_check`, `exchange_receipt_import_batch_id_*`).
- 새 테이블 권한은 007 안에서 줌(백엔드가 실행하는 grants 파일 목록이 고정이라). 기존 grants 파일은 그대로.

2026-12-24 PR #41(`63b60a5`) 확인 (마이그레이션 변경 없음):
- 백엔드가 007의 자리에 직접 쓰고, 켤 때 예전 `wisync_server` 값을 한 번 옮긴 뒤 예전 표·칼럼을 지움. 남는 `wisync_server` 표는 `manual_work`, `generation_work`(`replaced`), `video_views`.
- 작업 삭제는 행을 지우지 않고 `wisync_server.manual_work.deleted_at`·`deleted_by`로 표시. 영상 시청 기록은 `wisync_server.video_views`. 2026-12-24 owner 결정: 둘 다 `wisync_server`에 두고 wisync로 옮기지 않음. 0장 4번을 "퀴즈 조건용 시청 기록은 백엔드 스키마(wisync_server)에 둠"으로 고침(매뉴얼 9.3).
- 006 되돌리기도 다음 번호가 남아 있으면 멈추게 하고, 004·005 되돌리기 오류 문구의 순서를 007부터로 고침.

2026-12-28 PR #60(`9ccbbaa`) 확인:
- 백엔드가 영상 시청 기록과 이어 볼 위치를 008의 `wisync.video_watches`에 쓰고, 켤 때 예전 `wisync_server.video_views`를 한 번 옮긴 뒤 지움. 남는 `wisync_server` 표는 `manual_work`, `generation_work`, `step_embeddings`.
- `check_db`는 `video_watches`에 SELECT·INSERT·UPDATE(칼럼 하나라도)만 확인함(매뉴얼 9.6).

초안과 달라진 구현:
- `content_quizzes` 테이블은 만들지 않았습니다. 퀴즈 전체 정보가 없어서 `quiz_questions`가 `contents`를 바로 참조합니다(초안 3.2의 대안).
- 종류가 맞는지는 FK `(content_id, content_kind)`로 보장합니다.
- `content_results.content_kind`는 `quiz`·`game`만 허용합니다.
- `account_sessions.digest` 칼럼 이름은 그대로 두었습니다.
- 앱 역할 이름은 `wisync_app_runtime`입니다(`grants/app.sql`). 004 이후 운영자 권한은 `grants/directory_004.sql`에 있습니다.
- 사용 매뉴얼은 `docs/manual/README.md`, 변경 기록은 `docs/changelog.md`에 있습니다.

## 1. 현재 구조 요약

| 저장소 | 내용 | 비고 |
| --- | --- | --- |
| PostgreSQL `wisync` 001~003 | 부서, 사원, 계정(login_id + 활성화 토큰), 역할(admin·educator·learner, 다대다), 세션, 사원 반입(교환) | 콘텐츠 테이블 없음 |
| SQLite 001~012 | users(username·email), manuals, courses(body JSON), results, approved_snapshots, publication_requests, review_log, password_resets, media_cleanup | 교육 화면 저장소. 사용하는 백엔드(`Back_end`)는 이 저장소에 없음 → 다른 팀원 담당, 확인 필요 (2026-12-24 정정: 저장소의 `back-end/`가 잠시 `db/training.py`로 썼다가 PR #36부터 PostgreSQL로 바꿈. 지금은 쓰는 곳 없음) |

프론트엔드에서 확인한 사실:
- 가입·로그인 화면은 **이메일 방식**입니다(`signup.js`, `login.js`, `account.js`). 서버 연결 시 로그인 칸은 "아이디"로 바뀌고 `POST /api/login {username, password, new_password}`를 부릅니다. 첫 로그인 암호 변경(409 응답 → 새 암호 두 번)은 이미 화면에 있습니다.
- 한 번의 생성(`POST /api/manuals/{id}/generate`) 결과는 `course` 하나이고, 그 안에 영상(`/api/courses/{id}/video`), 퀴즈(`body.quiz`), 미니게임용 카드(`body.cards`)가 **함께** 들어 있습니다. 다운로드 zip도 "영상·퀴즈(·미니게임)" 묶음입니다. 단 미리보기의 영상 다시 만들기는 `kind: 'video'`로 한 종류만 요청합니다. → 6장 질문 2
- 콘텐츠 종류 값은 `video`, `game`, `quiz`입니다(`pkg.js` 102행, 결과 API의 `kind`). 미니게임은 `SHOW_GAME = false`로 현재 숨김입니다.
- 생성 상태는 화면에 필요합니다(홈 목록, 미리보기 3초 재조회, 관리자 작업 현황). 서버 상태 값: `generating`, `failed`, `ready`, `published`(+ `review` 일부).
- 이용 결과: 서버 연결 시 `POST /api/courses/{id}/results/{quiz|game}`, `GET /api/results`를 부릅니다. 오프라인 묶음(zip)의 학습 기록은 기기 브라우저에만 저장하고 CSV로 냅니다(`results.js`는 서버에 저장하지 않음). → 6장 질문 4
- 퀴즈는 모두 객관식(보기 4개, 정답 1개)입니다. 필드: `prompt`/`choices`/정답/`explanation`/`locator`(단계).
- 사번 예시는 7자리 숫자(`2024001`, 가짜 값). 기존 규칙: 1~64자 문자열(001 CHECK), 교육 동기화는 영문·숫자·`._-` 2~40자만 허용(README). 실제 자릿수는 확인 필요.

## 2. 테이블 트리

```text
departments (PK department_id)                         [기존 001]
└─ employees (PK employee_id, UQ employee_number)      [기존 001]
   ├─ exchange_identity (UQ employee_id)               [기존 002]  참조: exchange_installation
   └─ user_accounts (PK account_id, UQ employee_id)    [기존 001 + 변경]  참조: roles
      ├─ account_sessions (PK session_digest)          [기존 001]
      ├─ account_admin_logs (PK admin_log_id)          [신규, 질문 5]  참조: user_accounts(처리자)
      └─ manuals (PK manual_id)                        [신규]  올린 사람 = owner_account_id
         └─ generations (PK generation_id)             [신규, 질문 2]
            └─ contents (PK content_id, UQ generation_id+content_kind)
               ├─ content_videos (PK·FK content_id)
               │  └─ video_scenes (PK video_scene_id)
               ├─ content_games (PK·FK content_id)
               ├─ content_quizzes (PK·FK content_id)
               │  └─ quiz_questions (PK question_id)
               │     └─ quiz_choices (PK choice_id)
               └─ content_results (PK content_result_id) [신규, 질문 4]  참조: user_accounts(응시자)

roles (PK role_code)                                   [기존 001, 값 변경]  → user_accounts.role_code (참조)
exchange_installation (PK singleton)                   [기존 002] → exchange_identity, exchange_receipt (참조)
employee_import_batches (PK import_batch_id)           [기존 001]
└─ exchange_receipt (UQ import_batch_id)               [기존 002]
schema_migrations                                      [기존, postgres.py가 관리]
```

- 순환 참조 없음. 다대다 `account_roles`는 계정당 역할 하나(`user_accounts.role_code`)로 바꿉니다.
- 생성자는 `manuals.owner_account_id` 한 곳에만 둡니다(화면 규칙: 작업은 올린 본인만 봄). generations·contents에 같은 값을 다시 두지 않습니다.

## 3. 테이블별 칼럼

공통: 스키마 `wisync`, 정수 PK는 `bigint GENERATED ALWAYS AS IDENTITY`, 시각은 `timestamptz`.

### 3.1 계정 (기존 테이블 변경)

**roles** — 값만 바꿈 (질문 1)

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| role_code | text | **PK** | `member`(일반 사용자), `server_admin`(서버 관리자) |
| label | text | NN | 화면 표시 이름 |

**user_accounts** — 사원 테이블의 자식 1:1 유지(사원 테이블에 합치지 않음. 관리자 ID가 사원이 아닐 수 있어서 자식 테이블이 더 단순)

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| account_id | bigint | **PK** | 기존 |
| employee_id | bigint | **FK** → employees.employee_id, **UQ**, NULL 허용, ON DELETE RESTRICT | 사원 한 명당 계정 하나. 로그인 ID = employees.employee_number |
| admin_login_id | text | **UQ**, NULL 허용 | 사원이 아닌 관리자 ID 전용 (질문 1, 안 A) |
| role_code | text | **FK** → roles.role_code, NN, DEFAULT `'member'`, ON DELETE RESTRICT | 참조 |
| password_hash | text | NN, CHECK `LIKE '$argon2id$%'` | 원문 저장 안 함 |
| status | text | NN, DEFAULT `'active'`, CHECK IN (`active`,`disabled`) | 이용 정지 = disabled |
| must_change_password | boolean | NN, DEFAULT false | 관리자 초기화 후 첫 로그인 때 변경 |
| created_at | timestamptz | NN, DEFAULT now() | 회원 관리 "가입일" |
| last_login_at | timestamptz | NULL | 회원 관리 "마지막 로그인" |

- CHECK: `(employee_id IS NOT NULL) <> (admin_login_id IS NOT NULL)` — 둘 중 하나만.
- CHECK: `admin_login_id IS NULL OR role_code = 'server_admin'`.
- 가입 차단(사원 번호 방식):
  - 미등록 번호 → FK로 차단(가입 처리는 사번으로 employees를 찾아 employee_id를 넣음).
  - 이미 가입 → `UQ(employee_id)`로 차단.
  - 퇴사자 → `BEFORE INSERT` 트리거가 `employees.employment_status = 'employed'`가 아니면 거부(PL/pgSQL, 기본 포함).
  - 관리자 ID와 사원 번호 겹침 → 004 트리거 두 개가 `lower(사원 번호) = 관리자 ID`면 거부. 동시에 넣어도 한쪽만 들어가도록 012가 같은 로그인 값의 잠금을 먼저 잡음(0장 19번).
  - 관리자 권한 획득 불가 → 앱 실행용 역할에 `INSERT (employee_id, password_hash)` 열 권한만 주어 role_code는 항상 기본값 `member`. 트리거에서도 `employee_id IS NOT NULL AND role_code <> 'member'`인 INSERT를 거부.
- 삭제: `login_id` 칼럼과 CHECK(별도 아이디 금지 규칙), `status='pending'` 값(활성화 대기 없음).

**account_sessions** — 기존 유지, 이름만 정리 제안

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| digest | bytea | **PK**, CHECK 32바이트 | 세션 토큰 SHA-256 (기존 이름 유지, 바꾸면 `session_digest`) |
| account_id | bigint | **FK** → user_accounts.account_id, NN, ON DELETE CASCADE | 기존은 RESTRICT(기본값) |
| expires_at | timestamptz | NN | |

**account_admin_logs** (신규, 질문 5) — 회원 관리 "처리 기록"

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| admin_log_id | bigint | **PK** | |
| target_account_id | bigint | **FK** → user_accounts, NN, ON DELETE RESTRICT | 주된 부모(대상) |
| actor_account_id | bigint | **FK** → user_accounts, NN, ON DELETE RESTRICT | 참조(처리자) |
| action | text | NN, CHECK IN (`disable`,`enable`,`password_reset`) | 화면: 이용 정지·정지 해제·재설정 |
| reason | text | NN, CHECK 1~100자 | 화면 "사유 (필수)" |
| created_at | timestamptz | NN, DEFAULT now() | |

### 3.2 작업과 콘텐츠 (신규)

**manuals** — 올린 매뉴얼 = 작업 하나

| 칼럼 | 자료형 | 키·제약 | 화면 이름 / 설명 |
| --- | --- | --- | --- |
| manual_id | bigint | **PK** | `id` |
| owner_account_id | bigint | **FK** → user_accounts, NN, ON DELETE RESTRICT | 올린 사람(생성자) |
| title | text | NN, CHECK 1~200자 | `process` "매뉴얼 이름" |
| version_label | text | NN, CHECK 1~40자 | `version` "판" (Rev.3) |
| revision_date | date | NULL | `revision_date` "개정일" |
| source_path | text | NN, CHECK 상대 경로 | 원본 PDF 상대 경로 |
| source_filename | text | NN | `filename` |
| status | text | NN, CHECK IN (`waiting`,`converting`,`draft`,`needs_review`,`approved`,`unreadable`) | `MANUAL_STATUS`와 같은 값 |
| error_message | text | NULL | `error` (읽기 실패 사유) |
| outline | jsonb | NN, DEFAULT `'[]'` | 내용 확인 단계 목록(`outline`) — 질문 6 |
| created_at | timestamptz | NN, DEFAULT now() | `created` |
| downloaded_at | timestamptz | NULL | 처음 받은 때(7일 보관 기준) |
| retention_extended | boolean | NN, DEFAULT false | 7일 연장 한 번 |

- 인덱스: `(owner_account_id, created_at)`. UQ(owner_account_id, title, version_label)는 화면이 "같은 이름·판 안내"만 하므로 두지 않음(확인 필요).
- `days_left`, `can_extend`, `expires`는 계산 값이라 저장하지 않음.

**generations** — 생성 요청 한 번 (질문 2: 한 요청에 여러 종류면 유지, 한 종류면 contents에 합침)

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| generation_id | bigint | **PK** | 화면의 course `id` |
| manual_id | bigint | **FK** → manuals, NN, ON DELETE CASCADE | 매뉴얼 삭제 시 함께 삭제(화면 규칙) |
| status | text | NN, DEFAULT `'waiting'`, CHECK IN (`waiting`,`generating`,`ready`,`failed`) | 대기·생성 중·완료·실패 (질문 3) |
| error_message | text | NULL | 생성 실패 사유 |
| created_at | timestamptz | NN, DEFAULT now() | 생성 시각 |
| finished_at | timestamptz | NULL | |
| published_at | timestamptz | NULL | 화면 `published` 상태 = 이 값 있음 |

**contents** — 종류 공통 부모

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| content_id | bigint | **PK** | |
| generation_id | bigint | **FK** → generations, NN, ON DELETE CASCADE | |
| content_kind | text | NN, CHECK IN (`video`,`game`,`quiz`) | 프론트 값 그대로 |
| created_at | timestamptz | NN, DEFAULT now() | |

- **UQ** (generation_id, content_kind), 그리고 자식 1:1 테이블이 종류를 강제하도록 **UQ** (content_id, content_kind).

**content_videos** / **content_games** — 파일은 서버 파일 저장소, DB엔 상대 경로만

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| content_id | bigint | **PK**, **FK** (content_id, content_kind) → contents(content_id, content_kind), ON DELETE CASCADE | |
| content_kind | text | NN, CHECK = `'video'` (게임은 `'game'`) | 종류 일치 강제용 |
| file_path | text | NN, **UQ**, CHECK 상대 경로 | 기준 폴더 `WISYNC_CONTENT_DIR`(환경 변수, 이름 질문 7) 아래 경로 |
| duration_seconds | numeric(8,2) | NULL, CHECK > 0 | 영상만. 미리보기 "재생 시간"(`video_seconds`) |

- 상대 경로 CHECK: 앞이 `/`, `\`, `C:` 같은 드라이브가 아니고 `..` 단계가 없을 것.

**video_scenes** — 미리보기·직접 수정에서 장면별 자막을 고침 (`study_steps`, 질문 6)

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| video_scene_id | bigint | **PK** | |
| content_id | bigint | **FK** → content_videos, NN, ON DELETE CASCADE | |
| scene_no | integer | NN, CHECK ≥ 1, **UQ**(content_id, scene_no) | 단계 순서 |
| title | text | NN | `name`/`title` |
| caption | text | NN | `caption` (자막) |
| locator | text | NULL | 원문 위치 |
| caution | text | NN, 기본값 `''` (011) | 그 단계의 안전 주의사항. 빈 글 = 없음. CHECK 없음(`caption`과 같은 방식). 0장 18번 |

**content_quizzes** — 1:1 (content_id **PK·FK**, content_kind CHECK = `'quiz'`, ON DELETE CASCADE). 퀴즈 전체 정보가 더 없으면 이 테이블 없이 quiz_questions가 contents를 바로 참조해도 됨(질문 6).

**quiz_questions**

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| question_id | bigint | **PK** | |
| content_id | bigint | **FK** → content_quizzes, NN, ON DELETE CASCADE | |
| question_no | integer | NN, CHECK ≥ 1, **UQ**(content_id, question_no) | |
| prompt | text | NN | `prompt` / `q` |
| step_label | text | NULL | `step` ("3단계") |
| explanation | text | NULL | `explanation` / `why` |

**quiz_choices**

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| choice_id | bigint | **PK** | |
| question_id | bigint | **FK** → quiz_questions, NN, ON DELETE CASCADE | |
| choice_no | integer | NN, CHECK ≥ 1, **UQ**(question_id, choice_no) | 보기 순서 |
| label | text | NN | `choices[i]` / `opts[i]` |
| is_correct | boolean | NN, DEFAULT false | 정답. 부분 UQ 인덱스 `(question_id) WHERE is_correct`로 정답 하나 |

**content_results** (질문 4: 저장하기로 하면)

| 칼럼 | 자료형 | 키·제약 | 설명 |
| --- | --- | --- | --- |
| content_result_id | bigint | **PK** | |
| content_id | bigint | **FK** → contents, NN, ON DELETE CASCADE | 퀴즈·게임 |
| account_id | bigint | **FK** → user_accounts, NN, ON DELETE RESTRICT | 참조(응시자) |
| score | integer | NN, CHECK 0 ≤ score ≤ total | |
| total | integer | NN, CHECK > 0 | |
| created_at | timestamptz | NN, DEFAULT now() | |

- 시청 기록, 응답 상세(`details`)는 화면에 쓰는 곳을 찾지 못해 넣지 않음.

### 3.3 권한 (요약)

- 마이그레이션은 스키마 소유자, 앱은 NOLOGIN 역할 `wisync_app_runtime`(새 이름 제안)을 상속한 로그인으로 접속. 접속 정보는 `DATABASE_URL`·`WISYNC_MIGRATION_DATABASE_URL` 환경 변수.
- `wisync_app_runtime`: employees(employee_id, employee_number, employment_status) SELECT, user_accounts에 `INSERT (employee_id, password_hash)` + 비밀번호·로그인 시각 UPDATE 열 권한, 콘텐츠 테이블 SELECT·INSERT·UPDATE·DELETE.
- `server_admin` 계정 생성, role_code 변경은 운영자 CLI(스키마 소유자 또는 `wisync_directory_operator`)만.

## 4. 화면 ↔ 테이블 대응표

| 화면 (파일) | 화면 이름 | 테이블.칼럼 | 비고 |
| --- | --- | --- | --- |
| 회원가입 `signup.js` | 이메일(아이디) | employees.employee_number | **불일치**: 화면은 이메일 |
| 회원가입 | 비밀번호·확인 | user_accounts.password_hash | 해시만 |
| 회원가입 | 이름 | (저장 안 함) | 규칙상 가입 때 이름 확인 안 함. employees.name은 반입 데이터 |
| 회원가입 | 약관 동의 | 없음 | 동의 기록 저장 여부 질문 8 |
| 이메일 인증 `#/verify` | 인증 링크 | 없음 | 이메일 인증 안 씀 → 화면 제거 필요 |
| 로그인 `login.js` | 아이디/이메일, 비밀번호 | employee_number 또는 admin_login_id, password_hash | `username`으로 전송 |
| 로그인 | 새 비밀번호(첫 로그인) | must_change_password | |
| 비밀번호 찾기·재설정 `account.js` | 이메일, 재설정 링크 | 없음 | 관리자 초기화 방식이라 불필요 |
| 내 정보 `#/me` | email, 알림 메일 설정, 탈퇴 | 없음 | 메일 없음. 자가 탈퇴는 기존 규칙상 불가 → 확인 필요 |
| 홈 `home.js` | process, version, revision_date, filename, status, error, days_left | manuals.title, version_label, revision_date, source_filename, status, error_message, (계산) | |
| 업로드 `upload.js` | 매뉴얼 이름·판·개정일·PDF | manuals.title, version_label, revision_date, source_path | "올릴 권한" 체크 저장 여부 질문 8 |
| 내용 확인 `review.js`, 직접 수정 `edit.js` | outline(단계, issues, holds) | manuals.outline (jsonb) | 질문 6 |
| 미리보기 `preview.js` | course id·status, 영상, 장면 자막, 재생 시간 | generations, content_videos.file_path·duration_seconds, video_scenes | |
| 미리보기 | 퀴즈 | quiz_questions, quiz_choices | |
| 다운로드 `download.js` | zip 받기, 받은 날 | manuals.downloaded_at | zip은 파일(저장 안 함) |
| 작업자 화면 `pkg.js`(서버 연결) | 영상·게임 카드·퀴즈 | content_videos, content_games, quiz_* | 게임 카드 = video_scenes 제목 재사용(현재 `cards`) |
| 작업자 화면 | 퀴즈·게임 점수 | content_results | 질문 4 |
| 학습 결과 `results.js` | CSV 집계 | 없음 | 브라우저 안에서만 처리 |
| 회원 관리 `admin.js` | 이름, 이메일, 가입일, 이메일 인증, 마지막 로그인, 상태 | employees.name, (없음), user_accounts.created_at, (없음), last_login_at, status | 이메일 칼럼·인증 여부 없음 → 사번으로 대체 제안 |
| 회원 관리 | 처리 기록, 재설정 메일 | account_admin_logs | "재설정 메일" → "비밀번호 초기화" |
| 변환 작업 현황 | 작업 이름, 회원, 올린 때, 상태, 실패 이유 | manuals + generations | |
| 서버 상태 | 저장 공간, 백업 시각 등 | 없음 | 서버가 직접 측정 |

## 5. 기존 마이그레이션 판단

| 파일 | 판단 | 이유 |
| --- | --- | --- |
| PG 001 departments, employees | 유지 | 사원 번호 TEXT·UQ, 재직 상태 이미 있음 |
| PG 001 user_accounts | 대체(004에서 ALTER) | login_id 삭제, employee_id NULL 허용, role_code·must_change·시각 추가 |
| PG 001 roles | 유지, 값 변경 | admin/educator/learner → member/server_admin (질문 1) |
| PG 001 account_roles | 불필요 | 계정당 역할 하나로 단순화 |
| PG 001 account_activation_tokens | 불필요 | 사원 번호로 직접 가입 |
| PG 001 account_sessions | 유지 | FK에 ON DELETE CASCADE 추가 |
| PG 001 employee_import_batches, 002 exchange_* | 유지 | 사원 정보 반입(CLI) |
| PG 003 | 유지 | 이름 변경 완료본 |
| grants/directory.sql | 대체 | 새 grants 파일 추가(기존 파일은 그대로) |
| SQLite 001 users | 대체 | user_accounts로 |
| SQLite 001 manuals, courses, results | 대체 | manuals / generations·contents·자식 / content_results |
| SQLite 002 approved_snapshots, publication_requests | 불필요(확인 필요) | 화면은 published 상태만 사용 (2026-12-24: 승인 내용은 백엔드가 생성·분석에 써서 007 `approved_outlines`로 추가. publication_requests는 쓰지 않음) |
| SQLite 003 revision_date, 004 보관 칼럼 | 대체 | manuals.revision_date, downloaded_at, retention_extended |
| SQLite 005 email·mail_prefs·warned·password_resets | 불필요 | 이메일 미사용 |
| SQLite 006 owner, review_log | owner 대체 / review_log 확인 필요 | 검수기록.csv 다운로드 API 있음 → 질문 6 (2026-12-24: 007 `review_logs`로 추가) |
| SQLite 007·008 디렉터리 연결·보호 | 불필요 | 계정이 PG 하나로 합쳐지면 동기화가 필요 없음 |
| SQLite 009 인덱스 | 불필요 | 대상 테이블 대체 |
| SQLite 010 email_key | 불필요 | |
| SQLite 011 media_cleanup | 불필요(확인 필요) | 파일 삭제 대기열. 서버 구현에 필요하면 유지 |
| SQLite 012 | 불필요 | 이름 변경만 |

## 6. 프론트엔드와 맞지 않는 부분 (프론트엔드는 다른 팀원 담당, 고치지 않음)

> 2026-12-24 확인: PR #36 이후 화면에서 이메일 가입·인증·메일 재설정이 모두 빠지고 사원 번호·관리자 ID 방식으로 바뀌어 1~7번은 해결됐습니다. 아래는 당시 기록입니다.

1. `front-end/pages/prototype/screens/signup.js`: 이메일·이름·이메일 인증 가입. 규칙은 사원 번호 + 비밀번호만. 이름 칸과 `#/verify` 화면이 필요 없음.
2. `screens/login.js`: 파일 모드에서 "이메일" 칸과 `type=email`. 사원 번호 칸(`type=text`, 앞자리 0 보존)이 필요. 관리자 ID도 같은 칸으로 받을지 확인 필요.
3. `screens/account.js`: 비밀번호 찾기·재설정(메일 링크), 내 정보의 이메일·알림 메일 설정, 자가 탈퇴. 관리자 초기화 방식과 맞지 않음.
4. `screens/admin.js`: 회원 목록의 이메일·이메일 인증 칸, "재설정 메일" 버튼. 사번·"비밀번호 초기화"로 바꾸는 것을 제안.
5. `screens/home.js` 3행: "이메일 인증 전에는 새 변환이 잠긴다".
6. `front-end/README.md`: "회원가입 → 이메일 인증", `server-admin@example.com` 로그인 안내, 필요한 서버 기능 표의 인증 메일.
7. `services/prototype-api.js`: `saveMail`, `forgot`, `resetInfo`, `resetPassword`, `leave` API. 계정 API는 백엔드 담당과 함께 다시 정해야 함.
8. 생성 상태 값: 홈 예시 데이터(`waiting/converting/failed/review/making/makefail/preview/ready/downloaded`)와 서버 값(`generating/failed/ready/published`)이 섞여 있음. DB는 서버 값 기준.

## 7. owner에게 물을 질문 (결정됨)

> 2026-12-23 모두 결정되었습니다. 질문 n번의 결정은 0장 표의 n번을 보세요. 아래는 질문 당시 기록입니다.

1. **[결정됨 → 0장 1번]** **관리자 ID**: (안 A, 추천) `user_accounts.admin_login_id`로 사원 번호 없이 만든다. (안 B) employees에 관리자용 가짜 사원 번호(예: `ADMIN-0001`)를 등록한다 — 사원 반입과 섞여 비추천. 역할은 `member`·`server_admin` 두 개로 줄이고 기존 admin·educator·learner를 없애도 되는지, 사원이 server_admin을 겸할 수 있는지도 알려 주세요.
2. **[결정됨 → 0장 2번]** **한 번 생성에 콘텐츠 종류가 여러 개인가**: 화면상 한 요청 → 영상+퀴즈(+게임) 묶음으로 보입니다. 맞으면 generations → contents 구조, 한 종류씩이면 generations를 contents에 합칩니다.
3. **[결정됨 → 0장 3번]** **생성 상태 값**: `waiting/generating/ready/failed` + `published_at`으로 저장해도 되는지. 매뉴얼 변환 상태(manuals.status)와 따로 두는 것에 동의하는지.
4. **[결정됨 → 0장 4번]** **이용 결과 저장**: 서버 연결 화면이 퀴즈·게임 점수를 서버로 보냅니다. content_results를 만들지, 오프라인 묶음 CSV만 쓸지. 시청 기록·응답 상세는 만들지 않을 예정입니다.
5. **[결정됨 → 0장 5번]** **관리자 처리 기록**(account_admin_logs)을 만들지.
6. **[결정됨 → 0장 6번]** **내용 확인 데이터**: outline을 jsonb 한 칸으로 둘지(간단) 단계 테이블로 나눌지, review_log(검수기록.csv)와 video_scenes가 필요한지, 게임 카드를 장면과 공유해도 되는지.
7. **[결정됨 → 0장 7번]** **파일 저장소 환경 변수 이름**: 새 `WISYNC_CONTENT_DIR`로 할지 기존 `WISYNC_DATA_DIR`를 쓸지.
8. **[결정됨 → 0장 8번]** 약관 동의·업로드 권한 확인을 저장해야 하는지(현재 설계는 저장 안 함).
9. **[결정됨 → 0장 9번]** **기존 SQLite**: 교육 백엔드(Back_end, 이 저장소에 없음)가 SQLite를 쓰고 있습니다. (a) PostgreSQL로 옮기고 SQLite 파일은 보존만, (b) 당분간 병행, (c) 데이터 이관 스크립트까지 작성 중 무엇으로 할지. 이관한다면 이메일 칼럼 데이터는 버립니다.
10. **[결정됨 → 0장 10번]** **기존 PG 001~003을 적용한 운영 DB가 있는지**: 있으면 004에서 login_id·account_roles·activation_tokens를 지우는 것이 데이터 삭제라 별도 승인이 필요합니다. 없으면 같은 004로 정리합니다.
11. **[결정됨 → 0장 11번]** 사원 번호의 실제 자릿수·허용 문자(현재 규칙 1~64자, 동기화는 `[A-Za-z0-9._-]` 2~40자).
12. **[결정됨 → 0장 12번]** 퇴사 처리된 사원의 기존 계정은 자동으로 `disabled`로 바꿀지(트리거) 운영자 CLI로 할지.
