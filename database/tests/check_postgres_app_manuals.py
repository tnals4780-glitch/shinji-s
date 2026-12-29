"""앱 역할의 작업지침서(wisync.manuals)와 콘텐츠 표 여섯(contents~quiz_choices) 삭제 권한 회수(grants/app.sql) 시험.
테스트용 PostgreSQL 전용, 가짜 데이터.

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_app_manuals

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 하나와 역할 세 개(wisync_app_runtime, wisync_app,
wisync_directory_operator)를 만들고 끝나면 지웁니다. 세 역할이 이미 있는 클러스터에서는 시작 전에 멈춥니다.
시험 클러스터는 127.0.0.1 trust(비밀번호 없이 접속)여야 합니다(앱 계정 wisync_app으로 직접 접속).

먼저 예전 권한(DELETE ON wisync.manuals)을 다시 줘서 "앱이 매뉴얼을 지우면 검토 기록·학습 결과·시청 기록이
함께 사라짐"을 재현하고, 지금 권한 파일을 두 번 실행해 그 DELETE 하나만 회수되는지(다른 권한은 그대로),
앱 계정의 매뉴얼 DELETE·TRUNCATE가 42501로 막히는지, 백엔드가 쓰는 일(매뉴얼 추가·수정, 생성 삭제)은
그대로 되는지, 스키마 소유자는 지울 수 있는지 봅니다.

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

CONTENT_TABLES = ('contents', 'content_videos', 'video_scenes', 'content_games', 'quiz_questions', 'quiz_choices')
OLD_DELETE = ('manuals', *CONTENT_TABLES)  # 예전 app.sql이 앱 역할에 DELETE를 줬지만 지금은 회수하는 표
APP = 'wisync_app_runtime'   # 권한을 받는 역할(NOLOGIN)
LOGIN = 'wisync_app'         # 앱 서버가 접속하는 계정(LOGIN, APP의 구성원)
OPERATOR = 'wisync_directory_operator'
ROLES = (LOGIN, APP, OPERATOR)
GRANTS = MIGRATIONS / 'grants'
# 앱 역할이 wisync 스키마에서 받은 권한 전부: 표·시퀀스 단위와 칼럼 단위
PRIVILEGES = '''SELECT c.relname AS name, x.privilege_type AS kind
                FROM pg_class c, aclexplode(c.relacl) x
                WHERE c.relnamespace = 'wisync'::regnamespace AND x.grantee = %(role)s::regrole
                UNION ALL
                SELECT c.relname || '.' || a.attname, x.privilege_type
                FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid, aclexplode(a.attacl) x
                WHERE c.relnamespace = 'wisync'::regnamespace AND x.grantee = %(role)s::regrole'''
DELETABLE = '''SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'wisync'::regnamespace AND c.relkind = 'r'
               AND has_table_privilege(%s, c.oid, 'DELETE') ORDER BY 1'''
# 매뉴얼 하나에 딸린 행 수(생성·콘텐츠·결과·시청 기록·승인본·검토 기록)
LINKED = '''SELECT (SELECT count(*) FROM wisync.generations WHERE manual_id = %(m)s)
                 + (SELECT count(*) FROM wisync.contents c JOIN wisync.generations g USING (generation_id)
                    WHERE g.manual_id = %(m)s)
                 + (SELECT count(*) FROM wisync.content_results r JOIN wisync.contents c USING (content_id)
                    JOIN wisync.generations g USING (generation_id) WHERE g.manual_id = %(m)s)
                 + (SELECT count(*) FROM wisync.video_watches w JOIN wisync.contents c USING (content_id)
                    JOIN wisync.generations g USING (generation_id) WHERE g.manual_id = %(m)s)
                 + (SELECT count(*) FROM wisync.approved_outlines WHERE manual_id = %(m)s)
                 + (SELECT count(*) FROM wisync.review_logs WHERE manual_id = %(m)s) AS n'''


def privileges(db, role=APP):
    return {(row['name'], row['kind']) for row in db.execute(PRIVILEGES, {'role': role})}


def as_app(app, sql, params=()):
    """앱 계정 연결에서 한 묶음으로 실행하고 (결과, 오류)를 돌려준다."""
    try:
        with app.transaction():
            cur = app.execute(sql, params)
            return (cur.fetchall() if cur.description else cur.rowcount), None
    except psycopg.Error as exc:
        return None, exc


def linked(db, manual):
    return db.execute(LINKED, {'m': manual}).fetchone()['n']


def seed(db, app, owner, title):
    """앱 계정으로 매뉴얼 하나(INSERT 권한 확인 겸)와 생성 하나(영상·퀴즈), 결과·시청 기록·승인본·검토 기록 하나씩."""
    rows, exc = as_app(app, '''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path,
        source_filename) VALUES (%s, %s, 'Rev.1', 'manuals/1/a.pdf', 'a.pdf') RETURNING manual_id''', (owner, title))
    assert exc is None, exc
    manual = rows[0]['manual_id']
    with app.transaction():
        generation = app.execute('''INSERT INTO wisync.generations(manual_id, manual_revision, status, finished_at)
            VALUES (%s, 1, 'ready', now()) RETURNING generation_id''', (manual,)).fetchone()['generation_id']
        kinds = {kind: app.execute('''INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, %s)
                                      RETURNING content_id''', (generation, kind)).fetchone()['content_id']
                 for kind in ('video', 'quiz')}
        app.execute("INSERT INTO wisync.content_videos(content_id, file_path) VALUES (%s, %s)",
                    (kinds['video'], f'contents/{generation}/lesson.mp4'))
        app.execute("INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total) "
                    "VALUES (%s, 'quiz', %s, 1, 2)", (kinds['quiz'], owner))
        app.execute('INSERT INTO wisync.video_watches(account_id, content_id) VALUES (%s, %s)', (owner, kinds['video']))
        app.execute("INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 1, '[]')", (manual,))
        app.execute("INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action) "
                    "VALUES (%s, 1, %s, '승인')", (manual, owner))
    return manual, generation


def test(db, app, owner_url, app_url):
    print('1. 준비: 001~마지막 번호 적용, 권한 파일 세 개(store.prepare와 같은 차례), 가짜 사원 가입')
    migrate(db)
    for path in ('exchange.sql', 'app.sql', 'directory_004.sql'):
        db.execute((GRANTS / path).read_text(encoding='utf-8'))
    with db.transaction():
        db.execute("INSERT INTO wisync.departments(code, name) VALUES ('001', '가짜 부서')")
        db.execute("INSERT INTO wisync.employees(employee_number, name, department_id) "
                   "SELECT '00101', '가짜 사원', min(department_id) FROM wisync.departments")
        db.execute(f'SET LOCAL ROLE {APP}')
        owner = signup(db, '00101')['account_id']
    check('앱 계정 wisync_app으로 직접 접속', app.execute('SELECT current_user AS u').fetchone()['u'] == LOGIN)

    print('2. 바꾸기 전 재현: 예전 app.sql처럼 manuals와 콘텐츠 표 여섯에 DELETE를 줌 → 앱이 지우면 딸린 기록도 사라짐')
    db.execute(f"GRANT DELETE ON {', '.join('wisync.' + t for t in OLD_DELETE)} TO {APP}")
    before = privileges(db)
    manual, _ = seed(db, app, owner, '가짜 매뉴얼(예전 권한)')
    print(f'     지우기 전 딸린 행: {linked(db, manual)}')
    rows, exc = as_app(app, 'DELETE FROM wisync.manuals WHERE manual_id=%s', (manual,))
    check('바꾸기 전: 앱 계정이 매뉴얼을 지움, 생성·콘텐츠·결과·시청 기록·승인본·검토 기록 함께 삭제',
          exc is None and rows == 1 and linked(db, manual) == 0)

    print('3. 지금 권한 파일 다시 실행(store.prepare는 켤 때마다 실행, 두 번)')
    for _ in range(2):
        db.execute((GRANTS / 'app.sql').read_text(encoding='utf-8'))
    after = privileges(db)
    print(f'     없어진 권한: {sorted(before - after)}, 새로 생긴 권한: {sorted(after - before)}')
    check('없어진 권한은 manuals와 콘텐츠 표 여섯의 DELETE, 새로 생긴 권한 없음',
          before - after == {(table, 'DELETE') for table in OLD_DELETE} and after - before == set())
    check('앱 계정(wisync_app) 자체와 앱 역할 모두 manuals DELETE 없음', not any(
        db.execute("SELECT has_table_privilege(%s, 'wisync.manuals', 'DELETE') AS d", (role,)).fetchone()['d']
        for role in (APP, LOGIN)))
    deletable = [row['relname'] for row in db.execute(DELETABLE, (APP,))]
    print(f'     지금 앱 역할이 DELETE할 수 있는 wisync 표: {deletable}')
    check('앱 역할이 DELETE할 수 있는 wisync 표 = account_sessions, generations(백엔드가 지우는 두 표)',
          deletable == ['account_sessions', 'generations'])
    check('콘텐츠 표 여섯의 SELECT·INSERT·UPDATE는 그대로', all(
        db.execute('SELECT has_table_privilege(%s, %s, %s) AS p', (APP, f'wisync.{table}', kind)).fetchone()['p']
        for table in CONTENT_TABLES for kind in ('SELECT', 'INSERT', 'UPDATE')))
    check('앱 역할의 manuals SELECT·INSERT·UPDATE는 그대로', all(
        db.execute("SELECT has_table_privilege(%s, 'wisync.manuals', %s) AS p", (APP, kind)).fetchone()['p']
        for kind in ('SELECT', 'INSERT', 'UPDATE')))

    print('4. 앱 계정으로 매뉴얼 지우기 → 42501, 딸린 기록 그대로')
    manual, generation = seed(db, app, owner, '가짜 매뉴얼')
    count = linked(db, manual)
    for label, sql in (('DELETE', 'DELETE FROM wisync.manuals WHERE manual_id=%s'),
                       ('TRUNCATE', 'TRUNCATE wisync.manuals CASCADE')):
        rows, exc = as_app(app, sql, (manual,) if '%s' in sql else ())
        print(f'     {label}: {type(exc).__name__} sqlstate={getattr(exc, "sqlstate", None)}')
        check(f'앱 계정의 매뉴얼 {label} 거부(42501), 매뉴얼과 딸린 행 그대로',
              isinstance(exc, errors.InsufficientPrivilege) and exc.sqlstate == '42501' and linked(db, manual) == count
              and db.execute('SELECT 1 FROM wisync.manuals WHERE manual_id=%s', (manual,)).fetchone())

    for table in CONTENT_TABLES:
        rows, exc = as_app(app, f'DELETE FROM wisync.{table}')
        check(f'앱 계정의 {table} DELETE 거부(42501), 딸린 행 그대로',
              isinstance(exc, errors.InsufficientPrivilege) and linked(db, manual) == count)

    print('5. 백엔드가 쓰는 일은 그대로')
    rows, exc = as_app(app, '''UPDATE wisync.content_videos SET duration_seconds = 10 WHERE content_id IN (
                               SELECT content_id FROM wisync.contents WHERE generation_id=%s)''', (generation,))
    check('앱 계정의 영상 정보 고치기(UPDATE 그대로)', exc is None and rows == 1)
    with app.transaction():  # auth.py와 같은 세션 넣기·지우기
        app.execute('INSERT INTO wisync.account_sessions(digest, account_id, expires_at) '
                    "VALUES (%s, %s, now() + interval '1 hour'), (%s, %s, now() - interval '1 hour')",
                    (b'\x01' * 32, owner, b'\x02' * 32, owner))
    rows, exc = as_app(app, 'DELETE FROM wisync.account_sessions WHERE expires_at < now()')
    check('앱 계정의 지난 세션 지우기(auth.py:269와 같은 DELETE)', exc is None and rows == 1)
    rows, exc = as_app(app, 'DELETE FROM wisync.account_sessions WHERE account_id=%s', (owner,))
    check('앱 계정의 계정별 세션 지우기(auth.py:281와 같은 DELETE)', exc is None and rows == 1)
    rows, exc = as_app(app, '''UPDATE wisync.manuals SET outline='[]', status='draft', revision=revision+1
                               WHERE manual_id=%s RETURNING revision''', (manual,))
    check('앱 계정의 매뉴얼 내용·상태·저장 번호 고치기', exc is None and rows == [{'revision': 1}])
    rows, exc = as_app(app, 'DELETE FROM wisync.generations WHERE generation_id=%s', (generation,))
    check('앱 계정의 생성 삭제(courses.py와 같은 DELETE) → 콘텐츠·결과·시청 기록 함께 삭제, 승인본·검토 기록 그대로',
          exc is None and rows == 1 and linked(db, manual) == 2)

    print('6. 스키마 소유자는 백업 뒤 직접 지울 수 있음(매뉴얼 3.1의 4번)')
    with db.transaction():
        db.execute('DELETE FROM wisync.manuals WHERE manual_id=%s', (manual,))
    check('스키마 소유자의 매뉴얼 삭제 → 승인본·검토 기록 함께 삭제(CASCADE)', linked(db, manual) == 0)

    print('7. origin/develop 백엔드 사본: store.prepare 두 번(바뀐 권한 파일 실행), check_db.py after')
    if t011.backend(owner_url, app_url):
        check('백엔드가 켠 뒤에도 앱 역할의 wisync 권한 = 3단계 결과(manuals·콘텐츠 표 DELETE 없음)', privileges(db) == after)


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    if psycopg.conninfo.conninfo_to_dict(admin_url).get('host') not in ('127.0.0.1', 'localhost'):
        print('시험 클러스터는 127.0.0.1에서만 실행하세요.', file=sys.stderr)
        return 2
    name = f'wisync_testmd_{secrets.token_hex(4)}'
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
