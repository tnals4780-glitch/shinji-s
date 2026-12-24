-- 006_block_terminated_reactivation 되돌리기(무손실): 트리거와 함수를 지우고 006 적용 기록 한 줄을 지운다.
-- 업무 행은 그대로다. 되돌린 뒤에는 퇴사자 계정도 다시 active로 바꿀 수 있으니 운영자가 주의한다.
-- 005·004까지 되돌릴 때는 이 파일을 먼저 실행한 다음 postgresql_005_down.sql, postgresql_004_down.sql 순서로 실행한다.
-- 007이 남아 있으면 멈춘다. 먼저 postgresql_007_down.sql을 실행한다(되돌리기 순서 007 → 006 → 005 → 004).
-- 실행: 스키마 소유자로 대상 DB에서 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '006_block_terminated_reactivation.sql') THEN
        RAISE EXCEPTION '006이 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '006_block_terminated_reactivation.sql') THEN
        RAISE EXCEPTION '006 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요(007 → 006 → 005 → 004).';
    END IF;
END $$;

DROP TRIGGER user_accounts_active_guard ON wisync.user_accounts;
DROP FUNCTION wisync.user_accounts_active_guard();

DELETE FROM wisync.schema_migrations WHERE name = '006_block_terminated_reactivation.sql';
COMMIT;
