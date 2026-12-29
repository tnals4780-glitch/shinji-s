"""마이그레이션 008(영상 시청 기록 video_watches) 시험 (테스트용 PostgreSQL 전용, 가짜 데이터).

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -B -m database.tests.check_postgres_008

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 두 개와 앱 역할을 만들고 끝나면 지웁니다.
"앱 역할을 마이그레이션 뒤에 만들기"를 시험하므로 클러스터에 wisync_app_runtime 역할이 없어야 합니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import os
import secrets
import sys

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from database.db.directory.postgres import MIGRATIONS
from database.tests.check_postgres_004 import (
    APPLIED, PASSED, ROLLBACK_007, apply_until, blocked, catalog, check, rejects, signup)

NAME_008 = '008_video_watches.sql'
ROLLBACK_008 = ROLLBACK_007.with_name('postgresql_008_down.sql')
APP = 'wisync_app_runtime'
OPEN = '''INSERT INTO wisync.video_watches(account_id, content_id) VALUES (%s, %s)
          ON CONFLICT (account_id, content_id) DO NOTHING'''


def seed(db):
    """가짜 사원 두 명(가입), 매뉴얼 하나, 생성 하나(영상·퀴즈)."""
    with db.transaction():
        dept = db.execute("INSERT INTO wisync.departments(code, name) VALUES ('001', '가짜 부서') "
                          "RETURNING department_id").fetchone()['department_id']
        for number in ('00123', '00456'):
            db.execute('''INSERT INTO wisync.employees(employee_number, name, department_id)
                          VALUES (%s, '가짜 사원', %s)''', (number, dept))
        first = signup(db, '00123')['account_id']
        second = signup(db, '00456')['account_id']
        manual = db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path,
            source_filename) VALUES (%s, '가짜 매뉴얼', 'Rev.1', 'manuals/1/a.pdf', 'a.pdf') RETURNING manual_id''',
            (first,)).fetchone()['manual_id']
        generation = db.execute('''INSERT INTO wisync.generations(manual_id, manual_revision, status, finished_at,
            published_at) VALUES (%s, 1, 'ready', now(), now()) RETURNING generation_id''',
            (manual,)).fetchone()['generation_id']
        kinds = {kind: db.execute('''INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, %s)
                                     RETURNING content_id''', (generation, kind)).fetchone()['content_id']
                 for kind in ('video', 'quiz')}
        db.execute('''INSERT INTO wisync.content_videos(content_id, file_path, duration_seconds)
                      VALUES (%s, 'contents/1/lesson.mp4', 72)''', (kinds['video'],))
    return first, second, manual, kinds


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


def privileges(db):
    return db.execute('''SELECT has_table_privilege(%(r)s, 'wisync.video_watches', 'SELECT') AS sel,
        has_table_privilege(%(r)s, 'wisync.video_watches', 'INSERT') AS ins,
        has_table_privilege(%(r)s, 'wisync.video_watches', 'DELETE') AS del,
        has_column_privilege(%(r)s, 'wisync.video_watches', 'position_seconds', 'UPDATE') AS upd_position,
        has_column_privilege(%(r)s, 'wisync.video_watches', 'seen_seconds', 'UPDATE') AS upd_seen,
        has_column_privilege(%(r)s, 'wisync.video_watches', 'watched_at', 'UPDATE') AS upd_watched,
        has_column_privilege(%(r)s, 'wisync.video_watches', 'opened_at', 'UPDATE') AS upd_opened,
        has_column_privilege(%(r)s, 'wisync.video_watches', 'account_id', 'UPDATE') AS upd_account''',
                      {'r': APP}).fetchone()


def privileges_007(db):
    """007의 승인 내용·검토 기록 권한(grants/app.sql에도 같은 범위로 들어 있음)."""
    return db.execute('''SELECT
        has_table_privilege(%(r)s, 'wisync.approved_outlines', 'SELECT') AND has_table_privilege(%(r)s, 'wisync.approved_outlines', 'INSERT')
            AND has_table_privilege(%(r)s, 'wisync.review_logs', 'SELECT') AND has_table_privilege(%(r)s, 'wisync.review_logs', 'INSERT')
            AND has_sequence_privilege(%(r)s, 'wisync.review_logs_review_log_id_seq', 'USAGE') AS allowed,
        has_table_privilege(%(r)s, 'wisync.approved_outlines', 'UPDATE') OR has_table_privilege(%(r)s, 'wisync.approved_outlines', 'DELETE')
            OR has_table_privilege(%(r)s, 'wisync.review_logs', 'UPDATE') OR has_table_privilege(%(r)s, 'wisync.review_logs', 'DELETE') AS denied''',
                      {'r': APP}).fetchone()


EXPECTED = {'sel': True, 'ins': True, 'del': False, 'upd_position': True, 'upd_seen': True,
            'upd_watched': True, 'upd_opened': False, 'upd_account': False}


def without_watches(found):
    """catalog() 결과에서 video_watches 관련 줄만 뺀다."""
    columns, constraints, indexes, others = found
    return [[row for row in columns if row['table_name'] != 'video_watches'],
            [row for row in constraints if row['tbl'] != 'wisync.video_watches'],
            [row for row in indexes if 'video_watches' not in row['indexname']], others]


def test(db, base, admin):
    print('1. 001~008 적용 (앱 역할 없음: 008 안의 권한은 건너뜀. 009 이후는 적용하지 않음)')
    apply_until(base, 7)
    after_007 = catalog(base)
    apply_until(db, 8)  # 009 이후는 check_postgres_009.py에서 시험
    check('008 적용 기록', db.execute(APPLIED, (NAME_008,)).fetchone())
    check('008은 video_watches만 더함(나머지 구조 = 007까지 적용한 DB)', without_watches(catalog(db)) == after_007)
    keys = {row['conname']: row['def'] for row in db.execute('''SELECT conname, pg_get_constraintdef(oid) AS def
        FROM pg_constraint WHERE conrelid = 'wisync.video_watches'::regclass''')}
    print(f'     제약: {keys}')
    check('PK (account_id, content_id)', keys.get('video_watches_pkey') == 'PRIMARY KEY (account_id, content_id)')
    check('FK content_id → content_videos CASCADE', keys.get('video_watches_content_id_fkey')
          == 'FOREIGN KEY (content_id) REFERENCES wisync.content_videos(content_id) ON DELETE CASCADE')
    check('FK account_id → user_accounts RESTRICT', keys.get('video_watches_account_id_fkey')
          == 'FOREIGN KEY (account_id) REFERENCES wisync.user_accounts(account_id) ON DELETE RESTRICT')
    check('인덱스 video_watches_by_content', db.execute(
        "SELECT 1 FROM pg_indexes WHERE schemaname='wisync' AND indexname='video_watches_by_content'").fetchone())
    after_008 = catalog(db)

    print('2. 앱 역할을 마이그레이션 뒤에 만들고 grants/app.sql 다시 실행')
    admin.execute(f'CREATE ROLE {APP} NOLOGIN')
    check('역할만 만든 상태: video_watches 권한 없음', not any(privileges(db).values()))
    check('역할만 만든 상태: 007 승인 내용·검토 기록 권한 없음', privileges_007(db) == {'allowed': False, 'denied': False})
    db.execute((MIGRATIONS / 'grants' / 'app.sql').read_text(encoding='utf-8'))
    found = privileges(db)
    print(f'     권한: {found}')
    check('grants/app.sql 뒤 앱 역할 권한 = SELECT·INSERT·UPDATE(위치·끝까지 본 때)', found == EXPECTED)
    check('grants/app.sql 뒤 007 권한 = SELECT·INSERT·시퀀스, UPDATE·DELETE 없음',
          privileges_007(db) == {'allowed': True, 'denied': False})
    db.execute((MIGRATIONS / 'grants' / 'app.sql').read_text(encoding='utf-8'))
    check('grants/app.sql 두 번 실행해도 같음', privileges(db) == EXPECTED
          and privileges_007(db) == {'allowed': True, 'denied': False})
    base.execute((MIGRATIONS / 'grants' / 'app.sql').read_text(encoding='utf-8'))
    check('008 전(007까지) DB에서 grants/app.sql: 오류 없이 007 권한만 생김',
          privileges_007(base) == {'allowed': True, 'denied': False}
          and base.execute("SELECT to_regclass('wisync.video_watches') AS t").fetchone()['t'] is None)

    print('3. 저장과 위치 갱신 (앱 역할)')
    first, second, manual, kinds = seed(db)
    video = kinds['video']
    as_app(db, OPEN, (first, video))
    as_app(db, OPEN, (first, video))
    check('처음 연 때 한 줄, 다시 열어도 한 줄', db.execute(
        'SELECT count(*) AS n FROM wisync.video_watches').fetchone()['n'] == 1)
    row = db.execute('SELECT position_seconds, seen_seconds, watched_at FROM wisync.video_watches').fetchone()
    check('기본값: 위치 0, 본 곳 0, 끝까지 본 때 없음',
          row == {'position_seconds': 0, 'seen_seconds': 0, 'watched_at': None})
    saved = as_app(db, '''UPDATE wisync.video_watches
        SET position_seconds = %s, seen_seconds = greatest(seen_seconds, %s)
        WHERE account_id = %s AND content_id = %s RETURNING position_seconds, seen_seconds''',
                   (41.5, 41.5, first, video))
    check('이어 볼 위치와 본 곳 저장', [tuple(map(float, r.values())) for r in saved] == [(41.5, 41.5)])
    saved = as_app(db, '''UPDATE wisync.video_watches
        SET position_seconds = %s, seen_seconds = greatest(seen_seconds, %s)
        WHERE account_id = %s AND content_id = %s RETURNING position_seconds, seen_seconds''',
                   (10, 10, first, video))
    check('앞으로 되감아도 본 곳의 끝은 그대로', [tuple(map(float, r.values())) for r in saved] == [(10.0, 41.5)])
    with db.transaction():  # 끝까지 본 때가 처음 연 때보다 뒤가 되도록 처음 연 때를 앞당긴다(시험용, 소유자)
        db.execute("UPDATE wisync.video_watches SET opened_at = now() - interval '2 minutes'")
    done = as_app(db, '''UPDATE wisync.video_watches SET watched_at = coalesce(watched_at, now())
        WHERE account_id = %s AND content_id = %s RETURNING watched_at''', (first, video))
    again = as_app(db, '''UPDATE wisync.video_watches SET watched_at = coalesce(watched_at, now())
        WHERE account_id = %s AND content_id = %s RETURNING watched_at''', (first, video))
    check('끝까지 본 때 저장, 다시 보내도 처음 값 유지', done and done == again)
    seen = as_app(db, '''SELECT c.generation_id FROM wisync.video_watches w
        JOIN wisync.contents c ON c.content_id = w.content_id
        WHERE w.account_id = %s AND w.watched_at IS NOT NULL''', (first,))
    check('사람별 "끝까지 본 생성" 목록(지금 백엔드 watched_by와 같은 결과)', len(seen) == 1)

    print('4. 제약 위반 거부')
    rejects('위치 음수 차단', db, errors.CheckViolation,
            'UPDATE wisync.video_watches SET position_seconds = -1')
    rejects('본 곳 음수 차단', db, errors.CheckViolation, 'UPDATE wisync.video_watches SET seen_seconds = -0.01')
    rejects('위치 NULL 차단', db, errors.NotNullViolation, 'UPDATE wisync.video_watches SET position_seconds = NULL')
    rejects('끝까지 본 때가 처음 연 때보다 앞서면 차단', db, errors.CheckViolation,
            "UPDATE wisync.video_watches SET watched_at = opened_at - interval '1 second'")
    rejects('같은 사람·같은 영상 두 줄 차단', db, errors.UniqueViolation,
            'INSERT INTO wisync.video_watches(account_id, content_id) VALUES (%s, %s)', (first, video))
    rejects('영상이 아닌 콘텐츠(퀴즈) 차단', db, errors.ForeignKeyViolation,
            'INSERT INTO wisync.video_watches(account_id, content_id) VALUES (%s, %s)', (first, kinds['quiz']))
    rejects('없는 계정 차단', db, errors.ForeignKeyViolation,
            'INSERT INTO wisync.video_watches(account_id, content_id) VALUES (999999, %s)', (video,))
    rejects('계정 NULL 차단', db, errors.NotNullViolation,
            'INSERT INTO wisync.video_watches(account_id, content_id) VALUES (NULL, %s)', (video,))
    rejects('위치 자릿수(numeric(8,2)) 넘으면 차단', db, errors.NumericValueOutOfRange,
            'UPDATE wisync.video_watches SET position_seconds = 1000000')

    print('5. 앱 역할이 할 수 없는 것')
    denied('앱 역할의 처음 연 때 수정 차단', db, 'UPDATE wisync.video_watches SET opened_at = now()')
    denied('앱 역할의 계정 바꾸기 차단', db, 'UPDATE wisync.video_watches SET account_id = %s', (second,))
    denied('앱 역할의 시청 기록 삭제 차단', db, 'DELETE FROM wisync.video_watches')

    print('6. 부모 삭제 때 동작')
    as_app(db, OPEN, (second, video))
    rejects('시청 기록이 있는 계정 삭제 차단(RESTRICT)', db, (errors.RestrictViolation, errors.ForeignKeyViolation),
            'DELETE FROM wisync.user_accounts WHERE account_id = %s', (second,))

    print('7. 되돌리기 순서와 행 검사')
    message = blocked('008이 남아 있으면 007 되돌리기 차단', db, ROLLBACK_007)
    print(f'     메시지: {message}')
    check('007 되돌리기 차단 문구', '007 다음 마이그레이션' in message)
    message = blocked('시청 기록이 있으면 008 되돌리기 차단', db, ROLLBACK_008)
    print(f'     메시지: {message}')
    check('차단 뒤 구조·기록 그대로', catalog(db) == after_008 and db.execute(
        'SELECT count(*) AS n FROM wisync.video_watches').fetchone()['n'] == 2)
    denied('앱 역할의 작업(매뉴얼) 삭제 차단(grants/app.sql이 DELETE 회수)', db,
           'DELETE FROM wisync.manuals WHERE manual_id = %s', (manual,))
    check('차단 뒤 시청 기록 그대로', db.execute('SELECT count(*) AS n FROM wisync.video_watches').fetchone()['n'] == 2)
    with db.transaction():
        db.execute('DELETE FROM wisync.manuals WHERE manual_id = %s', (manual,))
    check('스키마 소유자가 작업(매뉴얼)을 지우면 시청 기록도 함께 삭제(CASCADE)', db.execute(
        'SELECT count(*) AS n FROM wisync.video_watches').fetchone()['n'] == 0)

    print('8. 008 되돌리기 → 007 구조, 007 되돌리기 가능, 재적용')
    db.execute(ROLLBACK_008.read_text(encoding='utf-8'))
    check('008 기록 삭제', not db.execute(APPLIED, (NAME_008,)).fetchone())
    check('008 되돌린 구조 = 007까지 적용한 구조', catalog(db) == after_007)
    db.execute(ROLLBACK_007.read_text(encoding='utf-8'))
    check('008을 되돌린 뒤에는 007 되돌리기 실행됨', not db.execute(
        APPLIED, ('007_backend_alignment.sql',)).fetchone())
    apply_until(db, 8)
    check('재적용(007·008) 구조 = 첫 적용 구조', catalog(db) == after_008)
    check('재적용 때 역할이 있으면 008 안에서 같은 권한', privileges(db) == EXPECTED)
    blocked('재적용 뒤에도 008이 남아 있으면 007 되돌리기 차단', db, ROLLBACK_007)


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    names = {'main': f'wisync_test8_{suffix}', 'base': f'wisync_base8_{suffix}'}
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
