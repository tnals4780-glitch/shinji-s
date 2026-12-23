# 변경 기록 (database/)

## 2026-12-23 — PostgreSQL 004: 사원 번호 가입 계정과 콘텐츠 저장

상태: 미커밋. 테스트용 PostgreSQL 17.12에서만 확인했습니다. **운영 DB에 적용하기 전에 데이터 백업과 별도 승인이 필요합니다.**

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

- SQLite `migrations/sqlite/001`~`012`, `db/training.py`: 보존만 합니다(PostgreSQL로 옮김, 이관 스크립트는 아직 없음).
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
