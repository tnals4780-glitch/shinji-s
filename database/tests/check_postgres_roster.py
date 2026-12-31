"""사원 CSV 미리보기(roster.make_plan) 검사 시험: 관리자 ID와 겹치는 번호, 가운데 공백·전각 글자 번호 (2026-12-30, 10차 검토 L2·L3).
테스트용 PostgreSQL 전용, 가짜 데이터.

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_roster

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 하나와 역할 네 개(wisync_app_runtime, wisync_app,
wisync_directory_operator, 운영자 로그인 wisync_testop_<임의>)를 만들고 끝나면 지웁니다. 앞의 세 역할이 이미 있는
클러스터에서는 시작 전에 멈춥니다. 127.0.0.1 trust(비밀번호 없이 접속)여야 합니다.

보는 것: CLI와 같은 운영자 로그인으로 roster() 미리보기·승인, 백엔드 직원 등록과 같은 앱 계정 + SET LOCAL ROLE로
make_plan. 관리자 ID와 같은 번호(대소문자 무시)는 미리보기에서 오류이고 승인하면 'rejected' 기록만 남음(전에는 미리보기
통과 뒤 승인에서 23505로 전체 취소, 기록 없음). 가운데 공백·전각 숫자·영문·원 숫자는 오류(값을 바꾸지 않음).
앞자리 0, 영문·`-`, 한글 번호는 그대로 받고 글자 그대로 저장. 이미 DB에 있는 예전 번호의 줄은 막지 않음.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import secrets
import sys
import tempfile
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from database.db.directory import accounts, roster
from database.db.directory.postgres import MIGRATIONS, migrate
from database.tests.check_postgres_004 import PASSED, check

APP = 'wisync_app_runtime'
LOGIN = 'wisync_app'
OPERATOR = 'wisync_directory_operator'
ROLES = (LOGIN, APP, OPERATOR)
GRANTS = MIGRATIONS / 'grants'
HEADER = 'employee_number,department_code,name\n'
BAD = {'00 19': roster.NUMBER_RULE, '\uff10\uff10\uff12\uff10': roster.NUMBER_RULE, 'AB\uff11': roster.NUMBER_RULE,
       '\u2460\u2461': roster.NUMBER_RULE, 'Site-Admin': roster.ADMIN_RULE, 'SITE-ADMIN': roster.ADMIN_RULE}
GOOD = ('00012', 'A-0013', '가-0014', 'e0015', '0016')


def csv_file(folder, name, numbers, bom=False):
    path = Path(folder) / name
    body = ''.join(f'{number},D01,가짜 사원 {index}\n' for index, number in enumerate(numbers, 1))
    path.write_bytes((('\ufeff' if bom else '') + HEADER + body).encode('utf-8'))
    return path


def reasons(result):
    """{줄 번호: [사유 목록]}"""
    found = {}
    for item in result['errors']:
        found.setdefault(item['line'], []).append(item['reason'])
    return found


def test(db, op, app, folder):
    print('1. 준비: 001~012, 권한 파일 세 개, 가짜 부서, 관리자 ID site-admin(스키마 소유자), 예전 번호 `00 99`')
    migrate(db)
    for name in ('exchange.sql', 'app.sql', 'directory_004.sql'):
        db.execute((GRANTS / name).read_text(encoding='utf-8'))
    db.execute("INSERT INTO wisync.departments(code, name) VALUES ('D01', '가짜 부서')")
    with db.transaction():
        accounts.create_admin(db, 'site-admin', 'FakePassw0rd99')
    # 이번 검사 전에 들어간 번호(가운데 공백). 이 번호의 줄은 막지 않아야 한다
    db.execute("INSERT INTO wisync.employees(employee_number, name, department_id) "
               "SELECT '00 99', '가짜 예전', department_id FROM wisync.departments")
    check('관리자 ID site-admin 한 개', db.execute(
        "SELECT count(*) AS n FROM wisync.user_accounts WHERE admin_login_id='site-admin'").fetchone()['n'] == 1)

    print('2. 운영자 로그인(CLI와 같은 역할)으로 미리보기: 이상한 번호와 관리자 ID 겹침')
    numbers = list(GOOD) + list(BAD)
    path = csv_file(folder, 'mixed.csv', numbers, bom=True)
    result = roster.roster(op, path)
    found = reasons(result)
    for line, number in enumerate(numbers, 2):
        if number in BAD:
            print(f'     {line}행 {number!r} → {found.get(line)}')
            check(f'{number!r}는 미리보기 오류({BAD[number][:14]}…)', found.get(line) == [BAD[number]])
        else:
            check(f'{number!r}는 오류 없음', line not in found)
    check('미리보기 결과: 오류 6개, 넣을 줄 5개', len(result['errors']) == 6 and result['insert'] == 5)
    check('미리보기는 아무것도 바꾸지 않음(사원 1명 그대로)', db.execute(
        'SELECT count(*) AS n FROM wisync.employees').fetchone()['n'] == 1)

    print('3. 같은 파일 승인: 오류가 있으면 23505 없이 rejected 기록만 남김')
    applied = roster.roster(op, path, approval=result['approval'])
    batch = db.execute('SELECT status, inserted_count, error_count FROM wisync.employee_import_batches '
                       'WHERE import_batch_id=%s', (applied['batch_id'],)).fetchone()
    print(f'     승인 결과 {applied["status"]}, 기록 {batch}')
    check('승인 결과 rejected, 기록 rejected·넣은 줄 0·오류 6', applied['status'] == 'rejected'
          and (batch['status'], batch['inserted_count'], batch['error_count']) == ('rejected', 0, 6))
    check('사원은 그대로 1명', db.execute('SELECT count(*) AS n FROM wisync.employees').fetchone()['n'] == 1)

    print('4. 관리자 ID 한 줄만 있는 파일(10차 검토 재현): 전에는 미리보기 통과 → 승인 23505')
    one = roster.roster(op, csv_file(folder, 'admin.csv', ['Site-Admin']))
    check('관리자 ID와 같은 번호는 미리보기에서 오류', one['errors'] == [{'line': 2, 'reason': roster.ADMIN_RULE}]
          and one['insert'] == 0)

    print('5. 고른 번호만 승인: 앞자리 0, 영문·-, 한글, 소문자 그대로 저장')
    good = csv_file(folder, 'good.csv', list(GOOD) + ['00 99'])
    preview = roster.roster(op, good)
    print(f'     미리보기 오류 {preview["errors"]}, insert {preview["insert"]}, unchanged {preview["unchanged"]}, '
          f'update {preview["update"]}')
    check('예전 번호 `00 99`의 줄은 막지 않음(이름만 바뀜 → update)', preview['errors'] == []
          and preview['insert'] == 5 and preview['update'] == 1)
    done = roster.roster(op, good, approval=preview['approval'])
    check('승인 applied', done['status'] == 'applied')
    stored = [row['employee_number'] for row in db.execute(
        'SELECT employee_number FROM wisync.employees ORDER BY employee_id')]
    print(f'     저장된 번호 {stored}')
    check('글자 그대로 저장(앞자리 0, 문자 보존, 바꾸지 않음)', stored == ['00 99', *GOOD])

    print('6. 앱 계정 + SET LOCAL ROLE(백엔드 members.py 직원 등록과 같은 방법)으로 make_plan')
    entries = [(2, {'employee_number': 'site-ADMIN', 'department_code': 'D01', 'name': '가짜'}),
               (3, {'employee_number': '００３０', 'department_code': 'D01', 'name': '가짜'}),
               (4, {'employee_number': '00031', 'department_code': 'D01', 'name': '가짜'})]
    with app.transaction():
        app.execute(f'SET LOCAL ROLE {OPERATOR}')
        changes, issues = roster.make_plan(app, entries, None, None)
    print(f'     issues {issues}')
    check('앱 계정 경로에서도 권한 오류 없이 두 오류', issues == [{'line': 2, 'reason': roster.ADMIN_RULE},
                                                    {'line': 3, 'reason': roster.NUMBER_RULE}]
          and [change['line'] for change in changes] == [4])

    print('7. 기준 함수 odd_number')
    for value, expected in (('00012', False), ('A-0013', False), ('가-0014', False), ('ab.c_d', False),
                            ('00 19', True), ('00\u00a019', True), ('\uff10\uff11', True), ('\u2460', True),
                            ('A\uff21', True)):
        check(f'odd_number({value!r}) = {expected}', roster.odd_number(value) is expected)


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    if psycopg.conninfo.conninfo_to_dict(admin_url).get('host') not in ('127.0.0.1', 'localhost'):
        print('시험 클러스터는 127.0.0.1에서만 실행하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    name, op_login = f'wisync_testroster_{suffix}', f'wisync_testop_{suffix}'
    with psycopg.connect(admin_url, autocommit=True) as admin:
        found = [row[0] for row in admin.execute('SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)', (list(ROLES),))]
        if found:
            print(f'{", ".join(found)} 역할이 이미 있는 클러스터입니다. 빈 시험 클러스터에서 실행하세요.', file=sys.stderr)
            return 2
        admin.execute(f'CREATE ROLE {APP} NOLOGIN')
        admin.execute(f'CREATE ROLE {OPERATOR} NOLOGIN')
        admin.execute(f'CREATE ROLE {LOGIN} LOGIN IN ROLE {APP}')
        admin.execute(f'GRANT {OPERATOR} TO {LOGIN} WITH INHERIT FALSE, SET TRUE')
        admin.execute(f'CREATE ROLE {op_login} LOGIN IN ROLE {OPERATOR}')  # 매뉴얼 2.2의 wisync_operator와 같은 구성
        admin.execute(f'CREATE DATABASE {name}')
        try:
            owner_url = psycopg.conninfo.make_conninfo(admin_url, dbname=name)
            with psycopg.connect(owner_url, row_factory=dict_row, autocommit=True) as db, \
                    psycopg.connect(owner_url, user=op_login, row_factory=dict_row, autocommit=True) as op, \
                    psycopg.connect(owner_url, user=LOGIN, row_factory=dict_row, autocommit=True) as app, \
                    tempfile.TemporaryDirectory(prefix='wisync_roster_') as folder:
                test(db, op, app, folder)
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            for role in (op_login, *ROLES):
                admin.execute(f'DROP ROLE IF EXISTS {role}')
    print(f'모두 통과: {len(PASSED)}개')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
