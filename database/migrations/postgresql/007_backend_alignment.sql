-- 007: 백엔드(back-end/)가 임시로 wisync_server 스키마(back-end/tables.sql)에 두는 값의 자리를 wisync에 만든다 (006 다음에 적용)
-- 근거: back-end/courses.py(생성·게시·점수), reviews.py(내용 확인·승인), tables.sql — 다른 팀원 담당
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       백엔드(back-end/store.py)는 켤 때 migrate를 실행하므로 이 파일도 자동으로 적용된다.
-- 되돌리기: database/rollback/postgresql_007_down.sql
--
-- 데이터를 지우거나 옮기지 않는다. 칼럼·테이블·제약을 더하고 제약 이름만 바꾼다.
-- 지금 백엔드가 쓰는 SQL은 그대로 동작한다(새 칼럼은 기본값이 있거나 비어 있어도 됨, 게시본 하나 검사는 커밋 때 함).
-- wisync_server의 값을 이쪽으로 옮기는 일은 백엔드가 쓰는 곳을 바꿀 때 함께 한다(매뉴얼 9.3절).
-- 기존 행에 채워지는 값: generations.manual_revision = 0(모름), content_results.details = '[]'.
-- 한 매뉴얼에 게시본(published_at 있음)이 둘 이상이면 아무것도 바꾸지 않고 오류로 멈춘다(매뉴얼 3.5절).

DO $$
DECLARE
    found bigint;
BEGIN
    SELECT count(*) INTO found FROM (
        SELECT manual_id FROM wisync.generations
        WHERE published_at IS NOT NULL GROUP BY manual_id HAVING count(*) > 1) AS twice;
    IF found > 0 THEN
        RAISE EXCEPTION '게시본이 둘 이상인 매뉴얼이 %개 있습니다. 매뉴얼마다 게시본을 하나만 남긴 뒤 다시 적용하세요.', found;
    END IF;
END $$;

-------------------------------------------------------------------------------
-- 1. 기존 테이블 칼럼 추가
-------------------------------------------------------------------------------

-- generations.manual_revision: 생성에 쓴 승인 내용의 manuals.revision (wisync_server.generation_work.revision)
-- 지금 백엔드는 이 칼럼 없이 INSERT하므로 기본값 0(모름)을 둔다. 서버는 값을 넣어야 한다.
ALTER TABLE wisync.generations
    ADD COLUMN manual_revision integer NOT NULL DEFAULT 0
        CONSTRAINT generations_manual_revision_check CHECK (manual_revision >= 0);

-- video_scenes 시작·끝 시각(초) (wisync_server.generation_work.scene_times의 [시작, 끝])
-- 둘 다 비거나 둘 다 있어야 한다.
ALTER TABLE wisync.video_scenes
    ADD COLUMN start_seconds numeric(8, 2),
    ADD COLUMN end_seconds numeric(8, 2),
    ADD CONSTRAINT video_scenes_seconds_check CHECK (
        (start_seconds IS NULL) = (end_seconds IS NULL)
        AND (start_seconds IS NULL OR (start_seconds >= 0 AND end_seconds >= start_seconds)));

-- content_results.details: 문항별 결과 목록 (wisync_server.result_details.details)
ALTER TABLE wisync.content_results
    ADD COLUMN details jsonb NOT NULL DEFAULT '[]'
        CONSTRAINT content_results_details_check CHECK (jsonb_typeof(details) = 'array');

-------------------------------------------------------------------------------
-- 2. 게시본 하나, 제약 이름 정리
-------------------------------------------------------------------------------

-- 매뉴얼당 게시본은 하나. 커밋할 때 검사한다(DEFERRABLE INITIALLY DEFERRED).
-- 백엔드는 한 트랜잭션에서 새 게시본에 published_at을 먼저 넣고 이전 게시본을 내리므로 문장마다 검사하면 막힌다.
-- "교체됨(replaced)" 상태는 두지 않는다(owner 결정). 백엔드는 wisync_server.generation_work.replaced에 둔다.
ALTER TABLE wisync.generations
    ADD CONSTRAINT generations_one_published EXCLUDE USING btree (manual_id WITH =)
        WHERE (published_at IS NOT NULL) DEFERRABLE INITIALLY DEFERRED;

-- 004에서 이름 없이 만든 CHECK 두 개에 뜻이 드러나는 이름을 붙인다.
ALTER TABLE wisync.generations RENAME CONSTRAINT generations_check TO generations_finished_check;
ALTER TABLE wisync.generations RENAME CONSTRAINT generations_check1 TO generations_published_check;

-- 003에서 칼럼 이름만 import_batch_id로 바꿔 남은 옛 제약 이름을 맞춘다.
ALTER TABLE wisync.exchange_receipt
    RENAME CONSTRAINT exchange_receipt_import_id_fkey TO exchange_receipt_import_batch_id_fkey;
ALTER TABLE wisync.exchange_receipt
    RENAME CONSTRAINT exchange_receipt_import_id_key TO exchange_receipt_import_batch_id_key;

-------------------------------------------------------------------------------
-- 3. 새 테이블: 승인 내용, 검토 기록 (wisync_server의 같은 이름 표와 칼럼이 같다)
-------------------------------------------------------------------------------

-- approved_outlines (PK (manual_id, revision)): 승인할 때의 outline. 영상·퀴즈는 이 내용으로 만든다
--   FK manual_id → manuals.manual_id (ON DELETE CASCADE: 작업을 지우면 함께 지움)
--   revision은 승인으로 올라간 manuals.revision 값(1 이상)
CREATE TABLE wisync.approved_outlines (
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision >= 1),
    outline jsonb NOT NULL CHECK (jsonb_typeof(outline) = 'array'),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (manual_id, revision)
);

-- review_logs (PK review_log_id): 내용 확인에서 누가 무엇을 바꿨는지 (결과물의 검수기록.csv)
--   FK manual_id → manuals.manual_id (ON DELETE CASCADE)  주된 부모
--   FK actor_account_id → user_accounts.account_id (ON DELETE RESTRICT)  참조(저장한 관리자)
--   action은 백엔드 reviews.py가 쓰는 낱말 그대로. step은 승인 줄에서 비어 있다.
CREATE TABLE wisync.review_logs (
    review_log_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision >= 1),
    actor_account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    action text NOT NULL CHECK (action IN ('단계 추가', '수정', '확인', '보류', '원문과 다른 값 확정', '승인')),
    step integer CHECK (step >= 1),
    title text NOT NULL DEFAULT '',
    item text NOT NULL DEFAULT '',
    old_value text NOT NULL DEFAULT '',
    new_value text NOT NULL DEFAULT '',
    reason text NOT NULL DEFAULT '',
    locator text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX review_logs_by_manual ON wisync.review_logs(manual_id, review_log_id);
CREATE INDEX review_logs_by_actor ON wisync.review_logs(actor_account_id);

-------------------------------------------------------------------------------
-- 4. 앱 역할 권한 (기존 grants 파일은 바꾸지 않는다)
--    백엔드는 켤 때 grants/exchange.sql, app.sql, directory_004.sql만 실행하므로 새 테이블 권한은 여기서 준다.
--    역할이 없으면(시험 DB 등) 건너뛴다. 기존 테이블에 더한 칼럼은 app.sql의 테이블 단위 권한에 이미 들어간다.
--    승인 내용과 검토 기록은 쌓기만 한다(UPDATE·DELETE 없음). 작업을 지우면 FK CASCADE로 함께 지워진다.
-------------------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wisync_app_runtime') THEN
        GRANT SELECT, INSERT ON wisync.approved_outlines, wisync.review_logs TO wisync_app_runtime;
        GRANT USAGE ON SEQUENCE wisync.review_logs_review_log_id_seq TO wisync_app_runtime;
    END IF;
END $$;
