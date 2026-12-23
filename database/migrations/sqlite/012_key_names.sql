-- 멘토링 반영: PK·FK 칼럼을 테이블별로 구분되는 이름으로 바꾼다 (RENAME COLUMN만, 데이터·행 순서 그대로).
-- SQLite 3.25 이상은 FK(복합 FK 포함)·인덱스·부분 인덱스 조건·트리거 본문의 칼럼 이름을 함께 고친다.
-- 인덱스 이름(courses_by_manual 등)은 그대로 둔다. API 응답 키는 SQL 별칭으로 이전과 같게 유지한다.
-- 되돌리기: 백업한 데이터 폴더 전체와 이전 코드를 함께 복원한다(database/README.md 012 절).
ALTER TABLE manuals RENAME COLUMN id TO manual_id;
ALTER TABLE manuals RENAME COLUMN owner TO owner_username;
ALTER TABLE courses RENAME COLUMN id TO course_id;
ALTER TABLE courses RENAME COLUMN manual TO manual_id;
ALTER TABLE results RENAME COLUMN id TO result_id;
ALTER TABLE results RENAME COLUMN course TO course_id;
ALTER TABLE approved_snapshots RENAME COLUMN manual TO manual_id;
ALTER TABLE publication_requests RENAME COLUMN id TO publication_request_id;
ALTER TABLE publication_requests RENAME COLUMN manual TO manual_id;
ALTER TABLE publication_requests RENAME COLUMN course TO course_id;
ALTER TABLE publication_requests RENAME COLUMN requester TO requester_username;
ALTER TABLE review_log RENAME COLUMN id TO review_log_id;
ALTER TABLE review_log RENAME COLUMN manual TO manual_id;
ALTER TABLE review_log RENAME COLUMN username TO actor_username;
