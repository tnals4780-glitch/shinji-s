-- 011_video_scene_caution 되돌리기: 011이 더한 칼럼 video_scenes.caution을 지우고 011 적용 기록 한 줄을 지운다.
-- 010 이하까지 되돌릴 때는 이 파일을 먼저 실행한다. 되돌리기는 높은 번호부터 한다(012 이상이 남아 있으면 멈춤).
-- 빈 글이 아닌 주의사항이 하나라도 있으면 아무것도 지우지 않고 멈춘다(안전 주의사항은 다시 만들 수 없는 업무 내용).
--   남겨야 하면 먼저 백업(매뉴얼 11장)하고, 지울지는 별도 승인을 받는다. 승인 뒤 빈 글로 바꾸고 다시 실행한다.
-- 모두 빈 글이면 잃는 값이 없다(다시 적용하면 모든 장면이 다시 빈 글에서 시작).
-- 권한은 표 단위라 따로 지울 것이 없다.
-- [주의] 백엔드는 켤 때 migrate를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 011이 다시 적용된다.
--   011 파일이 없는 코드로 바꾼 뒤 켠다. 백엔드가 caution을 쓰기 시작한 뒤라면 그 코드도 함께 되돌려야 한다.
-- 실행: 스키마 소유자로 대상 DB에서 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
DECLARE
    kept bigint;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '011_video_scene_caution.sql') THEN
        RAISE EXCEPTION '011이 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '011_video_scene_caution.sql') THEN
        RAISE EXCEPTION '011 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
    -- 세고 지우는 사이에 주의사항이 들어오지 않게 표를 잠근다
    LOCK TABLE wisync.video_scenes IN ACCESS EXCLUSIVE MODE;
    SELECT count(*) INTO kept FROM wisync.video_scenes WHERE caution <> '';
    IF kept > 0 THEN
        RAISE EXCEPTION '주의사항(video_scenes.caution)이 적힌 장면이 %개 있어 되돌리지 않았습니다. 백업과 승인 뒤 정리하고 다시 실행하세요(매뉴얼 3.2절).', kept;
    END IF;
END $$;

ALTER TABLE wisync.video_scenes DROP COLUMN caution;

DELETE FROM wisync.schema_migrations WHERE name = '011_video_scene_caution.sql';
COMMIT;
