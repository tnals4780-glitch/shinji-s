from collections import Counter
import json
import logging
import re
import sqlite3
import time
from contextlib import contextmanager

from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations' / 'sqlite'


LATEST_VERSION = 12

# 012부터 PK·FK 칼럼은 manual_id·course_id 등이다. 화면·API가 받는 키는 이전 이름 그대로 둔다.
# SELECT * 대신 아래 목록을 써서 칼럼 순서와 응답 키를 이전과 같게 맞춘다.
MANUAL_COLUMNS = '''manual_id AS id, family, version, process, filename, source, sections, outline, assets, status,
    mode, revision, error, created, reviewed, revision_date, kept_from, downloaded, extended, warned,
    owner_username AS owner'''
COURSE_COLUMNS = '''{0}.course_id AS id, {0}.manual_id AS manual, {0}.revision, {0}.status, {0}.body, {0}.error,
    {0}.created, {0}.generated, {0}.published'''
RESULT_COLUMNS = '''{0}.result_id AS id, {0}.username, {0}.course_id AS course, {0}.kind, {0}.score, {0}.total,
    {0}.details, {0}.created'''
REQUEST_COLUMNS = '''{0}.publication_request_id AS id, {0}.manual_id AS manual, {0}.revision,
    {0}.requester_username AS requester, {0}.status, {0}.created, {0}.course_id AS course'''


def migration_files():
    files = sorted(MIGRATIONS.glob('*.sql'))
    numbers = []
    for path in files:
        match = re.fullmatch(r'([0-9]{3})_.+\.sql', path.name)
        if not match or not path.is_file():
            raise RuntimeError(f'잘못된 SQLite 이관 파일: {path.name}')
        numbers.append(int(match[1]))
    if numbers != list(range(1, LATEST_VERSION + 1)):
        raise RuntimeError(f'SQLite 이관 번호 누락 또는 중복: {numbers}')
    return files


def apply_sql(db, sql):
    # executescript의 암묵적 COMMIT을 피하고 트리거 본문도 한 문장으로 실행한다.
    statement = ''
    for char in sql:
        statement += char
        if char == ';' and sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ''
    if statement.strip():
        db.execute(statement)


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def invalidate_resets(db, username):
    db.execute('UPDATE password_resets SET used=? WHERE username=? AND used IS NULL',
               (time.time(), username))


def normalize_email(value):
    return value.strip().lower()


def email_owners(db, email):
    key = normalize_email(email)
    if not key:
        return []
    owners = db.execute('''SELECT username, email, enabled, digest FROM users
                           WHERE email_key=? LIMIT 2''', (key,)).fetchall()
    # 외부 도구가 직전에 추가하거나 변경한 주소는 재기동 전에도 검사한다.
    if len(owners) < 2:
        for row in db.execute('''SELECT username, email, enabled, digest FROM users
                                 WHERE email_key IS NULL AND email <> '' '''):
            if normalize_email(row['email']) == key:
                owners.append(row)
                if len(owners) == 2:
                    break
    return owners


def refresh_email_keys(db):
    indexed = db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='users_unique_email'").fetchone()
    if indexed and not db.execute("SELECT 1 FROM users WHERE email_key IS NULL AND email<>'' LIMIT 1").fetchone():
        return
    rows = [(normalize_email(email) or None, rowid, current) for rowid, email, current in
            db.execute('SELECT rowid, email, email_key FROM users')]
    counts = Counter(key for key, _, _ in rows if key)
    duplicates = {key for key, count in counts.items() if count > 1}
    if duplicates and indexed:
        db.execute('DROP INDEX users_unique_email')
    db.executemany('UPDATE users SET email_key=? WHERE rowid=?',
                   [(key, rowid) for key, rowid, current in rows if key != current])
    if duplicates:
        logging.warning('중복 이메일 %d개로 고유 인덱스 생성을 보류합니다. 중복 해소 후 재기동하세요.', len(duplicates))
        db.execute('''UPDATE password_resets SET used=? WHERE used IS NULL AND username IN (
            SELECT username FROM users WHERE email_key IN (
                SELECT email_key FROM users WHERE email_key IS NOT NULL
                GROUP BY email_key HAVING count(*) > 1))''', (time.time(),))
    else:
        db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS users_unique_email
                      ON users(email_key) WHERE email_key IS NOT NULL''')


class Repository:
    def __init__(self, path):
        self.path = path
        files = migration_files()
        with self.connect(write=True) as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if not 0 <= version <= LATEST_VERSION:
                raise RuntimeError(f'지원하지 않는 SQLite 버전: {version}')
            version = self._bridge_directory_numbering(db, version)
            for number, migration in enumerate(files, 1):
                # 초기 개발판 v9에는 조회 인덱스가 누락된 경우가 있다.
                if number > version or number == version == 9:
                    apply_sql(db, migration.read_text(encoding='utf-8'))
            refresh_email_keys(db)
            if version != LATEST_VERSION:
                db.execute(f'PRAGMA user_version = {LATEST_VERSION}')

    def recover_interrupted_jobs(self):
        """단일 교육 서버의 시작 단계에서만 호출한다."""
        with self.connect(write=True) as db:
            db.execute("UPDATE courses SET status='failed', error='서버가 재시작됐습니다. 다시 생성해 주세요.' WHERE status='generating'")
            db.execute('''UPDATE manuals SET status='unreadable', error='변환하던 중 서버가 재시작됐습니다. 다시 올려 주세요.'
                          WHERE status='converting' ''')

    @staticmethod
    def _bridge_directory_numbering(db, version):
        """사원 디렉터리 변경이 006·007이던 브랜치 DB를 지금 번호(006 검수 기록, 007·008 디렉터리)로 맞춘다.

        그 DB는 users.directory_account_id가 있지만 manuals.owner(006_review_log)가 없다.
        빠진 006을 적용하고 번호를 하나 올린다(6→7, 7→8). 나머지는 평소처럼 이어서 적용한다.
        """
        if version not in (6, 7):
            return version
        users = {row[1] for row in db.execute('PRAGMA table_info(users)')}
        manuals = {row[1] for row in db.execute('PRAGMA table_info(manuals)')}
        if 'directory_account_id' not in users or 'owner' in manuals:
            return version
        apply_sql(db, (MIGRATIONS / '006_review_log.sql').read_text(encoding='utf-8'))
        return version + 1

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        try:
            if write:
                db.execute('BEGIN IMMEDIATE')
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def decode(row, keys=()):
        if not row:
            return None
        value = dict(row)
        for key in keys:
            value[key] = json.loads(value[key])
        return value

    def one(self, sql, args=(), keys=()):
        with self.connect() as db:
            return self.decode(db.execute(sql, args).fetchone(), keys)

    def many(self, sql, args=(), keys=()):
        with self.connect() as db:
            return [self.decode(row, keys) for row in db.execute(sql, args)]

    def manual(self, key):
        return self.one(f'SELECT {MANUAL_COLUMNS} FROM manuals WHERE manual_id=?', (key,), ('sections', 'outline', 'assets'))

    def search_manuals(self, query, owner=None):
        # owner를 주면 그 관리자가 올린 지침서(와 올린 사람 기록이 없는 예전 자료)만 찾는다.
        # Label-only catalog for educators. Source files and extracted values stay private.
        documents = self.many('''
            SELECT m.manual_id AS id, m.process, m.version, m.outline, c.course_id AS course
            FROM manuals m LEFT JOIN courses c ON c.manual_id=m.manual_id AND c.status='published'
            WHERE m.status='approved' AND (? IS NULL OR m.owner_username IN (?, '')) AND NOT EXISTS (
                SELECT 1 FROM manuals next WHERE next.family=m.family
                    AND next.created>m.created AND next.status='approved'
            ) ORDER BY m.created DESC
        ''', (owner, owner), keys=('outline',))
        rows = []
        for document in documents:
            titles = [step['title'] for step in document.pop('outline')]
            if not query or any(query in value.casefold() for value in [document['process'], *titles]):
                rows.append({**document, 'titles': titles})
        return rows

    def course(self, key):
        return self.one(f'''SELECT {COURSE_COLUMNS.format('c')}, m.process, m.version, m.family, m.reviewed, m.mode,
                            m.owner_username AS owner
                            FROM courses c JOIN manuals m ON m.manual_id=c.manual_id WHERE c.course_id=?''',
                        (key,), ('body',))

    def execute(self, sql, args=()):
        with self.connect(write=True) as db:
            return db.execute(sql, args).rowcount
