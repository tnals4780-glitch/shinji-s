-- 매뉴얼 내용 확인(outline)을 저장할 때마다 1씩 올리는 번호. 화면이 옛 내용으로 덮어쓰지 않게 한다.
-- 칼럼 하나만 더하므로 기존 행과 권한은 그대로다. 기존 행은 0에서 시작한다.
ALTER TABLE wisync.manuals
    ADD COLUMN revision integer NOT NULL DEFAULT 0
        CONSTRAINT manuals_revision_check CHECK (revision >= 0);
