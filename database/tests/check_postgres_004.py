"""마이그레이션 004·005·006·007 시험 (테스트용 PostgreSQL 전용, 가짜 데이터). 008은 check_postgres_008.py.

실행(저장소 루트):
    $env:WISYNC_TEST_POSTGRES_URL = 'host=127.0.0.1 port=55433 user=<시험 소유자> dbname=postgres'
    python -m database.tests.check_postgres_004

시험 클러스터의 관리자 접속만 넣으세요. 임시 DB 두 개와 역할 두 개를 만들고 끝나면 지웁니다.
운영·개발 DB 주소를 넣지 마세요.
"""
import hashlib
import os
import secrets
import sys
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from database.db.directory import accounts
from database.db.directory.postgres import MIGRATIONS, migrate

ROLLBACK = Path(__file__).resolve().parents[1] / 'rollback' / 'postgresql_004_down.sql'
ROLLBACK_005 = ROLLBACK.with_name('postgresql_005_down.sql')
ROLLBACK_006 = ROLLBACK.with_name('postgresql_006_down.sql')
ROLLBACK_007 = ROLLBACK.with_name('postgresql_007_down.sql')
ROLLBACK_003 = ROLLBACK.with_name('postgresql_003_down.sql')
NAME_005 = '005_manual_revision.sql'
NAME_006 = '006_block_terminated_reactivation.sql'
NAME_007 = '007_backend_alignment.sql'
APPLIED = 'SELECT 1 FROM wisync.schema_migrations WHERE name=%s'
# revision을 뺀 매뉴얼 행 (005 적용 전후 비교용)
MANUAL_ROW = '''SELECT manual_id, owner_account_id, title, version_label, revision_date, source_path, source_filename,
    status, error_message, outline, created_at, downloaded_at, retention_extended FROM wisync.manuals ORDER BY manual_id'''
TEST_ROLES = ('wisync_app_runtime', 'wisync_directory_operator', 'wisync_auth_runtime')
PASSED = []


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    PASSED.append(name)
    print(f'  [통과] {name}')


def rejects(name, db, error, sql, params=()):
    """제약 위반으로 거부되는지 본다. 실패한 문장만 저장점으로 되돌린다."""
    try:
        with db.transaction():
            db.execute(sql, params)
    except error:
        check(name, True)
        return
    raise AssertionError(f'{name}: 거부되지 않음')


def apply_until(db, last):
    """001~last 번호까지만 적용하고 postgres.migrate와 같은 형식으로 기록한다(004~007 이전 DB 재현).
    이미 적용한 번호는 건너뛴다."""
    with db.transaction():
        db.execute('CREATE SCHEMA IF NOT EXISTS wisync')
        db.execute('''CREATE TABLE IF NOT EXISTS wisync.schema_migrations (
            name text PRIMARY KEY, sha256 text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        applied = {row['name'] for row in db.execute('SELECT name FROM wisync.schema_migrations')}
        for path in sorted(MIGRATIONS.glob('*.sql')):
            if int(path.name[:3]) <= last and path.name not in applied:
                db.execute(path.read_text(encoding='utf-8'))
                db.execute('INSERT INTO wisync.schema_migrations(name, sha256) VALUES (%s, %s)',
                           (path.name, hashlib.sha256(path.read_bytes()).hexdigest()))


def catalog(db):
    """테이블·칼럼·제약·인덱스·트리거 정의 (칼럼 순서 제외) 비교용."""
    columns = db.execute('''
        SELECT table_name, column_name, data_type, is_nullable, column_default, is_identity
        FROM information_schema.columns WHERE table_schema='wisync' ORDER BY 1, 2''').fetchall()
    constraints = db.execute('''
        SELECT conrelid::regclass::text AS tbl, conname, pg_get_constraintdef(oid) AS def
        FROM pg_constraint WHERE connamespace='wisync'::regnamespace ORDER BY 1, 2''').fetchall()
    indexes = db.execute('''SELECT indexname, indexdef FROM pg_indexes
                            WHERE schemaname='wisync' ORDER BY 1''').fetchall()
    others = db.execute('''SELECT 'trigger:' || tgname AS name FROM pg_trigger t
                           JOIN pg_class c ON c.oid=t.tgrelid
                           WHERE c.relnamespace='wisync'::regnamespace AND NOT tgisinternal
                           UNION ALL SELECT 'function:' || proname FROM pg_proc
                           WHERE pronamespace='wisync'::regnamespace ORDER BY 1''').fetchall()
    return [columns, constraints, indexes, others]


def table_rows(db, columns=None):
    """업무 테이블의 모든 행. columns(테이블별 칼럼 목록)를 주면 그 칼럼만 본다(007 전후 비교용)."""
    if columns is None:
        columns = {}
        for row in db.execute('''SELECT table_name, column_name FROM information_schema.columns
                                 WHERE table_schema='wisync' AND table_name <> 'schema_migrations'
                                 ORDER BY table_name, ordinal_position'''):
            columns.setdefault(row['table_name'], []).append(row['column_name'])
    rows = {table: db.execute(f'SELECT {", ".join(names)} FROM wisync.{table} ORDER BY 1').fetchall()
            for table, names in columns.items()}
    return columns, rows


def blocked(name, db, path):
    """되돌리기 파일이 오류로 멈추는지 본다."""
    try:
        db.execute(path.read_text(encoding='utf-8'))
    except errors.RaiseException as exc:
        db.execute('ROLLBACK')
        check(name, True)
        return exc.diag.message_primary
    raise AssertionError(f'{name}: 실행됨')


def seed_contents(db, manual):
    """006 상태의 가짜 콘텐츠: 게시한 생성 하나(영상·장면·퀴즈·점수)."""
    with db.transaction():
        owner = db.execute('SELECT owner_account_id FROM wisync.manuals WHERE manual_id=%s',
                           (manual,)).fetchone()['owner_account_id']
        generation = db.execute('''INSERT INTO wisync.generations(manual_id, status, finished_at, published_at)
            VALUES (%s, 'ready', now(), now()) RETURNING generation_id''', (manual,)).fetchone()['generation_id']
        kinds = {kind: db.execute('''INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, %s)
                                     RETURNING content_id''', (generation, kind)).fetchone()['content_id']
                 for kind in ('video', 'quiz')}
        db.execute("INSERT INTO wisync.content_videos(content_id, file_path) VALUES (%s, 'contents/0/old.mp4')",
                   (kinds['video'],))
        db.execute("INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption) VALUES (%s, 1, '1단계', '')",
                   (kinds['video'],))
        db.execute("INSERT INTO wisync.quiz_questions(content_id, question_no, prompt) VALUES (%s, 1, '가짜?')",
                   (kinds['quiz'],))
        db.execute("INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total) "
                   "VALUES (%s, 'quiz', %s, 0, 1)", (kinds['quiz'], owner))
    return generation


def seed_legacy(db):
    """003 상태의 가짜 데이터: 활성 계정(관리자 역할), 활성화 대기 계정, 퇴사자."""
    with db.transaction():
        dept = db.execute("INSERT INTO wisync.departments(code, name) VALUES ('001', '가짜 부서') "
                          "RETURNING department_id").fetchone()['department_id']
        ids = {}
        for number, status in (('00123', 'employed'), ('00456', 'employed'),
                               ('00789', 'terminated'), ('A-0001', 'employed')):
            ids[number] = db.execute('''INSERT INTO wisync.employees(employee_number, name, department_id,
                employment_status) VALUES (%s, '가짜 사원', %s, %s) RETURNING employee_id''',
                (number, dept, status)).fetchone()['employee_id']
        active = db.execute('''INSERT INTO wisync.user_accounts(employee_id, login_id, password_hash, status)
            VALUES (%s, 'fake.user', %s, 'active') RETURNING account_id''',
            (ids['00123'], accounts.HASHER.hash('FakePassw0rd12'))).fetchone()['account_id']
        db.execute("INSERT INTO wisync.account_roles VALUES (%s, 'admin'), (%s, 'learner')", (active, active))
        db.execute("INSERT INTO wisync.account_sessions VALUES (%s, %s, now() + interval '1 hour')",
                   (secrets.token_bytes(32), active))
        pending = db.execute('''INSERT INTO wisync.user_accounts(employee_id, login_id)
            VALUES (%s, 'fake.pending') RETURNING account_id''', (ids['00456'],)).fetchone()['account_id']
        db.execute("INSERT INTO wisync.account_activation_tokens VALUES (%s, %s, now() + interval '1 day')",
                   (pending, secrets.token_bytes(32)))
    return ids, active


def signup(db, employee_number, password='FakePassw0rd34'):
    """가입 절차 흉내: 사원 번호로 사원을 찾고 (employee_id, password_hash)만 넣는다."""
    found = db.execute('SELECT employee_id FROM wisync.employees WHERE employee_number=%s',
                       (employee_number,)).fetchone()
    return db.execute('''INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (%s, %s)
                         RETURNING account_id, role_code''',
                      (found and found['employee_id'], accounts.HASHER.hash(password))).fetchone()


def test_migration(db, base):
    print('1. 003 상태 + 가짜 데이터 → 004 적용')
    apply_until(db, 3)
    ids, active = seed_legacy(db)
    apply_until(db, 4)
    check('004 적용 기록', db.execute(APPLIED, ('004_accounts_and_contents.sql',)).fetchone())
    check('활성화 대기 계정 삭제', db.execute('SELECT count(*) AS n FROM wisync.user_accounts').fetchone()['n'] == 1)
    row = db.execute('SELECT role_code, status, must_change_password FROM wisync.user_accounts '
                     'WHERE account_id=%s', (active,)).fetchone()
    check('기존 계정 유지, 일반 사용자로 변경', row == {'role_code': 'member', 'status': 'active',
                                               'must_change_password': False})
    check('세션 유지', db.execute('SELECT count(*) AS n FROM wisync.account_sessions').fetchone()['n'] == 1)
    check('login_id 칼럼 삭제', not db.execute('''SELECT 1 FROM information_schema.columns
        WHERE table_schema='wisync' AND table_name='user_accounts' AND column_name='login_id' ''').fetchone())
    with db.transaction():
        db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path, source_filename,
            status, outline) VALUES (%s, '가짜 004 매뉴얼', 'Rev.1', 'manuals/0/old.pdf', 'old.pdf', 'draft',
            '[{"title": "가짜 단계"}]')''', (active,))
    before = db.execute(MANUAL_ROW).fetchall()
    print(f'     004 상태 manuals: {before}')
    after_004 = catalog(db)

    print('2. 005 적용: manuals.revision 추가 (기존 행은 그대로, revision만 0)')
    apply_until(db, 5)
    check('005 적용 기록', db.execute(APPLIED, (NAME_005,)).fetchone())
    after = db.execute(MANUAL_ROW).fetchall()
    revisions = db.execute('SELECT revision FROM wisync.manuals ORDER BY manual_id').fetchall()
    print(f'     005 적용 뒤 manuals: {after}, revision: {revisions}')
    check('005 적용 뒤 기존 매뉴얼 행 그대로', after == before)
    check('005 적용 뒤 기존 행 revision = 0', revisions == [{'revision': 0}])
    rejects('revision 음수 차단', db, errors.CheckViolation, 'UPDATE wisync.manuals SET revision = -1')
    rejects('revision NULL 차단', db, errors.NotNullViolation, 'UPDATE wisync.manuals SET revision = NULL')
    with db.transaction():
        stale = db.execute('''UPDATE wisync.manuals SET revision = revision + 1
                              WHERE revision = 0 RETURNING revision''').fetchall()
        late = db.execute('UPDATE wisync.manuals SET revision = revision + 1 WHERE revision = 0').rowcount
    check('저장할 때 번호 올리기, 옛 번호로 저장하면 0행', stale == [{'revision': 1}] and late == 0)
    with db.transaction():
        db.execute('UPDATE wisync.manuals SET revision = 0')
    after_005 = catalog(db)

    print('3. 006 적용 전 검사: 퇴사자인데 active인 계정이 있으면 데이터를 바꾸지 않고 멈춤')
    with db.transaction():
        db.execute("UPDATE wisync.employees SET employment_status='terminated' WHERE employee_id=%s",
                   (ids['00123'],))
    try:
        migrate(db)
    except errors.RaiseException as exc:
        check('006 사전 검사가 오류로 멈춤', '퇴사한 사원의 계정' in exc.diag.message_primary)
    else:
        raise AssertionError('006 사전 검사가 오류로 멈추지 않음')
    check('006 미적용·계정 상태 그대로', not db.execute(APPLIED, (NAME_006,)).fetchone() and db.execute(
        'SELECT status FROM wisync.user_accounts WHERE account_id=%s', (active,)).fetchone()['status'] == 'active')
    with db.transaction():
        db.execute("UPDATE wisync.employees SET employment_status='employed' WHERE employee_id=%s",
                   (ids['00123'],))

    print('4. 006 적용 + 006 상태 가짜 콘텐츠')
    apply_until(db, 6)
    check('006 적용 기록', db.execute(APPLIED, (NAME_006,)).fetchone())
    after_006 = catalog(db)
    manual = db.execute('SELECT manual_id FROM wisync.manuals').fetchone()['manual_id']
    published = seed_contents(db, manual)
    with db.transaction():
        twice = db.execute('''INSERT INTO wisync.generations(manual_id, status, finished_at, published_at)
            VALUES (%s, 'ready', now(), now()) RETURNING generation_id''', (manual,)).fetchone()['generation_id']
    columns_006, rows_006 = table_rows(db)

    print('5. 007 적용 전 검사: 한 매뉴얼에 게시본이 둘이면 데이터를 바꾸지 않고 멈춤')
    try:
        migrate(db)
    except errors.RaiseException as exc:
        check('007 사전 검사가 오류로 멈춤', '게시본이 둘 이상' in exc.diag.message_primary)
    else:
        raise AssertionError('007 사전 검사가 오류로 멈추지 않음')
    check('007 미적용·구조와 행 그대로', not db.execute(APPLIED, (NAME_007,)).fetchone()
          and catalog(db) == after_006 and table_rows(db, columns_006)[1] == rows_006)
    with db.transaction():
        db.execute('UPDATE wisync.generations SET published_at=NULL WHERE generation_id=%s', (twice,))
    columns_006, rows_006 = table_rows(db)

    print('6. 007 적용: 006 이전 데이터 그대로, 새 칼럼만 채워짐')
    apply_until(db, 7)  # 008 이후는 check_postgres_008.py에서 시험
    check('007 적용 기록', db.execute(APPLIED, (NAME_007,)).fetchone())
    check('007 적용 뒤 006 칼럼의 모든 행 그대로', table_rows(db, columns_006)[1] == rows_006)
    filled = db.execute('''SELECT (SELECT array_agg(DISTINCT manual_revision) FROM wisync.generations) AS revisions,
        (SELECT array_agg(DISTINCT details) FROM wisync.content_results) AS details,
        (SELECT count(*) FROM wisync.video_scenes WHERE start_seconds IS NOT NULL OR end_seconds IS NOT NULL) AS others
        ''').fetchone()
    print(f'     007 적용 뒤 새 칼럼: {filled}')
    check('기존 행 manual_revision=0, details=[], 나머지 새 칼럼 NULL',
          filled == {'revisions': [0], 'details': [[]], 'others': 0})
    check('manual_revision 기본값 0(지금 백엔드의 INSERT 그대로 동작)', db.execute('''SELECT column_default
        FROM information_schema.columns WHERE table_schema='wisync' AND table_name='generations'
        AND column_name='manual_revision' ''').fetchone()['column_default'] == '0')
    names = ('generations_finished_check', 'generations_published_check', 'generations_one_published',
             'exchange_receipt_import_batch_id_fkey', 'exchange_receipt_import_batch_id_key')
    check('제약 이름 정리·게시본 하나 제약', {row['conname'] for row in db.execute(
        'SELECT conname FROM pg_constraint WHERE conname = ANY(%s)', (list(names),))} == set(names))
    after_007 = catalog(db)

    print('7. 007 되돌리기: 승인본·검토 기록이 있으면 멈춤, 비면 006 구조로')
    with db.transaction():
        actor = db.execute('SELECT owner_account_id FROM wisync.manuals').fetchone()['owner_account_id']
        db.execute("INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 1, '[]')",
                   (manual,))
        db.execute("INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action) "
                   "VALUES (%s, 1, %s, '승인')", (manual, actor))
    for label, path in (('004', ROLLBACK), ('005', ROLLBACK_005), ('006', ROLLBACK_006)):
        blocked(f'007이 남아 있으면 {label} 되돌리기 차단', db, path)
    message = blocked('승인본·검토 기록이 있으면 007 되돌리기 차단', db, ROLLBACK_007)
    print(f'     메시지: {message}')
    check('차단 뒤 구조·기록 그대로', catalog(db) == after_007 and db.execute(
        'SELECT (SELECT count(*) FROM wisync.approved_outlines) + (SELECT count(*) FROM wisync.review_logs) AS n'
    ).fetchone()['n'] == 2)
    with db.transaction():
        db.execute('DELETE FROM wisync.review_logs')
        db.execute('DELETE FROM wisync.approved_outlines')
    db.execute(ROLLBACK_007.read_text(encoding='utf-8'))
    check('007 되돌린 구조 = 006 구조', catalog(db) == after_006)
    check('007 기록 삭제·006 칼럼의 모든 행 그대로', not db.execute(APPLIED, (NAME_007,)).fetchone()
          and table_rows(db)[1] == rows_006)
    with db.transaction():
        db.execute('DELETE FROM wisync.generations')

    print('8. 되돌리기 006 → 005 (각 구조와 비교)')
    for label, path in (('004', ROLLBACK), ('005', ROLLBACK_005)):
        blocked(f'006이 남아 있으면 {label} 되돌리기 차단', db, path)
    db.execute(ROLLBACK_006.read_text(encoding='utf-8'))
    check('006 되돌린 구조 = 005 구조', catalog(db) == after_005)
    check('006 기록 삭제', not db.execute(APPLIED, (NAME_006,)).fetchone())
    db.execute(ROLLBACK_005.read_text(encoding='utf-8'))
    check('005 되돌린 구조 = 004 구조', catalog(db) == after_004)
    check('005 기록 삭제·매뉴얼 행 그대로', not db.execute(APPLIED, (NAME_005,)).fetchone()
          and db.execute(MANUAL_ROW).fetchall() == before)

    print('9. 004 되돌리기 전 검사: 004가 남아 있으면 003 되돌리기 차단, 다른 스키마의 FK가 있으면 004 되돌리기 차단')
    message = blocked('004가 남아 있으면 003 되돌리기 차단', db, ROLLBACK_003)
    print(f'     메시지: {message}')
    check('003 되돌리기 차단 문구·구조 그대로', '003 다음 마이그레이션' in message and catalog(db) == after_004)
    with db.transaction():  # 백엔드 wisync_server.manual_work처럼 wisync.manuals를 참조하는 가짜 표
        db.execute('CREATE SCHEMA fake_server')
        db.execute('''CREATE TABLE fake_server.manual_work (manual_id bigint PRIMARY KEY
                      REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE)''')
    message = blocked('다른 스키마의 FK가 있으면 004 되돌리기 차단', db, ROLLBACK)
    print(f'     메시지: {message}')
    check('차단 문구에 참조하는 표', 'fake_server.manual_work → wisync.manuals' in message)
    check('차단 뒤 구조·매뉴얼 행·가짜 표 그대로', catalog(db) == after_004
          and db.execute(MANUAL_ROW).fetchall() == before
          and db.execute("SELECT to_regclass('fake_server.manual_work') IS NOT NULL AS t").fetchone()['t'])
    with db.transaction():
        db.execute('DROP SCHEMA fake_server CASCADE')

    print('9-1. 004 되돌리기 → 003 구조와 비교')
    db.execute(ROLLBACK.read_text(encoding='utf-8'))
    check('004 기록 삭제', not db.execute(APPLIED, ('004_accounts_and_contents.sql',)).fetchone())
    check('되돌린 구조 = 새로 만든 003 구조', catalog(db) == catalog(base))
    check('되돌린 계정 login_id·역할', db.execute(
        "SELECT a.login_id, r.role_code FROM wisync.user_accounts a JOIN wisync.account_roles r USING (account_id)"
    ).fetchall() == [{'login_id': f'account-{active}', 'role_code': 'learner'}])

    print('9-2. 003 되돌리기 (003까지만 남은 DB)')
    db.execute(ROLLBACK_003.read_text(encoding='utf-8'))
    check('003 기록 삭제·옛 칼럼 이름(departments.id)', not db.execute(APPLIED, ('003_key_names.sql',)).fetchone()
          and db.execute('''SELECT 1 FROM information_schema.columns WHERE table_schema='wisync'
                            AND table_name='departments' AND column_name='id' ''').fetchone())
    message = blocked('003이 없는 DB에서 003 되돌리기 차단', db, ROLLBACK_003)
    check('003 미적용 문구', '003이 적용되지 않은' in message)

    print('10. 재적용 (003~007)')
    apply_until(db, 7)
    check('재적용 구조 = 첫 적용 구조', catalog(db) == after_007)
    check('재적용 후 기존 계정 유지', db.execute('SELECT count(*) AS n FROM wisync.user_accounts').fetchone()['n'] == 1)
    return ids, active


def test_accounts(db, ids):
    print('11. 사원 번호 가입과 차단')
    with db.transaction():
        account = signup(db, '00456')
    check('등록·재직 사원 가입 → 일반 사용자', account['role_code'] == 'member')
    rejects('미등록 사원 번호 차단', db, (errors.NotNullViolation, errors.CheckViolation),
            'INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (NULL, %s)',
            (accounts.HASHER.hash('FakePassw0rd34'),))
    rejects('없는 사원 ID 차단', db, errors.CheckViolation,
            'INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (999999, %s)',
            (accounts.HASHER.hash('FakePassw0rd34'),))
    rejects('이미 가입한 사원 번호 차단', db, errors.UniqueViolation,
            'INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (%s, %s)',
            (ids['00456'], accounts.HASHER.hash('FakePassw0rd34')))
    rejects('퇴사자 가입 차단', db, errors.CheckViolation,
            'INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (%s, %s)',
            (ids['00789'], accounts.HASHER.hash('FakePassw0rd34')))
    rejects('사원 계정에 관리자 역할 차단', db, errors.CheckViolation,
            "INSERT INTO wisync.user_accounts(employee_id, password_hash, role_code) VALUES (%s, %s, 'server_admin')",
            (ids['A-0001'], accounts.HASHER.hash('FakePassw0rd34')))
    rejects('해시가 아닌 비밀번호 차단', db, errors.CheckViolation,
            'INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (%s, %s)',
            (ids['A-0001'], 'FakePassw0rd34'))
    check('앞자리 0 보존', db.execute('SELECT employee_number FROM wisync.employees WHERE employee_id=%s',
                                      (ids['00456'],)).fetchone()['employee_number'] == '00456')
    check('0을 뺀 번호로는 찾지 못함', not db.execute(
        "SELECT 1 FROM wisync.employees WHERE employee_number='456'").fetchone())
    rejects('같은 사원 번호 중복 등록 차단', db, errors.UniqueViolation,
            "INSERT INTO wisync.employees(employee_number, name, department_id) "
            "SELECT '00456', '가짜', department_id FROM wisync.departments LIMIT 1")

    print('12. 관리자 ID와 운영 명령')
    accounts.create_admin(db, 'fake-admin', 'FakeAdminPw123')
    row = db.execute("SELECT employee_id, role_code, must_change_password FROM wisync.user_accounts "
                     "WHERE admin_login_id='fake-admin'").fetchone()
    check('관리자 ID: 사원 번호 없이 server_admin', row == {'employee_id': None, 'role_code': 'server_admin',
                                                         'must_change_password': True})
    rejects('관리자 ID와 같은 사원 번호 등록 차단', db, errors.UniqueViolation,
            "INSERT INTO wisync.employees(employee_number, name, department_id) "
            "SELECT 'FAKE-ADMIN', '가짜', department_id FROM wisync.departments LIMIT 1")
    rejects('관리자 ID를 일반 사용자로 차단', db, errors.CheckViolation,
            "UPDATE wisync.user_accounts SET role_code='member' WHERE admin_login_id='fake-admin'")
    accounts.reset_password(db, '00456', 'FakeTempPw1234')
    row = db.execute('SELECT must_change_password, password_hash FROM wisync.user_accounts '
                     'WHERE employee_id=%s', (ids['00456'],)).fetchone()
    check('비밀번호 초기화 → 다음 로그인 때 변경',
          row['must_change_password'] and accounts.password_matches(row['password_hash'], 'FakeTempPw1234'))
    accounts.terminate_employee(db, '00456')
    check('퇴사 처리 → 계정 이용 정지', db.execute('SELECT status FROM wisync.user_accounts WHERE employee_id=%s',
                                                   (ids['00456'],)).fetchone()['status'] == 'disabled')
    status = 'SELECT status FROM wisync.user_accounts WHERE employee_id=%s'
    try:
        accounts.set_account_status(db, '00456', 'active')
    except errors.CheckViolation as exc:
        check('006: 퇴사자 계정 정지 해제(enable) 차단', '퇴사한 사원의 계정' in exc.diag.message_primary)
    else:
        raise AssertionError('006: 퇴사자 계정이 다시 active가 됨')
    check('006: 차단 후 퇴사자 계정은 그대로 정지', db.execute(status, (ids['00456'],)).fetchone()['status'] == 'disabled')
    accounts.set_account_status(db, '00456', 'disabled')
    check('006: 퇴사자 계정 정지(disable)는 허용', True)
    accounts.set_account_status(db, '00123', 'disabled')
    accounts.set_account_status(db, '00123', 'active')
    check('006: 재직자 계정 정지 해제(enable) 허용', db.execute(status, (ids['00123'],)).fetchone()['status'] == 'active')
    accounts.set_account_status(db, 'fake-admin', 'disabled')
    accounts.set_account_status(db, 'fake-admin', 'active')
    check('006: 관리자 ID 정지 해제 허용', True)


def test_contents(db, owner):
    print('13. 세 종류 콘텐츠 저장')
    admin = db.execute("SELECT account_id FROM wisync.user_accounts WHERE admin_login_id='fake-admin'"
                       ).fetchone()['account_id']
    with db.transaction():
        manual = db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, revision_date,
            source_path, source_filename) VALUES (%s, '가짜 작업지침서', 'Rev.1', '2026-12-01',
            'manuals/1/source.pdf', 'fake.pdf') RETURNING manual_id''', (owner,)).fetchone()['manual_id']
        generation = db.execute('''INSERT INTO wisync.generations(manual_id, manual_revision) VALUES (%s, 1)
                                   RETURNING generation_id''', (manual,)).fetchone()['generation_id']
        kinds = {kind: db.execute('''INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, %s)
                                     RETURNING content_id''', (generation, kind)).fetchone()['content_id']
                 for kind in ('video', 'game', 'quiz')}
        db.execute('''INSERT INTO wisync.content_videos(content_id, file_path, duration_seconds)
                      VALUES (%s, 'contents/1/lesson.mp4', 72.5)''', (kinds['video'],))
        db.execute('''INSERT INTO wisync.video_scenes(content_id, scene_no, title, caption, start_seconds, end_seconds)
                      VALUES (%s, 1, '1단계', '가짜 자막', 0, 30.5), (%s, 2, '2단계', '가짜 자막', 30.5, 72.5)''',
                   (kinds['video'], kinds['video']))
        db.execute("INSERT INTO wisync.content_games(content_id, file_path) VALUES (%s, 'contents/1/game.html')",
                   (kinds['game'],))
        question = db.execute('''INSERT INTO wisync.quiz_questions(content_id, question_no, prompt, step_label)
            VALUES (%s, 1, '가짜 문제?', '1단계') RETURNING question_id''', (kinds['quiz'],)).fetchone()['question_id']
        db.execute('''INSERT INTO wisync.quiz_choices(question_id, choice_no, label, is_correct)
                      VALUES (%s, 1, '가', false), (%s, 2, '나', true), (%s, 3, '다', false)''',
                   (question, question, question))
        db.execute('''UPDATE wisync.generations SET status='ready', finished_at=now(), published_at=now()
                      WHERE generation_id=%s''', (generation,))
        db.execute("INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total, details) "
                   "VALUES (%s, 'quiz', %s, 1, 1, '[{\"correct\": true, \"step\": 1, \"locator\": \"3쪽\"}]')",
                   (kinds['quiz'], owner))
        db.execute('''INSERT INTO wisync.approved_outlines(manual_id, revision, outline)
                      VALUES (%s, 1, '[{"title": "가짜 단계"}]')''', (manual,))
        db.execute('''INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action, step, title, item,
                      old_value, new_value, reason, locator)
                      VALUES (%s, 1, %s, '수정', 1, '가짜 단계', '설명', '옛 값', '새 값', '', '3쪽'),
                             (%s, 1, %s, '승인', NULL, '', '', '', '', '', '')''', (manual, admin, manual, owner))
    check('007: 문항별 결과·승인본·검토 기록 저장', db.execute('''SELECT (SELECT details->0->>'locator'
        FROM wisync.content_results) AS locator, (SELECT count(*) FROM wisync.review_logs) AS logs''').fetchone()
        == {'locator': '3쪽', 'logs': 2})
    with db.transaction():
        plain = db.execute('INSERT INTO wisync.generations(manual_id) VALUES (%s) RETURNING manual_revision',
                           (manual,)).fetchone()
        db.execute('DELETE FROM wisync.generations WHERE manual_revision = 0 AND manual_id=%s', (manual,))
    check('007: manual_revision을 빼고 생성하면 기본값 0 (지금 백엔드 courses.py generate는 값을 넣음)', plain == {'manual_revision': 0})
    rejects('007: 매뉴얼당 게시본 둘 차단(커밋 때)', db, errors.ExclusionViolation,
            '''INSERT INTO wisync.generations(manual_id, manual_revision, status, finished_at, published_at)
               VALUES (%s, 1, 'ready', now(), now())''', (manual,))
    rejects('007: 음수 manual_revision 차단', db, errors.CheckViolation,
            'UPDATE wisync.generations SET manual_revision = -1 WHERE manual_id=%s', (manual,))
    with db.transaction():
        newer = db.execute('''INSERT INTO wisync.generations(manual_id, manual_revision, status, finished_at)
            VALUES (%s, 1, 'ready', now()) RETURNING generation_id''', (manual,)).fetchone()['generation_id']
        db.execute('UPDATE wisync.generations SET published_at=NULL WHERE manual_id=%s AND published_at IS NOT NULL',
                   (manual,))
        db.execute('UPDATE wisync.generations SET published_at=now() WHERE generation_id=%s', (newer,))
    check('007: 이전 게시본을 먼저 내리면 새로 게시 가능', db.execute('''SELECT generation_id FROM wisync.generations
        WHERE manual_id=%s AND published_at IS NOT NULL''', (manual,)).fetchall() == [{'generation_id': newer}])
    with db.transaction():  # back-end/courses.py publish와 같은 순서: 새 게시본 먼저, 이전 게시본은 나중에 내림
        newest = db.execute('''INSERT INTO wisync.generations(manual_id, manual_revision, status, finished_at)
            VALUES (%s, 1, 'ready', now()) RETURNING generation_id''', (manual,)).fetchone()['generation_id']
        db.execute('UPDATE wisync.generations SET published_at=now() WHERE generation_id=%s', (newest,))
        db.execute('''UPDATE wisync.generations SET published_at=NULL WHERE manual_id=%s AND generation_id<>%s
                      AND published_at IS NOT NULL''', (manual, newest))
    check('007: 백엔드 순서(새 게시 → 이전 내림)도 한 트랜잭션이면 가능', db.execute('''SELECT generation_id
        FROM wisync.generations WHERE manual_id=%s AND published_at IS NOT NULL''', (manual,)).fetchall()
        == [{'generation_id': newest}])
    for label, start, end in (('끝이 시작보다 앞', 10, 5), ('시작만 있음', 0, None), ('음수 시작', -1, 3)):
        rejects(f'007: 장면 시각 차단 ({label})', db, errors.CheckViolation,
                'UPDATE wisync.video_scenes SET start_seconds=%s, end_seconds=%s WHERE content_id=%s AND scene_no=1',
                (start, end, kinds['video']))
    rejects('007: 문항별 결과가 목록이 아니면 차단', db, errors.CheckViolation,
            "UPDATE wisync.content_results SET details='{}'")
    rejects('007: 승인본 revision 0 차단', db, errors.CheckViolation,
            "INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 0, '[]')", (manual,))
    rejects('007: 같은 revision 승인본 중복 차단', db, errors.UniqueViolation,
            "INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 1, '[]')", (manual,))
    rejects('007: 정해지지 않은 검토 동작 차단', db, errors.CheckViolation,
            "INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action) VALUES (%s, 1, %s, 'edit')",
            (manual, owner))
    try:
        with db.transaction():
            db.execute('DELETE FROM wisync.user_accounts WHERE account_id=%s', (admin,))
    except errors.RestrictViolation as exc:
        check('007: 검토 기록을 남긴 계정 삭제 차단', 'review_logs' in exc.diag.message_primary)
    else:
        raise AssertionError('007: 검토 기록을 남긴 계정이 지워짐')
    check('영상·게임·퀴즈 한 생성에 저장', db.execute(
        'SELECT count(*) AS n FROM wisync.contents WHERE generation_id=%s', (generation,)).fetchone()['n'] == 3)
    check('퀴즈 정답 조회', db.execute('''SELECT c.label FROM wisync.quiz_choices c
        WHERE c.question_id=%s AND c.is_correct''', (question,)).fetchone()['label'] == '나')
    rejects('정해지지 않은 종류 차단', db, errors.CheckViolation,
            "INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, 'audio')", (generation,))
    rejects('같은 생성에 같은 종류 중복 차단', db, errors.UniqueViolation,
            "INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, 'video')", (generation,))
    rejects('퀴즈 콘텐츠에 영상 파일 연결 차단', db, errors.ForeignKeyViolation,
            "INSERT INTO wisync.content_videos(content_id, file_path) VALUES (%s, 'contents/x.mp4')",
            (kinds['quiz'],))
    rejects('영상 콘텐츠에 문항 연결 차단', db, errors.ForeignKeyViolation,
            "INSERT INTO wisync.quiz_questions(content_id, question_no, prompt) VALUES (%s, 2, '가짜')",
            (kinds['video'],))
    rejects('문항당 정답 둘 차단', db, errors.UniqueViolation,
            "INSERT INTO wisync.quiz_choices(question_id, choice_no, label, is_correct) VALUES (%s, 4, '라', true)",
            (question,))
    for bad in ('/srv/a.mp4', 'C:/a.mp4', '\\\\server\\a.mp4', 'contents/../a.mp4', '..', ''):
        rejects(f'상대 경로가 아닌 파일 경로 차단: {bad!r}', db, errors.CheckViolation,
                'UPDATE wisync.content_games SET file_path=%s WHERE content_id=%s', (bad, kinds['game']))
    rejects('완료 시각 없는 완료 상태 차단', db, errors.CheckViolation,
            "INSERT INTO wisync.generations(manual_id, manual_revision, status) VALUES (%s, 1, 'ready')", (manual,))
    rejects('점수가 만점 초과 차단', db, errors.CheckViolation,
            "INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total) "
            "VALUES (%s, 'quiz', %s, 2, 1)", (kinds['quiz'], owner))
    with db.transaction():
        db.execute('DELETE FROM wisync.manuals WHERE manual_id=%s', (manual,))
    left = db.execute('''SELECT (SELECT count(*) FROM wisync.generations) + (SELECT count(*) FROM wisync.contents)
        + (SELECT count(*) FROM wisync.content_videos) + (SELECT count(*) FROM wisync.video_scenes)
        + (SELECT count(*) FROM wisync.content_games) + (SELECT count(*) FROM wisync.quiz_questions)
        + (SELECT count(*) FROM wisync.quiz_choices) + (SELECT count(*) FROM wisync.content_results)
        + (SELECT count(*) FROM wisync.approved_outlines) + (SELECT count(*) FROM wisync.review_logs) AS n''')
    check('작업 삭제 → 콘텐츠·파일 정보·점수·승인본·검토 기록 함께 삭제', left.fetchone()['n'] == 0)


def test_grants(db, ids):
    print('14. 권한(grants/app.sql, grants/directory_004.sql, 007 안의 새 테이블 권한)')
    for name in ('grants/exchange.sql', 'grants/app.sql', 'grants/directory_004.sql'):
        db.execute((MIGRATIONS / name).read_text(encoding='utf-8'))
    with db.transaction():
        db.execute('SET LOCAL ROLE wisync_app_runtime')
        account = db.execute('''INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (%s, %s)
                                RETURNING role_code''',
                             (ids['A-0001'], accounts.HASHER.hash('FakePassw0rd34'))).fetchone()
    check('앱 역할 가입 → member', account['role_code'] == 'member')
    with db.transaction():
        db.execute('SET LOCAL ROLE wisync_app_runtime')
        owner = db.execute('SELECT account_id FROM wisync.user_accounts WHERE employee_id=%s',
                           (ids['A-0001'],)).fetchone()['account_id']
        manual = db.execute('''INSERT INTO wisync.manuals(owner_account_id, title, version_label, source_path,
            source_filename) VALUES (%s, '가짜', 'Rev.1', 'manuals/9/a.pdf', 'a.pdf') RETURNING manual_id''',
            (owner,)).fetchone()['manual_id']
        generation = db.execute('''INSERT INTO wisync.generations(manual_id, manual_revision) VALUES (%s, 0)
                                   RETURNING generation_id''', (manual,)).fetchone()['generation_id']
        content = db.execute('''INSERT INTO wisync.contents(generation_id, content_kind) VALUES (%s, 'quiz')
                                RETURNING content_id''', (generation,)).fetchone()['content_id']
        db.execute("INSERT INTO wisync.content_results(content_id, content_kind, account_id, score, total) "
                   "VALUES (%s, 'quiz', %s, 1, 2)", (content, owner))
        db.execute('INSERT INTO wisync.account_admin_logs(target_account_id, actor_account_id, action, reason) '
                   "VALUES (%s, %s, 'disable', '가짜 사유')", (owner, owner))
        saved = db.execute('''UPDATE wisync.manuals SET outline='[]', revision=revision+1
                              WHERE manual_id=%s AND revision=0 RETURNING revision''', (manual,)).fetchone()
        db.execute("INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 1, '[]')",
                   (manual,))
        db.execute("INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action) "
                   "VALUES (%s, 1, %s, '승인')", (manual, owner))
        logged = db.execute('SELECT count(*) AS n FROM wisync.review_logs WHERE manual_id=%s',
                            (manual,)).fetchone()['n']
    check('005: 앱 역할이 내용 저장과 함께 revision 올리기', saved == {'revision': 1})
    check('007: 앱 역할 승인본·검토 기록 저장', logged == 1)
    try:
        with db.transaction():
            db.execute('SET LOCAL ROLE wisync_app_runtime')
            db.execute('DELETE FROM wisync.manuals WHERE manual_id=%s', (manual,))
    except errors.InsufficientPrivilege:
        check('앱 역할의 작업(매뉴얼) 삭제 차단, 검토 기록·결과 그대로', db.execute(
            '''SELECT (SELECT count(*) FROM wisync.review_logs WHERE manual_id=%s)
                      + (SELECT count(*) FROM wisync.content_results WHERE content_id=%s) AS n''',
            (manual, content)).fetchone()['n'] == 2)
    else:
        raise AssertionError('앱 역할이 작업(매뉴얼)을 지움')
    with db.transaction():
        db.execute('DELETE FROM wisync.manuals WHERE manual_id=%s', (manual,))
    check('스키마 소유자의 작업 삭제 → 승인본·검토 기록·처리 기록 함께 삭제(CASCADE)', not db.execute(
        'SELECT 1 FROM wisync.review_logs WHERE manual_id=%s', (manual,)).fetchone() and not db.execute(
        'SELECT 1 FROM wisync.content_results WHERE content_id=%s', (content,)).fetchone())
    for label, sql in (('앱 역할의 role_code 지정 차단',
                        "INSERT INTO wisync.user_accounts(employee_id, password_hash, role_code) "
                        "VALUES (NULL, 'x', 'server_admin')"),
                       ('앱 역할의 역할 변경 차단', "UPDATE wisync.user_accounts SET role_code='server_admin'"),
                       ('앱 역할의 관리자 ID 생성 차단',
                        "INSERT INTO wisync.user_accounts(admin_login_id, password_hash) VALUES ('x-admin', 'x')"),
                       ('007: 앱 역할의 검토 기록 수정 차단', "UPDATE wisync.review_logs SET reason='x'"),
                       ('007: 앱 역할의 승인본 삭제 차단', 'DELETE FROM wisync.approved_outlines')):
        try:
            with db.transaction():
                db.execute('SET LOCAL ROLE wisync_app_runtime')
                db.execute(sql)
        except errors.InsufficientPrivilege:
            check(label, True)
        else:
            raise AssertionError(label)
    with db.transaction():
        db.execute('SET LOCAL ROLE wisync_directory_operator')
        accounts.set_account_status(db, 'A-0001', 'disabled')
        accounts.set_account_status(db, 'A-0001', 'active')
    check('운영자 역할 이용 정지·해제', True)
    for role in ('wisync_app_runtime', 'wisync_directory_operator'):
        try:
            with db.transaction():
                db.execute(f'SET LOCAL ROLE {role}')
                db.execute("UPDATE wisync.user_accounts SET status='active' WHERE employee_id=%s", (ids['00456'],))
        except errors.CheckViolation:
            check(f'006: {role} 역할도 퇴사자 계정 재활성화 차단', True)
        else:
            raise AssertionError(f'006: {role} 역할이 퇴사자 계정을 재활성화함')
    try:
        with db.transaction():
            db.execute('SET LOCAL ROLE wisync_directory_operator')
            db.execute("UPDATE wisync.user_accounts SET role_code='server_admin'")
    except errors.InsufficientPrivilege:
        check('운영자 역할의 역할 변경 차단', True)
    else:
        raise AssertionError('운영자 역할의 역할 변경 차단')


def main():
    admin_url = os.environ.get('WISYNC_TEST_POSTGRES_URL')
    if not admin_url:
        print('WISYNC_TEST_POSTGRES_URL(시험 클러스터 관리자 접속)을 설정하세요.', file=sys.stderr)
        return 2
    suffix = secrets.token_hex(4)
    names = {'main': f'wisync_test_{suffix}', 'base': f'wisync_base_{suffix}'}
    with psycopg.connect(admin_url, autocommit=True) as admin:
        created_roles = []
        for role in TEST_ROLES:
            if not admin.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', (role,)).fetchone():
                admin.execute(f'CREATE ROLE {role} NOLOGIN')
                created_roles.append(role)
        for name in names.values():
            admin.execute(f'CREATE DATABASE {name}')
        try:
            def connect(name):
                return psycopg.connect(admin_url, dbname=names[name], row_factory=dict_row, autocommit=True)
            with connect('base') as base:
                apply_until(base, 3)
                with connect('main') as db:
                    ids, owner = test_migration(db, base)
                    test_accounts(db, ids)
                    test_contents(db, owner)
                    test_grants(db, ids)
        finally:
            for name in names.values():
                admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            for role in created_roles:
                admin.execute(f'DROP ROLE IF EXISTS {role}')
    print(f'모두 통과: {len(PASSED)}개')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
