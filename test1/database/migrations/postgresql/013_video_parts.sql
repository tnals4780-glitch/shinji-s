-- 한 과정에 여러 편을 만든 경우에만 첫 편부터 모두 기록한다.
-- content_videos에는 첫 파일 경로와 전체 길이, video_scenes에는 과정 기준 누적 시각을 둔다.
-- 기존 단일 영상과 시청 기록은 바꾸지 않는다.
CREATE TABLE wisync.video_parts (
    content_id bigint NOT NULL REFERENCES wisync.content_videos(content_id) ON DELETE CASCADE,
    part_no integer NOT NULL CHECK (part_no > 0),
    file_path text NOT NULL UNIQUE CHECK (wisync.is_relative_path(file_path)),
    start_seconds numeric(8,2) NOT NULL CHECK (start_seconds >= 0),
    duration_seconds numeric(8,2) NOT NULL CHECK (duration_seconds > 0),
    PRIMARY KEY (content_id, part_no),
    UNIQUE (content_id, start_seconds),
    CHECK ((part_no = 1) = (start_seconds = 0)),
    CHECK (start_seconds + duration_seconds <= 999999.99)
);
