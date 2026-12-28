-- 005_manual_revision 되돌리기: revision 칼럼과 005 적용 기록 한 줄만 지운다.
-- 004까지 되돌릴 때는 이 파일을 먼저 실행한다.
-- 006 이상이 남아 있으면 멈춘다. 되돌리기 순서는 007 → 006 → 005 → 004다.
-- [주의] 지운 revision 값은 돌아오지 않는다. 다시 적용하면 모든 행이 0에서 시작한다.
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '005_manual_revision.sql') THEN
        RAISE EXCEPTION '005가 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '005_manual_revision.sql') THEN
        RAISE EXCEPTION '005 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요(007 → 006 → 005 → 004).';
    END IF;
END $$;

ALTER TABLE wisync.manuals DROP COLUMN revision;
DELETE FROM wisync.schema_migrations WHERE name = '005_manual_revision.sql';
COMMIT;
