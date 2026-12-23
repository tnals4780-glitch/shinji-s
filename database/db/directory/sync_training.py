"""발급 계정 동기화와 교육용 최초 암호 설정."""
import argparse
import getpass
import logging
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from Back_end.app.api.auth import password_digest
from database.db.training import invalidate_resets


ROSTER = """
SELECT a.account_id, e.employee_number, a.status='active' AND e.employment_status='employed' AS active,
       ARRAY(SELECT r.role_code FROM wisync.account_roles r WHERE r.account_id=a.account_id) AS roles
FROM wisync.user_accounts a JOIN wisync.employees e ON e.employee_id=a.employee_id ORDER BY a.account_id
"""


def supported_number(name):
    return bool(re.fullmatch(r'[a-zA-Z0-9_.-]{2,40}', name)) and name.lower() != 'admin'


def sync(db, pg):
    """PG 결과를 모두 읽고 나서 SQLite 쓰기 잠금을 획득한다."""
    rows = list(pg.execute(ROSTER))
    invalid = sum(not supported_number(row['employee_number']) for row in rows)
    if invalid:
        logging.warning('동기화 사전 검사에서 지원하지 않는 사번 %d건 제외 (영문·숫자·_.- 2~40자, admin 제외)', invalid)
    with db:
        db.execute('BEGIN IMMEDIATE')
        return apply_rows(db, rows)


def apply_rows(db, rows):
    linked = dict(db.execute('SELECT directory_account_id, username FROM users WHERE directory_account_id IS NOT NULL'))
    conflicts = 0
    for row in rows:
        key, name = row['account_id'], row['employee_number']
        role = next((r for r in ('admin', 'educator', 'learner') if r in row['roles']), None)
        if not supported_number(name) or (key in linked and linked[key] != name):
            conflicts += 1
            continue
        if key not in linked:
            if db.execute('SELECT 1 FROM users WHERE username=? COLLATE NOCASE', (name,)).fetchone():
                conflicts += 1
                continue
            db.execute("""INSERT INTO users(username, digest, role, directory_account_id, enabled)
                          VALUES (?, '!', 'learner', ?, 0)""", (name, key))
        linked.pop(key, None)
        enabled = int(row['active'] and bool(role))
        db.execute("""UPDATE users SET role=?, session_version=session_version+(enabled > ?), enabled=?
                      WHERE directory_account_id=?""", (role if enabled else 'learner', enabled, enabled, key))
    db.executemany("""UPDATE users SET enabled=0, role='learner', session_version=session_version+enabled
                      WHERE directory_account_id=?""", [(key,) for key in linked])
    db.execute("""DELETE FROM password_resets WHERE username IN
                  (SELECT username FROM users WHERE directory_account_id IS NOT NULL AND enabled=0)""")
    return conflicts


def initialize(db, name, password, *, reset=False):
    if not (12 <= len(password) <= 180 and any(c.isalpha() for c in password)
            and any(c.isdigit() for c in password)):
        raise SystemExit('영문 또는 문자와 숫자를 포함해 12~180자로 입력하세요.')
    if not db.execute("""UPDATE users SET digest=?, must_change=1, session_version=session_version+1
                         WHERE username=? AND directory_account_id IS NOT NULL
                         AND enabled=1 AND (digest='!' OR ?)""", (password_digest(password), name, reset)).rowcount:
        raise SystemExit('활성 사원과 최초 설정 여부를 확인하세요.')
    invalidate_resets(db, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['sync', 'init-password', 'reset-password'])
    args = parser.parse_args()
    path = Path(os.getenv('WISYNC_DATA_DIR', 'data/private/wisync')) / 'training.sqlite'
    if args.action != 'sync':
        name = input('사번: ').strip()
        password = getpass.getpass('새 교육 암호: ')
        if password != getpass.getpass('확인: '):
            raise SystemExit('암호가 일치하지 않습니다.')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, timeout=10)) as db, db:
        db.execute('PRAGMA foreign_keys=ON')
        if db.execute('PRAGMA user_version').fetchone()[0] < 8:
            raise SystemExit('교육 서버를 먼저 기동해 008을 적용하세요.')
        if args.action != 'sync':
            initialize(db, name, password, reset=args.action == 'reset-password')
        else:
            from .postgres import connect
            with connect() as pg:
                conflicts = sync(db, pg)
    if args.action == 'sync' and conflicts:
        raise SystemExit(f'동기화 완료. 충돌 또는 지원하지 않는 사번 {conflicts}건 제외.')


if __name__ == '__main__':
    main()
