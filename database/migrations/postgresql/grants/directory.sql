-- DBA provisions these two NOLOGIN roles and assigns them to separate logins.
-- Run after the migration as the schema owner, in the target database.
-- Column names follow migration 003. Identity sequences keep their original *_id_seq names.
BEGIN;
GRANT USAGE ON SCHEMA wisync TO wisync_directory_operator, wisync_auth_runtime;

GRANT SELECT, INSERT, UPDATE ON wisync.departments, wisync.employees, wisync.user_accounts
    TO wisync_directory_operator;
GRANT SELECT ON wisync.roles TO wisync_directory_operator;
GRANT SELECT, INSERT ON wisync.account_roles, wisync.employee_import_batches
    TO wisync_directory_operator;
GRANT SELECT, INSERT, UPDATE, DELETE ON wisync.account_activation_tokens TO wisync_directory_operator;
GRANT SELECT, DELETE ON wisync.account_sessions TO wisync_directory_operator;
GRANT USAGE ON SEQUENCE wisync.departments_id_seq, wisync.employees_id_seq,
    wisync.user_accounts_id_seq, wisync.employee_import_batches_id_seq TO wisync_directory_operator;

GRANT SELECT (employee_id, employment_status) ON wisync.employees TO wisync_auth_runtime;
GRANT SELECT (account_id, employee_id, login_id, password_hash, status)
    ON wisync.user_accounts TO wisync_auth_runtime;
GRANT SELECT ON wisync.account_roles TO wisync_auth_runtime;
GRANT SELECT, INSERT ON wisync.account_sessions TO wisync_auth_runtime;
COMMIT;
