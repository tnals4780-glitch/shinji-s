-- 013_manual_pictures 되돌리기: 013이 만든 표 wisync.manual_pictures(권한·시퀀스 포함)를 지우고 013 적용 기록 한 줄을 지운다.
-- 012 이하까지 되돌릴 때는 이 파일을 먼저 실행한다. 되돌리기는 높은 번호부터 한다(014 이상이 남아 있으면 멈춤).
-- 그림 줄(manual_pictures)이 하나라도 있으면 아무것도 지우지 않고 멈춘다.
--   그림 자리는 관리자가 확인하고 고친 업무 내용이고, 승인한 outline이 그 번호를 가리킬 수 있다.
--   남겨야 하면 먼저 백업(매뉴얼 11장)하고, 지울지는 별도 승인을 받는다.
-- 권한(grants/app.sql이 준 SELECT·INSERT와 시퀀스 USAGE)은 DROP TABLE이 함께 지운다.
--   grants/app.sql의 manual_pictures 블록은 표가 없으면 건너뛴다.
-- [주의] 백엔드는 소유자 접속 주소가 있으면 켤 때 migrate를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 013이 다시 적용된다.
--   013 파일이 없는 코드로 바꾼 뒤 켠다. 백엔드가 이 표를 쓰기 시작한 뒤라면 그 코드도 함께 되돌려야 한다.
-- 실행: 스키마 소유자로 대상 DB에서 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
DECLARE
    kept bigint;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '013_manual_pictures.sql') THEN
        RAISE EXCEPTION '013이 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '013_manual_pictures.sql') THEN
        RAISE EXCEPTION '013 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
    -- 세고 지우는 사이에 그림 줄이 들어오지 않게 표를 잠근다
    LOCK TABLE wisync.manual_pictures IN ACCESS EXCLUSIVE MODE;
    SELECT count(*) INTO kept FROM wisync.manual_pictures;
    IF kept > 0 THEN
        RAISE EXCEPTION '그림 줄(manual_pictures)이 %개 있어 되돌리지 않았습니다. 백업과 승인 뒤 정리하고 다시 실행하세요(매뉴얼 3.9절).', kept;
    END IF;
END $$;

DROP TABLE wisync.manual_pictures;

DELETE FROM wisync.schema_migrations WHERE name = '013_manual_pictures.sql';
COMMIT;
