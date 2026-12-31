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
-- AI가 만들며 남긴 메모(예: 원문과 맞지 않아 뺀 퀴즈 수, 검토 16번). 미리보기에서 관리자에게 보인다.
-- wisync.generations에는 이런 칸이 없어 database 담당 구조를 바꾸지 않고 여기에 둔다
ALTER TABLE wisync_server.generation_work ADD COLUMN IF NOT EXISTS note text NOT NULL DEFAULT '';
-- 영상만 다시 만들기(작업자 위치 반영): 퀴즈와 확인·빼기 결정을 옮겨 올 원래 자료. 원래 자료를 치우면 비운다
ALTER TABLE wisync_server.generation_work ADD COLUMN IF NOT EXISTS source_generation_id bigint
    REFERENCES wisync.generations(generation_id) ON DELETE SET NULL;
-- 이 자료의 영상을 만들 때 쓴 작업자 자리({단계 번호: [x, y]}, 관리자가 저장한 것만). 미리보기가 '다시 만들어야 반영돼요'를 판단한다
ALTER TABLE wisync_server.generation_work ADD COLUMN IF NOT EXISTS stands jsonb NOT NULL DEFAULT '{}'::jsonb;

-- 여기에 두던 영상 시청 기록은 008에서 생긴 wisync.video_watches로 옮겼다(database/docs/manual 9.4절). 예전 표가 남아 있으면 한 번만 옮긴다
DO $$
DECLARE
    missing bigint;
BEGIN
    IF to_regclass('wisync_server.video_views') IS NOT NULL AND to_regclass('wisync.video_watches') IS NOT NULL THEN
        LOCK TABLE wisync_server.video_views IN ACCESS EXCLUSIVE MODE;  -- 옮기는 사이에 예전 서버가 새로 적으면 함께 지워진다
        SELECT count(*) INTO missing FROM wisync_server.video_views v
        WHERE NOT EXISTS (SELECT 1 FROM wisync.contents c JOIN wisync.content_videos cv ON cv.content_id = c.content_id
                          WHERE c.generation_id = v.generation_id AND c.content_kind = 'video');
        IF missing > 0 THEN
            RAISE EXCEPTION '영상이 없는 생성의 시청 기록이 %줄 있어 아무것도 옮기지 않았습니다.', missing;
        END IF;
        INSERT INTO wisync.video_watches AS w (account_id, content_id, opened_at, seen_seconds, watched_at)
            SELECT v.account_id, c.content_id, v.opened_at,
                   CASE WHEN v.watched_at IS NULL THEN 0 ELSE coalesce(cv.duration_seconds, 0) END, v.watched_at
            FROM wisync_server.video_views v
            JOIN wisync.contents c ON c.generation_id = v.generation_id AND c.content_kind = 'video'
            JOIN wisync.content_videos cv ON cv.content_id = c.content_id
        ON CONFLICT (account_id, content_id) DO UPDATE
            SET opened_at = least(w.opened_at, EXCLUDED.opened_at),
                seen_seconds = greatest(w.seen_seconds, EXCLUDED.seen_seconds),
                watched_at = least(w.watched_at, EXCLUDED.watched_at);
        DROP TABLE wisync_server.video_views;
    END IF;
END $$;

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

-- 정답이 글이라 값으로 견줄 수 없는 퀴즈를 관리자가 확인한 기록(검토 5번). checked: 원문과 맞음, removed: 이 문제를 뺌.
-- 뺀 문제는 미리보기·학습·채점에 쓰지 않는다. 앱은 wisync.quiz_questions를 지울 권한이 없어 여기에 표시만 한다.
-- 자료(generations)를 지우면 문제와 함께 지워진다
CREATE TABLE IF NOT EXISTS wisync_server.quiz_checks (
    question_id bigint PRIMARY KEY REFERENCES wisync.quiz_questions(question_id) ON DELETE CASCADE,
    decision text NOT NULL CHECK (decision IN ('checked', 'removed')),
    account_id bigint REFERENCES wisync.user_accounts(account_id) ON DELETE SET NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);

-- 관리자 승인을 기다리는 직원 가입(검토 20번). 가입하면 계정은 status='disabled'로 만들고 여기에 넣는다.
-- 여기에 있으면 로그인에서 "승인을 기다리고 있어요"로 정지와 구분한다. 승인하면 active로 바꾸고 지운다.
-- wisync.user_accounts.status에는 004부터 'pending'이 없어 database 담당 구조를 바꾸지 않고 여기에 둔다
CREATE TABLE IF NOT EXISTS wisync_server.signup_requests (
    account_id bigint PRIMARY KEY REFERENCES wisync.user_accounts(account_id) ON DELETE CASCADE,
    requested_at timestamptz NOT NULL DEFAULT now(),
    place text NOT NULL DEFAULT ''  -- 가입한 PC의 주소
);
-- 가입 거절: 승인을 기다리는 계정만 지운다. 앱은 user_accounts를 지울 권한이 없어 이 함수만 쓰게 한다.
-- 사원 등록은 남으므로 그 번호로 다시 가입할 수 있다
CREATE OR REPLACE FUNCTION wisync_server.reject_signup(target bigint) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH gone AS (
        DELETE FROM wisync.user_accounts a USING wisync_server.signup_requests r
        WHERE a.account_id = target AND r.account_id = a.account_id AND a.status = 'disabled'
        RETURNING 1)
    SELECT count(*) > 0 FROM gone
$$;
REVOKE ALL ON FUNCTION wisync_server.reject_signup(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION wisync_server.reject_signup(bigint) TO wisync_app_runtime;

GRANT USAGE ON SCHEMA wisync_server TO wisync_app_runtime;
-- 퀴즈 확인과 가입 요청만 앱에서 직접 지운다.
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA wisync_server TO wisync_app_runtime;
REVOKE DELETE ON ALL TABLES IN SCHEMA wisync_server FROM wisync_app_runtime;
GRANT DELETE ON wisync_server.quiz_checks, wisync_server.signup_requests TO wisync_app_runtime;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA wisync_server TO wisync_app_runtime;
