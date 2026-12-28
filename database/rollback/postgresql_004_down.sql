-- 004_accounts_and_contents 되돌리기: 테이블 구조를 003 상태로 되돌리고 004 적용 기록 한 줄을 지운다.
-- [주의] 무손실이 아닙니다.
--   - 004 이후 저장한 매뉴얼·콘텐츠·점수·관리자 처리 기록은 모두 지워집니다.
--   - 004가 지운 login_id·account_roles·활성화 코드·pending 계정은 돌아오지 않습니다(백업에서 복원).
--   - 되돌린 계정의 login_id는 'account-<account_id>'로 채우고, 역할은 learner로 넣습니다.
--   - 사원 번호 없는 관리자 ID 계정이 있으면 003 구조에 담을 수 없어 중단합니다(먼저 백업 후 정리).
--   - 다른 스키마(백엔드의 wisync_server 등)의 표가 wisync 표를 FK로 참조하면 아무것도 바꾸지 않고 중단합니다.
--     그 표를 자동으로 지우지 않습니다(다른 팀원 담당, 데이터 삭제는 승인 대상).
-- 운영 DB에서는 데이터 백업(매뉴얼 11장: wisync_server를 포함한 DB 전체)과 별도 승인 없이 실행하지 않습니다.
-- 실행: 스키마 소유자로 대상 DB에서 한 트랜잭션으로 실행 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
DECLARE
    refs text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '004_accounts_and_contents.sql') THEN
        RAISE EXCEPTION '004가 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '004_accounts_and_contents.sql') THEN
        RAISE EXCEPTION '004 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.user_accounts WHERE admin_login_id IS NOT NULL) THEN
        RAISE EXCEPTION '관리자 ID 계정이 있어 되돌릴 수 없습니다. 백업 후 해당 계정을 정리하세요.';
    END IF;
    -- 다른 스키마(예: 백엔드의 wisync_server)의 표가 wisync 표를 FK로 참조하면 아래 DROP TABLE이 중간에 막힌다.
    -- 그 표는 다른 팀원 담당이고 지우는 것은 승인 대상이므로 자동으로 지우지 않고, 아무것도 바꾸기 전에 멈춘다.
    SELECT string_agg(format('%s → %s', c.conrelid::regclass, c.confrelid::regclass), ', '
                      ORDER BY c.conrelid::regclass::text, c.conname)
        INTO refs
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.confrelid
    WHERE c.contype = 'f' AND t.relnamespace = 'wisync'::regnamespace
      AND c.connamespace <> 'wisync'::regnamespace;
    IF refs IS NOT NULL THEN
        RAISE EXCEPTION '다른 스키마의 표가 wisync 표를 참조하고 있어 되돌리지 않았습니다(아무것도 바뀌지 않음): %. 백업(매뉴얼 11장) 뒤 그 표의 담당자와 정리할지 정하고, 승인을 받아 정리한 다음 다시 실행하세요.', refs;
    END IF;
END $$;

DROP TABLE wisync.content_results, wisync.quiz_choices, wisync.quiz_questions, wisync.content_games,
    wisync.video_scenes, wisync.content_videos, wisync.contents, wisync.generations, wisync.manuals,
    wisync.account_admin_logs;
DROP FUNCTION wisync.is_relative_path(text);

DROP TRIGGER employees_admin_id_guard ON wisync.employees;
DROP FUNCTION wisync.employees_admin_id_guard();
DROP TRIGGER user_accounts_guard ON wisync.user_accounts;
DROP FUNCTION wisync.user_accounts_guard();

ALTER TABLE wisync.account_sessions
    DROP CONSTRAINT account_sessions_account_id_fkey,
    ADD CONSTRAINT account_sessions_account_id_fkey
        FOREIGN KEY (account_id) REFERENCES wisync.user_accounts(account_id);

ALTER TABLE wisync.user_accounts
    DROP CONSTRAINT user_accounts_role_check,
    DROP CONSTRAINT user_accounts_owner_check,
    DROP COLUMN last_login_at,
    DROP COLUMN created_at,
    DROP COLUMN must_change_password,
    DROP COLUMN role_code,
    DROP COLUMN admin_login_id,
    DROP CONSTRAINT user_accounts_employee_id_fkey,
    DROP CONSTRAINT user_accounts_status_check,
    ALTER COLUMN status SET DEFAULT 'pending',
    ALTER COLUMN password_hash DROP NOT NULL,
    ALTER COLUMN employee_id SET NOT NULL,
    ADD CONSTRAINT user_accounts_employee_id_fkey
        FOREIGN KEY (employee_id) REFERENCES wisync.employees(employee_id),
    ADD CONSTRAINT user_accounts_status_check CHECK (status IN ('pending', 'active', 'disabled')),
    ADD CONSTRAINT user_accounts_check CHECK (status <> 'active' OR password_hash IS NOT NULL),
    ADD COLUMN login_id text;
UPDATE wisync.user_accounts SET login_id = 'account-' || account_id;
ALTER TABLE wisync.user_accounts
    ALTER COLUMN login_id SET NOT NULL,
    ADD CONSTRAINT user_accounts_login_id_key UNIQUE (login_id),
    ADD CONSTRAINT user_accounts_login_id_check CHECK (login_id COLLATE "C" ~ '^[a-z0-9][a-z0-9_.-]{2,63}$');

DELETE FROM wisync.roles;
INSERT INTO wisync.roles(role_code, label) VALUES
    ('admin', '관리자'), ('educator', '교육 담당자'), ('learner', '학습자');

CREATE TABLE wisync.account_roles (
    account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id),
    role_code text NOT NULL REFERENCES wisync.roles(role_code),
    PRIMARY KEY (account_id, role_code)
);
CREATE INDEX account_roles_by_role ON wisync.account_roles(role_code);
INSERT INTO wisync.account_roles(account_id, role_code) SELECT account_id, 'learner' FROM wisync.user_accounts;

CREATE TABLE wisync.account_activation_tokens (
    account_id bigint PRIMARY KEY REFERENCES wisync.user_accounts(account_id),
    digest bytea NOT NULL UNIQUE CHECK (octet_length(digest) = 32),
    expires_at timestamptz NOT NULL
);

DELETE FROM wisync.schema_migrations WHERE name = '004_accounts_and_contents.sql';
COMMIT;
