-- 003_key_names 되돌리기(무손실): 이름만 되돌리고 003 적용 기록 한 줄을 지운다. 업무 행은 그대로다.
-- 열 권한과 시퀀스는 이름 변경을 따라가므로 권한을 다시 줄 필요가 없다.
-- 실행: psql -v ON_ERROR_STOP=1 -f database/rollback/postgresql_003_down.sql (스키마 소유자, 대상 DB)
-- 이후 이전 코드(bcdca4f 이전 grants/directory.sql 포함)로 전환한다. 자세한 순서: database/docs/EMPLOYEE_DIRECTORY.md
-- 003이 적용되지 않았거나 더 높은 번호(004 이후)가 남아 있으면 아무것도 바꾸지 않고 멈춘다. 되돌리기는 높은 번호부터 한다.
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '003_key_names.sql') THEN
        RAISE EXCEPTION '003이 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '003_key_names.sql') THEN
        RAISE EXCEPTION '003 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
END $$;

ALTER TABLE wisync.roles RENAME COLUMN role_code TO code;
ALTER TABLE wisync.exchange_receipt RENAME COLUMN import_batch_id TO import_id;
ALTER TABLE wisync.employee_import_batches RENAME COLUMN import_batch_id TO id;
ALTER TABLE wisync.user_accounts RENAME COLUMN account_id TO id;
ALTER TABLE wisync.employees RENAME COLUMN employee_id TO id;
ALTER TABLE wisync.departments RENAME COLUMN department_id TO id;
DELETE FROM wisync.schema_migrations WHERE name = '003_key_names.sql';
COMMIT;
