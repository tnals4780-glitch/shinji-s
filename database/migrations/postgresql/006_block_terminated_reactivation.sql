-- 006: 퇴사자 계정 재활성화 차단 (005 다음에 적용)
-- 퇴사한 사원(employees.employment_status <> 'employed')의 계정은 status를 'active'로 바꿀 수 없다.
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
-- 되돌리기: database/rollback/postgresql_006_down.sql (무손실: 트리거·함수만 지움)
--
-- 데이터를 바꾸지 않는다. 이미 "퇴사자인데 active"인 계정이 있으면 아무것도 바꾸지 않고 오류로 멈춘다.
-- 운영자가 해당 계정을 먼저 정지(cli disable)한 뒤 다시 적용한다. 확인 SQL은 매뉴얼 3.4절.
-- 새 테이블·칼럼이 없으므로 grants 파일은 바꾸지 않는다.

DO $$
DECLARE
    found bigint;
BEGIN
    SELECT count(*) INTO found
    FROM wisync.user_accounts a
    JOIN wisync.employees e ON e.employee_id = a.employee_id
    WHERE a.status = 'active' AND e.employment_status <> 'employed';
    IF found > 0 THEN
        RAISE EXCEPTION '퇴사한 사원의 계정 %개가 아직 사용 중(active)입니다. 먼저 disable 명령으로 정지한 뒤 다시 적용하세요.', found;
    END IF;
END $$;

-- 계정을 active로 바꾸거나 active로 둔 채 수정할 때, 사원 계정이면 재직 중인지 확인한다.
-- 관리자 ID 계정(employee_id IS NULL)은 검사하지 않는다. 새 계정(INSERT)은 004의 user_accounts_guard가 막는다.
CREATE FUNCTION wisync.user_accounts_active_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM wisync.employees e
        WHERE e.employee_id = NEW.employee_id AND e.employment_status = 'employed'
    ) THEN
        RAISE EXCEPTION '퇴사한 사원의 계정은 다시 사용할 수 없습니다.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER user_accounts_active_guard BEFORE UPDATE OF status ON wisync.user_accounts
    FOR EACH ROW WHEN (NEW.status = 'active' AND NEW.employee_id IS NOT NULL)
    EXECUTE FUNCTION wisync.user_accounts_active_guard();
