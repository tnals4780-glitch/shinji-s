-- 012: 사원 번호와 관리자 ID를 동시에 등록해도 같은 로그인 값이 두 개 생기지 않게 한다 (011 다음에 적용)
-- 근거: owner 결정(2026-12-28, item 43) "만들기(표를 늘리지 않는 잠금 방식)" — DB 전체 검토 2차 오류 3, 3·4차 E3.
--   2026-12-28 owner가 레드팀 4차 상위 5건(③)으로 다시 요청. 처음 초안은 011 번호였으나 011을 장면 주의사항 칸이
--   먼저 써서 012로 다시 썼다(초안 백업: %LOCALAPPDATA%\shinji-s-backup\login-lock-draft-20261228-154004).
-- 문제: 로그인 칸 하나로 사원 번호와 관리자 ID를 함께 받으므로 004가 두 트리거로 서로 겹치지 않게 막는다.
--   그런데 두 트리거는 다른 표를 EXISTS로만 본다. 한쪽이 아직 커밋하지 않았으면 다른 쪽이 보지 못해
--   사원 번호 'Admin7'과 관리자 ID 'admin7'이 동시에 들어갈 수 있었다(임시 PG19에서 재현, check_postgres_012).
--   그러면 로그인과 CLI의 계정 찾기(사원 번호 = 값 OR 관리자 ID = lower(값))가 계정 두 개를 찾는다.
--   사원 번호를 고치는 경로(UPDATE OF employee_number, 백엔드 직원 정보 고치기)도 같은 빈틈이었다.
-- 고치는 방법: 표는 새로 만들지 않는다. 두 트리거 함수가 검사 전에 같은 로그인 값의 잠금을 잡는다.
--   잠금은 pg_advisory_xact_lock(824178411, hashtext(lower(값))): 트랜잭션이 끝나면(커밋·취소) 저절로 풀린다.
--   뒤에 온 쪽은 앞 트랜잭션이 끝날 때까지 기다린 뒤 검사하므로 앞에서 커밋한 값을 보고 거부한다.
--   앞 트랜잭션이 취소되면 뒤에 온 쪽은 그대로 성공한다.
-- 대소문자·정규화 정책은 004·accounts.py와 같다(바꾸지 않음):
--   관리자 ID는 소문자로만 저장(CHECK, accounts.normalize_admin_login이 strip().lower()),
--   사원 번호는 입력 그대로 저장(앞자리 0·대문자 보존)하고 겹침 검사만 lower(사원 번호) = 관리자 ID로 한다.
--   잠금 키도 그 비교 값(lower)으로 만들므로, 검사에서 같다고 보는 두 값은 반드시 같은 잠금을 잡는다.
-- 잠금 키 공간: 두 정수(int4, int4) 형식을 쓴다. PostgreSQL에서 이 형식은 한 정수(bigint) 형식과 키가 겹치지 않는다.
--   한 정수 형식: 마이그레이션 824178381(postgres.py LOCK_KEY와 되돌리기 파일), 백엔드 hashtext('wisync first admin'),
--   hashtext('wisync publish'), hashtext('wisync admins').
--   두 정수 형식: 백엔드 (hashtext('wisync quiz') = 33131188, 계정 번호)와 이 파일의 (824178411, 해시)뿐이라 첫 칸이 다르다.
--   서로 다른 로그인 값의 해시가 우연히 같으면 그 둘이 잠깐 차례로 처리될 뿐 결과는 같다.
-- 바뀌는 것: 함수 두 개의 본문만(CREATE OR REPLACE). 트리거·표·권한·데이터·오류 문구·SQLSTATE는 그대로다.
--   - wisync.user_accounts_guard(): 관리자 ID가 있을 때만 잠금(사원 가입은 잠그지 않음)
--   - wisync.employees_admin_id_guard(): 사원 번호를 넣거나 바꿀 때 잠금
-- 전제: 앱과 CLI는 READ COMMITTED(기본값)로 쓴다. REPEATABLE READ 이상에서는 기다린 뒤에도 앞 커밋을 보지 못하므로
--   사원·관리자 ID를 넣는 트랜잭션은 기본 격리 수준으로 둔다(지금 코드는 모두 기본값. 매뉴얼 3.8절).
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       백엔드(back-end/store.py)는 소유자 접속 주소가 있을 때 켜면서 migrate를 실행한다.
-- 되돌리기: database/rollback/postgresql_012_down.sql (함수 두 개를 011 상태 = 004의 본문으로 되돌린다)
-- [이미 겹친 값] 같은 로그인 값을 가진 사원 번호와 관리자 ID가 이미 있으면 아무것도 바꾸지 않고 멈춘다(매뉴얼 3.8절).
-- [주의] 012가 적용된 DB를 012 파일이 없는 코드로 켜면 "적용된 마이그레이션 파일이 변경되었거나 누락되었습니다."로
--   멈춘다. 012는 develop에 넣고 모든 팀원이 같은 날 받는다(매뉴얼 3.8절).

-------------------------------------------------------------------------------
-- 1. 이미 겹친 값 검사 (두 표를 잠근 뒤 본다. 검사와 함수 교체 사이에 새 값이 들어오지 못하게 한다)
-------------------------------------------------------------------------------
DO $$
DECLARE
    clashes text;
BEGIN
    LOCK TABLE wisync.employees, wisync.user_accounts IN SHARE ROW EXCLUSIVE MODE;
    SELECT string_agg(a.admin_login_id, ', ' ORDER BY a.admin_login_id) INTO clashes
    FROM wisync.user_accounts a
    JOIN wisync.employees e ON lower(e.employee_number) = a.admin_login_id;
    IF clashes IS NOT NULL THEN
        RAISE EXCEPTION '사원 번호와 같은 관리자 ID가 있어 아무것도 바꾸지 않았습니다: %. 백업(매뉴얼 11장)하고 한쪽을 정리한 뒤 다시 적용하세요(매뉴얼 3.8절).', clashes;
    END IF;
END $$;

-------------------------------------------------------------------------------
-- 2. 관리자 ID를 넣거나 바꿀 때: 같은 로그인 값의 잠금을 잡고 사원 번호와 비교 (나머지는 004와 같음)
-------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION wisync.user_accounts_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.employee_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM wisync.employees e
        WHERE e.employee_id = NEW.employee_id AND e.employment_status = 'employed'
    ) THEN
        RAISE EXCEPTION '등록된 재직 사원만 가입할 수 있습니다.' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.admin_login_id IS NOT NULL THEN
        -- 012: 같은 로그인 값의 사원 번호 등록이 끝날 때까지 기다린 뒤 본다
        PERFORM pg_advisory_xact_lock(824178411, hashtext(lower(NEW.admin_login_id)));
        IF EXISTS (
            SELECT 1 FROM wisync.employees e WHERE lower(e.employee_number) = NEW.admin_login_id
        ) THEN
            RAISE EXCEPTION '관리자 ID가 사원 번호와 같습니다.' USING ERRCODE = 'unique_violation';
        END IF;
    END IF;
    RETURN NEW;
END $$;

-------------------------------------------------------------------------------
-- 3. 사원 번호를 넣거나 바꿀 때: 같은 로그인 값의 잠금을 잡고 관리자 ID와 비교 (나머지는 004와 같음)
-------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION wisync.employees_admin_id_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    -- 012: 같은 로그인 값의 관리자 ID 생성이 끝날 때까지 기다린 뒤 본다
    PERFORM pg_advisory_xact_lock(824178411, hashtext(lower(NEW.employee_number)));
    IF EXISTS (SELECT 1 FROM wisync.user_accounts a WHERE a.admin_login_id = lower(NEW.employee_number)) THEN
        RAISE EXCEPTION '사원 번호가 관리자 ID와 같습니다.' USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END $$;
