-- 이전 개발판의 함수 기반 인덱스만 교체한다. 원본 주소는 유지한다.
DROP INDEX IF EXISTS users_unique_email_unicode;
DROP INDEX IF EXISTS users_unique_email;
ALTER TABLE users ADD COLUMN email_key TEXT;

-- 외부 도구가 주소만 수정하면 이전 주소로 조회되지 않도록 한다.
CREATE TRIGGER clear_stale_email_key AFTER UPDATE OF email ON users
WHEN NEW.email IS NOT OLD.email AND NEW.email_key IS OLD.email_key
     AND NEW.email_key IS NOT NULL AND NEW.email IS NOT NEW.email_key
BEGIN
    UPDATE users SET email_key=NULL WHERE rowid=NEW.rowid;
END;

CREATE INDEX users_pending_email ON users(email)
    WHERE email_key IS NULL AND email <> '';
