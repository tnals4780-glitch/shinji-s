"""마이그레이션 013(매뉴얼 그림 목록 wisync.manual_pictures) 시험 (테스트용 PostgreSQL 전용, 가짜 데이터).

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_013

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 두 개와 역할 세 개(wisync_app_runtime, wisync_app,
wisync_directory_operator)를 만들고 끝나면 지웁니다. 세 역할이 이미 있는 클러스터에서는 시작 전에 멈춥니다.
앱 계정 wisync_app(LOGIN, wisync_app_runtime의 구성원, 매뉴얼 2.2절과 같은 모양)으로 직접 접속해 넣기·거절을 봅니다.
그래서 시험 클러스터는 127.0.0.1 trust(비밀번호 없이 접속)여야 합니다.

백엔드 사본 시험(선택): check_postgres_011과 같은 방법(WISYNC_TEST_BACKEND_PYTHON, origin/develop의 back-end/를
운영체제 임시 폴더에 꺼내고 이 database/를 옆에 복사)으로 012 상태 DB를 store.prepare가 013까지 올리는지와
check_db.py after를 봅니다. 값이 없으면 '미검증'으로 건너뜁니다. 작업 폴더의 백엔드는 켜지 않습니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import secrets
import shutil
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from database.db.directory.postgres import MIGRATIONS, DirectoryError, migrate
from database.tests.check_postgres_004 import APPLIED, PASSED, ROLLBACK, apply_until, blocked, catalog, check, rejects
from database.tests import check_postgres_010 as t010
from database.tests import check_postgres_011 as t011

NAME_013 = '013_manual_pictures.sql'
ROLLBACK_011 = ROLLBACK.with_name('postgresql_011_down.sql')
ROLLBACK_012 = ROLLBACK.with_name('postgresql_012_down.sql')
ROLLBACK_013 = ROLLBACK.with_name('postgresql_013_down.sql')
APP = 'wisync_app_runtime'   # 권한을 받는 역할(NOLOGIN)
LOGIN = 'wisync_app'         # 앱 서버가 접속하는 계정(LOGIN, APP의 구성원)
OPERATOR = 'wisync_directory_operator'
ROLES = (LOGIN, APP, OPERATOR)
GRANTS = MIGRATIONS / 'grants'
APP_SQL = (GRANTS / 'app.sql').read_text(encoding='utf-8')
COUNT = 'SELECT count(*) AS n FROM wisync.schema_migrations'
PICTURES = 'SELECT count(*) AS n FROM wisync.manual_pictures'
INSERT = '''INSERT INTO wisync.manual_pictures(manual_id, page_no, x0, y0, x1, y1, label)
            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING picture_id'''
# 라벨을 빼고 넣으면 기본값 ''
INSERT_NO_LABEL = '''INSERT INTO wisync.manual_pictures(manual_id, page_no, x0, y0, x1, y1)
                     VALUES (%s, %s, %s, %s, %s, %s) RETURNING picture_id'''
PLACE = ('manual_id', 'page_no', 'x0', 'y0', 'x1', 'y1', 'label')
NOTHING = INSERT.replace('RETURNING', f'ON CONFLICT ({", ".join(PLACE)}) DO NOTHING RETURNING')
NOTHING_ANY = INSERT.replace('RETURNING', 'ON CONFLICT DO NOTHING RETURNING')
DO_UPDATE = INSERT.replace('RETURNING', f'ON CONFLICT ({", ".join(PLACE)}) DO UPDATE SET label = EXCLUDED.label RETURNING')
FIND = '''SELECT picture_id FROM wisync.manual_pictures
          WHERE manual_id=%s AND page_no=%s AND x0=%s AND y0=%s AND x1=%s AND y1=%s AND label=%s'''
# 013이 만드는 칼럼 (catalog()의 칼럼 줄 모양, 이름순)
COLUMNS = [('created_at', 'timestamp with time zone', 'NO', 'CURRENT_TIMESTAMP', 'NO'),
           ('label', 'text', 'NO', "''::text", 'NO'),
           ('manual_id', 'bigint', 'NO', None, 'NO'),
           ('page_no', 'integer', 'NO', None, 'NO'),
           ('picture_id', 'bigint', 'NO', None, 'YES'),
           ('x0', 'numeric', 'NO', None, 'NO'), ('x1', 'numeric', 'NO', None, 'NO'),
           ('y0', 'numeric', 'NO', None, 'NO'), ('y1', 'numeric', 'NO', None, 'NO')]


def pictures_part(found):
    """catalog() 결과 가운데 manual_pictures 부분: (칼럼, 제약 이름→정의, 인덱스 이름→정의)."""
    columns, constraints, indexes, _ = found
    return ([(r['column_name'], r['data_type'], r['is_nullable'], r['column_default'], r['is_identity'])
             for r in columns if r['table_name'] == 'manual_pictures'],
            {r['conname']: r['def'] for r in constraints if r['tbl'] == 'wisync.manual_pictures'},
            {r['indexname']: r['indexdef'] for r in indexes if r['indexname'].startswith('manual_pictures')})


def acl(db, name, kind='table'):
    """표나 시퀀스의 ACL을 {받는 역할: {권한}}으로. 소유자 줄은 뺀다. PUBLIC은 '-'."""
    found = {}
    for row in db.execute('''SELECT coalesce(g.rolname, '-') AS grantee, a.privilege_type
                             FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) a
                             LEFT JOIN pg_roles g ON g.oid = a.grantee
                             WHERE c.oid = %s::regclass AND a.grantee <> c.relowner''', (name,)):
        found.setdefault(row['grantee'], set()).add(row['privilege_type'])
    return found


def column_acls(db):
    return db.execute('''SELECT count(*) AS n FROM pg_attribute
                         WHERE attrelid = 'wisync.manual_pictures'::regclass AND attacl IS NOT NULL''').fetchone()['n']


def privileges_ok(db):
    """앱 역할은 표에 SELECT·INSERT, 시퀀스에 USAGE만. 다른 역할·PUBLIC은 없음. 칼럼 단위 권한 없음."""
    return (acl(db, 'wisync.manual_pictures') == {APP: {'SELECT', 'INSERT'}}
            and acl(db, 'wisync.manual_pictures_picture_id_seq') == {APP: {'USAGE'}}
            and column_acls(db) == 0)


def denied(name, app, sql, params=()):
    rejects(name, app, errors.InsufficientPrivilege, sql, params)


def add(app, manual, page, x0, y0, x1, y1, label=None):
    with app.transaction():
        if label is None:
            return app.execute(INSERT_NO_LABEL, (manual, page, x0, y0, x1, y1)).fetchone()['picture_id']
        return app.execute(INSERT, (manual, page, x0, y0, x1, y1, label)).fetchone()['picture_id']


def new_manual(db, owner, n):
    with db.transaction():
        return db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path,
            source_filename) VALUES (%s, %s, 'Rev.1', %s, 'b.pdf') RETURNING manual_id''',
            (owner, f'가짜 매뉴얼 {n}', f'manuals/{n}/b.pdf')).fetchone()['manual_id']


def test(db, base, admin, app_url, owner_url):
    print('1. 기준: 012까지, 013까지 적용한 구조 (팀원 DB와 같은 상태)')
    apply_until(base, 13)
    after_013_base = catalog(base)
    apply_until(db, 12)
    after_012 = catalog(db)
    check('001~012 적용 기록 열두 줄', db.execute(COUNT).fetchone()['n'] == 12)
    for path in ('exchange.sql', 'app.sql', 'directory_004.sql'):
        db.execute((GRANTS / path).read_text(encoding='utf-8'))
    check('012 DB에서 grants/app.sql 실행 오류 없음(manual_pictures 블록 건너뜀)', catalog(db) == after_012)
    first, second, manual, kinds, generation = t010.seed(db)
    owner = first['account_id']

    print('2. 서버가 켤 때 쓰는 postgres.migrate로 013 적용')
    migrate(db)
    check('013 적용 기록, 001~013 열세 줄', db.execute(APPLIED, (NAME_013,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 13)
    after_013 = catalog(db)
    check('migrate 결과 = 파일을 차례로 실행한 구조', after_013 == after_013_base)
    check('구조 = 012 구조 + manual_pictures 표 하나(다른 표·제약·인덱스·함수 그대로)',
          t011.without_later(after_013) == after_012)
    columns, constraints, indexes = pictures_part(after_013)
    check('칼럼 아홉 개와 형식(numeric 네 개, label 기본값 빈 글, picture_id 자동 번호, created_at 기본값)', columns == COLUMNS)
    scale = db.execute('''SELECT array_agg(format_type(atttypid, atttypmod) ORDER BY attname) AS t FROM pg_attribute
                          WHERE attrelid = 'wisync.manual_pictures'::regclass AND attname IN ('x0','x1','y0','y1')''').fetchone()['t']
    check('x0·x1·y0·y1 = numeric(7,2)', scale == ['numeric(7,2)'] * 4)
    print(f'     제약: {sorted(constraints)}')
    check('PK picture_id', constraints.get('manual_pictures_pkey') == 'PRIMARY KEY (picture_id)')
    check('FK manual_id → manuals(manual_id) ON DELETE CASCADE', constraints.get('manual_pictures_manual_id_fkey')
          == 'FOREIGN KEY (manual_id) REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE')
    check('UNIQUE (manual_id, page_no, x0, y0, x1, y1, label)', constraints.get('manual_pictures_place_key')
          == 'UNIQUE (manual_id, page_no, x0, y0, x1, y1, label)')
    check('CHECK 세 개(쪽 번호, 자리, 이름 길이)', {'manual_pictures_page_no_check', 'manual_pictures_box_check',
                                              'manual_pictures_label_check'} <= set(constraints))
    check('인덱스는 PK와 UNIQUE 둘뿐(FK 조회는 manual_id로 시작하는 UNIQUE가 씀)',
          sorted(indexes) == ['manual_pictures_pkey', 'manual_pictures_place_key']
          and '(manual_id, page_no, x0, y0, x1, y1, label)' in indexes['manual_pictures_place_key'])
    migrate(db)
    check('migrate 두 번 실행해도 같음', catalog(db) == after_013 and db.execute(COUNT).fetchone()['n'] == 13)

    print('3. 권한: grants/app.sql (서버가 켤 때마다 실행)')
    check('app.sql 전(013 파일에는 GRANT 없음): 앱 역할 권한 없음', acl(db, 'wisync.manual_pictures') == {})
    db.execute(APP_SQL)
    check('app.sql 뒤: 앱 역할 SELECT·INSERT, 시퀀스 USAGE만. 운영자·PUBLIC 없음', privileges_ok(db))
    db.execute(APP_SQL)
    check('app.sql 두 번 실행: 구조·권한 그대로', catalog(db) == after_013 and privileges_ok(db))
    db.execute(f'GRANT UPDATE, DELETE, TRUNCATE ON wisync.manual_pictures TO {APP}')
    db.execute(f'GRANT UPDATE (label) ON wisync.manual_pictures TO {APP}')
    check('손으로 UPDATE·DELETE·TRUNCATE·UPDATE(label)를 준 상태 만들기',
          acl(db, 'wisync.manual_pictures')[APP] >= {'UPDATE', 'DELETE', 'TRUNCATE'} and column_acls(db) == 1)
    db.execute(APP_SQL)
    check('app.sql을 다시 실행하면 UPDATE·DELETE·TRUNCATE와 칼럼 UPDATE까지 회수', privileges_ok(db))
    has = db.execute('''SELECT has_table_privilege(%(o)s, 'wisync.manual_pictures', 'SELECT') AS o_s,
                               has_table_privilege(%(o)s, 'wisync.manual_pictures', 'INSERT') AS o_i,
                               has_table_privilege(%(l)s, 'wisync.manual_pictures', 'UPDATE') AS l_u,
                               has_table_privilege(%(l)s, 'wisync.manual_pictures', 'DELETE') AS l_d,
                               has_table_privilege(%(l)s, 'wisync.manual_pictures', 'TRUNCATE') AS l_t,
                               has_any_column_privilege(%(l)s, 'wisync.manual_pictures', 'UPDATE') AS l_cu''',
                     {'o': OPERATOR, 'l': LOGIN}).fetchone()
    check('명단 운영자(wisync_directory_operator)는 읽기·넣기 모두 없음', not has['o_s'] and not has['o_i'])
    check('앱 계정 wisync_app(구성원)도 UPDATE·DELETE·TRUNCATE·칼럼 UPDATE 없음',
          not (has['l_u'] or has['l_d'] or has['l_t'] or has['l_cu']))

    with psycopg.connect(app_url, row_factory=dict_row, autocommit=True) as app:
        check('앱 계정으로 접속(current_user = wisync_app)', app.execute('SELECT current_user AS u').fetchone()['u'] == LOGIN)

        print('4. 앱 계정: 정상 넣기와 반올림')
        one = add(app, manual, 1, 36, 72.5, 300.25, 400, '작업 위치')
        row = app.execute('SELECT * FROM wisync.manual_pictures WHERE picture_id=%s', (one,)).fetchone()
        check('정상 INSERT(RETURNING picture_id, 값 그대로, created_at 채워짐)',
              (row['page_no'], row['x0'], row['y0'], row['x1'], row['y1'], row['label'])
              == (1, Decimal('36.00'), Decimal('72.50'), Decimal('300.25'), Decimal('400.00'), '작업 위치')
              and row['created_at'] is not None)
        rounded = add(app, manual, 2, '10.004', '10.005', '20.0049', '20.995', '')
        row = app.execute('SELECT x0, y0, x1, y1 FROM wisync.manual_pictures WHERE picture_id=%s', (rounded,)).fetchone()
        print(f'     10.004, 10.005, 20.0049, 20.995 → {row["x0"]}, {row["y0"]}, {row["x1"]}, {row["y1"]}')
        check('소수 셋째 자리는 반올림(0.004 버림, 0.005 올림)',
              (row['x0'], row['y0'], row['x1'], row['y1'])
              == (Decimal('10.00'), Decimal('10.01'), Decimal('20.00'), Decimal('21.00')))
        tiny = add(app, manual, 9, '-0.004', '-0.0049', 1, 1)
        row = app.execute('SELECT x0, y0 FROM wisync.manual_pictures WHERE picture_id=%s', (tiny,)).fetchone()
        check('-0.004처럼 반올림하면 0이 되는 값은 0.00으로 들어감(검사는 반올림한 값으로)', row['x0'] == 0 and row['y0'] == 0)
        edge = add(app, manual, 9, 0, 0, '99999.99', '99999.99', '큰 자리')
        check('가장 큰 값 99999.99 들어감', edge > 0)

        print('5. 앱 계정: 막히는 값')
        bad = errors.CheckViolation
        rejects('page_no 0 차단', app, bad, INSERT, (manual, 0, 1, 1, 2, 2, ''))
        rejects('page_no 음수 차단', app, bad, INSERT, (manual, -1, 1, 1, 2, 2, ''))
        rejects('x0 음수 차단', app, bad, INSERT, (manual, 1, '-0.01', 1, 2, 2, ''))
        rejects('y0 음수 차단', app, bad, INSERT, (manual, 1, 1, -5, 2, 2, ''))
        rejects('x1 음수 차단', app, bad, INSERT, (manual, 1, 1, 1, -2, 2, ''))
        rejects('x0 = x1(폭 0) 차단', app, bad, INSERT, (manual, 1, 5, 1, 5, 2, ''))
        rejects('x0 > x1 차단', app, bad, INSERT, (manual, 1, 6, 1, 5, 2, ''))
        rejects('y0 = y1(높이 0) 차단', app, bad, INSERT, (manual, 1, 1, 7, 2, 7, ''))
        rejects('y0 > y1 차단', app, bad, INSERT, (manual, 1, 1, 8, 2, 7, ''))
        rejects('반올림하면 폭 0(5.001 ~ 5.004 → 5.00 ~ 5.00) 차단', app, bad, INSERT,
                (manual, 1, '5.001', 1, '5.004', 2, ''))
        rejects('반올림하면 x0 > x1(5.006 ~ 5.004) 차단', app, bad, INSERT, (manual, 1, '5.006', 1, '5.004', 2, ''))
        for place in range(4):
            values = [1, 1, 2, 2]
            values[place] = 'NaN'
            rejects(f'{("x0", "y0", "x1", "y1")[place]} NaN 차단', app, bad, INSERT, (manual, 1, *values, ''))
        for value in ('Infinity', '-Infinity'):
            rejects(f'x1 {value} 차단(numeric(7,2)가 받지 않음)', app, errors.NumericValueOutOfRange, INSERT,
                    (manual, 1, 1, 1, value, 2, ''))
            rejects(f'y0 {value} 차단', app, errors.NumericValueOutOfRange, INSERT, (manual, 1, 1, value, 2, 2, ''))
        rejects('100000 이상 차단(numeric(7,2) 한도)', app, errors.NumericValueOutOfRange, INSERT,
                (manual, 1, 1, 1, 100000, 2, ''))
        rejects('label NULL 차단', app, errors.NotNullViolation, INSERT, (manual, 1, 1, 1, 2, 2, None))
        rejects('label 201자 차단', app, bad, INSERT, (manual, 1, 1, 1, 2, 2, '가' * 201))
        rejects('없는 manual_id 차단(FK)', app, errors.ForeignKeyViolation, INSERT, (999999, 1, 1, 1, 2, 2, ''))
        rejects('picture_id 직접 넣기 차단(GENERATED ALWAYS)', app, errors.GeneratedAlways,
                'INSERT INTO wisync.manual_pictures(picture_id, manual_id, page_no, x0, y0, x1, y1) VALUES (1, %s, 1, 1, 1, 2, 2)',
                (manual,))
        check('막힌 뒤 줄 수 그대로(4줄)', app.execute(PICTURES).fetchone()['n'] == 4)

        print('6. 앱 계정: label과 중복 (UNIQUE = 자리 + label)')
        long_ko = add(app, manual, 3, 1, 1, 2, 2, '가' * 200)
        long_4b = add(app, manual, 3, 1, 1, 2, 2, '\U0001F527' * 200)
        check('label 200자 한글(600바이트)·4바이트 글자 200자(800바이트)도 UNIQUE 인덱스에 들어감', long_ko and long_4b)
        blank = add(app, manual, 4, 10, 10, 50, 50)
        check("label을 빼면 빈 글('')", app.execute('SELECT label FROM wisync.manual_pictures WHERE picture_id=%s',
                                                     (blank,)).fetchone()['label'] == '')
        rejects("같은 자리·빈 label 두 번째(명시한 '') 차단", app, errors.UniqueViolation, INSERT, (manual, 4, 10, 10, 50, 50, ''))
        rejects('같은 자리·빈 label 두 번째(label 생략) 차단', app, errors.UniqueViolation, INSERT_NO_LABEL,
                (manual, 4, 10, 10, 50, 50))
        rejects('같은 자리·같은 label 차단', app, errors.UniqueViolation, INSERT, (manual, 1, 36, 72.5, 300.25, 400, '작업 위치'))
        rejects('반올림하면 같은 자리·같은 label(36.004, 72.499, 300.2549, 399.996) 차단', app, errors.UniqueViolation,
                INSERT, (manual, 1, '36.004', '72.499', '300.2549', '399.996', '작업 위치'))
        renamed = add(app, manual, 1, 36, 72.5, 300.25, 400, '작업 위치 사진')
        check('같은 자리·다른 label은 새 줄로 들어감(이름 고치기)', renamed > one)
        spaced = add(app, manual, 1, 36, 72.5, 300.25, 400, ' 작업 위치 ')
        check("앞뒤 공백만 다른 label(' 작업 위치 ')은 다른 이름으로 들어감(DB는 다듬지 않음)", spaced > renamed)
        other_page = add(app, manual, 5, 36, 72.5, 300.25, 400, '작업 위치')
        check('다른 쪽의 같은 자리·같은 label은 들어감', other_page > spaced)
        manual_b = new_manual(db, owner, 'B')
        other_manual = add(app, manual_b, 1, 36, 72.5, 300.25, 400, '작업 위치')
        check('다른 매뉴얼의 같은 쪽·자리·label은 들어감', other_manual > other_page)

        print('7. 앱 계정: 고치기·지우기 거절과 ON CONFLICT')
        denied('UPDATE(label) 거절', app, "UPDATE wisync.manual_pictures SET label = '바꿈' WHERE picture_id = %s", (one,))
        denied('UPDATE(자리) 거절', app, 'UPDATE wisync.manual_pictures SET x1 = 301 WHERE picture_id = %s', (one,))
        denied('DELETE 거절', app, 'DELETE FROM wisync.manual_pictures WHERE picture_id = %s', (one,))
        denied('TRUNCATE 거절', app, 'TRUNCATE wisync.manual_pictures')
        denied('SELECT … FOR UPDATE 거절(UPDATE 권한 필요)', app,
               'SELECT picture_id FROM wisync.manual_pictures WHERE picture_id = %s FOR UPDATE', (one,))
        denied('ON CONFLICT DO UPDATE 거절(UPDATE 권한 없음)', app, DO_UPDATE, (manual, 1, 36, 72.5, 300.25, 400, '작업 위치'))
        before = app.execute(PICTURES).fetchone()['n']
        last = db.execute('SELECT last_value FROM wisync.manual_pictures_picture_id_seq').fetchone()['last_value']
        with app.transaction():
            got = app.execute(NOTHING, (manual, 1, 36, 72.5, 300.25, 400, '작업 위치')).fetchall()
        check('ON CONFLICT (자리, label) DO NOTHING: 오류 없음, 새 줄 없음, 번호를 돌려주지 않음(RETURNING 0줄)',
              got == [] and app.execute(PICTURES).fetchone()['n'] == before)
        with app.transaction():
            got = app.execute(NOTHING_ANY, (manual, 4, 10, 10, 50, 50, '')).fetchall()
        check('ON CONFLICT DO NOTHING(대상 생략)도 같음', got == [] and app.execute(PICTURES).fetchone()['n'] == before)
        with app.transaction():
            fresh = app.execute(NOTHING, (manual, 6, 1, 1, 2, 2, '새 그림')).fetchone()['picture_id']
        check('ON CONFLICT DO NOTHING: 겹치지 않으면 넣고 번호를 돌려줌', fresh > 0)
        print(f'     건너뛰기 전 마지막 번호 {last}, 건너뛴 두 번 뒤 새 줄 = {fresh}')
        check('건너뛴 ON CONFLICT도 자동 번호를 하나씩 씀(번호가 비어도 됨)', fresh == last + 3)

        print('8. 앱 계정: 이름 A → B → A로 되돌리기')
        place = (manual, 7, 100, 200, 300, 400)
        a = add(app, *place, '작업 위치 A')
        b = add(app, *place, '작업 위치 B')
        with app.transaction():
            back = app.execute(NOTHING, (*place, '작업 위치 A')).fetchall()
        check('A로 되돌리는 새 줄은 막힘(DO NOTHING이라 오류 없이 0줄)', back == [])
        found = app.execute(FIND, (*place, '작업 위치 A')).fetchone()['picture_id']
        check('같은 자리·A 이름의 예전 줄 번호를 SELECT로 찾아 다시 씀', found == a and b > a)
        check('같은 자리에 줄 두 개(A·B)가 남음. 어느 쪽을 쓰는지는 outline의 그림 번호가 정함', app.execute(
            'SELECT count(*) AS n FROM wisync.manual_pictures WHERE manual_id=%s AND page_no=7', (manual,)).fetchone()['n'] == 2)

    print('9. 매뉴얼 삭제 → 그림 줄도 함께 지워짐 (FK CASCADE, 소유자)')
    left = db.execute('SELECT count(*) AS n FROM wisync.manual_pictures WHERE manual_id=%s', (manual,)).fetchone()['n']
    with db.transaction():
        db.execute('DELETE FROM wisync.manuals WHERE manual_id=%s', (manual_b,))
    check('매뉴얼 B를 지우면 B의 그림 줄이 없어짐', db.execute(
        'SELECT count(*) AS n FROM wisync.manual_pictures WHERE manual_id=%s', (manual_b,)).fetchone()['n'] == 0)
    check('다른 매뉴얼의 그림 줄은 그대로', db.execute(
        'SELECT count(*) AS n FROM wisync.manual_pictures WHERE manual_id=%s', (manual,)).fetchone()['n'] == left)
    with db.transaction():
        db.execute('SET LOCAL enable_seqscan = off')
        plan = '\n'.join(r['QUERY PLAN'] for r in db.execute(
            'EXPLAIN SELECT 1 FROM wisync.manual_pictures WHERE manual_id = %s', (manual,)))
    check('manual_id 조회(CASCADE·매뉴얼별 목록)가 UNIQUE 인덱스를 씀', 'manual_pictures_place_key' in plan)

    print('10. 013 되돌리기 머리 검사')
    message = blocked('013이 남아 있으면 012 되돌리기 차단', db, ROLLBACK_012)
    check('차단 문구 "012 다음 마이그레이션"', '012 다음 마이그레이션' in message)
    with db.transaction():
        db.execute("INSERT INTO wisync.schema_migrations(name, sha256) VALUES ('014_fake.sql', 'x')")
    message = blocked('014가 남아 있으면 013 되돌리기 차단', db, ROLLBACK_013)
    check('차단 문구 "013 다음 마이그레이션"', '013 다음 마이그레이션' in message)
    db.execute("DELETE FROM wisync.schema_migrations WHERE name = '014_fake.sql'")
    message = blocked('그림 줄이 있으면 013 되돌리기 차단', db, ROLLBACK_013)
    print(f'     메시지: {message}')
    check('차단 문구(줄 수와 3.9절 안내)', f'{left}개 있어 되돌리지 않았습니다' in message and '3.9절' in message)
    check('차단 뒤 구조·적용 기록·줄 그대로', catalog(db) == after_013 and db.execute(COUNT).fetchone()['n'] == 13
          and db.execute(PICTURES).fetchone()['n'] == left)

    print('11. 그림 줄을 비운 뒤(소유자) 013 되돌리기 → 012 구조')
    with db.transaction():
        db.execute('TRUNCATE wisync.manual_pictures')
    db.execute(ROLLBACK_013.read_text(encoding='utf-8'))
    check('013 기록 삭제, 001~012 열두 줄', not db.execute(APPLIED, (NAME_013,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 12)
    check('되돌린 구조 = 012까지 적용한 구조(표·시퀀스 없음)', catalog(db) == after_012
          and db.execute("SELECT to_regclass('wisync.manual_pictures_picture_id_seq') AS s").fetchone()['s'] is None)
    db.execute(APP_SQL)
    check('되돌린 DB에서 grants/app.sql 오류 없음(블록 건너뜀)', catalog(db) == after_012)
    message = blocked('되돌린 DB에서 013 되돌리기를 또 하면 차단', db, ROLLBACK_013)
    check('차단 문구 "013이 적용되지 않은 DB"', '013이 적용되지 않은 DB' in message)

    print('12. 다시 적용 → 첫 적용 구조, 권한도 같음')
    migrate(db)
    db.execute(APP_SQL)
    check('재적용 구조 = 첫 적용 구조, 열세 줄', catalog(db) == after_013 and db.execute(COUNT).fetchone()['n'] == 13)
    check('재적용 뒤 권한 같음', privileges_ok(db))
    with psycopg.connect(app_url, row_factory=dict_row, autocommit=True) as app:
        check('재적용 뒤 앱 계정이 넣기', add(app, manual, 1, 1, 1, 2, 2, '다시') > 0)
    with db.transaction():
        db.execute('TRUNCATE wisync.manual_pictures')

    print('13. 되돌리는 순서 013 → 012 → 011 → 다시 적용')
    with db.transaction():
        db.execute("UPDATE wisync.video_scenes SET caution = ''")
    for path in (ROLLBACK_013, ROLLBACK_012, ROLLBACK_011):
        db.execute(path.read_text(encoding='utf-8'))
    check('013·012·011 되돌리기 → 열 줄', db.execute(COUNT).fetchone()['n'] == 10)
    migrate(db)
    check('다시 적용 → 013 구조, 열세 줄', catalog(db) == after_013 and db.execute(COUNT).fetchone()['n'] == 13)

    print('14. 013이 적용된 DB를 013 파일이 없는 코드로 켜면 멈춤 (알려진 일)')
    with tempfile.TemporaryDirectory(prefix='wisync013_') as folder:
        for path in sorted(MIGRATIONS.glob('*.sql')):
            if int(path.name[:3]) <= 12:
                shutil.copy(path, folder)
        message = t010.migrate_fails(db, DirectoryError, Path(folder))
    print(f'     메시지: {message}')
    check('013 없는 코드의 migrate가 멈춤', message == '적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.')

    print('15. origin/develop 백엔드 사본: 012 상태 DB를 store.prepare(켤 때 준비)가 013까지 올림, check_db.py after')
    db.execute(ROLLBACK_013.read_text(encoding='utf-8'))
    check('백엔드를 켜기 전 012 상태(열두 줄)', db.execute(COUNT).fetchone()['n'] == 12)
    if t011.backend(owner_url, app_url):
        check('백엔드가 켤 때 013 적용 → 013 구조, 권한(app.sql) 같음', catalog(db) == after_013 and privileges_ok(db)
              and db.execute(APPLIED, (NAME_013,)).fetchone() is not None)


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    if psycopg.conninfo.conninfo_to_dict(admin_url).get('host') not in ('127.0.0.1', 'localhost'):
        print('시험 클러스터는 127.0.0.1에서만 실행하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    names = {'main': f'wisync_test13_{suffix}', 'base': f'wisync_base13_{suffix}'}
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
            def connect(name):
                return psycopg.connect(admin_url, dbname=names[name], row_factory=dict_row, autocommit=True)
            owner_url = psycopg.conninfo.make_conninfo(admin_url, dbname=names['main'])
            app_url = psycopg.conninfo.make_conninfo(admin_url, dbname=names['main'], user=LOGIN)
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
