-- 012_login_id_lock 되돌리기: 함수 두 개를 011 상태(004가 만든 본문 그대로)로 되돌리고 012 적용 기록 한 줄을 지운다.
-- 011 이하까지 되돌릴 때는 이 파일을 먼저 실행한다. 되돌리기는 높은 번호부터 한다(013 이상이 남아 있으면 멈춤).
-- 바뀌는 것: wisync.user_accounts_guard(), wisync.employees_admin_id_guard()의 본문만. 트리거·표·권한·데이터는 그대로다.
--   005~011은 두 함수를 바꾸지 않았으므로 011 상태의 본문 = 004의 본문이다.
-- 지우는 데이터가 없으므로 멈추는 데이터 검사는 없다.
-- [주의] 되돌린 뒤에는 사원 번호와 관리자 ID를 동시에 등록하면 같은 로그인 값이 둘 생길 수 있다(012 전과 같음).
-- [주의] 백엔드는 소유자 접속 주소가 있으면 켤 때 migrate를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 012가 다시 적용된다.
--   012 파일이 없는 코드로 바꾼 뒤 켠다.
-- 실행: 스키마 소유자로 대상 DB에서 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '012_login_id_lock.sql') THEN
        RAISE EXCEPTION '012가 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '012_login_id_lock.sql') THEN
        RAISE EXCEPTION '012 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
END $$;

-- 004_accounts_and_contents.sql의 본문 그대로
CREATE OR REPLACE FUNCTION wisync.user_accounts_guard() RETURNS trigger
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

-- 004_accounts_and_contents.sql의 본문 그대로
CREATE OR REPLACE FUNCTION wisync.employees_admin_id_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM wisync.user_accounts a WHERE a.admin_login_id = lower(NEW.employee_number)) THEN
        RAISE EXCEPTION '사원 번호가 관리자 ID와 같습니다.' USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END $$;

DELETE FROM wisync.schema_migrations WHERE name = '012_login_id_lock.sql';
COMMIT;
