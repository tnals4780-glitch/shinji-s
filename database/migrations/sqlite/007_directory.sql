ALTER TABLE users ADD COLUMN directory_account_id INTEGER;
CREATE UNIQUE INDEX users_directory_account ON users(directory_account_id);
ALTER TABLE users ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1));
ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0;
