ALTER TABLE users ADD COLUMN must_change INTEGER NOT NULL DEFAULT 0 CHECK(must_change IN (0,1));
UPDATE users SET must_change=1, session_version=session_version+1 WHERE directory_account_id IS NOT NULL;
UPDATE users SET role='learner' WHERE enabled=0 AND directory_account_id IS NOT NULL;
CREATE TRIGGER protect_directory_user BEFORE DELETE ON users
WHEN OLD.directory_account_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'directory user cannot be deleted');
END;
