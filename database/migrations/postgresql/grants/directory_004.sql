-- 004 이후 사원 디렉터리 운영자(wisync_directory_operator) 권한. 004 적용 뒤 스키마 소유자가 실행합니다.
-- 004 이후에는 grants/directory.sql을 다시 실행하지 마세요(지운 테이블·칼럼을 가리켜 실패합니다).
-- 운영자는 사원·부서 반입, 비밀번호 초기화, 이용 정지·해제, 퇴사 처리, 미가입 사원 지우기만 합니다.
-- 계정 생성과 역할 변경은 할 수 없습니다(서버 관리자 ID는 스키마 소유자만 생성).
BEGIN;
-- 001 시절의 user_accounts 전체 INSERT·UPDATE 권한을 회수하고 필요한 칼럼만 다시 줍니다.
REVOKE INSERT, UPDATE ON wisync.user_accounts FROM wisync_directory_operator;
-- 004 이후 쓰지 않는 이전 인증 역할의 권한(001 grants/directory.sql)도 회수합니다. 역할이 없으면 건너뜁니다.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wisync_auth_runtime') THEN
        REVOKE ALL ON wisync.user_accounts, wisync.employees, wisync.account_sessions FROM wisync_auth_runtime;
    END IF;
END $$;

GRANT USAGE ON SCHEMA wisync TO wisync_directory_operator;
GRANT SELECT, INSERT, UPDATE ON wisync.departments, wisync.employees TO wisync_directory_operator;
-- 잘못 등록한 미가입 사원 지우기(2026-12-28). 가입한 사원은 user_accounts FK(ON DELETE RESTRICT, 23001)가,
-- 기업 파일로 반입한 사원은 exchange_identity FK(NO ACTION, 23503)가 막습니다. 부서·다른 표의 DELETE는 주지 않습니다.
GRANT DELETE ON wisync.employees TO wisync_directory_operator;
GRANT SELECT ON wisync.roles TO wisync_directory_operator;
GRANT SELECT, INSERT ON wisync.employee_import_batches TO wisync_directory_operator;
GRANT SELECT (account_id, employee_id, admin_login_id, role_code, status, must_change_password,
    created_at, last_login_at) ON wisync.user_accounts TO wisync_directory_operator;
GRANT UPDATE (password_hash, must_change_password, status) ON wisync.user_accounts TO wisync_directory_operator;
GRANT SELECT, DELETE ON wisync.account_sessions TO wisync_directory_operator;
GRANT USAGE ON SEQUENCE wisync.departments_id_seq, wisync.employees_id_seq,
    wisync.employee_import_batches_id_seq TO wisync_directory_operator;
COMMIT;
