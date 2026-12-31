-- 014: 관리자가 직접 조정한 영상 속 작업자 자리 wisync.scene_stands (013 다음에 적용)
-- 근거: owner 결정(2026-12-31, 작업자 위치 조정 설계 승인). 설비 설정이 있는 매뉴얼의 함체 장면에서
--   관리자가 미리보기에서 작업자를 옮겨 저장한 자리를 매뉴얼·승인 판(revision)·단계 번호마다 남긴다.
--   - 바닥 좌표(그림 단위, ai/ai/scene_plan.py의 세계 좌표)만 저장한다. 화면 픽셀은 저장하지 않는다.
--   - 자동 자리는 저장하지 않는다(코드가 계산한다). 줄이 있으면 그 자리를 먼저 쓴다. 줄을 지우면 자동 자리로 돌아간다.
--   - 다시 승인해서 판이 바뀌면 예전 판의 줄은 쓰지 않는다(키에 revision이 있다). 기록으로 남는다.
--   - row_version: 동시 수정 검사용. 고칠 때마다 1 늘린다(백엔드가 기대한 값과 다르면 거절한다).
-- 범위 검사: 넉넉한 범위만 막는다. 설 수 있는 자리인지(함체·문·작업대·바닥판)는 설비 설정을 아는 백엔드가 검사한다.
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       백엔드(back-end/store.py)는 켤 때 migrate를 실행하므로 개발·시험 DB에서는 이 파일도 자동으로 적용된다.
-- 되돌리기: database/rollback/postgresql_014_down.sql (저장한 자리가 한 줄이라도 있으면 멈춤)
-- 권한: 010부터는 새 표의 권한을 이 파일에 넣지 않고 grants/app.sql에만 둔다.
CREATE TABLE wisync.scene_stands (
    manual_id bigint NOT NULL,
    revision integer NOT NULL CHECK (revision >= 1),
    step_no integer NOT NULL CHECK (step_no >= 1),
    stand_x numeric(7,1) NOT NULL CHECK (stand_x BETWEEN -2000 AND 2000),
    stand_y numeric(7,1) NOT NULL CHECK (stand_y BETWEEN -2000 AND 2000),
    saved_by bigint NOT NULL REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT,
    saved_at timestamptz NOT NULL DEFAULT now(),
    row_version integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
    PRIMARY KEY (manual_id, revision, step_no),
    FOREIGN KEY (manual_id, revision) REFERENCES wisync.approved_outlines(manual_id, revision) ON DELETE CASCADE
);
