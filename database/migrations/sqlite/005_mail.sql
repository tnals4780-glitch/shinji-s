-- 메일: 계정 이메일, 알림 메일 설정, 비밀번호 재설정 링크, 삭제 하루 전 알림
-- mail_prefs: 세 글자 1/0 = 변환 끝남(확인할 항목) · 자료 다 만듦 · 자동 삭제 하루 전 (처음엔 모두 켬)
ALTER TABLE users ADD COLUMN email TEXT NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN mail_prefs TEXT NOT NULL DEFAULT '111';
CREATE INDEX IF NOT EXISTS users_by_email ON users(email);
ALTER TABLE manuals ADD COLUMN warned REAL;
CREATE TABLE IF NOT EXISTS password_resets (
    token TEXT PRIMARY KEY,           -- 링크 토큰의 SHA-256 (토큰 자체는 저장하지 않음)
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    expires REAL NOT NULL,
    used REAL
);
