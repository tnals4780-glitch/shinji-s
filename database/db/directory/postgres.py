"""사원 디렉터리용 PostgreSQL 연결과 전진 전용 마이그레이션.

교육 화면 저장소(database/db/training.py, SQLite)와 별개로 `wisync` 스키마만 사용합니다.
"""
import hashlib
import os
import re
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

MIGRATIONS = Path(__file__).resolve().parents[2] / 'migrations' / 'postgresql'
GRANTS = MIGRATIONS / 'grants'
LOCK_KEY = 824178381


class DirectoryError(ValueError):
    """원본 자료를 드러내지 않고 화면에 보여 줄 수 있는 운영 오류."""


def connect(variable='DATABASE_URL'):
    dsn = os.environ.get(variable)
    if not dsn:
        raise DirectoryError(f'{variable} 환경변수를 설정하세요.')
    return psycopg.connect(dsn, row_factory=dict_row)


def migrate(db):
    """적용한 파일은 SHA-256으로 고정합니다. 이미 적용한 파일을 고치면 중단합니다."""
    with db.transaction():
        db.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK_KEY,))
        db.execute('CREATE SCHEMA IF NOT EXISTS wisync')
        db.execute('''
            CREATE TABLE IF NOT EXISTS wisync.schema_migrations (
                name text PRIMARY KEY, sha256 text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        applied = {row['name']: row['sha256'] for row in db.execute(
            'SELECT name, sha256 FROM wisync.schema_migrations')}
        files = sorted(MIGRATIONS.glob('*.sql'))
        if not files:
            raise DirectoryError('PostgreSQL 마이그레이션 파일이 없습니다.')
        numbers = set()
        for path in files:
            match = re.fullmatch(r'([0-9]{3})_.+\.sql', path.name)
            if not match or not path.is_file():
                raise DirectoryError('PostgreSQL 마이그레이션 파일명을 확인하세요.')
            prefix = match[1]
            if int(prefix) in numbers:
                raise DirectoryError('PostgreSQL 마이그레이션 번호가 중복되었습니다.')
            numbers.add(int(prefix))
        known = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in files}
        if any(known.get(name) != checksum for name, checksum in applied.items()):
            raise DirectoryError('적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.')
        if applied and any(path.name < max(applied) and path.name not in applied for path in files):
            raise DirectoryError('마이그레이션 번호는 마지막 적용 번호보다 커야 합니다.')
        for path in files:
            if path.name not in applied:
                db.execute(path.read_text(encoding='utf-8'))
                db.execute('INSERT INTO wisync.schema_migrations(name, sha256) VALUES (%s, %s)',
                           (path.name, known[path.name]))
