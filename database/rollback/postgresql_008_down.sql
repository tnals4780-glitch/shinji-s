-- 008_video_watches 되돌리기: 008이 만든 표(인덱스·권한 포함)를 지우고 008 적용 기록 한 줄을 지운다.
-- 더 낮은 번호까지 되돌릴 때는 이 파일을 먼저 실행한다. 되돌리기는 높은 번호부터 한다.
-- 시청 기록(video_watches)에 행이 하나라도 있으면 아무것도 지우지 않고 멈춘다.
--   기록을 남겨야 하면 먼저 백업(매뉴얼 11장)하고, 지울지는 별도 승인을 받는다.
-- [주의] 백엔드는 켤 때 migrate를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 008이 다시 적용된다.
--   008 파일이 없는 코드로 바꾼 뒤 켠다.
-- 실행: 스키마 소유자로 대상 DB에서 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '008_video_watches.sql') THEN
        RAISE EXCEPTION '008이 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '008_video_watches.sql') THEN
        RAISE EXCEPTION '008 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.video_watches) THEN
        RAISE EXCEPTION '시청 기록이 남아 있어 되돌리지 않았습니다. 백업과 승인 뒤 정리하고 다시 실행하세요.';
    END IF;
END $$;

DROP TABLE wisync.video_watches;

DELETE FROM wisync.schema_migrations WHERE name = '008_video_watches.sql';
COMMIT;
