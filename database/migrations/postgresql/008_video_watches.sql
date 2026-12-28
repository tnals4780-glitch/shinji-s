-- 008: 영상 시청 기록과 시청 위치의 자리를 wisync에 만든다 (007 다음에 적용)
-- 근거: owner 요청(2026-12-24) "기록과 시청 위치를 저장할 자리가 필요"
--       back-end/courses.py(영상 연 때, 끝까지 본 때, 끝까지 봐야 퀴즈), tables.sql의 wisync_server.video_views,
--       front-end/pages/prototype/screens/pkg.js(본 곳까지만 옮기기: seen, 끝까지 봄: watched) — 다른 팀원 담당
--       화면의 "이어 보기" 버튼(pkg.js:158)은 퀴즈·게임으로 넘어가는 버튼이라 위치와 상관없다.
--       position_seconds(이어 볼 위치)는 지금 쓰는 화면이 없고, owner 요청으로 미리 둔 칸이다.
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       백엔드(back-end/store.py)는 켤 때 migrate를 실행하므로 개발·시험 DB에서는 이 파일도 자동으로 적용된다.
-- 되돌리기: database/rollback/postgresql_008_down.sql
--
-- 새 테이블 하나만 만든다. 기존 데이터를 지우거나 옮기지 않는다.
-- wisync_server.video_views의 값을 이쪽으로 옮기는 일은 백엔드가 쓰는 곳을 바꿀 때 함께 한다(매뉴얼 9.4절).
-- 지금 백엔드의 SQL은 이 파일 뒤에도 그대로 동작한다(wisync_server.video_views를 건드리지 않음).

-------------------------------------------------------------------------------
-- 1. 새 테이블: 영상 시청 기록 (사람 한 명 × 영상 하나 = 한 줄)
-------------------------------------------------------------------------------

-- video_watches (PK (account_id, content_id)): 직원이 영상을 처음 연 때, 이어 볼 위치, 본 곳의 끝, 끝까지 본 때
--   FK content_id → content_videos.content_id (ON DELETE CASCADE)  주된 부모(영상을 지우면 함께 지움)
--   FK account_id → user_accounts.account_id (ON DELETE RESTRICT)  참조(시청 기록이 있는 계정은 지울 수 없음)
--   위치는 영상 처음부터의 초(numeric(8,2), content_videos.duration_seconds와 같은 형식). 0 이상
--   position_seconds: 마지막으로 보던 곳(다시 열면 여기서 이어 봄)
--   seen_seconds: 처음 볼 때 끊기지 않고 본 곳의 끝(아직 안 본 곳으로 건너뛰지 못하게 하는 기준)
--   watched_at: 끝까지 본 때(비어 있으면 아직). 처음 연 때보다 앞설 수 없다
CREATE TABLE wisync.video_watches (
    account_id bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    content_id bigint NOT NULL REFERENCES wisync.content_videos(content_id) ON DELETE CASCADE,
    opened_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    position_seconds numeric(8, 2) NOT NULL DEFAULT 0 CHECK (position_seconds >= 0),
    seen_seconds numeric(8, 2) NOT NULL DEFAULT 0 CHECK (seen_seconds >= 0),
    watched_at timestamptz,
    PRIMARY KEY (account_id, content_id),
    CONSTRAINT video_watches_watched_check CHECK (watched_at IS NULL OR watched_at >= opened_at)
);
-- PK가 account_id로 시작하므로 "이 사람이 본 영상"은 PK로 찾는다. 영상 쪽(영상 삭제 CASCADE, 영상별 집계)은 이 인덱스로 찾는다.
CREATE INDEX video_watches_by_content ON wisync.video_watches(content_id);

-------------------------------------------------------------------------------
-- 2. 앱 역할 권한
--    역할이 없으면(시험 DB 등) 건너뛴다. 역할을 나중에 만들었으면 grants/app.sql을 다시 실행한다(같은 권한).
--    처음 연 때(opened_at)와 누구·어느 영상인지는 바꿀 수 없다. 위치와 끝까지 본 때만 고친다.
--    줄을 지우지 않는다(DELETE 없음). 영상을 지우면 FK CASCADE로 함께 지워진다.
-------------------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wisync_app_runtime') THEN
        GRANT SELECT, INSERT ON wisync.video_watches TO wisync_app_runtime;
        GRANT UPDATE (position_seconds, seen_seconds, watched_at) ON wisync.video_watches TO wisync_app_runtime;
    END IF;
END $$;
