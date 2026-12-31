"""마이그레이션 011(장면 주의사항 칸 video_scenes.caution) 시험 (테스트용 PostgreSQL 전용, 가짜 데이터).

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_011

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 두 개와 역할 세 개(wisync_app_runtime, wisync_app,
wisync_directory_operator)를 만들고 끝나면 지웁니다. 세 역할이 이미 있는 클러스터에서는 시작 전에 멈춥니다.
앱 계정 wisync_app(LOGIN, wisync_app_runtime의 구성원, 매뉴얼 2.2절과 같은 모양)으로 직접 접속해 새 칸을 읽고 씁니다.
그래서 시험 클러스터는 127.0.0.1 trust(비밀번호 없이 접속)여야 합니다.

백엔드 사본 시험(선택): WISYNC_TEST_BACKEND_PYTHON에 psycopg·psycopg_pool이 있는 파이썬 경로를 넣으면
origin/develop의 back-end/를 운영체제 임시 폴더에 꺼내고(git archive) 이 저장소의 database/를 옆에 복사한 뒤
그 사본의 store.prepare(켤 때 준비)와 check_db.py after를 실행합니다. 자료 폴더도 임시 폴더로 바꿉니다(끝나면 지움).
값이 없으면 이 부분은 '미검증'으로 건너뜁니다. 작업 폴더의 백엔드는 켜지 않습니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import shutil
import secrets
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from database.db.directory.postgres import MIGRATIONS, DirectoryError, migrate
from database.tests.check_postgres_004 import APPLIED, PASSED, ROLLBACK, apply_until, blocked, catalog, check, rejects
from database.tests import check_postgres_010 as t010

ROOT = Path(__file__).resolve().parents[2]
NAME_011 = '011_video_scene_caution.sql'
ROLLBACK_008 = ROLLBACK.with_name('postgresql_008_down.sql')
ROLLBACK_009 = ROLLBACK.with_name('postgresql_009_down.sql')
ROLLBACK_010 = ROLLBACK.with_name('postgresql_010_down.sql')
ROLLBACK_011 = ROLLBACK.with_name('postgresql_011_down.sql')
APP = 'wisync_app_runtime'   # 권한을 받는 역할(NOLOGIN)
LOGIN = 'wisync_app'         # 앱 서버가 접속하는 계정(LOGIN, APP의 구성원)
OPERATOR = 'wisync_directory_operator'
ROLES = (LOGIN, APP, OPERATOR)
APP_SQL = (MIGRATIONS / 'grants' / 'app.sql').read_text(encoding='utf-8')
COUNT = 'SELECT count(*) AS n FROM wisync.schema_migrations'
# 백엔드 사본이 켤 때 적용하는 파일 전체(2026-12-28 012 추가 때 011 고정값에서 바꿈)
LATEST = [path.name for path in sorted(MIGRATIONS.glob('*.sql'))]
# caution을 뺀 장면 행 (011 전후 비교용)
SCENES = '''SELECT video_scene_id, content_id, scene_no, title, caption, locator, start_seconds, end_seconds
            FROM wisync.video_scenes ORDER BY video_scene_id'''
# 011이 더하는 칼럼 하나 (catalog()의 칼럼 줄 모양)
CAUTION_ROW = {'table_name': 'video_scenes', 'column_name': 'caution', 'data_type': 'text',
               'is_nullable': 'NO', 'column_default': "''::text", 'is_identity': 'NO'}
# PostgreSQL 18부터 NOT NULL도 이름 있는 제약으로 pg_constraint에 남는다(이 시험은 PostgreSQL 19)
CAUTION_NOT_NULL = {'tbl': 'wisync.video_scenes', 'conname': 'video_scenes_caution_not_null', 'def': 'NOT NULL caution'}
# 백엔드 back-end/courses.py:110(origin/develop a567e57)의 장면 저장 SQL. caution 없이 저장한다
OLD_INSERT = '''INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, locator, start_seconds, end_seconds)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s)'''
# 백엔드가 caution을 쓰게 되면 쓸 SQL(안내 문구의 예시와 같다)
NEW_INSERT = '''INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, caution, locator, start_seconds, end_seconds)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)'''
# 백엔드 back-end/courses.py:203(body_of)의 장면 읽기 SQL에 caution만 더한 것
READ_SQL = '''SELECT s.scene_no AS id, s.title, s.caption AS detail, s.caution, s.locator,
                     v.duration_seconds::float8 AS seconds, s.start_seconds::float8 AS start, s.end_seconds::float8 AS end
              FROM wisync.contents c JOIN wisync.content_videos v ON v.content_id = c.content_id
              JOIN wisync.video_scenes s ON s.content_id = v.content_id
              WHERE c.generation_id=%s ORDER BY s.scene_no'''


def with_caution(found):
    """catalog() 결과에 011의 칼럼 한 줄(과 PostgreSQL 18 이상이면 그 NOT NULL 제약 한 줄)만 더한 것."""
    columns, constraints, indexes, others = found
    if any(row['def'].startswith('NOT NULL ') for row in constraints):
        constraints = sorted(constraints + [CAUTION_NOT_NULL], key=lambda row: (row['tbl'], row['conname']))
    return [sorted(columns + [CAUTION_ROW], key=lambda row: (row['table_name'], row['column_name'])),
            constraints, indexes, others]


def migrate_fails(db, error, sql_dir=None):
    return t010.migrate_fails(db, error, sql_dir)


def migrate_to(db, last):
    """서버가 켤 때 쓰는 postgres.migrate로 있는 번호를 모두 적용한 뒤, last 다음 번호는 높은 번호부터 되돌려 last까지만 남긴다.
    (2026-12-28 012 추가 때 011용으로 더하고, 2026-12-31 013 추가 때 012 시험도 쓰도록 번호를 받게 함)"""
    migrate(db)
    later = [row['name'] for row in db.execute(
        'SELECT name FROM wisync.schema_migrations WHERE name > %s ORDER BY name DESC', (last,))]
    for name in later:
        db.execute(ROLLBACK.with_name(f'postgresql_{name[:3]}_down.sql').read_text(encoding='utf-8'))
    return later


def migrate_to_011(db):
    """011까지만 남긴다. 이 시험은 011 상태를 본다. 012는 check_postgres_012, 013은 check_postgres_013"""
    return migrate_to(db, NAME_011)


# 011 다음 번호가 새로 만든 표(백엔드 사본은 마지막 번호까지 적용하므로 구조 비교에서 뺀다). 012는 표를 만들지 않음
LATER_TABLES = ('manual_pictures',)  # 013


def without_later(found):
    """catalog() 결과에서 LATER_TABLES의 칼럼·제약·인덱스를 뺀 것(트리거·함수는 없음)."""
    columns, constraints, indexes, others = found
    return [[row for row in columns if row['table_name'] not in LATER_TABLES],
            [row for row in constraints if row['tbl'] not in {f'wisync.{name}' for name in LATER_TABLES}],
            [row for row in indexes if not row['indexname'].startswith(LATER_TABLES)], others]


def scene_rows(db):
    return db.execute(SCENES).fetchall()


def cautions(db):
    return [row['caution'] for row in db.execute('SELECT caution FROM wisync.video_scenes ORDER BY video_scene_id')]


def seed(db):
    """010 상태의 가짜 자료(소유자): 사원 둘, 매뉴얼, 게시한 생성(영상, 장면 둘, 퀴즈). 장면 하나는 자막이 빈 글."""
    first, second, manual, kinds, generation = t010.seed(db)
    with db.transaction():
        db.execute('''INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, locator)
                      VALUES (%s, 2, '2단계', '', 'PDF 2쪽')''', (kinds['video'],))
    return first, second, manual, kinds, generation


def privileges(db):
    """wisync_app 계정이 caution 칼럼에 가진 권한(구성원 권한 포함)."""
    return db.execute('''SELECT has_column_privilege(%(r)s, 'wisync.video_scenes', 'caution', 'SELECT') AS s,
                                has_column_privilege(%(r)s, 'wisync.video_scenes', 'caution', 'INSERT') AS i,
                                has_column_privilege(%(r)s, 'wisync.video_scenes', 'caution', 'UPDATE') AS u''',
                      {'r': LOGIN}).fetchone()


def test(db, base, admin, app_url, owner_url):
    print('1. 기준: 007까지, 010까지 적용한 구조 (앱 역할 없음)')
    apply_until(base, 7)
    after_007 = catalog(base)
    apply_until(base, 10)
    after_010 = catalog(base)
    apply_until(db, 10)
    check('001~010 적용 기록 열 줄(팀원 DB와 같은 상태)', db.execute(COUNT).fetchone()['n'] == 10)
    check('010까지 적용한 두 DB의 구조가 같음', catalog(db) == after_010)
    first, second, manual, kinds, generation = seed(db)
    before = scene_rows(db)
    check('예전 장면 두 줄(자막 있음·빈 글)', [row['caption'] for row in before] == ['가짜 자막', ''])

    print('2. 서버가 켤 때 쓰는 postgres.migrate로 011 적용 → 예전 장면은 빈 글')
    migrate_to_011(db)
    check('011 적용 기록, 001~011 열한 줄', db.execute(APPLIED, (NAME_011,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 11)
    check("예전 장면의 caution이 모두 빈 글('')", cautions(db) == ['', ''])
    check('예전 장면의 다른 칼럼 값 그대로', scene_rows(db) == before)
    check('구조 = 010 구조 + video_scenes.caution 칼럼 하나(text, NOT NULL, 기본값 빈 글)와 그 NOT NULL 제약. 다른 제약·인덱스·함수 그대로',
          catalog(db) == with_caution(after_010))
    last = db.execute('''SELECT attname FROM pg_attribute WHERE attrelid = 'wisync.video_scenes'::regclass
                         AND attnum > 0 AND NOT attisdropped ORDER BY attnum DESC LIMIT 1''').fetchone()['attname']
    check('caution은 video_scenes의 마지막 칼럼', last == 'caution')
    after_011 = catalog(db)
    migrate_to_011(db)
    check('migrate 두 번 실행해도 같음', catalog(db) == after_011 and db.execute(COUNT).fetchone()['n'] == 11)

    print('3. 빈 값 막기 (소유자)')
    rejects('caution을 NULL로 고치기 차단', db, errors.NotNullViolation, 'UPDATE wisync.video_scenes SET caution = NULL')
    rejects('caution에 NULL을 넣어 저장 차단', db, errors.NotNullViolation,
            "INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, caution) VALUES (%s, 9, '가짜', '', NULL)",
            (kinds['video'],))
    check('막힌 뒤 행 그대로', cautions(db) == ['', ''])

    print('4. 앱 역할을 011 뒤에 만들고 grants/app.sql 실행 → 앱 계정(wisync_app)으로 직접 접속해 읽고 쓰기')
    admin.execute(f'CREATE ROLE {APP} NOLOGIN')
    admin.execute(f'CREATE ROLE {OPERATOR} NOLOGIN')
    admin.execute(f'CREATE ROLE {LOGIN} LOGIN IN ROLE {APP}')
    # 서버가 켤 때 직원 관리 역할을 SET으로 쓸 수 있는지 본다(back-end/check_db.py not_ready). 매뉴얼 2.2-5와 같은 방법
    admin.execute(f'GRANT {OPERATOR} TO {LOGIN} WITH INHERIT FALSE, SET TRUE')
    db.execute(APP_SQL)
    db.execute(APP_SQL)
    check('grants/app.sql 두 번 실행 오류 없음, 구조 그대로', catalog(db) == after_011)
    check('wisync_app의 caution 권한: SELECT·INSERT·UPDATE(표 단위 권한에서 옴)',
          privileges(db) == {'s': True, 'i': True, 'u': True})
    check('video_scenes 권한은 표 단위(칼럼 단위 권한 없음)', db.execute('''SELECT count(*) AS n
        FROM pg_attribute WHERE attrelid = 'wisync.video_scenes'::regclass AND attacl IS NOT NULL''').fetchone()['n'] == 0)
    with psycopg.connect(app_url, row_factory=dict_row, autocommit=True) as app:
        check('앱 계정으로 접속(current_user = wisync_app)',
              app.execute('SELECT current_user AS u').fetchone()['u'] == LOGIN)
        check('앱 계정: 예전 장면의 caution 읽기(빈 글)', [row['caution'] for row in app.execute(
            'SELECT caution FROM wisync.video_scenes ORDER BY scene_no')] == ['', ''])
        with app.transaction():
            app.execute(OLD_INSERT, (kinds['video'], 3, '3단계', '토크 체결', 'PDF 3쪽', 10, 20))
        check('앱 계정: 지금 백엔드 SQL(caution 없이 저장)이 그대로 동작, caution은 빈 글', app.execute(
            'SELECT caution FROM wisync.video_scenes WHERE scene_no = 3').fetchone()['caution'] == '')
        with app.transaction():
            app.execute(NEW_INSERT, (kinds['video'], 4, '4단계', 'M10 볼트를 조인다.', '이미 조인 볼트는 다시 조이지 않는다.',
                                     'PDF 3쪽', 20, 30))
        check('앱 계정: caution을 넣어 저장(INSERT)', app.execute(
            'SELECT caution FROM wisync.video_scenes WHERE scene_no = 4').fetchone()['caution']
              == '이미 조인 볼트는 다시 조이지 않는다.')
        with app.transaction():
            changed = app.execute('''UPDATE wisync.video_scenes SET caution = %s
                                     WHERE content_id = %s AND scene_no = 1''', ('장갑을 낀다.', kinds['video'])).rowcount
        check('앱 계정: 예전 장면의 caution 고치기(UPDATE)', changed == 1 and app.execute(
            'SELECT caution FROM wisync.video_scenes WHERE scene_no = 1').fetchone()['caution'] == '장갑을 낀다.')
        scenes = app.execute(READ_SQL, (generation,)).fetchall()
        check('앱 계정: 화면에 줄 장면 읽기(백엔드 body_of SQL + caution)', [(s['id'], s['caution']) for s in scenes]
              == [(1, '장갑을 낀다.'), (2, ''), (3, ''), (4, '이미 조인 볼트는 다시 조이지 않는다.')])
        rejects('앱 계정: caution을 NULL로 고치기 차단', app, errors.NotNullViolation,
                'UPDATE wisync.video_scenes SET caution = NULL WHERE scene_no = 2')
        rejects('앱 계정: caution에 NULL을 넣어 저장 차단', app, errors.NotNullViolation, NEW_INSERT,
                (kinds['video'], 5, '5단계', '', None, '', None, None))
        with app.transaction():
            app.execute("UPDATE wisync.video_scenes SET caution = '' WHERE scene_no = 1")
        check("앱 계정: 빈 글('')로 되돌리기 허용(주의사항 없음)", app.execute(
            'SELECT caution FROM wisync.video_scenes WHERE scene_no = 1').fetchone()['caution'] == '')

    print('5. 011 되돌리기 머리 검사')
    with db.transaction():
        db.execute("INSERT INTO wisync.schema_migrations(name, sha256) VALUES ('012_fake.sql', 'x')")
    message = blocked('012가 남아 있으면 011 되돌리기 차단', db, ROLLBACK_011)
    check('차단 문구 "011 다음 마이그레이션"', '011 다음 마이그레이션' in message)
    db.execute("DELETE FROM wisync.schema_migrations WHERE name = '012_fake.sql'")
    message = blocked('주의사항이 적힌 장면이 있으면 011 되돌리기 차단', db, ROLLBACK_011)
    print(f'     메시지: {message}')
    check('차단 문구(장면 수와 3.2절 안내)', '적힌 장면이 1개 있어 되돌리지 않았습니다' in message and '3.2절' in message)
    message = blocked('011이 남아 있으면 010 되돌리기 차단', db, ROLLBACK_010)
    check('010 되돌리기 차단 문구', '010 다음 마이그레이션' in message)
    check('차단 뒤 구조·적용 기록·주의사항 그대로', catalog(db) == after_011 and db.execute(COUNT).fetchone()['n'] == 11
          and cautions(db)[3] == '이미 조인 볼트는 다시 조이지 않는다.')

    print('6. 주의사항을 빈 글로 비운 뒤 011 되돌리기 → 010 구조와 같음')
    before = scene_rows(db)
    with db.transaction():
        db.execute("UPDATE wisync.video_scenes SET caution = ''")
    db.execute(ROLLBACK_011.read_text(encoding='utf-8'))
    check('011 기록 삭제, 001~010 열 줄', not db.execute(APPLIED, (NAME_011,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 10)
    check('되돌린 구조 = 010까지 적용한 구조', catalog(db) == after_010)
    check('되돌린 뒤 장면의 다른 칼럼 값 그대로', scene_rows(db) == before)
    with psycopg.connect(app_url, row_factory=dict_row, autocommit=True) as app:
        with app.transaction():
            app.execute(OLD_INSERT, (kinds['video'], 5, '5단계', '', '', None, None))
        check('되돌린 뒤에도 앱 계정이 지금 백엔드 SQL로 장면 저장', app.execute(
            'SELECT count(*) AS n FROM wisync.video_scenes').fetchone()['n'] == 5)
    message = blocked('되돌린 DB에서 011 되돌리기를 또 하면 차단', db, ROLLBACK_011)
    check('차단 문구 "011이 적용되지 않은 DB"', '011이 적용되지 않은 DB' in message)

    print('7. 다시 적용 → 첫 적용 구조, 모든 장면이 빈 글에서 시작')
    migrate_to_011(db)
    check('재적용 구조 = 첫 적용 구조, 열한 줄', catalog(db) == after_011 and db.execute(COUNT).fetchone()['n'] == 11)
    check("재적용 뒤 모든 장면 caution = ''", set(cautions(db)) == {''})
    check('재적용 뒤 wisync_app의 caution 권한 그대로', privileges(db) == {'s': True, 'i': True, 'u': True})

    print('8. 011이 적용된 DB를 011 파일이 없는 코드로 켜면 멈춤 (알려진 일)')
    with tempfile.TemporaryDirectory(prefix='wisync011_') as folder:
        for path in sorted(MIGRATIONS.glob('*.sql')):
            if int(path.name[:3]) <= 10:
                shutil.copy(path, folder)
        message = migrate_fails(db, DirectoryError, Path(folder))
    print(f'     메시지: {message}')
    check('011 없는 코드의 migrate가 멈춤', message == '적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.')

    print('9. 되돌리는 순서 011 → 010 → 009 → 008 → 다시 적용')
    for path in (ROLLBACK_011, ROLLBACK_010, ROLLBACK_009, ROLLBACK_008):
        db.execute(path.read_text(encoding='utf-8'))
    check('011·010·009·008 되돌리기 → 007까지 적용한 구조, 일곱 줄', catalog(db) == after_007
          and db.execute(COUNT).fetchone()['n'] == 7)
    migrate_to_011(db)
    check('다시 적용 → 011 구조, 열한 줄', catalog(db) == after_011 and db.execute(COUNT).fetchone()['n'] == 11)
    db.execute(APP_SQL)
    check('다시 적용한 뒤 grants/app.sql 오류 없음, caution 권한 그대로', privileges(db) == {'s': True, 'i': True, 'u': True})

    print('10. origin/develop 백엔드 사본: 010 상태 DB를 store.prepare(켤 때 준비)가 마지막 번호까지 올림, check_db.py after '
          '(백엔드는 PR #76부터 caution을 저장·전달)')
    db.execute(ROLLBACK_011.read_text(encoding='utf-8'))
    check('백엔드를 켜기 전 010 상태(열 줄)', db.execute(COUNT).fetchone()['n'] == 10)
    if backend(owner_url, app_url):
        check('백엔드가 켤 때 011(과 그 뒤 번호) 적용 → 013의 새 표를 빼면 011 구조(012는 함수 본문만 바꿔 구조 같음)',
              without_later(catalog(db)) == after_011 and catalog(db) != after_011)


def backend(owner_url, app_url):
    python = os.environ.get('WISYNC_TEST_BACKEND_PYTHON')
    if not python:
        print('  [미검증] WISYNC_TEST_BACKEND_PYTHON이 없어 백엔드 사본 시험을 건너뜀')
        return False
    archive = subprocess.run(['git', 'archive', '--format=tar', 'origin/develop', 'back-end'], cwd=ROOT,
                             capture_output=True, check=True).stdout
    commit = subprocess.run(['git', 'rev-parse', '--short', 'origin/develop'], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout.strip()
    with tempfile.TemporaryDirectory(prefix='wisync011_backend_') as folder:
        folder = Path(folder)
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            tar.extractall(folder / 'copy', filter='data')
        shutil.copytree(ROOT / 'database', folder / 'copy' / 'database',
                        ignore=shutil.ignore_patterns('__pycache__', 'drafts', '*.pyc'))
        env = {**os.environ, 'WISYNC_MIGRATION_DATABASE_URL': owner_url, 'DATABASE_URL': app_url,
               'WISYNC_DATA_DIR': str(folder / 'data'), 'WISYNC_CONTENT_DIR': str(folder / 'data' / 'files'),
               'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}
        # 서버 연결(앱 계정)로 점검하고, 적용 기록은 소유자 접속으로 읽는다(앱 계정은 schema_migrations를 못 읽음)
        start = ('import os, psycopg, store, check_db\n'
                 'with store.pool.connection() as db:\n'
                 '    problems = check_db.not_ready(db)\n'
                 "    who = db.execute('SELECT current_user AS u').fetchone()['u']\n"
                 "with psycopg.connect(os.environ['WISYNC_MIGRATION_DATABASE_URL']) as owner:\n"
                 "    applied = [r[0] for r in owner.execute('SELECT name FROM wisync.schema_migrations ORDER BY name')]\n"
                 "print('store.prepare OK', who, len(applied), applied[-1], problems)\n"
                 'store.pool.close()\n')
        for turn in (1, 2):
            result = subprocess.run([python, '-B', '-c', start], cwd=folder / 'copy' / 'back-end', env=env,
                                    capture_output=True, text=True, encoding='utf-8', errors='replace')
            print(f'     ({commit}, {turn}번째 켜기) 결과 코드 {result.returncode}: {result.stdout.strip()} {result.stderr.strip()[-500:]}')
            check(f'백엔드 사본 store.prepare + not_ready 통과({turn}번째 켜기, 앱 계정, 마지막 번호까지 적용)',
                  result.returncode == 0 and f'store.prepare OK {LOGIN} {len(LATEST)} {LATEST[-1]} []' in result.stdout)
        result = subprocess.run([python, '-B', 'check_db.py', 'after'], cwd=folder / 'copy' / 'back-end', env=env,
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        print(f'     check_db.py after: 결과 코드 {result.returncode}: {result.stdout.strip()} {result.stderr.strip()[-500:]}')
        check('백엔드 사본 check_db.py after 통과', result.returncode == 0
              and '표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.' in result.stdout)
        check('사본의 자료 폴더는 임시 폴더 안에만 생김', (folder / 'data' / 'files' / 'videos').is_dir())
    return True


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    names = {'main': f'wisync_test11_{suffix}', 'base': f'wisync_base11_{suffix}'}
    with psycopg.connect(admin_url, autocommit=True) as admin:
        found = [row[0] for row in admin.execute('SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)', (list(ROLES),))]
        if found:
            print(f'{", ".join(found)} 역할이 이미 있는 클러스터입니다. 빈 시험 클러스터에서 실행하세요.', file=sys.stderr)
            return 2
        for name in names.values():
            admin.execute(f'CREATE DATABASE {name}')
        try:
            def connect(name):
                return psycopg.connect(admin_url, dbname=names[name], row_factory=dict_row, autocommit=True)
            info = psycopg.conninfo.conninfo_to_dict(admin_url)
            owner_url = psycopg.conninfo.make_conninfo(admin_url, dbname=names['main'])
            app_url = psycopg.conninfo.make_conninfo(admin_url, dbname=names['main'], user=LOGIN)
            if info.get('host') not in ('127.0.0.1', 'localhost'):
                print('시험 클러스터는 127.0.0.1에서만 실행하세요.', file=sys.stderr)
                return 2
            with connect('base') as base, connect('main') as db:
                test(db, base, admin, app_url, owner_url)
        finally:
            for name in names.values():
                admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            for role in ROLES:
                admin.execute(f'DROP ROLE IF EXISTS {role}')
    print(f'모두 통과: {len(PASSED)}개')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
