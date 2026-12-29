"""명단 담당 역할의 미가입 사원 지우기 권한(grants/directory_004.sql의 DELETE ON wisync.employees) 시험.
테스트용 PostgreSQL 전용, 가짜 데이터.

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_remove_employee

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 하나와 역할 세 개(wisync_app_runtime, wisync_app,
wisync_directory_operator)를 만들고 끝나면 지웁니다. 세 역할이 이미 있는 클러스터에서는 시작 전에 멈춥니다.
시험 클러스터는 127.0.0.1 trust(비밀번호 없이 접속)여야 합니다(앱 계정 wisync_app으로 직접 접속).
앱 계정은 매뉴얼 2장처럼 운영자 역할을 WITH INHERIT FALSE, SET TRUE로 받습니다.

먼저 지금 권한 파일을 적용한 뒤 그 DELETE 한 줄만 회수해 바꾸기 전 상태("운영자도 사원을 못 지움", 42501)를
재현하고, 권한 파일을 다시 실행한 뒤 미가입 사원 지우기 성공, 가입한 사원 23001, 기업 파일로 반입한 사원 23503,
역할을 바꾸지 않은 앱 계정 42501, 다른 표의 DELETE 없음을 봅니다.

백엔드 사본 시험(선택): WISYNC_TEST_BACKEND_PYTHON이 있으면 check_postgres_011과 같은 방법으로
store.prepare 두 번과 check_db.py after를 봅니다. 값이 없으면 '미검증'으로 건너뜁니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import secrets
import sys

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from database.db.directory.postgres import MIGRATIONS, migrate
from database.tests.check_postgres_004 import PASSED, check, signup
from database.tests import check_postgres_011 as t011

APP = 'wisync_app_runtime'   # 권한을 받는 역할(NOLOGIN)
LOGIN = 'wisync_app'         # 앱 서버가 접속하는 계정(LOGIN, APP의 구성원)
OPERATOR = 'wisync_directory_operator'
ROLES = (LOGIN, APP, OPERATOR)
GRANTS = MIGRATIONS / 'grants'
# back-end/members.py remove_person의 DELETE(origin/develop)와 같은 문장
REMOVE = '''DELETE FROM wisync.employees e WHERE employee_number=%s AND employment_status='employed'
            AND NOT EXISTS (SELECT 1 FROM wisync.user_accounts a WHERE a.employee_id = e.employee_id)
            RETURNING name'''
FKS = '''SELECT c.conrelid::regclass::text AS tbl, c.conname, c.confdeltype
         FROM pg_constraint c WHERE c.contype = 'f' AND c.confrelid = 'wisync.employees'::regclass ORDER BY 1, 2'''
DELETABLE = '''SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'wisync'::regnamespace AND c.relkind = 'r'
               AND has_table_privilege(%s, c.oid, 'DELETE') ORDER BY 1'''


def as_operator(app, sql, params=(), role=OPERATOR):
    """앱 계정 연결에서 한 묶음(role이 있으면 SET LOCAL ROLE)으로 실행하고 (결과 행 목록, 오류)를 돌려준다."""
    try:
        with app.transaction():
            if role:
                app.execute(f'SET LOCAL ROLE {role}')
            cur = app.execute(sql, params)
            return (cur.fetchall() if cur.description else cur.rowcount), None
    except psycopg.Error as exc:
        return None, exc


def show(label, exc):
    print(f'     {label}: {type(exc).__name__} sqlstate={getattr(exc, "sqlstate", None)} '
          f'table={getattr(getattr(exc, "diag", None), "table_name", None)} '
          f'"{getattr(getattr(exc, "diag", None), "message_primary", None)}"')


def exists(db, number):
    return db.execute('SELECT 1 FROM wisync.employees WHERE employee_number=%s', (number,)).fetchone() is not None


def test(db, app, owner_url, app_url):
    print('1. 준비: 001~마지막 번호 적용, 권한 파일 세 개(store.prepare와 같은 차례)')
    migrate(db)
    for path in ('exchange.sql', 'app.sql', 'directory_004.sql'):
        db.execute((GRANTS / path).read_text(encoding='utf-8'))
    fks = db.execute(FKS).fetchall()
    for row in fks:
        print(f"     employees를 참조하는 FK: {row['tbl']} {row['conname']} ON DELETE {row['confdeltype']}")
    check('employees를 참조하는 FK는 user_accounts(r=RESTRICT)와 exchange_identity(a=NO ACTION) 두 개',
          [(row['tbl'], row['confdeltype']) for row in fks]
          == [('wisync.exchange_identity', 'a'), ('wisync.user_accounts', 'r')])
    with db.transaction():
        db.execute("INSERT INTO wisync.departments(code, name) VALUES ('001', '가짜 부서')")
        for number in ('00101', '00102', '00103', '00104'):
            db.execute("INSERT INTO wisync.employees(employee_number, name, department_id) "
                       "SELECT %s, '가짜 사원', min(department_id) FROM wisync.departments", (number,))
        db.execute(f'SET LOCAL ROLE {APP}')
        signup(db, '00102')  # 가입한 사원
    with db.transaction():
        db.execute("INSERT INTO wisync.exchange_installation(company, source_system, profile, inbox) "
                   "VALUES ('가짜회사', 'fake-hr', 'A', 'C:/fake/inbox')")
        db.execute("INSERT INTO wisync.exchange_identity(company, source_system, source_id, employee_id) "
                   "SELECT '가짜회사', 'fake-hr', 'S-1', employee_id FROM wisync.employees WHERE employee_number='00103'")
    check('앱 계정 wisync_app으로 직접 접속', app.execute('SELECT current_user AS u').fetchone()['u'] == LOGIN)

    print('2. 바꾸기 전 재현: DELETE ON employees 한 줄만 회수 → 운영자 역할로도 사원을 못 지움')
    db.execute(f'REVOKE DELETE ON wisync.employees FROM {OPERATOR}')
    rows, exc = as_operator(app, REMOVE, ('00101',))
    show('바꾸기 전 운영자 DELETE', exc)
    check('바꾸기 전: 운영자 역할의 사원 DELETE 거부(42501)', isinstance(exc, errors.InsufficientPrivilege)
          and exists(db, '00101'))
    before = [row['relname'] for row in db.execute(DELETABLE, (OPERATOR,))]
    print(f'     바꾸기 전 운영자가 DELETE할 수 있는 표: {before}')

    print('3. 지금 권한 파일 적용(두 번 실행해도 같음)')
    for _ in range(2):
        db.execute((GRANTS / 'directory_004.sql').read_text(encoding='utf-8'))
    after = [row['relname'] for row in db.execute(DELETABLE, (OPERATOR,))]
    print(f'     지금 운영자가 DELETE할 수 있는 표: {after}')
    check('운영자의 DELETE 표 = account_sessions, employees (늘어난 것은 employees 하나)',
          after == ['account_sessions', 'employees'] and set(after) - set(before) == {'employees'})
    check('앱 역할(wisync_app_runtime)과 앱 계정 자체에는 employees DELETE 없음',
          not db.execute("SELECT has_table_privilege(%s, 'wisync.employees', 'DELETE') AS d", (APP,)).fetchone()['d']
          and not db.execute("SELECT has_table_privilege(%s, 'wisync.employees', 'DELETE') AS d", (LOGIN,)).fetchone()['d'])

    print('4. 앱 계정 + SET LOCAL ROLE wisync_directory_operator (백엔드 store.directory()와 같은 방법)')
    rows, exc = as_operator(app, REMOVE, ('00101',))
    print(f'     미가입 사원 지우기 결과: {rows} 오류={exc!r}')
    check('미가입 사원 지우기 성공(백엔드 remove_person과 같은 DELETE, RETURNING name)',
          exc is None and rows == [{'name': '가짜 사원'}] and not exists(db, '00101'))
    rows, exc = as_operator(app, REMOVE, ('00102',))
    check('가입한 사원: 백엔드 DELETE의 조건으로 0행(지우지 않음)', exc is None and rows == [] and exists(db, '00102'))
    rows, exc = as_operator(app, 'DELETE FROM wisync.employees WHERE employee_number=%s', ('00102',))
    show('가입한 사원 조건 없이 DELETE', exc)
    check('가입한 사원: FK가 막음(RestrictViolation 23001, user_accounts)', isinstance(exc, errors.RestrictViolation)
          and exc.sqlstate == '23001' and exc.diag.table_name == 'user_accounts' and exists(db, '00102'))
    rows, exc = as_operator(app, REMOVE, ('00103',))
    show('반입 연결 사원 DELETE', exc)
    check('기업 파일로 반입한 사원: FK가 막음(ForeignKeyViolation 23503, exchange_identity)',
          isinstance(exc, errors.ForeignKeyViolation) and exc.sqlstate == '23503'
          and exc.diag.table_name == 'exchange_identity' and exists(db, '00103'))
    with db.transaction():
        db.execute("UPDATE wisync.employees SET employment_status='terminated' WHERE employee_number='00104'")
    rows, exc = as_operator(app, REMOVE, ('00104',))
    check('퇴사 처리한 사원: 백엔드 DELETE의 조건으로 0행', exc is None and rows == [] and exists(db, '00104'))

    print('5. 역할을 바꾸지 않은 앱 계정, 다른 표')
    rows, exc = as_operator(app, REMOVE, ('00104',), role=None)
    show('역할을 바꾸지 않은 앱 계정 DELETE', exc)
    check('앱 계정 그대로(역할 바꾸지 않음): 사원 DELETE 거부(42501)', isinstance(exc, errors.InsufficientPrivilege))
    rows, exc = as_operator(app, REMOVE, ('00104',), role=APP)
    check('앱 역할(wisync_app_runtime)로 바꿔도: 사원 DELETE 거부(42501)', isinstance(exc, errors.InsufficientPrivilege))
    for table in ('departments', 'user_accounts', 'roles', 'employee_import_batches', 'exchange_identity',
                  'exchange_receipt', 'exchange_installation', 'account_admin_logs', 'manuals'):
        rows, exc = as_operator(app, f'DELETE FROM wisync.{table}')
        check(f'운영자 역할의 {table} DELETE 거부(42501)', isinstance(exc, errors.InsufficientPrivilege))

    print('6. origin/develop 백엔드 사본: store.prepare 두 번(바뀐 권한 파일 실행), check_db.py after')
    if t011.backend(owner_url, app_url):
        after_backend = [row['relname'] for row in db.execute(DELETABLE, (OPERATOR,))]
        check('백엔드가 켠 뒤에도 운영자의 DELETE 표 = account_sessions, employees', after_backend == after)


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    if psycopg.conninfo.conninfo_to_dict(admin_url).get('host') not in ('127.0.0.1', 'localhost'):
        print('시험 클러스터는 127.0.0.1에서만 실행하세요.', file=sys.stderr)
        return 2
    name = f'wisync_testrm_{secrets.token_hex(4)}'
    with psycopg.connect(admin_url, autocommit=True) as admin:
        found = [row[0] for row in admin.execute('SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)', (list(ROLES),))]
        if found:
            print(f'{", ".join(found)} 역할이 이미 있는 클러스터입니다. 빈 시험 클러스터에서 실행하세요.', file=sys.stderr)
            return 2
        admin.execute(f'CREATE ROLE {APP} NOLOGIN')
        admin.execute(f'CREATE ROLE {OPERATOR} NOLOGIN')
        admin.execute(f'CREATE ROLE {LOGIN} LOGIN IN ROLE {APP}')
        admin.execute(f'GRANT {OPERATOR} TO {LOGIN} WITH INHERIT FALSE, SET TRUE')  # 매뉴얼 2장과 같은 방법
        admin.execute(f'CREATE DATABASE {name}')
        try:
            owner_url = psycopg.conninfo.make_conninfo(admin_url, dbname=name)
            app_url = psycopg.conninfo.make_conninfo(admin_url, dbname=name, user=LOGIN)
            with psycopg.connect(owner_url, row_factory=dict_row, autocommit=True) as db, \
                    psycopg.connect(app_url, row_factory=dict_row, autocommit=True) as app:
                test(db, app, owner_url, app_url)
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            for role in ROLES:
                admin.execute(f'DROP ROLE IF EXISTS {role}')
    print(f'모두 통과: {len(PASSED)}개')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
