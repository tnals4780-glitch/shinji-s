-- 010: 쓰는 코드가 없는 표 wisync.step_embeddings(009)를 지운다 (009 다음에 적용)
-- 근거: owner 결정(2026-12-28, 'DB 정리' 일, DB 전체 검토 M2의 A, "푸시된 010을 임베딩 표만 지우게 고치기")
--   - 단계 임베딩은 AI가 이미 쓰는 wisync_server.step_embeddings에 둔다(ai/ai/hybrid.py:55,73, back-end/tables.sql — 다른 팀원 담당).
--   - wisync.step_embeddings는 origin/develop(9ccbbaa)의 백엔드·AI·화면 어디에서도 읽거나 쓰지 않는다(시험 파일만 씀, 2026-12-28 검색).
--   - 008의 wisync.video_watches는 지우지 않는다. 9ccbbaa(PR #60)부터 백엔드가 쓴다(courses.py, tables.sql, check_db.py).
-- 함께 사라지는 것: 표의 PK, CHECK(해시·지문 모양, 숫자 목록 검사), FK, 앱 역할 권한. DROP TABLE이 함께 지운다.
-- 권한: 이 파일에는 GRANT를 넣지 않는다(DB 전체 검토 M5: 010부터 앱 권한은 grants/app.sql에만 둔다).
--       grants/app.sql의 step_embeddings 블록은 to_regclass 검사로 표가 없으면 건너뛴다.
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       백엔드(back-end/store.py)는 켤 때 migrate를 실행하므로 개발·시험 DB에서는 이 파일도 자동으로 적용된다.
-- 되돌리기: database/rollback/postgresql_010_down.sql (009가 만든 모양 그대로 다시 만든다. 값은 돌아오지 않는다)
--
-- [데이터 보호] 표에 행이 있으면 아무것도 바꾸지 않고 오류로 멈춘다(migrate 전체가 취소됨).
--   백엔드를 켤 때 이 오류가 나면 서버가 켜지지 않는다. 안내 문구대로 백업하고 승인을 받아 행을 정리한 뒤 다시 켠다.
-- [주의] 010이 적용된 DB를 010 파일이 없는 코드로 켜면
--   "적용된 마이그레이션 파일이 변경되었거나 누락되었습니다." 오류로 멈춘다(내장 서버는 모든 작업 폴더가 같이 쓴다).
--   010은 develop에 넣고 모든 팀원이 같은 날 받는다(매뉴얼 3.6절).

-------------------------------------------------------------------------------
-- 1. 행 검사 (표를 잠근 뒤 센다. 검사와 지우기 사이에 줄이 들어오지 못하게 한다)
-------------------------------------------------------------------------------
DO $$
DECLARE
    embeddings bigint;
BEGIN
    IF to_regclass('wisync.step_embeddings') IS NULL THEN
        RAISE EXCEPTION '009가 만든 표 wisync.step_embeddings가 없습니다. 손으로 지운 DB인지 확인하세요(매뉴얼 3.6절).';
    END IF;
    LOCK TABLE wisync.step_embeddings IN ACCESS EXCLUSIVE MODE;
    SELECT count(*) INTO embeddings FROM wisync.step_embeddings;
    IF embeddings > 0 THEN
        RAISE EXCEPTION '단계 임베딩(wisync.step_embeddings)에 %줄이 남아 있어 아무것도 바꾸지 않았습니다. 백업(매뉴얼 11장)하고 승인을 받아 행을 지운 뒤 다시 적용하세요(매뉴얼 3.6절).', embeddings;
    END IF;
END $$;

-------------------------------------------------------------------------------
-- 2. 표 지우기 (제약·권한도 함께 지워진다. 이 표를 참조하는 다른 표는 없다)
-------------------------------------------------------------------------------
DROP TABLE wisync.step_embeddings;
