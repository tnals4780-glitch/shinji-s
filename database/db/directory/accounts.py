"""사원 계정 발급·활성화·세션·권한·비활성화 (CLI와 이후 인증 API용)."""
import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .postgres import DirectoryError

HASHER = PasswordHasher()
LOGIN_ID = re.compile(r'[a-z0-9][a-z0-9_.-]{2,63}', re.ASCII)
# 없는 계정에도 같은 비용으로 검증해 응답 시간으로 아이디 존재 여부를 알 수 없게 한다.
DUMMY_HASH = HASHER.hash(secrets.token_urlsafe(24))


def password_matches(password_hash, password):
    """불일치·손상된 해시 모두 False. 손상된 해시로 로그인 예외가 나지 않게 한다."""
    try:
        return HASHER.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def normalize_login(value):
    trimmed = value.strip()
    normalized = trimmed.lower()
    if not trimmed.isascii() or not LOGIN_ID.fullmatch(normalized):
        raise DirectoryError('로그인 아이디는 영문·숫자로 시작하는 3~64자여야 합니다.')
    return normalized


def digest(token):
    # 활성화 코드와 세션 토큰은 해시만 저장합니다.
    return hashlib.sha256(token.encode('utf-8')).digest()


def issue_account(db, employee_number, login_id, *, reissue=False):
    login_id = normalize_login(login_id)
    token = secrets.token_urlsafe(32)
    with db.transaction():
        employee = db.execute('''
            SELECT employee_id FROM wisync.employees WHERE employee_number=%s
                AND employment_status='employed' FOR UPDATE
        ''', (employee_number,)).fetchone()
        if employee is None:
            raise DirectoryError('계정을 발급할 재직 사원을 찾을 수 없습니다.')
        if reissue:
            account = db.execute('''
                SELECT account_id FROM wisync.user_accounts
                WHERE employee_id=%s AND login_id=%s AND status='pending' FOR UPDATE
            ''', (employee['employee_id'], login_id)).fetchone()
            if account is None:
                raise DirectoryError('같은 아이디의 활성화 대기 계정만 코드를 재발급할 수 있습니다.')
        else:
            account = db.execute('''
                INSERT INTO wisync.user_accounts(employee_id, login_id)
                VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING account_id
            ''', (employee['employee_id'], login_id)).fetchone()
            if account is None:
                raise DirectoryError('사원 계정 또는 로그인 아이디가 이미 등록되어 있습니다.')
            db.execute("INSERT INTO wisync.account_roles VALUES (%s, 'learner')", (account['account_id'],))
        db.execute('''
            INSERT INTO wisync.account_activation_tokens(account_id, digest, expires_at)
            VALUES (%s, %s, CURRENT_TIMESTAMP + INTERVAL '1 day')
            ON CONFLICT (account_id) DO UPDATE SET digest=EXCLUDED.digest, expires_at=EXCLUDED.expires_at
        ''', (account['account_id'], digest(token)))
    return token


def activate_account(db, token, password):
    if not 12 <= len(password) <= 128:
        raise DirectoryError('비밀번호는 12~128자로 입력하세요.')
    password_hash = HASHER.hash(password)
    with db.transaction():
        account = db.execute('''
            SELECT a.account_id FROM wisync.account_activation_tokens t
            JOIN wisync.user_accounts a ON a.account_id=t.account_id
            JOIN wisync.employees e ON e.employee_id=a.employee_id
            WHERE t.digest=%s AND t.expires_at > CURRENT_TIMESTAMP
                AND a.status='pending' AND e.employment_status='employed'
            FOR UPDATE OF a, e
        ''', (digest(token),)).fetchone()
        if not account:
            return False
        consumed = db.execute('''
            DELETE FROM wisync.account_activation_tokens
            WHERE account_id=%s AND digest=%s AND expires_at > CURRENT_TIMESTAMP
        ''', (account['account_id'], digest(token))).rowcount
        if not consumed:
            return False
        db.execute("UPDATE wisync.user_accounts SET password_hash=%s, status='active' WHERE account_id=%s",
                   (password_hash, account['account_id']))
        return True


def start_session(db, login_id, password):
    if len(password) > 128:
        return None
    try:
        login_id = normalize_login(login_id)
    except DirectoryError:
        password_matches(DUMMY_HASH, password)
        return None
    with db.transaction():
        account = db.execute('''
            SELECT a.account_id, a.password_hash FROM wisync.user_accounts a
            JOIN wisync.employees e ON e.employee_id=a.employee_id
            WHERE a.login_id=%s AND a.status='active' AND e.employment_status='employed'
        ''', (login_id,)).fetchone()
        if account is None:
            password_matches(DUMMY_HASH, password)
            return None
        if not password_matches(account['password_hash'], password):
            return None
        token = secrets.token_urlsafe(32)
        # 확인과 발급 사이에 비밀번호·상태가 바뀌었으면 세션을 만들지 않습니다.
        created = db.execute('''
            INSERT INTO wisync.account_sessions(digest, account_id, expires_at)
            SELECT %s, a.account_id, CURRENT_TIMESTAMP + INTERVAL '8 hours' FROM wisync.user_accounts a
            JOIN wisync.employees e ON e.employee_id=a.employee_id
            WHERE a.account_id=%s AND a.status='active' AND e.employment_status='employed'
                AND a.password_hash=%s
        ''', (digest(token), account['account_id'], account['password_hash'])).rowcount
        return token if created else None


def lookup_session(db, token):
    return db.execute('''
        SELECT a.account_id, e.employee_id,
            ARRAY(SELECT role_code FROM wisync.account_roles r WHERE r.account_id=a.account_id ORDER BY role_code) AS roles
        FROM wisync.account_sessions s JOIN wisync.user_accounts a ON a.account_id=s.account_id
        JOIN wisync.employees e ON e.employee_id=a.employee_id
        WHERE s.digest=%s AND s.expires_at > CURRENT_TIMESTAMP
            AND a.status='active' AND e.employment_status='employed'
    ''', (digest(token),)).fetchone()


def grant_role(db, login_id, role):
    with db.transaction():
        added = db.execute('''
            INSERT INTO wisync.account_roles(account_id, role_code)
            SELECT a.account_id, r.role_code FROM wisync.user_accounts a CROSS JOIN wisync.roles r
            WHERE a.login_id=%s AND r.role_code=%s AND a.status <> 'disabled'
            ON CONFLICT DO NOTHING
        ''', (normalize_login(login_id), role)).rowcount
        return bool(added)


def disable_account(db, login_id):
    with db.transaction():
        account = db.execute('''
            UPDATE wisync.user_accounts SET status='disabled' WHERE login_id=%s RETURNING account_id
        ''', (normalize_login(login_id),)).fetchone()
        if not account:
            raise DirectoryError('계정을 찾을 수 없습니다.')
        db.execute('DELETE FROM wisync.account_sessions WHERE account_id=%s', (account['account_id'],))
        db.execute('DELETE FROM wisync.account_activation_tokens WHERE account_id=%s', (account['account_id'],))


def terminate_employee(db, employee_number):
    with db.transaction():
        employee = db.execute('''
            UPDATE wisync.employees SET employment_status='terminated', updated_at=CURRENT_TIMESTAMP
            WHERE employee_number=%s RETURNING employee_id
        ''', (employee_number,)).fetchone()
        if not employee:
            raise DirectoryError('사원을 찾을 수 없습니다.')
        account = db.execute('SELECT login_id FROM wisync.user_accounts WHERE employee_id=%s',
                             (employee['employee_id'],)).fetchone()
        if account:
            disable_account(db, account['login_id'])
