"""마이그레이션 012(사원 번호와 관리자 ID 동시 등록 막기) 시험 (테스트용 PostgreSQL 전용, 가짜 데이터).

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_012

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 두 개와 역할 세 개(wisync_app_runtime, wisync_app,
wisync_directory_operator)를 만들고 끝나면 지웁니다. 세 역할이 이미 있는 클러스터에서는 시작 전에 멈춥니다.
시험 클러스터는 127.0.0.1 trust(비밀번호 없이 접속)여야 합니다(백엔드 사본이 앱 계정 wisync_app으로 접속).
두 연결로 같은 로그인 값을 동시에 넣어, 012 전에는 둘 다 들어가고 012 뒤에는 뒤에 온 쪽이 기다렸다가 거부되는지 봅니다.
"012가 없는 코드로 켜기"는 001~011 파일만 복사한 임시 폴더(운영체제 임시 폴더, 끝나면 지움)로 흉내 냅니다.

백엔드 사본 시험(선택): WISYNC_TEST_BACKEND_PYTHON에 psycopg·psycopg_pool이 있는 파이썬 경로를 넣으면
check_postgres_011과 같은 방법(origin/develop의 back-end/를 임시 폴더에 꺼내고 이 database/를 옆에 복사)으로
011 상태 DB를 store.prepare가 마지막 번호까지 올리는지와 check_db.py after를 봅니다. 값이 없으면 '미검증'으로 건너뜁니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import secrets
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from database.db.directory import accounts
from database.db.directory.postgres import MIGRATIONS, DirectoryError, migrate
from database.tests.check_postgres_004 import APPLIED, PASSED, ROLLBACK, apply_until, blocked, catalog, check, rejects, signup
from database.tests import check_postgres_010 as t010
from database.tests import check_postgres_011 as t011

NAME_012 = '012_login_id_lock.sql'
ROLLBACK_011 = ROLLBACK.with_name('postgresql_011_down.sql')
ROLLBACK_012 = ROLLBACK.with_name('postgresql_012_down.sql')
APP = 'wisync_app_runtime'   # 권한을 받는 역할(NOLOGIN)
LOGIN = 'wisync_app'         # 앱 서버가 접속하는 계정(LOGIN, APP의 구성원)
OPERATOR = 'wisync_directory_operator'
ROLES = (LOGIN, APP, OPERATOR)
GRANTS = MIGRATIONS / 'grants'
COUNT = 'SELECT count(*) AS n FROM wisync.schema_migrations'
FUNCTIONS = ('user_accounts_guard', 'employees_admin_id_guard')
LOCK_CLASS = 824178411
WAIT = 10  # 기다리는 쪽이 잠금 대기에 들어가는지 볼 최대 초


def migrate_to_012(db):
    """서버가 켤 때 쓰는 postgres.migrate로 모두 적용한 뒤 012 다음 번호는 되돌린다(2026-12-31 013 추가 때 더함).
    이 시험은 012 상태를 본다. 013은 check_postgres_013"""
    return t011.migrate_to(db, NAME_012)


def definitions(db):
    """두 함수의 정의 전문(pg_get_functiondef), 소유자, 권한."""
    return db.execute('''SELECT p.proname, pg_get_functiondef(p.oid) AS def, p.proowner::regrole::text AS owner,
            p.proacl::text AS acl, p.prosecdef, p.proconfig::text AS config
        FROM pg_proc p WHERE p.pronamespace = 'wisync'::regnamespace AND p.proname = ANY(%s)
        ORDER BY 1''', (list(FUNCTIONS),)).fetchall()


def add_employee(db, number, role=OPERATOR, commit=True):
    """운영자 역할로 사원을 넣는다(백엔드 직원 등록·CLI roster와 같은 역할). commit=False면 트랜잭션을 연 채로 둔다."""
    db.execute('BEGIN')
    db.execute(f'SET LOCAL ROLE {role}')
    db.execute("INSERT INTO wisync.employees(employee_number, name, department_id) "
               "SELECT %s, '가짜 사원', min(department_id) FROM wisync.departments", (number,))
    if commit:
        db.execute('COMMIT')


def add_admin(db, login, commit=True):
    """스키마 소유자로 관리자 ID를 만든다(accounts.create_admin과 같은 INSERT). commit=False면 트랜잭션을 연 채로 둔다."""
    db.execute('BEGIN')
    db.execute('''INSERT INTO wisync.user_accounts(admin_login_id, role_code, password_hash, must_change_password)
                  VALUES (%s, 'server_admin', %s, true)''', (login, accounts.HASHER.hash('FakePassw0rd34')))
    if commit:
        db.execute('COMMIT')


def rename(old, new, commit=True):
    """운영자 역할로 사원 번호를 고친다(백엔드 직원 정보 고치기와 같은 UPDATE OF employee_number)."""
    def run(db):
        db.execute('BEGIN')
        db.execute(f'SET LOCAL ROLE {OPERATOR}')
        db.execute('UPDATE wisync.employees SET employee_number = %s WHERE employee_number = %s', (new, old))
        if commit:
            db.execute('COMMIT')
    return run


def waiting_on_lock(watch, pid):
    """pid 연결이 로그인 값 잠금(advisory, 첫 키 LOCK_CLASS)을 기다리는지 WAIT초 동안 본다."""
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline:
        if watch.execute('''SELECT 1 FROM pg_locks WHERE pid = %s AND locktype = 'advisory' AND NOT granted
                            AND classid::bigint = %s''', (pid, LOCK_CLASS)).fetchone():
            return True
        time.sleep(0.05)
    return False


def race(connect, first, second, watch, finish='COMMIT'):
    """first(연결) 동작을 커밋 전까지 하고, second를 다른 연결에서 시작한다.
    second가 잠금을 기다리는지 본 뒤 first를 finish(COMMIT/ROLLBACK)하고 second의 결과(None 또는 오류)를 돌려준다.
    012 전에는 기다릴 잠금이 없으므로 WAIT초를 다 본 뒤 False가 된다."""
    with connect() as one, connect() as two, ThreadPoolExecutor(1) as pool:
        first(one)
        pid = two.info.backend_pid

        def run():
            try:
                second(two)
                two.execute('COMMIT')
                return None
            except psycopg.Error as exc:
                two.execute('ROLLBACK')
                return exc
        future = pool.submit(run)
        waited = waiting_on_lock(watch, pid)
        one.execute(finish)
        return waited, future.result(timeout=WAIT * 3)


def logins(db, value):
    """로그인 칸에 value를 넣었을 때 찾히는 계정 수(back-end/auth.py, accounts.find_account와 같은 조건)."""
    return db.execute('''SELECT count(*) AS n FROM wisync.user_accounts a
        LEFT JOIN wisync.employees e ON e.employee_id = a.employee_id
        WHERE e.employee_number = %s OR a.admin_login_id = lower(%s)''', (value, value)).fetchone()['n']


def drop_pair(db, number, login):
    """시험으로 넣은 사원(과 그 계정)과 관리자 ID를 지운다(스키마 소유자)."""
    with db.transaction():
        db.execute('DELETE FROM wisync.user_accounts WHERE admin_login_id = %s OR employee_id IN '
                   '(SELECT employee_id FROM wisync.employees WHERE employee_number = %s)', (login, number))
        db.execute('DELETE FROM wisync.employees WHERE employee_number = %s', (number,))


def migrate_fails(db, error, sql_dir=None):
    return t010.migrate_fails(db, error, sql_dir)


def test(db, base, connect, owner_url, app_url):
    print('1. 기준: 011까지 적용한 구조와 함수 정의 (팀원 DB와 같은 상태)')
    apply_until(base, 11)
    after_011, defs_011 = catalog(base), definitions(base)
    apply_until(db, 11)
    check('001~011 적용 기록 열한 줄', db.execute(COUNT).fetchone()['n'] == 11)
    check('011까지 적용한 두 DB의 구조·함수 정의가 같음', catalog(db) == after_011 and definitions(db) == defs_011)
    for path in ('exchange.sql', 'app.sql', 'directory_004.sql'):
        db.execute((GRANTS / path).read_text(encoding='utf-8'))
    with db.transaction():
        db.execute("INSERT INTO wisync.departments(code, name) VALUES ('001', '가짜 부서')")
    add_employee(db, '00123')
    with db.transaction():
        signup(db, '00123')

    print('2. 012 전: 두 연결이 같은 로그인 값을 동시에 넣으면 둘 다 들어감 (고칠 문제 재현)')
    waited, result = race(connect, lambda one: add_employee(one, 'Admin7', commit=False),
                          lambda two: add_admin(two, 'admin7', commit=False), db)
    print(f'     012 전 결과: 기다림={waited}, 뒤에 온 쪽 오류={result!r}')
    check('012 전: 기다리지 않고 둘 다 커밋됨', not waited and result is None)
    with db.transaction():
        db.execute(f'SET LOCAL ROLE {APP}')
        signup(db, 'Admin7')
    found = logins(db, 'Admin7')
    print(f'     012 전 로그인 칸 "Admin7"로 찾히는 계정 수: {found}')
    check('012 전: 로그인 칸 "Admin7"로 계정 두 개가 찾힘', found == 2)

    print('3. 이미 겹친 값이 있으면 012가 멈추고 아무것도 바뀌지 않음 (서버가 켤 때 쓰는 postgres.migrate)')
    message = migrate_fails(db, errors.RaiseException)
    print(f'     메시지: {message}')
    check('겹친 관리자 ID를 알려 주고 멈춤(3.8절 안내)', 'admin7' in message and '매뉴얼 3.8절' in message)
    check('멈춘 뒤 구조·함수·적용 기록 그대로', catalog(db) == after_011 and definitions(db) == defs_011
          and db.execute(COUNT).fetchone()['n'] == 11)
    drop_pair(db, 'Admin7', 'admin7')

    print('4. 012 적용')
    migrate_to_012(db)
    check('012 적용 기록, 001~012 열두 줄', db.execute(APPLIED, (NAME_012,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 12)
    check('표·칼럼·제약·인덱스·트리거·함수 목록 = 011 구조(함수 본문만 바뀜)', catalog(db) == after_011)
    defs_012 = definitions(db)
    check('두 함수 본문에 로그인 값 잠금(824178411)', all(f'pg_advisory_xact_lock({LOCK_CLASS}' in row['def']
                                                       for row in defs_012))
    keys = ('proname', 'owner', 'acl', 'prosecdef', 'config')
    check('함수 소유자·권한·SECURITY INVOKER·search_path 그대로', [{k: row[k] for k in keys} for row in defs_012]
          == [{k: row[k] for k in keys} for row in defs_011])
    migrate_to_012(db)
    check('migrate 두 번 실행해도 같음', definitions(db) == defs_012 and db.execute(COUNT).fetchone()['n'] == 12)

    print('5. 012 뒤: 같은 로그인 값을 동시에 넣으면 뒤에 온 쪽이 기다렸다가 거부됨')
    waited, result = race(connect, lambda one: add_employee(one, 'Admin7', commit=False),
                          lambda two: add_admin(two, 'admin7', commit=False), db)
    print(f'     012 뒤 결과: 기다림={waited}, 뒤에 온 쪽 오류={type(result).__name__} '
          f'sqlstate={getattr(result, "sqlstate", None)} "{getattr(getattr(result, "diag", None), "message_primary", None)}"')
    check('사원 번호 먼저(미커밋) → 관리자 ID는 잠금을 기다림', waited)
    check('앞이 커밋하면 관리자 ID 거부(UniqueViolation 23505, "관리자 ID가 사원 번호와 같습니다.")',
          isinstance(result, errors.UniqueViolation) and result.sqlstate == '23505'
          and result.diag.message_primary == '관리자 ID가 사원 번호와 같습니다.')
    with db.transaction():
        db.execute(f'SET LOCAL ROLE {APP}')
        signup(db, 'Admin7')
    found = logins(db, 'Admin7')
    print(f'     012 뒤 로그인 칸 "Admin7"로 찾히는 계정 수: {found}')
    check('사원 번호만 남음: 관리자 ID admin7 없음, 가입 뒤 로그인 칸 "Admin7"로 한 계정', found == 1
          and db.execute("SELECT count(*) AS n FROM wisync.user_accounts WHERE admin_login_id = 'admin7'").fetchone()['n'] == 0)

    waited, result = race(connect, lambda one: add_admin(one, 'admin8', commit=False),
                          lambda two: add_employee(two, 'ADMIN8', commit=False), db)
    check('관리자 ID 먼저(미커밋) → 사원 번호는 잠금을 기다림', waited)
    check('앞이 커밋하면 사원 번호 거부(UniqueViolation 23505, "사원 번호가 관리자 ID와 같습니다.")',
          isinstance(result, errors.UniqueViolation) and result.diag.message_primary == '사원 번호가 관리자 ID와 같습니다.')
    check('관리자 ID만 남음(로그인 칸 "ADMIN8"로 한 개)', logins(db, 'ADMIN8') == 1)

    waited, result = race(connect, lambda one: add_employee(one, 'Admin9', commit=False),
                          lambda two: add_admin(two, 'admin9', commit=False), db, finish='ROLLBACK')
    check('앞이 취소하면 기다리던 관리자 ID가 들어감', waited and result is None and logins(db, 'admin9') == 1)

    waited, result = race(connect, rename('00123', 'Admin10', commit=False),
                          lambda two: add_admin(two, 'admin10', commit=False), db)
    check('사원 번호 고치기(UPDATE OF employee_number) 먼저 → 관리자 ID는 기다렸다가 거부',
          waited and isinstance(result, errors.UniqueViolation))
    with db.transaction():
        db.execute("UPDATE wisync.employees SET employee_number = '00123' WHERE employee_number = 'Admin10'")

    waited, result = race(connect, lambda one: add_admin(one, 'admin12', commit=False),
                          rename('00123', 'Admin12', commit=False), db)
    check('관리자 ID 먼저 → 사원 번호 고치기는 기다렸다가 거부, 번호 그대로(00123)', waited
          and isinstance(result, errors.UniqueViolation) and logins(db, '00123') == 1 and logins(db, 'Admin12') == 1)

    with connect() as one, connect() as two:
        add_employee(one, 'Other1', commit=False)
        two.execute("SET lock_timeout = '2s'")
        started = time.monotonic()
        add_admin(two, 'zeta1')
        one.execute('COMMIT')
    check('다른 로그인 값은 기다리지 않음(2초 안에 커밋)', time.monotonic() - started < 2 and logins(db, 'zeta1') == 1)

    add_employee(db, '00555')
    with connect() as one, connect() as two:
        one.execute('BEGIN')
        one.execute(f'SET LOCAL ROLE {APP}')
        signup(one, '00555')
        two.execute("SET lock_timeout = '2s'")
        add_admin(two, 'solo1')
        one.execute('ROLLBACK')
    check('사원 가입(관리자 ID 없음)은 잠그지 않음: 커밋 전 가입이 있어도 관리자 ID 생성', logins(db, 'solo1') == 1)

    print('6. 그대로여야 하는 흐름 (앱·운영자 역할)')
    add_employee(db, '00999')
    with db.transaction():
        db.execute(f'SET LOCAL ROLE {APP}')
        joined = signup(db, '00999')
    check('앱 역할로 사원 번호 가입(member)', joined['role_code'] == 'member')
    check('앞자리 0 보존(00999)', db.execute("SELECT employee_number FROM wisync.employees e JOIN wisync.user_accounts a "
                                         "USING (employee_id) WHERE a.account_id = %s",
                                         (joined['account_id'],)).fetchone()['employee_number'] == '00999')
    rejects('이미 가입한 번호 차단', db, errors.UniqueViolation,
            f"SET LOCAL ROLE {APP}; INSERT INTO wisync.user_accounts(employee_id, password_hash) "
            "SELECT employee_id, '$argon2id$v=19$m=1,t=1,p=1$ZmFrZQ$ZmFrZQ' FROM wisync.employees "
            "WHERE employee_number = '00999'")
    rejects('등록되지 않은 번호 차단', db, (errors.NotNullViolation, errors.ForeignKeyViolation, errors.CheckViolation),
            f"SET LOCAL ROLE {APP}; INSERT INTO wisync.user_accounts(employee_id, password_hash) "
            "VALUES (NULL, '$argon2id$v=19$m=1,t=1,p=1$ZmFrZQ$ZmFrZQ')")
    add_employee(db, '00777')
    with db.transaction():
        db.execute("UPDATE wisync.employees SET employment_status = 'terminated' WHERE employee_number = '00777'")
    rejects('퇴사자 가입 차단(CheckViolation)', db, errors.CheckViolation,
            f"SET LOCAL ROLE {APP}; INSERT INTO wisync.user_accounts(employee_id, password_hash) "
            "SELECT employee_id, '$argon2id$v=19$m=1,t=1,p=1$ZmFrZQ$ZmFrZQ' FROM wisync.employees "
            "WHERE employee_number = '00777'")
    accounts.create_admin(db, ' Server.Admin ', 'FakePassw0rd34')
    check('accounts.create_admin(CLI)로 관리자 ID 생성(앞뒤 공백 제거·소문자 저장, server_admin)', db.execute(
        "SELECT role_code FROM wisync.user_accounts WHERE admin_login_id = 'server.admin'").fetchone()
        == {'role_code': 'server_admin'})
    rejects('관리자 ID와 같은 사원 번호 차단(차례로 넣을 때, 대문자)', db, errors.UniqueViolation,
            f"SET LOCAL ROLE {OPERATOR}; INSERT INTO wisync.employees(employee_number, name, department_id) "
            "SELECT 'SERVER.ADMIN', '가짜', min(department_id) FROM wisync.departments")
    rejects('사원 번호와 같은 관리자 ID 차단(차례로 넣을 때)', db, errors.UniqueViolation,
            "INSERT INTO wisync.user_accounts(admin_login_id, role_code, password_hash) "
            "VALUES ('admin7', 'server_admin', '$argon2id$v=19$m=1,t=1,p=1$ZmFrZQ$ZmFrZQ')")
    add_employee(db, 'A-0012')
    check('문자 섞인 사원 번호 그대로 저장(A-0012, 대문자 보존)', db.execute(
        "SELECT 1 FROM wisync.employees WHERE employee_number = 'A-0012'").fetchone() is not None)
    check('로그인 찾기 조건: 사원 번호·관리자 ID 각각 한 계정', logins(db, '00999') == 1
          and logins(db, 'Server.Admin') == 1 and accounts.find_account(db, '00999') == joined['account_id'])

    print('7. 012 되돌리기 머리 검사와 되돌리기')
    message = blocked('012가 남아 있으면 011 되돌리기 차단', db, ROLLBACK_011)
    check('차단 문구 "011 다음 마이그레이션"', '011 다음 마이그레이션' in message)
    with db.transaction():
        db.execute("INSERT INTO wisync.schema_migrations(name, sha256) VALUES ('013_fake.sql', 'x')")
    message = blocked('013이 남아 있으면 012 되돌리기 차단', db, ROLLBACK_012)
    check('차단 문구 "012 다음 마이그레이션", 함수 그대로', '012 다음 마이그레이션' in message and definitions(db) == defs_012)
    db.execute("DELETE FROM wisync.schema_migrations WHERE name = '013_fake.sql'")
    db.execute(ROLLBACK_012.read_text(encoding='utf-8'))
    check('012 기록 삭제, 001~011 열한 줄', not db.execute(APPLIED, (NAME_012,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 11)
    check('되돌린 함수 정의 = 011 DB의 정의(pg_get_functiondef 전문·소유자·권한)', definitions(db) == defs_011)
    check('되돌린 구조 = 011 구조', catalog(db) == after_011)
    message = blocked('되돌린 뒤 012 되돌리기를 또 실행하면 차단', db, ROLLBACK_012)
    check('차단 문구 "012가 적용되지 않은 DB"', '012가 적용되지 않은 DB' in message)

    print('8. 다시 적용')
    migrate_to_012(db)
    check('재적용: 기록 열두 줄, 함수 정의 = 첫 적용', db.execute(COUNT).fetchone()['n'] == 12
          and definitions(db) == defs_012 and catalog(db) == after_011)
    waited, result = race(connect, lambda one: add_employee(one, 'Admin11', commit=False),
                          lambda two: add_admin(two, 'admin11', commit=False), db)
    check('재적용 뒤에도 동시 등록이 한쪽만 성공', waited and isinstance(result, errors.UniqueViolation))
    with db.transaction():
        db.execute("UPDATE wisync.video_scenes SET caution = ''")
    for path in (ROLLBACK_012, ROLLBACK_011):
        db.execute(path.read_text(encoding='utf-8'))
    check('012 → 011 차례로 되돌리기 실행됨(열 줄)', db.execute(COUNT).fetchone()['n'] == 10)
    migrate_to_012(db)
    check('011·012 다시 적용', db.execute(COUNT).fetchone()['n'] == 12 and definitions(db) == defs_012)

    print('9. 012가 적용된 DB를 012 파일이 없는 코드로 켜면 멈춤 (알려진 일)')
    with tempfile.TemporaryDirectory(prefix='wisync012_') as folder:
        for path in sorted(MIGRATIONS.glob('*.sql')):
            if int(path.name[:3]) <= 11:
                shutil.copy(path, folder)
        message = migrate_fails(db, DirectoryError, Path(folder))
    print(f'     메시지: {message}')
    check('012 없는 코드의 migrate가 멈춤', message == '적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.')

    print('10. origin/develop 백엔드 사본: 011 상태 DB를 store.prepare(켤 때 준비)가 마지막 번호까지 올림, check_db.py after')
    db.execute(ROLLBACK_012.read_text(encoding='utf-8'))
    check('백엔드를 켜기 전 011 상태(열한 줄)', db.execute(COUNT).fetchone()['n'] == 11 and definitions(db) == defs_011)
    if t011.backend(owner_url, app_url):
        check('백엔드가 켤 때 012 적용 → 함수 정의 = 첫 적용, 구조 = 011 구조(013의 새 표는 뺌)', definitions(db) == defs_012
              and t011.without_later(catalog(db)) == after_011 and db.execute(APPLIED, (NAME_012,)).fetchone() is not None)


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    if psycopg.conninfo.conninfo_to_dict(admin_url).get('host') not in ('127.0.0.1', 'localhost'):
        print('시험 클러스터는 127.0.0.1에서만 실행하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    names = {'main': f'wisync_test12_{suffix}', 'base': f'wisync_base12_{suffix}'}
    with psycopg.connect(admin_url, autocommit=True) as admin:
        found = [row[0] for row in admin.execute('SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)', (list(ROLES),))]
        if found:
            print(f'{", ".join(found)} 역할이 이미 있는 클러스터입니다. 빈 시험 클러스터에서 실행하세요.', file=sys.stderr)
            return 2
        admin.execute(f'CREATE ROLE {APP} NOLOGIN')
        admin.execute(f'CREATE ROLE {OPERATOR} NOLOGIN')
        admin.execute(f'CREATE ROLE {LOGIN} LOGIN IN ROLE {APP}')
        # 서버가 켤 때 직원 관리 역할을 SET으로 쓸 수 있는지 본다(back-end/check_db.py not_ready). 매뉴얼 2.2-5와 같은 방법
        admin.execute(f'GRANT {OPERATOR} TO {LOGIN} WITH INHERIT FALSE, SET TRUE')
        for name in names.values():
            admin.execute(f'CREATE DATABASE {name}')
        try:
            def connect(name='main'):
                return psycopg.connect(admin_url, dbname=names[name], row_factory=dict_row, autocommit=True)
            owner_url = psycopg.conninfo.make_conninfo(admin_url, dbname=names['main'])
            app_url = psycopg.conninfo.make_conninfo(admin_url, dbname=names['main'], user=LOGIN)
            with connect('base') as base, connect('main') as db:
                test(db, base, connect, owner_url, app_url)
        finally:
            for name in names.values():
                admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            for role in ROLES:
                admin.execute(f'DROP ROLE IF EXISTS {role}')
    print(f'모두 통과: {len(PASSED)}개')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
