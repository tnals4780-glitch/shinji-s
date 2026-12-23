-- 올린 사람과 검수 기록 (spec: Front_end/pages/prototype/screens-spec.js 업로드·내용 확인·미리보기 "기준")
-- owner: 올린 관리자 아이디. 작업은 올린 본인만 본다. 비어 있으면(예전 자료) 관리자 모두에게 보인다.
--        관리자가 한 명뿐이면 예전 자료도 그 관리자 것으로 채운다.
-- review_log: 올릴 권한 확인, 고른 값, 보류 사유, 원문과 다른 값 확정, 승인을 한 사람·일시.
--             결과물 안 검수기록.csv로 나가고, 작업을 지우면 함께 지운다.
ALTER TABLE manuals ADD COLUMN owner TEXT NOT NULL DEFAULT '';
UPDATE manuals SET owner = (SELECT username FROM users WHERE role='admin')
    WHERE (SELECT COUNT(*) FROM users WHERE role='admin') = 1;
CREATE TABLE IF NOT EXISTS review_log (
    id INTEGER PRIMARY KEY,
    manual TEXT NOT NULL REFERENCES manuals(id),
    revision INTEGER NOT NULL,
    created REAL NOT NULL,
    username TEXT NOT NULL,
    action TEXT NOT NULL,
    step INTEGER,
    title TEXT NOT NULL DEFAULT '',
    item TEXT NOT NULL DEFAULT '',
    old_value TEXT NOT NULL DEFAULT '',
    new_value TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    locator TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS review_log_by_manual ON review_log(manual, id);
