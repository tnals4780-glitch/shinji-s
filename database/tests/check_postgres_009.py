"""마이그레이션 009(AI 단계 임베딩 step_embeddings, real[]) 시험 (테스트용 PostgreSQL 전용, 가짜 데이터).

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_009

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 두 개, 스키마 소유자 역할, 앱 역할과 앱 로그인 역할을 만들고 끝나면 지웁니다.
"앱 역할을 마이그레이션 뒤에 만들기"를 시험하므로 클러스터에 wisync_app_runtime 역할이 없어야 합니다.
마이그레이션은 스키마 소유자 역할로 CLI(python -m database.db.directory.cli migrate)를 실행해 적용합니다.
운영·개발 DB 주소를 넣지 마세요. 쓰는 패키지: psycopg(database/requirements.txt).
"""
import hashlib
import os
import random
import secrets
import struct
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from database.db.directory.postgres import MIGRATIONS
from database.tests.check_postgres_004 import APPLIED, PASSED, ROLLBACK, apply_until, blocked, catalog, check, rejects

ROOT = Path(__file__).resolve().parents[2]
NAME_009 = '009_step_embeddings.sql'
ROLLBACK_008 = ROLLBACK.with_name('postgresql_008_down.sql')
ROLLBACK_009 = ROLLBACK.with_name('postgresql_009_down.sql')
ROLLBACK_010 = ROLLBACK.with_name('postgresql_010_down.sql')
APP = 'wisync_app_runtime'
APP_LOGIN = 'wisync_test_app_login'
OWNER = 'wisync_test_schema_owner'
DIGEST = 'a' * 64  # 가짜 모델 지문
# AI 담당 hybrid.py의 SQL에서 표 이름만 wisync_server → wisync로 바꾼 것
SELECT_SQL = '''
                SELECT manual_id, step_no, text_hash, embedding FROM wisync.step_embeddings
                WHERE manual_id = ANY(%s) AND model_digest = %s'''
UPSERT_SQL = '''
                        INSERT INTO wisync.step_embeddings
                        (manual_id, step_no, text_hash, model_digest, embedding) VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (manual_id, step_no) DO UPDATE SET
                        text_hash=excluded.text_hash, model_digest=excluded.model_digest,
                        embedding=excluded.embedding'''


def f32(x):
    """float32로 정확히 나타낼 수 있는 값으로 맞춘다(real은 4바이트 실수)."""
    return struct.unpack('f', struct.pack('f', x))[0]


def unit_vector(rng, size=1024):
    raw = [rng.gauss(0, 1) for _ in range(size)]
    norm = sum(x * x for x in raw) ** 0.5
    return [f32(x / norm) for x in raw]


def text_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def privileges(db):
    return db.execute('''SELECT has_table_privilege(%(r)s, 'wisync.step_embeddings', 'SELECT') AS sel,
        has_table_privilege(%(r)s, 'wisync.step_embeddings', 'INSERT') AS ins,
        has_table_privilege(%(r)s, 'wisync.step_embeddings', 'DELETE') AS del,
        has_table_privilege(%(r)s, 'wisync.step_embeddings', 'TRUNCATE') AS trunc,
        has_column_privilege(%(r)s, 'wisync.step_embeddings', 'text_hash', 'UPDATE') AS upd_hash,
        has_column_privilege(%(r)s, 'wisync.step_embeddings', 'model_digest', 'UPDATE') AS upd_digest,
        has_column_privilege(%(r)s, 'wisync.step_embeddings', 'embedding', 'UPDATE') AS upd_embedding,
        has_column_privilege(%(r)s, 'wisync.step_embeddings', 'manual_id', 'UPDATE') AS upd_manual,
        has_column_privilege(%(r)s, 'wisync.step_embeddings', 'step_no', 'UPDATE') AS upd_step''',
                      {'r': APP}).fetchone()


EXPECTED = {'sel': True, 'ins': True, 'del': False, 'trunc': False, 'upd_hash': True, 'upd_digest': True,
            'upd_embedding': True, 'upd_manual': False, 'upd_step': False}


def cli_migrate(url):
    """스키마 소유자 접속으로 CLI migrate를 실행한다(백엔드·운영과 같은 경로)."""
    result = subprocess.run([sys.executable, '-B', '-m', 'database.db.directory.cli', 'migrate'], cwd=ROOT,
                            env={**os.environ, 'WISYNC_MIGRATION_DATABASE_URL': url, 'PYTHONDONTWRITEBYTECODE': '1'},
                            capture_output=True, text=True, encoding='utf-8', errors='replace')
    print(f'     migrate: 결과 코드 {result.returncode}, {result.stdout.strip()} {result.stderr.strip()}')
    return result.returncode == 0 and '처리 완료' in result.stdout


def down_to_009(db):
    """CLI migrate는 있는 파일을 모두 적용한다. 010 이후가 적용됐으면 높은 번호부터 되돌려 009까지만 남긴다.
    (010은 step_embeddings를 지운다. 이 시험은 009가 만든 표를 보므로 010을 되돌린 상태에서 한다. 010은 check_postgres_010)"""
    later = [row['name'] for row in db.execute(
        "SELECT name FROM wisync.schema_migrations WHERE name > %s ORDER BY name DESC", (NAME_009,))]
    for name in later:
        db.execute(ROLLBACK.with_name(f'postgresql_{name[:3]}_down.sql').read_text(encoding='utf-8'))
    return later


def seed(owner):
    with owner.transaction():
        dept = owner.execute("INSERT INTO wisync.departments(code, name) VALUES ('001', '가짜 부서') "
                             "RETURNING department_id").fetchone()['department_id']
        employee = owner.execute('''INSERT INTO wisync.employees(employee_number, name, department_id)
            VALUES ('00123', '가짜 사원', %s) RETURNING employee_id''', (dept,)).fetchone()['employee_id']
        account = owner.execute('''INSERT INTO wisync.user_accounts(employee_id, password_hash)
            VALUES (%s, '$argon2id$v=19$m=1,t=1,p=1$ZmFrZQ$ZmFrZQ') RETURNING account_id''',
                                (employee,)).fetchone()['account_id']
        return [owner.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path,
            source_filename) VALUES (%s, %s, 'Rev.1', %s, 'a.pdf') RETURNING manual_id''',
                              (account, f'가짜 매뉴얼 {i}', f'manuals/{i}/a.pdf')).fetchone()['manual_id']
                for i in (1, 2)]


def test(admin, owner, base, app, owner_url):
    rng = random.Random(9)
    print('1. 스키마 소유자로 CLI migrate: 있는 번호 모두 적용 → 009 다음 번호는 되돌려 001~009만 남김 (앱 역할 없음)')
    apply_until(base, 8)
    after_008 = catalog(base)
    check('CLI migrate 성공(처리 완료)', cli_migrate(owner_url))
    after_all = catalog(owner)
    later = down_to_009(owner)
    print(f'     되돌린 009 다음 번호: {later}')
    check('009 적용 기록, 001~009 아홉 줄', owner.execute(APPLIED, (NAME_009,)).fetchone() and owner.execute(
        'SELECT count(*) AS n FROM wisync.schema_migrations').fetchone()['n'] == 9)
    check('표 소유자 = 스키마 소유자', owner.execute(
        "SELECT pg_get_userbyid(relowner) AS o FROM pg_class WHERE oid = 'wisync.step_embeddings'::regclass"
    ).fetchone()['o'] == OWNER)
    keys = {row['conname']: row['def'] for row in owner.execute('''SELECT conname, pg_get_constraintdef(oid) AS def
        FROM pg_constraint WHERE conrelid = 'wisync.step_embeddings'::regclass''')}
    print(f'     제약 이름: {sorted(keys)}')
    check('PK (manual_id, step_no)', keys.get('step_embeddings_pkey') == 'PRIMARY KEY (manual_id, step_no)')
    check('FK manual_id → manuals CASCADE, 다른 FK 없음',
          [d for d in keys.values() if d.startswith('FOREIGN KEY')]
          == ['FOREIGN KEY (manual_id) REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE'])
    check('인덱스는 PK 하나', [r['indexname'] for r in owner.execute(
        "SELECT indexname FROM pg_indexes WHERE tablename = 'step_embeddings'")] == ['step_embeddings_pkey'])
    after_009 = catalog(owner)

    print('2. 앱 역할을 마이그레이션 뒤에 만들고 grants/app.sql 다시 실행')
    admin.execute(f'CREATE ROLE {APP} NOLOGIN')
    admin.execute(f'CREATE ROLE {APP_LOGIN} LOGIN IN ROLE {APP}')
    check('역할만 만든 상태: step_embeddings 권한 없음', not any(privileges(owner).values()))
    owner.execute((MIGRATIONS / 'grants' / 'app.sql').read_text(encoding='utf-8'))
    found = privileges(owner)
    print(f'     권한: {found}')
    check('grants/app.sql 뒤 앱 역할 권한 = SELECT·INSERT·UPDATE(text_hash, model_digest, embedding), DELETE 없음',
          found == EXPECTED)
    base.execute((MIGRATIONS / 'grants' / 'app.sql').read_text(encoding='utf-8'))
    check('009 전(008까지) DB에서 grants/app.sql: 오류 없이 건너뜀', base.execute(
        "SELECT to_regclass('wisync.step_embeddings') AS t").fetchone()['t'] is None)

    print('3. AI 코드와 같은 저장·조회 SQL (앱 로그인 역할)')
    manuals = seed(owner)
    vectors = {(manuals[0], n): unit_vector(rng) for n in (1, 2, 3)}
    with app.transaction(), app.cursor() as cursor:
        cursor.executemany(UPSERT_SQL, [(*k, text_hash(f'단계 {k[1]}'), DIGEST, v) for k, v in vectors.items()])
    rows = app.execute(SELECT_SQL, ([manuals[0], manuals[1]], DIGEST)).fetchall()
    check('저장한 3줄을 조회', len(rows) == 3)
    # PostgreSQL은 real을 float32 값이 정확히 되돌아오는 가장 짧은 십진수로 보낸다. Python float(8바이트)로 읽은 값을
    # 다시 float32로 맞추면 저장한 값과 비트까지 같다.
    check('1024개 float32 값이 저장·조회 뒤 그대로(float32로 비교, 손실 없음)',
          all([f32(x) for x in row['embedding']] == vectors[row['manual_id'], row['step_no']] for row in rows)
          and all(len(row['embedding']) == 1024 for row in rows))
    check('text_hash 그대로', all(row['text_hash'] == text_hash(f'단계 {row["step_no"]}') for row in rows))
    check('다른 모델 지문으로는 조회되지 않음', app.execute(SELECT_SQL, ([manuals[0]], 'b' * 64)).fetchall() == [])
    new = unit_vector(rng)
    with app.transaction(), app.cursor() as cursor:
        cursor.executemany(UPSERT_SQL, [(manuals[0], 2, text_hash('바뀐 단계 2'), 'sha256:' + 'c' * 64, new)])
    row = app.execute('SELECT text_hash, model_digest, embedding FROM wisync.step_embeddings '
                      'WHERE manual_id = %s AND step_no = 2', (manuals[0],)).fetchone()
    check('같은 단계 다시 저장 → 한 줄을 덮어씀("sha256:" 붙은 지문도 받음)', row == {
        'text_hash': text_hash('바뀐 단계 2'), 'model_digest': 'sha256:' + 'c' * 64, 'embedding': row['embedding']} and [f32(x) for x in row['embedding']] == new
          and owner.execute('SELECT count(*) AS n FROM wisync.step_embeddings').fetchone()['n'] == 3)
    # 2026-12-28 owner 결정: AI 코드가 지우지 않으므로 앱 역할에 DELETE를 주지 않는다(필요해지면 grants/app.sql로 다시 줌)
    try:
        with app.transaction():
            app.execute('DELETE FROM wisync.step_embeddings WHERE manual_id = %s AND step_no > %s', (manuals[0], 2))
    except errors.InsufficientPrivilege:
        check('앱 역할의 임베딩 DELETE 차단(줄 그대로)', owner.execute(
            'SELECT count(*) AS n FROM wisync.step_embeddings').fetchone()['n'] == 3)
    else:
        raise AssertionError('앱 역할의 임베딩 DELETE 차단')

    print('4. 제약 위반 거부')
    good = unit_vector(rng, 4)
    insert = 'INSERT INTO wisync.step_embeddings VALUES (%s, %s, %s, %s, %s)'
    cases = [
        ('원소 0개 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [])),
        ('원소 4097개 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [0.5] * 4097)),
        ('2차원 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [[0.5, 0.5], [0.5, 0.5]])),
        ('NULL 원소 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [0.5, None, 0.5])),
        ('NaN 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [0.5, float('nan')])),
        ('무한대 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [0.5, float('inf')])),
        ('-무한대 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [float('-inf'), 0.5])),
        ('모두 0인 목록 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [0.0] * 1024)),
        ('모두 -0.0인 목록 차단', errors.CheckViolation, (1, text_hash('x'), DIGEST, [-0.0] * 8)),
        ('text_hash 대문자 차단', errors.CheckViolation, (1, text_hash('x').upper(), DIGEST, good)),
        ('text_hash 63자 차단', errors.CheckViolation, (1, text_hash('x')[:63], DIGEST, good)),
        ('model_digest 이름(qwen3-embedding:0.6b) 차단', errors.CheckViolation,
         (1, text_hash('x'), 'qwen3-embedding:0.6b', good)),
        ('model_digest 빈 글자 차단', errors.CheckViolation, (1, text_hash('x'), '', good)),
        ('step_no 0 차단', errors.CheckViolation, (0, text_hash('x'), DIGEST, good)),
        ('NULL embedding 차단', errors.NotNullViolation, (1, text_hash('x'), DIGEST, None)),
    ]
    for label, error, (step, hashed, digest, vector) in cases:
        rejects(label, owner, error, insert, (manuals[1], step, hashed, digest, vector))
    rejects('첫 번호가 1이 아닌 목록 차단', owner, errors.CheckViolation,
            "INSERT INTO wisync.step_embeddings VALUES (%s, 1, %s, %s, '[0:1]={0.6,0.8}')",
            (manuals[1], text_hash('x'), DIGEST))
    rejects('없는 매뉴얼 차단', owner, errors.ForeignKeyViolation, insert, (999999, 1, text_hash('x'), DIGEST, good))
    with owner.transaction():
        owner.execute(insert, (manuals[1], 1, text_hash('x'), DIGEST, [f32(0.6), f32(0.8)]))
        owner.execute(insert, (manuals[1], 2, text_hash('y'), DIGEST, [0.0, -0.0, 1.0]))
    check('정상 값(원소 2개, 0이 섞인 목록)은 받음', owner.execute(
        'SELECT count(*) AS n FROM wisync.step_embeddings WHERE manual_id = %s', (manuals[1],)).fetchone()['n'] == 2)

    print('5. 앱 역할이 할 수 없는 것')
    for label, sql in (('앱 역할의 manual_id 수정 차단', 'UPDATE wisync.step_embeddings SET manual_id = manual_id'),
                       ('앱 역할의 step_no 수정 차단', 'UPDATE wisync.step_embeddings SET step_no = step_no'),
                       ('앱 역할의 TRUNCATE 차단', 'TRUNCATE wisync.step_embeddings')):
        try:
            with app.transaction():
                app.execute(sql)
        except errors.InsufficientPrivilege:
            check(label, True)
        else:
            raise AssertionError(label)

    print('6. 되돌리기 순서와 행 검사')
    message = blocked('009가 남아 있으면 008 되돌리기 차단', owner, ROLLBACK_008)
    print(f'     메시지: {message}')
    check('008 되돌리기 차단 문구', '008 다음 마이그레이션' in message)
    message = blocked('임베딩이 있으면 009 되돌리기 차단', owner, ROLLBACK_009)
    print(f'     메시지: {message}')
    check('차단 뒤 구조·행 그대로', catalog(owner) == after_009 and owner.execute(
        'SELECT count(*) AS n FROM wisync.step_embeddings').fetchone()['n'] == 5)

    print('7. 간단한 측정: 앱 역할로 1천 줄·1만 줄(줄마다 1024개) 읽기')
    many = [(manuals[1], n, text_hash(str(n)), DIGEST, unit_vector(rng)) for n in range(3, 10003)]
    with owner.transaction(), owner.cursor() as cursor:
        cursor.executemany(insert, many)
    size = owner.execute("SELECT pg_size_pretty(pg_total_relation_size('wisync.step_embeddings')) AS s").fetchone()['s']
    for limit in (1000, 10000):
        started = time.perf_counter()
        rows = app.execute(SELECT_SQL + ' AND step_no <= %s', ([manuals[1]], DIGEST, limit)).fetchall()
        took = time.perf_counter() - started
        print(f'     {len(rows)}줄 읽기: {took:.3f}초')
    print(f'     표 크기(1만 5줄): {size}')
    check('측정 뒤 1만 줄 모두 읽음', len(rows) == 10000)

    print('8. 매뉴얼 삭제 → 함께 삭제(CASCADE). 앱 역할은 매뉴얼을 못 지움(grants/app.sql)')
    try:
        with app.transaction():
            app.execute('DELETE FROM wisync.manuals WHERE manual_id = %s', (manuals[1],))
    except errors.InsufficientPrivilege:
        check('앱 역할의 매뉴얼 삭제 차단(42501)', True)
    else:
        raise AssertionError('앱 역할이 매뉴얼을 지움')
    with owner.transaction():
        owner.execute('DELETE FROM wisync.manuals WHERE manual_id = %s', (manuals[1],))
    check('스키마 소유자가 매뉴얼을 지우면 그 임베딩도 함께 삭제', owner.execute(
        'SELECT count(*) AS n FROM wisync.step_embeddings WHERE manual_id = %s', (manuals[1],)).fetchone()['n'] == 0)
    with owner.transaction():
        owner.execute('DELETE FROM wisync.step_embeddings')

    print('9. 009 되돌리기 → 008 구조, 008 되돌리기 가능, 스키마 소유자로 재적용')
    owner.execute(ROLLBACK_009.read_text(encoding='utf-8'))
    check('009 기록 삭제', not owner.execute(APPLIED, (NAME_009,)).fetchone())
    check('009 되돌린 구조 = 008까지 적용한 구조', catalog(owner) == after_008)
    owner.execute(ROLLBACK_008.read_text(encoding='utf-8'))
    check('009를 되돌린 뒤에는 008 되돌리기 실행됨', not owner.execute(
        APPLIED, ('008_video_watches.sql',)).fetchone())
    check('CLI migrate 재적용 성공', cli_migrate(owner_url))
    check('재적용(008·009와 그 다음 번호) 구조 = 첫 적용 구조', catalog(owner) == after_all)
    down_to_009(owner)
    check('다시 009까지 되돌린 구조 = 009 구조', catalog(owner) == after_009)
    check('재적용 때 역할이 있으면 009 안에서 같은 권한', privileges(owner) == EXPECTED)


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    names = {'main': f'wisync_test9_{suffix}', 'base': f'wisync_base9_{suffix}'}
    with psycopg.connect(admin_url, autocommit=True) as admin:
        for role in (APP, APP_LOGIN, OWNER):
            if admin.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', (role,)).fetchone():
                print(f'{role} 역할이 이미 있는 클러스터입니다. 빈 시험 클러스터에서 실행하세요.', file=sys.stderr)
                return 2
        admin.execute(f'CREATE ROLE {OWNER} LOGIN')
        for name in names.values():
            admin.execute(f'CREATE DATABASE {name} OWNER {OWNER}')
        try:
            owner_url = make_conninfo(admin_url, user=OWNER, dbname=names['main'])
            with psycopg.connect(owner_url, row_factory=dict_row, autocommit=True) as owner, \
                    psycopg.connect(admin_url, dbname=names['base'], row_factory=dict_row, autocommit=True) as base:
                def app_connect():
                    return psycopg.connect(make_conninfo(admin_url, user=APP_LOGIN, dbname=names['main']),
                                           row_factory=dict_row, autocommit=True)
                test(admin, owner, base, LazyApp(app_connect), owner_url)
        finally:
            for name in names.values():
                admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            for role in (APP_LOGIN, APP, OWNER):
                admin.execute(f'DROP ROLE IF EXISTS {role}')
    print(f'모두 통과: {len(PASSED)}개')
    return 0


class LazyApp:
    """앱 로그인 역할은 시험 중에 만들어지므로 처음 쓸 때 접속한다."""
    def __init__(self, connect):
        self._connect, self._db = connect, None

    def __getattr__(self, name):
        if self._db is None:
            self._db = self._connect()
        return getattr(self._db, name)


if __name__ == '__main__':
    raise SystemExit(main())
