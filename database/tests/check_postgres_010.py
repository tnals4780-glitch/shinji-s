"""마이그레이션 010(쓰지 않는 표 video_watches·step_embeddings 지우기) 시험 (테스트용 PostgreSQL 전용, 가짜 데이터).

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_010

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 두 개와 앱 역할을 만들고 끝나면 지웁니다.
"앱 역할을 010 뒤에 만들기"를 시험하므로 클러스터에 wisync_app_runtime 역할이 없어야 합니다.
"010이 없는 코드로 켜기"는 001~009 파일만 복사한 임시 폴더(운영체제 임시 폴더, 끝나면 지움)로 흉내 냅니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from database.db.directory import postgres
from database.db.directory.postgres import MIGRATIONS, DirectoryError, migrate
from database.tests.check_postgres_004 import APPLIED, PASSED, ROLLBACK, apply_until, blocked, catalog, check, rejects, signup
from database.tests import check_postgres_008 as t008
from database.tests import check_postgres_009 as t009

NAME_010 = '010_drop_watches_and_embeddings.sql'
ROLLBACK_008 = ROLLBACK.with_name('postgresql_008_down.sql')
ROLLBACK_009 = ROLLBACK.with_name('postgresql_009_down.sql')
ROLLBACK_010 = ROLLBACK.with_name('postgresql_010_down.sql')
APP = 'wisync_app_runtime'
GONE = ('video_watches', 'step_embeddings')
APP_SQL = (MIGRATIONS / 'grants' / 'app.sql').read_text(encoding='utf-8')
COUNT = 'SELECT count(*) AS n FROM wisync.schema_migrations'


def without_gone(found):
    """catalog() 결과에서 010이 지우는 두 표의 줄만 뺀다."""
    columns, constraints, indexes, others = found
    return [[row for row in columns if row['table_name'] not in GONE],
            [row for row in constraints if row['tbl'] not in {f'wisync.{t}' for t in GONE}],
            [row for row in indexes if not row['indexname'].startswith(GONE)], others]


def shape(db):
    """칼럼 순서·자료형(typmod 포함)·NOT NULL과 표 권한(relacl). catalog()가 보지 않는 것까지 비교한다."""
    return db.execute('''SELECT c.relname, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod) AS type,
            a.attnotnull, c.relacl::text AS acl
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        WHERE c.relnamespace = 'wisync'::regnamespace AND c.relname = ANY(%s) AND a.attnum > 0
            AND NOT a.attisdropped ORDER BY 1, 2''', (list(GONE),)).fetchall()


def leftovers(db):
    """wisync 스키마에 두 표 이름으로 시작하는 개체(표·인덱스·시퀀스 등)가 남았는지."""
    return [row['relname'] for row in db.execute(
        "SELECT relname FROM pg_class WHERE relnamespace = 'wisync'::regnamespace "
        "AND (relname LIKE 'video\\_watches%%' OR relname LIKE 'step\\_embeddings%%')")]


def exists(db, table):
    return db.execute('SELECT to_regclass(%s) AS t', (f'wisync.{table}',)).fetchone()['t'] is not None


def as_app(db, sql, params=()):
    with db.transaction():
        db.execute(f'SET LOCAL ROLE {APP}')
        cursor = db.execute(sql, params)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def denied(name, db, sql, params=()):
    try:
        as_app(db, sql, params)
    except errors.InsufficientPrivilege:
        check(name, True)
        return
    raise AssertionError(f'{name}: 허용됨')


def migrate_fails(db, error, sql_dir=None):
    """postgres.migrate가 멈추는지 본다(서버가 켤 때 쓰는 함수). sql_dir를 주면 그 폴더의 파일로 migrate한다."""
    saved = postgres.MIGRATIONS
    if sql_dir:
        postgres.MIGRATIONS = sql_dir
    try:
        migrate(db)
    except error as exc:
        return str(exc)
    finally:
        postgres.MIGRATIONS = saved
    raise AssertionError('migrate가 멈추지 않음')


def seed(db):
    """가짜 사원 둘(가입), 매뉴얼 하나, 게시한 생성 하나(영상·장면·퀴즈·보기·결과)를 소유자로 저장한다(앱 역할을 만들기 전)."""
    with db.transaction():
        dept = db.execute("INSERT INTO wisync.departments(code, name) VALUES ('001', '가짜 부서') "
                          "RETURNING department_id").fetchone()['department_id']
        for number in ('00123', 'A-0007'):
            db.execute('''INSERT INTO wisync.employees(employee_number, name, department_id)
                          VALUES (%s, '가짜 사원', %s)''', (number, dept))
    with db.transaction():
        first = signup(db, '00123')
        second = signup(db, 'A-0007')['account_id']
        manual = db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path,
            source_filename) VALUES (%s, '가짜 매뉴얼', 'Rev.1', 'manuals/1/a.pdf', 'a.pdf') RETURNING manual_id''',
            (first['account_id'],)).fetchone()['manual_id']
        db.execute("INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 1, '[]')", (manual,))
        db.execute('''INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action)
                      VALUES (%s, 1, %s, '승인')''', (manual, first['account_id']))
        generation = db.execute('''INSERT INTO wisync.generations(manual_id, manual_revision, status, finished_at,
            published_at) VALUES (%s, 1, 'ready', now(), now()) RETURNING generation_id''',
            (manual,)).fetchone()['generation_id']
        kinds = {kind: db.execute('''INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, %s)
                                     RETURNING content_id''', (generation, kind)).fetchone()['content_id']
                 for kind in ('video', 'quiz')}
        db.execute('''INSERT INTO wisync.content_videos(content_id, file_path, duration_seconds)
                      VALUES (%s, 'videos/1/lesson.mp4', 72)''', (kinds['video'],))
        db.execute('''INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, start_seconds, end_seconds)
                      VALUES (%s, 1, '1단계', '가짜 자막', 0, 12.5)''', (kinds['video'],))
        question = db.execute('''INSERT INTO wisync.quiz_questions(content_id, question_no, prompt, step_label)
            VALUES (%s, 1, '가짜 문제?', '1') RETURNING question_id''', (kinds['quiz'],)).fetchone()['question_id']
        db.execute('''INSERT INTO wisync.quiz_choices(question_id, choice_no, label, is_correct)
                      VALUES (%s, 1, '맞음', true), (%s, 2, '틀림', false)''', (question, question))
        db.execute('''INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total, details)
                      VALUES (%s, 'quiz', %s, 1, 1, '[{"no": 1, "ok": true}]')''', (kinds['quiz'], second))
    return first, second, manual, kinds


def fake_rows(db, account, video, manual):
    """두 표에 가짜 행을 넣는다(소유자)."""
    with db.transaction():
        db.execute('INSERT INTO wisync.video_watches(account_id, content_id, position_seconds) VALUES (%s, %s, 41.5)',
                   (account, video))
        db.execute('INSERT INTO wisync.step_embeddings VALUES (%s, 1, %s, %s, %s)',
                   (manual, 'b' * 64, 'a' * 64, [0.6, 0.8]))


def test(db, base, admin):
    print('1. 기준: 007까지, 009까지 적용한 구조 (앱 역할 없음)')
    apply_until(base, 7)
    after_007 = catalog(base)
    apply_until(base, 9)
    after_009 = catalog(base)
    apply_until(db, 9)
    check('001~009 적용 기록 아홉 줄(팀원 DB와 같은 상태)', db.execute(COUNT).fetchone()['n'] == 9)
    check('009까지 적용한 두 DB의 구조가 같음', catalog(db) == after_009)
    check('두 표가 있음', all(exists(db, t) for t in GONE))

    print('2. 행이 있으면 010이 멈추고 아무것도 바뀌지 않음 (서버가 켤 때 쓰는 postgres.migrate)')
    first, second, manual, kinds = seed_more(db)
    before_rows = db.execute('SELECT (SELECT count(*) FROM wisync.contents) AS c, '
                             '(SELECT count(*) FROM wisync.user_accounts) AS a').fetchone()
    for label, sql in (('시청 기록만', 'DELETE FROM wisync.step_embeddings'),
                       ('단계 임베딩만', 'DELETE FROM wisync.video_watches'),
                       ('두 표 모두', None)):
        fake_rows(db, first['account_id'], kinds['video'], manual)
        if sql:
            db.execute(sql)
        message = migrate_fails(db, errors.RaiseException)
        print(f'     메시지({label}): {message}')
        check(f'행이 있으면 멈춤({label})', '아무것도 바꾸지 않았습니다' in message and '매뉴얼 3.6절' in message)
        check(f'멈춘 뒤 구조·적용 기록·행 그대로({label})', catalog(db) == after_009
              and db.execute(COUNT).fetchone()['n'] == 9 and not db.execute(APPLIED, (NAME_010,)).fetchone()
              and db.execute('SELECT (SELECT count(*) FROM wisync.contents) AS c, '
                             '(SELECT count(*) FROM wisync.user_accounts) AS a').fetchone() == before_rows)
        with db.transaction():
            db.execute('DELETE FROM wisync.video_watches')
            db.execute('DELETE FROM wisync.step_embeddings')
    check('행 수 메시지에 두 표의 줄 수가 나옴', 'video_watches 1줄' in message and 'step_embeddings 1줄' in message)

    print('3. 두 표가 비면 010 적용')
    migrate(db)
    check('010 적용 기록, 001~010 열 줄', db.execute(APPLIED, (NAME_010,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 10)
    check('두 표가 없음(to_regclass 빈 값)', not any(exists(db, t) for t in GONE))
    check('두 표의 인덱스·시퀀스 등 남은 개체 없음', leftovers(db) == [])
    check('나머지 구조 = 009까지 적용한 구조에서 두 표만 뺀 것', catalog(db) == without_gone(after_009))
    after_010 = catalog(db)
    migrate(db)
    check('migrate 두 번 실행해도 같음', catalog(db) == after_010 and db.execute(COUNT).fetchone()['n'] == 10)

    print('4. 010이 적용된 DB를 010 파일이 없는 코드로 켜면 멈춤 (알려진 일)')
    with tempfile.TemporaryDirectory(prefix='wisync010_') as folder:
        for path in sorted(MIGRATIONS.glob('*.sql')):
            if int(path.name[:3]) <= 9:
                shutil.copy(path, folder)
        message = migrate_fails(db, DirectoryError, Path(folder))
    print(f'     메시지: {message}')
    check('010 없는 코드의 migrate가 멈춤', message == '적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.')

    print('5. 앱 역할을 010 뒤에 만들고 grants/app.sql 실행 → 주요 흐름(앱 역할)')
    admin.execute(f'CREATE ROLE {APP} NOLOGIN')
    db.execute(APP_SQL)
    db.execute(APP_SQL)
    check('010 DB에서 grants/app.sql 두 번 실행: 오류 없이 두 표 블록을 건너뜀', not any(exists(db, t) for t in GONE))
    base.execute(APP_SQL)  # 비교 기준(009 DB)에도 같은 권한을 준다
    db.execute("INSERT INTO wisync.employees(employee_number, name, department_id) "
               "SELECT '00999', '가짜 신입', department_id FROM wisync.departments")
    with db.transaction():
        db.execute(f'SET LOCAL ROLE {APP}')
        joined = signup(db, '00999')
    check('앱 역할로 사원 번호 가입(앞자리 0, member)', joined['role_code'] == 'member')
    rejects('앱 역할: 이미 가입한 번호 차단', db, errors.UniqueViolation,
            f"SET LOCAL ROLE {APP}; INSERT INTO wisync.user_accounts(employee_id, password_hash) "
            "SELECT employee_id, '$argon2id$v=19$m=1,t=1,p=1$ZmFrZQ$ZmFrZQ' FROM wisync.employees "
            "WHERE employee_number = '00999'")
    rejects('앱 역할: 등록되지 않은 번호 차단', db, (errors.NotNullViolation, errors.ForeignKeyViolation, errors.CheckViolation),
            f"SET LOCAL ROLE {APP}; INSERT INTO wisync.user_accounts(employee_id, password_hash) "
            "VALUES (NULL, '$argon2id$v=19$m=1,t=1,p=1$ZmFrZQ$ZmFrZQ')")
    made = seed_more(db)
    check('앱 역할로 매뉴얼·생성·영상 콘텐츠 저장', exists(db, 'content_videos') and db.execute(
        'SELECT count(*) AS n FROM wisync.content_videos WHERE content_id = %s', (made[3]['video'],)).fetchone()['n'] == 1)
    rows = as_app(db, '''SELECT g.generation_id, count(*) AS kinds FROM wisync.generations g
        JOIN wisync.contents c ON c.generation_id = g.generation_id
        WHERE g.manual_id = %s AND g.published_at IS NOT NULL GROUP BY 1''', (manual,))
    check('게시한 생성과 콘텐츠 두 종류 읽기', [r['kinds'] for r in rows] == [2])
    quiz = as_app(db, '''SELECT q.prompt, c.label FROM wisync.quiz_questions q
        JOIN wisync.quiz_choices c ON c.question_id = q.question_id WHERE q.content_id = %s AND c.is_correct''',
                  (kinds['quiz'],))
    check('퀴즈 문항과 정답 읽기', quiz == [{'prompt': '가짜 문제?', 'label': '맞음'}])
    as_app(db, '''INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total, details)
                  VALUES (%s, 'quiz', %s, 0, 1, '[]')''', (kinds['quiz'], first['account_id']))
    check('채점 결과 저장(앱 역할)', db.execute('SELECT count(*) AS n FROM wisync.content_results').fetchone()['n'] == 2)
    as_app(db, "UPDATE wisync.user_accounts SET last_login_at = now(), must_change_password = false "
               "WHERE account_id = %s", (first['account_id'],))
    check('로그인 시각 저장(앱 역할)', db.execute('SELECT last_login_at FROM wisync.user_accounts WHERE account_id = %s',
                                         (first['account_id'],)).fetchone()['last_login_at'] is not None)
    check('가입한 사원 번호 앞자리 0·문자 그대로', [r['employee_number'] for r in as_app(db, '''SELECT e.employee_number
        FROM wisync.user_accounts a JOIN wisync.employees e ON e.employee_id = a.employee_id ORDER BY 1''')]
          == ['00123', '00999', 'A-0007'])
    try:
        as_app(db, 'SELECT 1 FROM wisync.video_watches')
    except errors.UndefinedTable:
        check('지운 표 video_watches를 찾으면 "없는 표" 오류', True)
    else:
        raise AssertionError('video_watches가 남아 있음')
    as_app(db, 'DELETE FROM wisync.manuals')
    check('앱 역할이 매뉴얼을 지우면 생성·콘텐츠·문항·결과·검토 기록이 함께 삭제(CASCADE)', db.execute('''SELECT
        (SELECT count(*) FROM wisync.generations) + (SELECT count(*) FROM wisync.contents)
        + (SELECT count(*) FROM wisync.quiz_choices) + (SELECT count(*) FROM wisync.content_results)
        + (SELECT count(*) FROM wisync.review_logs) AS n''').fetchone()['n'] == 0)

    print('6. 010 되돌리기 머리 검사')
    with db.transaction():
        db.execute("INSERT INTO wisync.schema_migrations(name, sha256) VALUES ('011_fake.sql', 'x')")
    message = blocked('011이 남아 있으면 010 되돌리기 차단', db, ROLLBACK_010)
    check('차단 문구 "010 다음 마이그레이션"', '010 다음 마이그레이션' in message)
    db.execute("DELETE FROM wisync.schema_migrations WHERE name = '011_fake.sql'")
    db.execute('CREATE TABLE wisync.step_embeddings (x integer)')
    message = blocked('다시 만들 표가 이미 있으면 010 되돌리기 차단', db, ROLLBACK_010)
    check('차단 문구 "이미 있습니다"', '이미 있습니다' in message)
    db.execute('DROP TABLE wisync.step_embeddings')
    message = blocked('010이 남아 있으면 009 되돌리기 차단', db, ROLLBACK_009)
    check('009 되돌리기 차단 문구', '009 다음 마이그레이션' in message)
    check('차단 뒤 구조 그대로', catalog(db) == after_010)

    print('7. 010 되돌리기 → 008·009가 만든 모양과 같음 (역할이 있으면 권한도)')
    db.execute(ROLLBACK_010.read_text(encoding='utf-8'))
    check('010 기록 삭제, 001~009 아홉 줄', not db.execute(APPLIED, (NAME_010,)).fetchone()
          and db.execute(COUNT).fetchone()['n'] == 9)
    check('되돌린 구조 = 009까지 적용한 구조(칼럼·기본값·제약·FK 삭제 동작·인덱스)', catalog(db) == after_009)
    check('칼럼 순서·자료형(numeric(8,2), real[])·NOT NULL·표 권한(relacl)이 009 DB와 같음', shape(db) == shape(base))
    check('되돌린 video_watches 앱 권한 = 008과 같음', t008.privileges(db) == t008.EXPECTED)
    check('되돌린 step_embeddings 앱 권한 = 009와 같음', t009.privileges(db) == t009.EXPECTED)
    first, second, manual, kinds = seed_more(db)
    as_app(db, t008.OPEN, (first['account_id'], kinds['video']))
    as_app(db, '''UPDATE wisync.video_watches SET position_seconds = 41.5, seen_seconds = greatest(seen_seconds, 41.5)
                  WHERE account_id = %s AND content_id = %s''', (first['account_id'], kinds['video']))
    as_app(db, t009.UPSERT_SQL, (manual, 1, 'c' * 64, 'a' * 64, [0.6, 0.8]))
    as_app(db, t009.UPSERT_SQL, (manual, 1, 'd' * 64, 'a' * 64, [0.8, 0.6]))
    check('되돌린 두 표에 앱 역할로 저장·덮어쓰기', db.execute('''SELECT
        (SELECT position_seconds FROM wisync.video_watches) AS p,
        (SELECT text_hash FROM wisync.step_embeddings) AS h''').fetchone() == {'p': 41.5, 'h': 'd' * 64})
    denied('되돌린 video_watches: 앱 역할 삭제 차단', db, 'DELETE FROM wisync.video_watches')
    denied('되돌린 step_embeddings: 앱 역할 삭제 차단', db, 'DELETE FROM wisync.step_embeddings')
    rejects('되돌린 video_watches: 퀴즈 콘텐츠 차단(FK content_videos)', db, errors.ForeignKeyViolation,
            'INSERT INTO wisync.video_watches(account_id, content_id) VALUES (%s, %s)',
            (first['account_id'], kinds['quiz']))
    rejects('되돌린 step_embeddings: 모두 0인 목록 차단(CHECK)', db, errors.CheckViolation,
            'INSERT INTO wisync.step_embeddings VALUES (%s, 2, %s, %s, %s)', (manual, 'c' * 64, 'a' * 64, [0.0, 0.0]))
    rejects('되돌린 video_watches: 시청 기록이 있는 계정 삭제 차단(RESTRICT)', db,
            (errors.RestrictViolation, errors.ForeignKeyViolation),
            'DELETE FROM wisync.user_accounts WHERE account_id = %s', (first['account_id'],))

    print('8. 다시 적용: 행이 있으면 멈춤 → 비우면 적용 → 같은 구조')
    message = migrate_fails(db, errors.RaiseException)
    check('되돌린 뒤 행이 생기면 다시 적용 때도 멈춤', '아무것도 바꾸지 않았습니다' in message
          and catalog(db) == after_009)
    as_app(db, 'DELETE FROM wisync.manuals WHERE manual_id = %s', (manual,))
    check('매뉴얼 삭제 CASCADE로 두 표의 행도 삭제', db.execute('''SELECT (SELECT count(*) FROM wisync.video_watches)
        + (SELECT count(*) FROM wisync.step_embeddings) AS n''').fetchone()['n'] == 0)
    migrate(db)
    check('재적용 구조 = 첫 적용 구조', catalog(db) == after_010 and db.execute(COUNT).fetchone()['n'] == 10)

    print('9. 되돌리는 순서 010 → 009 → 008 → 다시 적용')
    db.execute(ROLLBACK_010.read_text(encoding='utf-8'))
    db.execute(ROLLBACK_009.read_text(encoding='utf-8'))
    check('009 되돌리기 실행됨(step_embeddings 없음)', not exists(db, 'step_embeddings')
          and exists(db, 'video_watches'))
    db.execute(ROLLBACK_008.read_text(encoding='utf-8'))
    check('008 되돌리기 실행됨 → 007까지 적용한 구조', catalog(db) == after_007
          and db.execute(COUNT).fetchone()['n'] == 7)
    migrate(db)
    check('008·009·010 다시 적용 → 010 구조, 열 줄', catalog(db) == after_010 and db.execute(COUNT).fetchone()['n'] == 10)
    db.execute(APP_SQL)
    check('다시 적용한 뒤 grants/app.sql 오류 없음', leftovers(db) == [])


_SEEDED = []


def seed_more(db):
    """처음에는 seed(소유자). 두 번째부터는 사원·부서를 다시 만들지 않고 매뉴얼·생성·영상을 앱 역할로 새로 만든다."""
    if not _SEEDED:
        _SEEDED.append(seed(db))
        return _SEEDED[0]
    first, second, _, _ = _SEEDED[0]
    _SEEDED.append(None)
    n = len(_SEEDED)
    with db.transaction():
        db.execute(f'SET LOCAL ROLE {APP}')
        manual = db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path,
            source_filename) VALUES (%s, %s, 'Rev.1', %s, 'a.pdf') RETURNING manual_id''',
            (first['account_id'], f'가짜 매뉴얼 {n}', f'manuals/{n}/a.pdf')).fetchone()['manual_id']
        generation = db.execute('''INSERT INTO wisync.generations(manual_id, manual_revision, status, finished_at,
            published_at) VALUES (%s, 1, 'ready', now(), now()) RETURNING generation_id''',
            (manual,)).fetchone()['generation_id']
        kinds = {kind: db.execute('''INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, %s)
                                     RETURNING content_id''', (generation, kind)).fetchone()['content_id']
                 for kind in ('video', 'quiz')}
        db.execute('''INSERT INTO wisync.content_videos(content_id, file_path, duration_seconds)
                      VALUES (%s, %s, 72)''', (kinds['video'], f'videos/{n}/lesson.mp4'))
    return first, second, manual, kinds


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    names = {'main': f'wisync_test10_{suffix}', 'base': f'wisync_base10_{suffix}'}
    with psycopg.connect(admin_url, autocommit=True) as admin:
        if admin.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', (APP,)).fetchone():
            print(f'{APP} 역할이 이미 있는 클러스터입니다. 빈 시험 클러스터에서 실행하세요.', file=sys.stderr)
            return 2
        for name in names.values():
            admin.execute(f'CREATE DATABASE {name}')
        try:
            def connect(name):
                return psycopg.connect(admin_url, dbname=names[name], row_factory=dict_row, autocommit=True)
            with connect('base') as base, connect('main') as db:
                test(db, base, admin)
        finally:
            for name in names.values():
                admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            admin.execute(f'DROP ROLE IF EXISTS {APP}')
    print(f'모두 통과: {len(PASSED)}개')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
