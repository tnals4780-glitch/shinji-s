"""저장: database 폴더의 Repository를 그대로 쓰고, 회원 기능에 필요한 표만 같은 파일에 더한다.

계정(이메일, 비밀번호 해시, 역할)은 database의 users 표에 있다. 이름·상태·가입일은 여기 members 표에 둔다.
직원 상태: verify 이메일 인증 전 → wait 승인 대기 → on 이용 중 / no 거절, on ↔ off 정지
"""
import hashlib
import os
import secrets
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT), str(ROOT / 'ai')]  # database.… 과 ai.llm.… 을 찾기 위해
from database.db.training import Repository, apply_sql, normalize_email  # noqa: E402

DATA = Path(os.environ.get('WISYNC_DATA_DIR') or Path.home() / 'WI-Sync')
DATA.mkdir(parents=True, exist_ok=True)

TABLES = '''
CREATE TABLE IF NOT EXISTS members (
    username TEXT PRIMARY KEY REFERENCES users(username) ON DELETE CASCADE,
    name TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('verify','wait','on','off','no')),
    joined REAL NOT NULL,             -- 가입하고 필수 약관에 동의한 때
    last_login REAL,
    news INTEGER NOT NULL DEFAULT 0   -- 소식 받기(선택) 동의
);
CREATE TABLE IF NOT EXISTS email_verifications (
    token TEXT PRIMARY KEY,           -- 링크 토큰의 SHA-256 (토큰 자체는 저장하지 않음)
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,           -- 쿠키 값의 SHA-256
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS member_log (
    member_log_id INTEGER PRIMARY KEY,
    created REAL NOT NULL,
    actor_username TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    action TEXT NOT NULL,
    target_username TEXT NOT NULL,
    target_name TEXT NOT NULL,
    reason TEXT NOT NULL
);
'''

repo = Repository(DATA / 'training.sqlite')
with repo.connect(write=True) as _db:
    apply_sql(_db, TABLES)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_token(db, table, username, seconds):
    """링크·쿠키에 쓸 값을 만들고 해시만 저장한다. table은 코드에 적은 이름만 넘긴다."""
    token = secrets.token_urlsafe(32)
    db.execute(f'DELETE FROM {table} WHERE expires < ?', (time.time() - 7 * 86400,))
    db.execute(f'INSERT INTO {table}(token, username, expires) VALUES (?,?,?)',
               (token_hash(token), username, time.time() + seconds))
    return token


def find_member(db, email):
    return db.execute('''SELECT u.username, u.email, u.digest, u.role, m.name, m.state
                         FROM users u JOIN members m ON m.username=u.username
                         WHERE u.email_key=?''', (normalize_email(email),)).fetchone()


def set_state(db, username, state):
    db.execute('UPDATE members SET state=? WHERE username=?', (state, username))
    # database 쪽 코드가 보는 사용 가능 여부도 같이 맞춘다
    db.execute('UPDATE users SET enabled=? WHERE username=?', (int(state == 'on'), username))


def has_admin():
    return repo.one("SELECT 1 FROM users WHERE role='admin'") is not None
