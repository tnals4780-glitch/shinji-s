-- 012_key_names 되돌리기(무손실): 이름만 되돌리고 user_version을 11로 낮춘다. 행은 그대로다.
-- 실행 전 같은 데이터 폴더를 여는 모든 프로세스를 멈추고 PRAGMA user_version이 12인지 확인한다.
-- 실행 방법과 확인 SQL: database/README.md "012 되돌리기". 한 트랜잭션이라 중간에 실패하면 아무것도 바뀌지 않는다.
BEGIN IMMEDIATE;
ALTER TABLE review_log RENAME COLUMN actor_username TO username;
ALTER TABLE review_log RENAME COLUMN manual_id TO manual;
ALTER TABLE review_log RENAME COLUMN review_log_id TO id;
ALTER TABLE publication_requests RENAME COLUMN requester_username TO requester;
ALTER TABLE publication_requests RENAME COLUMN course_id TO course;
ALTER TABLE publication_requests RENAME COLUMN manual_id TO manual;
ALTER TABLE publication_requests RENAME COLUMN publication_request_id TO id;
ALTER TABLE approved_snapshots RENAME COLUMN manual_id TO manual;
ALTER TABLE results RENAME COLUMN course_id TO course;
ALTER TABLE results RENAME COLUMN result_id TO id;
ALTER TABLE courses RENAME COLUMN manual_id TO manual;
ALTER TABLE courses RENAME COLUMN course_id TO id;
ALTER TABLE manuals RENAME COLUMN owner_username TO owner;
ALTER TABLE manuals RENAME COLUMN manual_id TO id;
PRAGMA user_version = 11;
COMMIT;
