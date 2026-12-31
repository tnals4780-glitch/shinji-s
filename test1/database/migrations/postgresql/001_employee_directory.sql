-- 사원 디렉터리 (PostgreSQL 전용, 스키마 wisync)
-- SQLite 교육 저장소(database/migrations/*.sql)와 별개입니다. 기존 SQLite 데이터는 바뀌지 않습니다.
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL)
-- 되돌리기: 이 스키마에는 신규 객체만 있으므로 DROP SCHEMA wisync CASCADE 로 제거합니다.
CREATE TABLE wisync.departments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code text NOT NULL UNIQUE CHECK (code <> '' AND code = btrim(code) AND length(code) <= 64),
    name text NOT NULL CHECK (btrim(name) <> '' AND length(name) <= 120),
    active boolean NOT NULL DEFAULT true
);

CREATE TABLE wisync.employees (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_number text NOT NULL UNIQUE
        CHECK (employee_number <> '' AND employee_number = btrim(employee_number) AND length(employee_number) <= 64),
    name text NOT NULL CHECK (btrim(name) <> '' AND length(name) <= 120),
    department_id bigint NOT NULL REFERENCES wisync.departments(id),
    employment_status text NOT NULL DEFAULT 'employed'
        CHECK (employment_status IN ('employed', 'terminated')),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX employees_by_department ON wisync.employees(department_id);

CREATE TABLE wisync.user_accounts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id bigint NOT NULL UNIQUE REFERENCES wisync.employees(id),
    login_id text NOT NULL UNIQUE
        CHECK (login_id COLLATE "C" ~ '^[a-z0-9][a-z0-9_.-]{2,63}$'),
    password_hash text CHECK (password_hash LIKE '$argon2id$%'),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'active', 'disabled')),
    CHECK (status <> 'active' OR password_hash IS NOT NULL)
);

CREATE TABLE wisync.roles (
    code text PRIMARY KEY,
    label text NOT NULL
);
INSERT INTO wisync.roles(code, label) VALUES
    ('admin', '관리자'), ('educator', '교육 담당자'), ('learner', '학습자');

CREATE TABLE wisync.account_roles (
    account_id bigint NOT NULL REFERENCES wisync.user_accounts(id),
    role_code text NOT NULL REFERENCES wisync.roles(code),
    PRIMARY KEY (account_id, role_code)
);
CREATE INDEX account_roles_by_role ON wisync.account_roles(role_code);

CREATE TABLE wisync.employee_import_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[a-f0-9]{64}$'),
    status text NOT NULL CHECK (status IN ('applied', 'rejected')),
    inserted_count integer NOT NULL DEFAULT 0 CHECK (inserted_count >= 0),
    updated_count integer NOT NULL DEFAULT 0 CHECK (updated_count >= 0),
    unchanged_count integer NOT NULL DEFAULT 0 CHECK (unchanged_count >= 0),
    error_count integer NOT NULL DEFAULT 0 CHECK (error_count >= 0),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE wisync.account_activation_tokens (
    account_id bigint PRIMARY KEY REFERENCES wisync.user_accounts(id),
    digest bytea NOT NULL UNIQUE CHECK (octet_length(digest) = 32),
    expires_at timestamptz NOT NULL
);

CREATE TABLE wisync.account_sessions (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    account_id bigint NOT NULL REFERENCES wisync.user_accounts(id),
    expires_at timestamptz NOT NULL
);
CREATE INDEX account_sessions_by_account ON wisync.account_sessions(account_id);
CREATE INDEX account_sessions_by_expiry ON wisync.account_sessions(expires_at);
