"""운영자용 계정 관리: 관리자 ID 생성, 비밀번호 초기화, 이용 정지·해제, 퇴사 처리 (마이그레이션 004 기준).

사원 계정의 로그인 ID는 사원 번호(employees.employee_number)이고, 서버 관리자는 사원 번호 없는
관리자 ID(user_accounts.admin_login_id)를 씁니다. 가입·로그인 처리는 서버(백엔드) 담당이며 여기에 두지 않습니다.
"""
import re

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .postgres import DirectoryError

HASHER = PasswordHasher()   # Argon2id
ADMIN_LOGIN_ID = re.compile(r'[a-z][a-z0-9_.-]{2,63}', re.ASCII)


def password_matches(password_hash, password):
    """불일치·손상된 해시 모두 False."""
    try:
        return HASHER.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def hash_password(password):
    """화면 규칙과 같게 영문과 숫자를 섞은 12~128자만 받습니다. 원문은 저장하지 않습니다."""
    if not (12 <= len(password) <= 128 and re.search(r'[A-Za-z]', password) and re.search(r'\d', password)):
        raise DirectoryError('비밀번호는 영문과 숫자를 섞어 12~128자로 입력하세요.')
    return HASHER.hash(password)


def normalize_admin_login(value):
    normalized = value.strip().lower()
    if not normalized.isascii() or not ADMIN_LOGIN_ID.fullmatch(normalized):
        raise DirectoryError('관리자 ID는 영문 소문자로 시작하는 3~64자(영문·숫자·._-)여야 합니다.')
    return normalized


def find_account(db, login):
    """로그인 칸에 넣는 값(사원 번호 또는 관리자 ID)으로 계정을 찾습니다. 사원 번호는 앞자리 0까지 그대로 비교합니다."""
    account = db.execute('''
        SELECT a.account_id FROM wisync.user_accounts a
        LEFT JOIN wisync.employees e ON e.employee_id = a.employee_id
        WHERE e.employee_number = %s OR a.admin_login_id = lower(%s)
        FOR UPDATE OF a
    ''', (login.strip(), login.strip())).fetchone()
    if account is None:
        raise DirectoryError('계정을 찾을 수 없습니다.')
    return account['account_id']


def create_admin(db, admin_login_id, password):
    """서버 관리자 ID를 만듭니다. 스키마 소유자 접속(WISYNC_MIGRATION_DATABASE_URL)에서만 실행합니다."""
    login = normalize_admin_login(admin_login_id)
    password_hash = hash_password(password)
    with db.transaction():
        db.execute('''
            INSERT INTO wisync.user_accounts(admin_login_id, role_code, password_hash, must_change_password)
            VALUES (%s, 'server_admin', %s, true)
        ''', (login, password_hash))


def reset_password(db, login, password):
    """관리자 초기화: 임시 비밀번호로 바꾸고 다음 로그인 때 변경하게 하며 기존 세션을 끊습니다."""
    password_hash = hash_password(password)
    with db.transaction():
        account_id = find_account(db, login)
        db.execute('''UPDATE wisync.user_accounts SET password_hash=%s, must_change_password=true
                      WHERE account_id=%s''', (password_hash, account_id))
        db.execute('DELETE FROM wisync.account_sessions WHERE account_id=%s', (account_id,))


def set_account_status(db, login, status):
    """status: 'disabled'(이용 정지) 또는 'active'(정지 해제). 정지하면 세션도 끊습니다.
    퇴사자 계정을 'active'로 바꾸면 DB 트리거(006)가 CheckViolation으로 거부합니다."""
    with db.transaction():
        account_id = find_account(db, login)
        db.execute('UPDATE wisync.user_accounts SET status=%s WHERE account_id=%s', (status, account_id))
        if status == 'disabled':
            db.execute('DELETE FROM wisync.account_sessions WHERE account_id=%s', (account_id,))


def terminate_employee(db, employee_number):
    """퇴사 처리: 재직 상태를 바꾸고 계정이 있으면 이용 정지합니다. 퇴사자는 새로 가입할 수 없습니다(DB 트리거)."""
    with db.transaction():
        employee = db.execute('''
            UPDATE wisync.employees SET employment_status='terminated', updated_at=CURRENT_TIMESTAMP
            WHERE employee_number=%s RETURNING employee_id
        ''', (employee_number,)).fetchone()
        if not employee:
            raise DirectoryError('사원을 찾을 수 없습니다.')
        account = db.execute('''UPDATE wisync.user_accounts SET status='disabled' WHERE employee_id=%s
                                RETURNING account_id''', (employee['employee_id'],)).fetchone()
        if account:
            db.execute('DELETE FROM wisync.account_sessions WHERE account_id=%s', (account['account_id'],))
