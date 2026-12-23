-- 004: 사원 번호 가입 계정 정리 + 콘텐츠(동영상·미니게임·퀴즈) 저장 테이블 (003 다음에 적용)
-- 설계: database/docs/design-draft.md (2026-12-23 owner 승인) / 매뉴얼: database/docs/manual/
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
-- 되돌리기: database/rollback/postgresql_004_down.sql (구조만 되돌림. 지운 데이터는 백업에서 복원)
--
-- [주의] 이 파일은 기존 데이터를 지웁니다. 운영 DB에 적용하기 전 데이터 백업(pg_dump)과 별도 승인이 필요합니다.
--   - 테이블 삭제: account_activation_tokens(활성화 코드), account_roles(계정·역할 다대다)
--   - 칼럼 삭제: user_accounts.login_id(별도 아이디)
--   - 행 삭제: 비밀번호를 정하지 않은 활성화 대기(pending) 계정, 역할 admin·educator·learner
--   - 기존 계정은 모두 일반 사용자(member)가 됩니다. 서버 관리자(server_admin)는 사원 번호 없는 관리자 ID로만 만듭니다.
--
-- 표기: PK 기본 키, FK 외래 키(참조 테이블.칼럼, 부모 삭제 시 동작), UQ 고유. 시각은 timestamptz.

-------------------------------------------------------------------------------
-- 1. 계정
-------------------------------------------------------------------------------

DROP TABLE wisync.account_activation_tokens;   -- 사원 번호로 직접 가입하므로 활성화 코드가 필요 없음
DROP TABLE wisync.account_roles;               -- 계정당 역할 하나(user_accounts.role_code)로 단순화

-- roles (PK role_code): 일반 사용자와 서버 관리자 두 가지만 둔다.
DELETE FROM wisync.roles;
INSERT INTO wisync.roles(role_code, label) VALUES
    ('member', '일반 사용자'), ('server_admin', '서버 관리자');

-- 비밀번호를 정하지 않은 활성화 대기 계정은 새 가입 절차로 다시 가입한다.
DELETE FROM wisync.account_sessions s USING wisync.user_accounts a
    WHERE s.account_id = a.account_id AND a.status = 'pending';
DELETE FROM wisync.user_accounts WHERE status = 'pending';

-- user_accounts (PK account_id)
--   FK employee_id → employees.employee_id (ON DELETE RESTRICT), UQ employee_id: 사원 한 명당 계정 하나
--   UQ admin_login_id: 사원 번호 없는 서버 관리자 ID
--   FK role_code → roles.role_code (ON DELETE RESTRICT)
ALTER TABLE wisync.user_accounts
    DROP CONSTRAINT user_accounts_check,          -- 001: status <> 'active' OR password_hash IS NOT NULL
    DROP CONSTRAINT user_accounts_status_check,   -- 001: pending·active·disabled
    DROP CONSTRAINT user_accounts_employee_id_fkey,
    DROP COLUMN login_id,                         -- 로그인 ID는 employees.employee_number (별도 아이디 없음)
    ALTER COLUMN employee_id DROP NOT NULL,
    ALTER COLUMN password_hash SET NOT NULL,      -- 해시만 저장 (CHECK '$argon2id$%'는 001 그대로)
    ALTER COLUMN status SET DEFAULT 'active',
    ADD CONSTRAINT user_accounts_status_check CHECK (status IN ('active', 'disabled')),
    ADD CONSTRAINT user_accounts_employee_id_fkey
        FOREIGN KEY (employee_id) REFERENCES wisync.employees(employee_id) ON DELETE RESTRICT,
    ADD COLUMN admin_login_id text
        CONSTRAINT user_accounts_admin_login_id_key UNIQUE
        CONSTRAINT user_accounts_admin_login_id_check
            CHECK (admin_login_id COLLATE "C" ~ '^[a-z][a-z0-9_.-]{2,63}$'),
    ADD COLUMN role_code text NOT NULL DEFAULT 'member'
        CONSTRAINT user_accounts_role_code_fkey REFERENCES wisync.roles(role_code) ON DELETE RESTRICT,
    ADD COLUMN must_change_password boolean NOT NULL DEFAULT false,
    ADD COLUMN created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ADD COLUMN last_login_at timestamptz,
    -- 사원 계정과 관리자 ID 중 정확히 하나
    ADD CONSTRAINT user_accounts_owner_check CHECK ((employee_id IS NULL) <> (admin_login_id IS NULL)),
    -- 서버 관리자 = 관리자 ID 계정. 사원 계정은 항상 일반 사용자(가입으로 관리자 권한을 얻을 수 없음)
    ADD CONSTRAINT user_accounts_role_check CHECK ((role_code = 'server_admin') = (admin_login_id IS NOT NULL));

-- 가입 차단: 퇴사자(employment_status <> 'employed')는 계정을 새로 만들거나 연결할 수 없다.
-- 미등록 사원 번호는 FK, 이미 가입한 사원은 UQ(employee_id)가 막는다.
CREATE FUNCTION wisync.user_accounts_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.employee_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM wisync.employees e
        WHERE e.employee_id = NEW.employee_id AND e.employment_status = 'employed'
    ) THEN
        RAISE EXCEPTION '등록된 재직 사원만 가입할 수 있습니다.' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.admin_login_id IS NOT NULL AND EXISTS (
        SELECT 1 FROM wisync.employees e WHERE lower(e.employee_number) = NEW.admin_login_id
    ) THEN
        RAISE EXCEPTION '관리자 ID가 사원 번호와 같습니다.' USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER user_accounts_guard BEFORE INSERT OR UPDATE OF employee_id, admin_login_id
    ON wisync.user_accounts FOR EACH ROW EXECUTE FUNCTION wisync.user_accounts_guard();

-- 로그인 칸 하나로 받으므로 새 사원 번호가 기존 관리자 ID와 같으면 거부한다.
CREATE FUNCTION wisync.employees_admin_id_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM wisync.user_accounts a WHERE a.admin_login_id = lower(NEW.employee_number)) THEN
        RAISE EXCEPTION '사원 번호가 관리자 ID와 같습니다.' USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER employees_admin_id_guard BEFORE INSERT OR UPDATE OF employee_number
    ON wisync.employees FOR EACH ROW EXECUTE FUNCTION wisync.employees_admin_id_guard();

-- account_sessions (PK digest): FK account_id → user_accounts.account_id, 계정 삭제 시 세션도 삭제(CASCADE)
ALTER TABLE wisync.account_sessions
    DROP CONSTRAINT account_sessions_account_id_fkey,
    ADD CONSTRAINT account_sessions_account_id_fkey
        FOREIGN KEY (account_id) REFERENCES wisync.user_accounts(account_id) ON DELETE CASCADE;

-- account_admin_logs (PK admin_log_id): 회원 관리 화면의 처리 기록
--   FK target_account_id → user_accounts.account_id (ON DELETE RESTRICT)  주된 부모(대상)
--   FK actor_account_id  → user_accounts.account_id (ON DELETE RESTRICT)  참조(처리한 서버 관리자)
CREATE TABLE wisync.account_admin_logs (
    admin_log_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    target_account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    actor_account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    action text NOT NULL CHECK (action IN ('disable', 'enable', 'password_reset')),
    reason text NOT NULL CHECK (btrim(reason) <> '' AND length(reason) <= 100),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX account_admin_logs_by_target ON wisync.account_admin_logs(target_account_id, created_at);
CREATE INDEX account_admin_logs_by_actor ON wisync.account_admin_logs(actor_account_id);

-------------------------------------------------------------------------------
-- 2. 작업(매뉴얼)과 콘텐츠
--    파일은 서버 파일 저장소(기준 폴더: 환경 변수 WISYNC_CONTENT_DIR)에 두고 DB에는 상대 경로만 저장한다.
-------------------------------------------------------------------------------

-- 상대 경로 검사: 비어 있지 않음, 절대 경로·드라이브·'..' 단계·제어 문자 금지
CREATE FUNCTION wisync.is_relative_path(path text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT path <> '' AND length(path) <= 1024
       AND path !~ '^[/\\]' AND path !~ '^[A-Za-z]:'
       AND path !~ '(^|[/\\])\.\.([/\\]|$)' AND path !~ '[[:cntrl:]]'
$$;

-- manuals (PK manual_id): 올린 매뉴얼 = 작업 하나. 생성자는 owner_account_id 한 곳에만 저장
--   FK owner_account_id → user_accounts.account_id (ON DELETE RESTRICT)
--   UQ source_path
CREATE TABLE wisync.manuals (
    manual_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    title text NOT NULL CHECK (btrim(title) <> '' AND length(title) <= 200),
    version_label text NOT NULL CHECK (btrim(version_label) <> '' AND length(version_label) <= 40),
    revision_date date,
    source_path text NOT NULL UNIQUE CHECK (wisync.is_relative_path(source_path)),
    source_filename text NOT NULL CHECK (btrim(source_filename) <> '' AND length(source_filename) <= 255),
    status text NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'converting', 'draft', 'needs_review', 'approved', 'unreadable')),
    error_message text,
    outline jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(outline) = 'array'),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    downloaded_at timestamptz,
    retention_extended boolean NOT NULL DEFAULT false
);
CREATE INDEX manuals_by_owner ON wisync.manuals(owner_account_id, created_at);

-- generations (PK generation_id): 생성 요청 한 번 (영상·퀴즈·미니게임이 한 묶음으로 나옴)
--   FK manual_id → manuals.manual_id (ON DELETE CASCADE: 작업을 지우면 만든 콘텐츠도 지움)
CREATE TABLE wisync.generations (
    generation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'generating', 'ready', 'failed')),
    error_message text,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at timestamptz,
    published_at timestamptz,
    CHECK ((finished_at IS NOT NULL) = (status IN ('ready', 'failed'))),
    CHECK (published_at IS NULL OR status = 'ready')
);
CREATE INDEX generations_by_manual ON wisync.generations(manual_id, created_at);

-- contents (PK content_id): 종류 공통 부모. 종류 값은 프론트엔드와 같은 video·game·quiz
--   FK generation_id → generations.generation_id (ON DELETE CASCADE)
--   UQ (generation_id, content_kind): 한 생성에 종류별 하나
--   UQ (content_id, content_kind): 자식 테이블이 종류를 맞게 참조하도록 하는 키
CREATE TABLE wisync.contents (
    content_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    generation_id bigint NOT NULL REFERENCES wisync.generations(generation_id) ON DELETE CASCADE,
    content_kind text NOT NULL CHECK (content_kind IN ('video', 'game', 'quiz')),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (generation_id, content_kind),
    UNIQUE (content_id, content_kind)
);

-- content_videos (PK content_id): 동영상 파일 정보
--   FK (content_id, content_kind) → contents(content_id, content_kind) (ON DELETE CASCADE), UQ file_path
CREATE TABLE wisync.content_videos (
    content_id bigint PRIMARY KEY,
    content_kind text NOT NULL DEFAULT 'video' CHECK (content_kind = 'video'),
    file_path text NOT NULL UNIQUE CHECK (wisync.is_relative_path(file_path)),
    duration_seconds numeric(8, 2) CHECK (duration_seconds > 0),
    FOREIGN KEY (content_id, content_kind) REFERENCES wisync.contents(content_id, content_kind) ON DELETE CASCADE
);

-- video_scenes (PK video_scene_id): 장면별 제목·자막 (미리보기·직접 수정에서 고침, 미니게임 카드로도 씀)
--   FK content_id → content_videos.content_id (ON DELETE CASCADE), UQ (content_id, scene_no)
CREATE TABLE wisync.video_scenes (
    video_scene_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    content_id bigint NOT NULL REFERENCES wisync.content_videos(content_id) ON DELETE CASCADE,
    scene_no integer NOT NULL CHECK (scene_no >= 1),
    title text NOT NULL CHECK (btrim(title) <> ''),
    caption text NOT NULL,
    locator text,
    UNIQUE (content_id, scene_no)
);

-- content_games (PK content_id): 미니게임 파일 정보
--   FK (content_id, content_kind) → contents(content_id, content_kind) (ON DELETE CASCADE), UQ file_path
CREATE TABLE wisync.content_games (
    content_id bigint PRIMARY KEY,
    content_kind text NOT NULL DEFAULT 'game' CHECK (content_kind = 'game'),
    file_path text NOT NULL UNIQUE CHECK (wisync.is_relative_path(file_path)),
    FOREIGN KEY (content_id, content_kind) REFERENCES wisync.contents(content_id, content_kind) ON DELETE CASCADE
);

-- quiz_questions (PK question_id): 퀴즈 문항
--   FK (content_id, content_kind) → contents(content_id, content_kind) (ON DELETE CASCADE)
--   UQ (content_id, question_no)
CREATE TABLE wisync.quiz_questions (
    question_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    content_id bigint NOT NULL,
    content_kind text NOT NULL DEFAULT 'quiz' CHECK (content_kind = 'quiz'),
    question_no integer NOT NULL CHECK (question_no >= 1),
    prompt text NOT NULL CHECK (btrim(prompt) <> ''),
    step_label text,
    explanation text,
    UNIQUE (content_id, question_no),
    FOREIGN KEY (content_id, content_kind) REFERENCES wisync.contents(content_id, content_kind) ON DELETE CASCADE
);

-- quiz_choices (PK choice_id): 객관식 보기와 정답
--   FK question_id → quiz_questions.question_id (ON DELETE CASCADE), UQ (question_id, choice_no)
--   UQ (question_id) WHERE is_correct: 문항당 정답 하나
CREATE TABLE wisync.quiz_choices (
    choice_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question_id bigint NOT NULL REFERENCES wisync.quiz_questions(question_id) ON DELETE CASCADE,
    choice_no integer NOT NULL CHECK (choice_no >= 1),
    label text NOT NULL CHECK (btrim(label) <> ''),
    is_correct boolean NOT NULL DEFAULT false,
    UNIQUE (question_id, choice_no)
);
CREATE UNIQUE INDEX quiz_choices_one_correct ON wisync.quiz_choices(question_id) WHERE is_correct;

-- content_results (PK content_result_id): 퀴즈·미니게임 점수 (작업자 화면이 서버로 보냄)
--   FK (content_id, content_kind) → contents(content_id, content_kind) (ON DELETE CASCADE)  주된 부모
--   FK account_id → user_accounts.account_id (ON DELETE RESTRICT)  참조(응시자)
CREATE TABLE wisync.content_results (
    content_result_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    content_id bigint NOT NULL,
    content_kind text NOT NULL CHECK (content_kind IN ('quiz', 'game')),
    account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    score integer NOT NULL CHECK (score >= 0),
    total integer NOT NULL CHECK (total > 0),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (score <= total),
    FOREIGN KEY (content_id, content_kind) REFERENCES wisync.contents(content_id, content_kind) ON DELETE CASCADE
);
CREATE INDEX content_results_by_content ON wisync.content_results(content_id);
CREATE INDEX content_results_by_account ON wisync.content_results(account_id, created_at);
