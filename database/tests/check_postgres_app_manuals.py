"""앱 역할의 작업지침서(wisync.manuals)와 콘텐츠 표 여섯(contents~quiz_choices) 삭제 권한 회수(grants/app.sql) 시험.
테스트용 PostgreSQL 전용, 가짜 데이터.

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_app_manuals

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 하나와 역할 세 개(wisync_app_runtime, wisync_app,
wisync_directory_operator), 백엔드 사본 시험 때 앱 역할에 드는 역할 셋(둘째 로그인 wisync_app_b,
NOLOGIN 역할 wisync_app_nologin, 슈퍼유저 로그인 wisync_app_super)을 만들고 끝나면 지웁니다.
이 여섯 역할 가운데 하나라도 이미 있는 클러스터에서는 시작 전에 멈춥니다.
시험 클러스터는 127.0.0.1 trust(비밀번호 없이 접속)여야 합니다(앱 계정 wisync_app으로 직접 접속).

먼저 예전 권한(DELETE ON wisync.manuals)을 다시 줘서 "앱이 매뉴얼을 지우면 검토 기록·학습 결과·시청 기록이
함께 사라짐"을 재현하고, 지금 권한 파일을 두 번 실행해 그 DELETE 하나만 회수되는지(다른 권한은 그대로),
앱 계정의 매뉴얼 DELETE·TRUNCATE가 42501로 막히는지, 백엔드가 쓰는 일(매뉴얼 추가·수정, 생성 삭제)은
그대로 되는지, 스키마 소유자는 지울 수 있는지 봅니다. 적용 기록(schema_migrations)은 앱 역할이 name 칼럼만
읽고(SELECT), 다른 칼럼 읽기와 넣기·고치기·지우기는 42501로 막히며, 다시 실행하면 손으로 준 권한이 회수되는지 봅니다.

백엔드 사본 시험(선택): WISYNC_TEST_BACKEND_PYTHON이 있으면 check_postgres_011과 같은 방법으로
store.prepare 두 번과 check_db.py after를 보고, 회사 운영 방식(소유자 주소 없이 앱 계정으로만 켬)으로
적용 기록 읽기 권한, 모르는 번호, 빠진 번호, 직원 관리 SET 권한 점검을 봅니다. 직원 관리 권한은 앱 역할에 든
로그인(슈퍼유저 제외)을 모두 보아, 하나라도 없으면 그 이름을 알리고 멈추는지 봅니다(develop 3d318ab부터, 매뉴얼 9.6절).
값이 없으면 '미검증'으로 건너뜁니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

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
OTHER_LOGIN = 'wisync_app_b'  # 직원 관리 역할 없이 앱 역할만 받은 둘째 로그인(9단계)
NOLOGIN_MEMBER = 'wisync_app_nologin'  # 앱 역할에 든 NOLOGIN 역할(9단계, 점검 대상 아님)
SUPER_LOGIN = 'wisync_app_super'  # 앱 역할에 든 슈퍼유저 로그인(9단계, 점검 대상 아님)
ROLES = (LOGIN, OTHER_LOGIN, NOLOGIN_MEMBER, SUPER_LOGIN, APP, OPERATOR)
GRANTS = MIGRATIONS / 'grants'
ROOT = Path(__file__).resolve().parents[2]
NAMES = 'SELECT name FROM wisync.schema_migrations ORDER BY name'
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

    print('7. 적용 기록(schema_migrations): 앱 역할은 이름(name) 칼럼만 읽음(서버가 켤 때 번호를 견줌)')
    names = [row['name'] for row in db.execute(NAMES)]
    check('app.sql 뒤 앱 역할의 적용 기록 권한 = name 칼럼 SELECT 하나(표 단위 권한 없음)', migration_privileges(db) == ONLY_NAME)
    rows, exc = as_app(app, NAMES)
    check('앱 계정이 적용한 번호의 이름을 모두 읽음(마지막 번호까지)', exc is None and [row['name'] for row in rows] == names
          == [path.name for path in sorted(MIGRATIONS.glob('*.sql'))])
    for label, sql in (('sha256 읽기', 'SELECT sha256 FROM wisync.schema_migrations'),
                       ('applied_at 읽기', 'SELECT applied_at FROM wisync.schema_migrations'),
                       ('표 전체 읽기(SELECT *)', 'SELECT * FROM wisync.schema_migrations'),
                       ('넣기', "INSERT INTO wisync.schema_migrations(name, sha256) VALUES ('099_fake.sql', 'x')"),
                       ('고치기', "UPDATE wisync.schema_migrations SET name = name"),
                       ('지우기', 'DELETE FROM wisync.schema_migrations'),
                       ('TRUNCATE', 'TRUNCATE wisync.schema_migrations')):
        rows, exc = as_app(app, sql)
        check(f'앱 계정의 적용 기록 {label} 거부(42501)', isinstance(exc, errors.InsufficientPrivilege))
    check('적용 기록 그대로', [row['name'] for row in db.execute(NAMES)] == names)
    check('명단 운영자 역할·PUBLIC은 적용 기록 권한 없음', not any(
        db.execute("SELECT has_any_column_privilege(%s, 'wisync.schema_migrations', %s) AS p", (role, kind)).fetchone()['p']
        for role in (OPERATOR, 'public') for kind in ('SELECT', 'INSERT', 'UPDATE')))
    db.execute(f'GRANT ALL ON wisync.schema_migrations TO {APP}')
    db.execute(f'GRANT UPDATE (sha256), SELECT (applied_at) ON wisync.schema_migrations TO {APP}')
    db.execute((GRANTS / 'app.sql').read_text(encoding='utf-8'))
    check('손으로 표 전체·칼럼 권한을 더 줘도 app.sql을 다시 실행하면 name SELECT 하나만 남음', migration_privileges(db) == ONLY_NAME)
    db.execute('ALTER TABLE wisync.schema_migrations RENAME TO schema_migrations_away')
    try:
        db.execute((GRANTS / 'app.sql').read_text(encoding='utf-8'))
        check('적용 기록 표가 없는 DB(손으로 SQL만 실행)에서도 app.sql 오류 없음(그 줄만 건너뜀)', True)
    finally:
        db.execute('ALTER TABLE wisync.schema_migrations_away RENAME TO schema_migrations')
    check('권한 그대로(name SELECT 하나)', migration_privileges(db) == ONLY_NAME and privileges(db) == after)

    print('8. origin/develop 백엔드 사본: store.prepare 두 번(바뀐 권한 파일 실행), check_db.py after')
    if t011.backend(owner_url, app_url):
        check('백엔드가 켠 뒤에도 앱 역할의 wisync 권한 = 3·7단계 결과(manuals·콘텐츠 표 DELETE 없음, 적용 기록은 name만)',
              privileges(db) == after)
        company(db, owner_url, app_url)


ONLY_NAME = {('schema_migrations.name', 'SELECT')}


def lacks(login):
    """백엔드(check_db.not_ready)가 직원 관리 권한 없는 앱 로그인마다 내는 문구. 서버를 켤 때와 check_db.py after가 같다."""
    return f'앱 서버 계정 {login}에 직원 관리 권한({OPERATOR})이 없어요.'


def migration_privileges(db):
    return {one for one in privileges(db) if one[0].split('.')[0] == 'schema_migrations'}


def company(db, owner_url, app_url):
    """회사 운영 방식: 소유자 주소 없이 앱 계정으로만 켤 때 적용 기록·직원 관리 권한 점검(origin/develop 백엔드 사본)."""
    print('9. 회사 운영 방식(소유자 주소 없음): 적용 기록 읽기 권한, 모르는 번호, 빠진 번호, 직원 관리 SET 권한')
    archive = subprocess.run(['git', 'archive', '--format=tar', 'origin/develop', 'back-end'], cwd=ROOT,
                             capture_output=True, check=True).stdout
    app_sql = (GRANTS / 'app.sql').read_text(encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='wisyncmd_company_') as folder:
        folder = Path(folder)
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            tar.extractall(folder / 'copy', filter='data')
        shutil.copytree(ROOT / 'database', folder / 'copy' / 'database',
                        ignore=shutil.ignore_patterns('__pycache__', 'drafts', '*.pyc'))
        env = {key: value for key, value in os.environ.items() if key != 'WISYNC_MIGRATION_DATABASE_URL'}
        env.update({'WISYNC_DATA_DIR': str(folder / 'data'), 'WISYNC_CONTENT_DIR': str(folder / 'data' / 'files'),
                    'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'})

        def run(label, url=app_url, args=('-c', "import store; print('켜짐'); store.pool.close()"), owner=False):
            result = subprocess.run([os.environ['WISYNC_TEST_BACKEND_PYTHON'], '-B', *args], cwd=folder / 'copy' / 'back-end',
                                    env={**env, 'DATABASE_URL': url, **({'WISYNC_MIGRATION_DATABASE_URL': owner_url} if owner else {})},
                                    capture_output=True, text=True, encoding='utf-8', errors='replace')
            said = (result.stdout + result.stderr).strip()
            print(f'     {label}: 결과 코드 {result.returncode}: {said[-400:]}')
            return result.returncode, said

        code, said = run('지금 그대로 켜기')
        check('적용 기록을 읽고 켜짐, "확인하지 못했어요" 경고 없음', code == 0 and '켜짐' in said and '확인하지 못했어요' not in said)
        db.execute(f'REVOKE ALL ON wisync.schema_migrations FROM {APP}')
        code, said = run('바꾸기 전 재현(이름 읽기 권한 없음)')
        check('바꾸기 전: 경고만 하고 그대로 켜짐(번호를 견주지 못함)', code == 0 and '켜짐' in said and '확인하지 못했어요' in said)
        db.execute(app_sql)
        db.execute("INSERT INTO wisync.schema_migrations(name, sha256) VALUES ('099_fake.sql', 'x')")
        code, said = run('모르는 번호가 있음')
        check('모르는 번호: 켜지 않고 번호를 알림', code != 0 and '켜짐' not in said and '이 코드에 없는 번호: 099_fake.sql' in said)
        code, said = run('check_db.py after', args=('check_db.py', 'after'), owner=True)
        check('check_db.py after도 모르는 번호를 알림', code == 1 and '099_fake.sql을 이 코드가 몰라요.' in said)
        db.execute("DELETE FROM wisync.schema_migrations WHERE name = '099_fake.sql'")
        last = db.execute('SELECT name, sha256, applied_at FROM wisync.schema_migrations ORDER BY name DESC LIMIT 1').fetchone()
        db.execute('DELETE FROM wisync.schema_migrations WHERE name = %(name)s', last)
        code, said = run('마지막 번호의 기록이 빠짐')
        check('빠진 번호: 켜지 않고 그 번호를 알림', code != 0 and '켜짐' not in said and f"{last['name']}을 적용하지 않았어요." in said)
        db.execute('INSERT INTO wisync.schema_migrations(name, sha256, applied_at) VALUES (%(name)s, %(sha256)s, %(applied_at)s)', last)
        db.execute(f'REVOKE {OPERATOR} FROM {LOGIN}')
        code, said = run('직원 관리 역할을 뺀 앱 계정')
        check('직원 관리 SET 권한 없음: 켜지 않고 그 계정 이름을 알림', code != 0 and '켜짐' not in said and lacks(LOGIN) in said)
        code, said = run('check_db.py after', args=('check_db.py', 'after'), owner=True)
        check('check_db.py after도 같은 문구로 알림(앱 로그인 하나, 권한 없음)', code == 1 and '문제가 1개 있어요.' in said and lacks(LOGIN) in said)
        db.execute(f'GRANT {OPERATOR} TO {LOGIN} WITH INHERIT FALSE, SET TRUE')
        db.execute(f'CREATE ROLE {OTHER_LOGIN} LOGIN IN ROLE {APP}')
        other_url = psycopg.conninfo.make_conninfo(app_url, user=OTHER_LOGIN)
        code, said = run('둘째 로그인(앱 역할만, 직원 관리 없음)', url=other_url)
        check('둘째 로그인으로 켜면 멈추고 그 계정 이름을 알림', code != 0 and '켜짐' not in said and lacks(OTHER_LOGIN) in said)
        code, said = run('check_db.py after', args=('check_db.py', 'after'), owner=True)
        check('check_db.py after도 멈추고 권한 없는 로그인 wisync_app_b만 알림(wisync_app은 권한 있음, 9.6절)',
              code == 1 and '문제가 1개 있어요.' in said and lacks(OTHER_LOGIN) in said and lacks(LOGIN) not in said)
        db.execute(f'GRANT {OPERATOR} TO {OTHER_LOGIN} WITH INHERIT TRUE, SET FALSE')
        code, said = run('check_db.py after', args=('check_db.py', 'after'), owner=True)
        check('직원 관리 역할을 INHERIT로만(SET 없이) 받은 로그인도 권한 없음으로 알림',
              code == 1 and '문제가 1개 있어요.' in said and lacks(OTHER_LOGIN) in said)
        db.execute(f'GRANT {OPERATOR} TO {OTHER_LOGIN} WITH SET TRUE')
        code, said = run('check_db.py after', args=('check_db.py', 'after'), owner=True)
        check('앱 로그인 둘 모두 SET 권한이 있으면 통과', code == 0 and '표, 칼럼, 권한이 모두 있어요.' in said)
        code, said = run('둘째 로그인으로 켜기(SET 권한 받은 뒤)', url=other_url)
        check('둘째 로그인으로도 켜짐', code == 0 and '켜짐' in said)
        db.execute(f'DROP ROLE {OTHER_LOGIN}')
        db.execute(f'CREATE ROLE {NOLOGIN_MEMBER} NOLOGIN IN ROLE {APP}')
        db.execute(f'CREATE ROLE {SUPER_LOGIN} LOGIN SUPERUSER IN ROLE {APP}')
        code, said = run('check_db.py after', args=('check_db.py', 'after'), owner=True)
        check('앱 역할에 든 NOLOGIN 역할과 슈퍼유저 로그인은 직원 관리 권한이 없어도 보지 않음(통과)',
              code == 0 and '표, 칼럼, 권한이 모두 있어요.' in said and NOLOGIN_MEMBER not in said and SUPER_LOGIN not in said)
        db.execute(f'DROP ROLE {NOLOGIN_MEMBER}')
        db.execute(f'DROP ROLE {SUPER_LOGIN}')
        db.execute(f'REVOKE {APP} FROM {LOGIN}')
        code, said = run('check_db.py after', args=('check_db.py', 'after'), owner=True)
        check('앱 역할에 든 로그인이 하나도 없으면 멈추고 알림',
              code == 1 and f'{APP}로 접속하는 앱 서버 계정이 없어요. (database/docs/manual 2.2절)' in said)
        db.execute(f'GRANT {APP} TO {LOGIN}')
        code, said = run('되돌린 뒤 다시 켜기')
        check('모두 되돌린 뒤 wisync_app으로 켜짐, 경고 없음', code == 0 and '켜짐' in said and '확인하지 못했어요' not in said)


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
