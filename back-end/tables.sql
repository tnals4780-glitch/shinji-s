-- 데이터베이스 담당의 구조(wisync)에 아직 자리가 없는 값만 담는 서버의 표. 서버를 켤 때 없으면 만든다.
-- 운영 데이터베이스에서는 서버가 실행하지 않는다. 스키마 소유자가 한 묶음(psql -1)으로 실행한다: front-end/README.md의 "운영 데이터베이스에 반영하기"
-- wisync에 같은 자리가 생기면 그쪽으로 옮기고 여기서 지운다.
CREATE SCHEMA IF NOT EXISTS wisync_server;

-- 매뉴얼마다 하나: 원문에서 읽은 글, 예시 자료인지
CREATE TABLE IF NOT EXISTS wisync_server.manual_work (
    manual_id bigint PRIMARY KEY REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    mode text NOT NULL DEFAULT 'llm' CHECK (mode IN ('llm', 'sample')),
    sections jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(sections) = 'array')
);
-- 관리자가 지운 때와 사람. 지운 매뉴얼은 화면에서만 빼고 학습 기록과 자료는 남긴다
ALTER TABLE wisync_server.manual_work
    ADD COLUMN IF NOT EXISTS deleted_at timestamptz,
    ADD COLUMN IF NOT EXISTS deleted_by bigint REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT;

-- 내용 확인을 저장한 횟수는 여기에 두다가 005에서 생긴 wisync.manuals.revision으로 옮겼다. 예전 표가 남아 있으면 한 번만 옮긴다
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'wisync_server' AND table_name = 'manual_work' AND column_name = 'revision') THEN
        UPDATE wisync.manuals m SET revision = w.revision FROM wisync_server.manual_work w WHERE w.manual_id = m.manual_id;
        ALTER TABLE wisync_server.manual_work DROP COLUMN revision;
    END IF;
END $$;

-- 만든 교육 자료마다 하나: 새 자료로 바뀌었는지
CREATE TABLE IF NOT EXISTS wisync_server.generation_work (
    generation_id bigint PRIMARY KEY REFERENCES wisync.generations(generation_id) ON DELETE CASCADE,
    replaced boolean NOT NULL DEFAULT false
);

-- 직원이 교육영상을 처음 연 때와 끝까지 본 때. 끝까지 봐야 퀴즈를 풀 수 있다
CREATE TABLE IF NOT EXISTS wisync_server.video_views (
    account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE CASCADE,
    generation_id bigint NOT NULL REFERENCES wisync.generations(generation_id) ON DELETE CASCADE,
    opened_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    watched_at timestamptz,
    PRIMARY KEY (account_id, generation_id)
);

-- 여기에 두던 승인 내용, 내용 확인 기록, 만든 자료의 저장 번호와 장면 시간, 문제별 결과는 007에서 생긴 wisync의 자리로 옮겼다.
-- 예전 표가 남아 있으면 한 번만 옮긴다. 한 묶음이라 하나라도 못 옮기면 아무것도 지우지 않는다
DO $$
BEGIN
    IF to_regclass('wisync_server.approved_outlines') IS NOT NULL THEN
        INSERT INTO wisync.approved_outlines(manual_id, revision, outline, created_at)
            SELECT manual_id, revision, outline, created_at FROM wisync_server.approved_outlines;
        DROP TABLE wisync_server.approved_outlines;
    END IF;
    IF to_regclass('wisync_server.review_logs') IS NOT NULL THEN
        INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action, step, title, item,
                                       old_value, new_value, reason, locator, created_at)
            SELECT manual_id, revision, actor_account_id, action, step, title, item, old_value, new_value, reason, locator, created_at
            FROM wisync_server.review_logs ORDER BY review_log_id;
        DROP TABLE wisync_server.review_logs;
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'wisync_server' AND table_name = 'generation_work' AND column_name = 'scene_times') THEN
        UPDATE wisync.generations g SET manual_revision = w.revision
            FROM wisync_server.generation_work w WHERE w.generation_id = g.generation_id;
        UPDATE wisync.video_scenes s SET start_seconds = (w.scene_times -> s.scene_no::text ->> 0)::numeric,
                                         end_seconds = (w.scene_times -> s.scene_no::text ->> 1)::numeric
            FROM wisync.contents c JOIN wisync_server.generation_work w ON w.generation_id = c.generation_id
            WHERE c.content_id = s.content_id AND w.scene_times ? s.scene_no::text;
        ALTER TABLE wisync_server.generation_work DROP COLUMN revision, DROP COLUMN scene_times;
    END IF;
    IF to_regclass('wisync_server.result_details') IS NOT NULL THEN
        UPDATE wisync.content_results r SET details = d.details
            FROM wisync_server.result_details d WHERE d.content_result_id = r.content_result_id;
        DROP TABLE wisync_server.result_details;
    END IF;
END $$;

-- 검색 시 현재 단계의 본문과 모델이 일치하는 벡터만 재사용한다.
CREATE TABLE IF NOT EXISTS wisync_server.step_embeddings (
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    step_no integer NOT NULL CHECK (step_no > 0),
    text_hash text NOT NULL,
    model_digest text NOT NULL,
    embedding real[] NOT NULL CHECK (cardinality(embedding) > 0),
    PRIMARY KEY (manual_id, step_no)
);

GRANT USAGE ON SCHEMA wisync_server TO wisync_app_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA wisync_server TO wisync_app_runtime;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA wisync_server TO wisync_app_runtime;
