-- 데이터베이스 담당의 구조(wisync)에 아직 자리가 없는 값만 담는 서버의 표. 서버를 켤 때 없으면 만든다.
-- wisync에 같은 자리가 생기면 그쪽으로 옮기고 여기서 지운다.
CREATE SCHEMA IF NOT EXISTS wisync_server;

-- 매뉴얼마다 하나: 원문에서 읽은 글, 예시 자료인지
CREATE TABLE IF NOT EXISTS wisync_server.manual_work (
    manual_id bigint PRIMARY KEY REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    mode text NOT NULL DEFAULT 'llm' CHECK (mode IN ('llm', 'sample')),
    sections jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(sections) = 'array')
);

-- 내용 확인을 저장한 횟수는 여기에 두다가 005에서 생긴 wisync.manuals.revision으로 옮겼다. 예전 표가 남아 있으면 한 번만 옮긴다
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'wisync_server' AND table_name = 'manual_work' AND column_name = 'revision') THEN
        UPDATE wisync.manuals m SET revision = w.revision FROM wisync_server.manual_work w WHERE w.manual_id = m.manual_id;
        ALTER TABLE wisync_server.manual_work DROP COLUMN revision;
    END IF;
END $$;

-- 승인할 때마다 하나: 승인한 내용 그대로. 영상과 퀴즈는 이 내용으로 만든다
CREATE TABLE IF NOT EXISTS wisync_server.approved_outlines (
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    revision integer NOT NULL,
    outline jsonb NOT NULL CHECK (jsonb_typeof(outline) = 'array'),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (manual_id, revision)
);

-- 내용 확인 기록: 누가 언제 무엇을 고치고, 보류하고, 승인했는지
CREATE TABLE IF NOT EXISTS wisync_server.review_logs (
    review_log_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    revision integer NOT NULL,
    actor_account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    action text NOT NULL,
    step integer,
    title text NOT NULL,
    item text NOT NULL,
    old_value text NOT NULL,
    new_value text NOT NULL,
    reason text NOT NULL,
    locator text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS review_logs_by_manual ON wisync_server.review_logs(manual_id);

-- 만든 교육 자료마다 하나: 어느 승인 내용으로 만들었는지, 새 자료로 바뀌었는지, 장면이 시작하고 끝나는 초
CREATE TABLE IF NOT EXISTS wisync_server.generation_work (
    generation_id bigint PRIMARY KEY REFERENCES wisync.generations(generation_id) ON DELETE CASCADE,
    revision integer NOT NULL,
    replaced boolean NOT NULL DEFAULT false,
    scene_times jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(scene_times) = 'object')
);

-- 퀴즈를 푼 기록마다 하나: 문제마다 고른 답과 정답
CREATE TABLE IF NOT EXISTS wisync_server.result_details (
    content_result_id bigint PRIMARY KEY REFERENCES wisync.content_results(content_result_id) ON DELETE CASCADE,
    details jsonb NOT NULL CHECK (jsonb_typeof(details) = 'array')
);

GRANT USAGE ON SCHEMA wisync_server TO wisync_app_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA wisync_server TO wisync_app_runtime;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA wisync_server TO wisync_app_runtime;
