-- 007_backend_alignment 되돌리기: 007이 더한 칼럼·테이블·제약을 지우고 제약 이름을 되돌린 뒤 007 적용 기록 한 줄을 지운다.
-- 006·005·004까지 되돌릴 때는 이 파일을 먼저 실행한다. 되돌리기는 높은 번호부터 한다(008 이상이 남아 있으면 멈춤).
-- 승인 내용(approved_outlines)이나 검토 기록(review_logs)에 행이 하나라도 있으면 아무것도 지우지 않고 멈춘다.
--   기록을 남겨야 하면 먼저 백업(매뉴얼 11장, DB 전체)하고, 지울지는 별도 승인을 받는다.
-- [주의] 아래 칼럼 값은 사라지고 다시 적용해도 돌아오지 않는다(다시 적용하면 0·'[]'·NULL에서 시작).
--   generations.manual_revision, video_scenes.start_seconds·end_seconds, content_results.details
-- [주의] 백엔드는 켤 때 migrate를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 007이 다시 적용된다.
--   007 파일이 없는 코드로 바꾼 뒤 켠다.
-- 실행: 스키마 소유자로 대상 DB에서 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '007_backend_alignment.sql') THEN
        RAISE EXCEPTION '007이 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '007_backend_alignment.sql') THEN
        RAISE EXCEPTION '007 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.approved_outlines) OR EXISTS (SELECT 1 FROM wisync.review_logs) THEN
        RAISE EXCEPTION '승인 내용 또는 검토 기록이 남아 있어 되돌리지 않았습니다. 백업과 승인 뒤 정리하고 다시 실행하세요.';
    END IF;
END $$;

DROP TABLE wisync.review_logs, wisync.approved_outlines;

ALTER TABLE wisync.exchange_receipt
    RENAME CONSTRAINT exchange_receipt_import_batch_id_key TO exchange_receipt_import_id_key;
ALTER TABLE wisync.exchange_receipt
    RENAME CONSTRAINT exchange_receipt_import_batch_id_fkey TO exchange_receipt_import_id_fkey;
ALTER TABLE wisync.generations RENAME CONSTRAINT generations_published_check TO generations_check1;
ALTER TABLE wisync.generations RENAME CONSTRAINT generations_finished_check TO generations_check;
ALTER TABLE wisync.generations DROP CONSTRAINT generations_one_published;

ALTER TABLE wisync.content_results DROP COLUMN details;
ALTER TABLE wisync.video_scenes DROP CONSTRAINT video_scenes_seconds_check,
    DROP COLUMN start_seconds, DROP COLUMN end_seconds;
ALTER TABLE wisync.generations DROP COLUMN manual_revision;

DELETE FROM wisync.schema_migrations WHERE name = '007_backend_alignment.sql';
COMMIT;
