-- 멘토링 반영: PK·FK 칼럼을 테이블별로 구분되는 이름으로 바꾼다 (002 다음, RENAME COLUMN만).
-- FK·열 단위 권한·IDENTITY 시퀀스(departments_id_seq 등 이름 유지)는 PostgreSQL이 함께 옮긴다.
-- 적용 후 grants/directory.sql을 다시 실행해도 되도록 그 파일은 새 이름을 쓴다.
-- 되돌리기: 적용 전 pg_dump 백업으로 복원한다(PM/docs/EMPLOYEE_DIRECTORY.md).
ALTER TABLE wisync.departments RENAME COLUMN id TO department_id;
ALTER TABLE wisync.employees RENAME COLUMN id TO employee_id;
ALTER TABLE wisync.user_accounts RENAME COLUMN id TO account_id;
ALTER TABLE wisync.employee_import_batches RENAME COLUMN id TO import_batch_id;
ALTER TABLE wisync.exchange_receipt RENAME COLUMN import_id TO import_batch_id;
ALTER TABLE wisync.roles RENAME COLUMN code TO role_code;
