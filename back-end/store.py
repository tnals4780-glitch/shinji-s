"""저장: PostgreSQL 연결과 파일 폴더.

계정, 사원, 매뉴얼, 교육 자료, 점수는 데이터베이스 담당의 wisync 표에 둔다(database/docs/manual).
그 구조에 아직 자리가 없는 값만 tables.sql의 wisync_server 표에 둔다.
PDF와 영상은 파일 폴더에 두고 표에는 그 안의 경로만 적는다.
"""
import hashlib
import logging
import os
import shutil
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT), str(ROOT / 'ai')]  # database.… 과 ai.… 를 찾기 위해
import backup  # noqa: E402
import check_db  # noqa: E402
import local_db  # noqa: E402
from database.db.directory.postgres import DirectoryError, connect, migrate  # noqa: E402

DATA = Path(os.environ.get('WISYNC_DATA_DIR') or Path.home() / 'WI-Sync')
FILES = Path(os.environ.get('WISYNC_CONTENT_DIR') or DATA / 'files')
for _folder in ('manuals', 'videos'):
    (FILES / _folder).mkdir(parents=True, exist_ok=True)
LEFTOVERS = DATA / 'files-to-delete.txt'
BUSY, FULL = 80, 95  # 저장 공간이 이만큼(%) 차면 서버 상태에 표시하고, 새 업로드를 막는다

OWNER_URL = check_db.OWNER_URL  # 표를 만들고 관리자를 넣을 때만 쓰는 접속. 운영 데이터베이스에서는 비워 둔다
GRANTS = ROOT / 'database' / 'migrations' / 'postgresql' / 'grants'
TABLES = Path(__file__).with_name('tables.sql')
TABLES_DONE = DATA / 'tables-applied.txt'  # 마지막으로 실행한 tables.sql의 해시


def refuse_unknown(done):
    """이 코드가 모르는 번호가 적용된 데이터베이스에서는 켜지 않는다. 예전 코드로 저장하면 새 칸의 값이 사라진다."""
    if unknown := sorted(done - check_db.files()):
        raise DirectoryError('\n'.join([
            '이 서버의 코드가 데이터베이스와 맞지 않아 켜지 않았어요. 바꾼 것은 없어요. 코드가 오래됐을 때 나와요. '
            'GitHub에서 최신 코드를 받은 뒤 다시 켜 주세요.', *(f'- 이 코드에 없는 번호: {name}' for name in unknown),
            '최신 코드인데도 나오면 이 글을 데이터베이스 담당에게 보내 주세요. (database/docs/manual 3.6절)']))


def save_first():
    """새 번호나 바뀐 tables.sql은 되돌리기 어려우므로 적용하기 전에 백업한다. 백업하지 못하면 적용하지 않는다."""
    try:
        if backup.used():
            print('데이터베이스를 새 판으로 바꾸기 전에 백업하고 있어요. 자료가 많으면 몇 분 걸려요.', flush=True)
            backup.make()
    except Exception as err:
        raise DirectoryError('데이터베이스를 새 판으로 바꾸기 전에 백업해야 하는데 백업하지 못했어요. 그래서 바꾸지 않고 멈췄어요. '
                             f'백업 폴더({backup.FOLDER})가 있는 디스크가 연결되어 있는지, 남은 공간이 있는지 확인하고 다시 켜 주세요.\n까닭: {err}') from err


def prepare():
    """표와 권한을 준비한다. 표를 만드는 접속 주소가 있을 때만 한다."""
    with connect(OWNER_URL) as db:
        done = check_db.applied(db) or set()  # 처음 설치하면 비어 있다
        if done and '004' not in {name[:3] for name in done}:
            # 004는 예전 계정을 지운다. 쓰던 데이터베이스는 사람이 백업하고 직접 적용해야 한다
            raise DirectoryError('쓰던 데이터베이스예요. database/docs/manual의 3장대로 백업하고 적용한 뒤 다시 켜 주세요.')
        refuse_unknown(done)
        if problems := check_db.old_values(db):
            raise DirectoryError('\n'.join(['예전 값이 새 규칙에 맞지 않아 옮기지 않았어요. 바꾼 것은 없어요. 아래 값을 고친 뒤 다시 켜 주세요. '
                                            '고치는 법: front-end/README.md의 "운영 데이터베이스에 반영하기"', *(f'- {one}' for one in problems[:20]),
                                            *([f'- 그 밖에 {len(problems) - 20}개'] if len(problems) > 20 else [])]))
        tables = TABLES.read_text(encoding='utf-8')
        mark = hashlib.sha256(tables.encode()).hexdigest()
        changed = not TABLES_DONE.is_file() or TABLES_DONE.read_text(encoding='utf-8') != mark
        if local_db.running and done and (check_db.files() - done or changed):  # 회사의 PostgreSQL은 데이터베이스 담당이 백업한다
            save_first()
        migrate(db)
        db.commit()
        db.autocommit = True
        for path in (GRANTS / 'exchange.sql', GRANTS / 'app.sql', GRANTS / 'directory_004.sql'):
            db.execute(path.read_text(encoding='utf-8'))
        db.execute(tables)
        if changed:
            TABLES_DONE.write_text(mark, encoding='utf-8')


if os.environ.get(OWNER_URL):
    prepare()
if not os.environ.get('DATABASE_URL'):
    raise DirectoryError('데이터베이스 접속 주소(DATABASE_URL)가 없어요.')
pool = ConnectionPool(os.environ['DATABASE_URL'], min_size=2, max_size=12, timeout=10, open=False,
                      check=ConnectionPool.check_connection, kwargs={'row_factory': dict_row})
pool.open(wait=True, timeout=15)
with pool.connection() as _db:
    _problems = check_db.not_ready(_db)
    _done = None if os.environ.get(OWNER_URL) else check_db.applied(_db)  # 소유자 주소가 있으면 prepare에서 견줬다
if _done is not None:
    try:
        refuse_unknown(_done)
    except DirectoryError:
        pool.close()
        raise
    _problems += check_db.not_applied(_done)
elif not os.environ.get(OWNER_URL):
    logging.warning('적용한 번호의 기록(wisync.schema_migrations)을 읽을 권한이 없어, 서버의 코드와 데이터베이스가 맞는지 확인하지 못했어요. 데이터베이스 담당에게 알려 주세요.')
if _problems:
    pool.close()
    raise DirectoryError('\n'.join(['데이터베이스에 서버가 쓸 표나 권한이 없어요. 서버 담당자가 front-end/README.md의 '
                                    '"운영 데이터베이스에 반영하기"대로 반영한 뒤 다시 켜 주세요.', *(f'- {one}' for one in _problems)]))


@contextmanager
def tx():
    """한 묶음으로 저장한다. 오류가 나면 모두 취소된다."""
    with pool.connection() as db:
        yield db


@contextmanager
def directory():
    """사원 명단을 다루는 묶음. 이 안에서만 명단 담당 권한을 쓴다."""
    with tx() as db:
        db.execute('SET LOCAL ROLE wisync_directory_operator')
        yield db


def one(sql, args=None):
    with tx() as db:
        return db.execute(sql, args).fetchone()


def many(sql, args=None):
    with tx() as db:
        return db.execute(sql, args).fetchall()


def execute(sql, args=None):
    with tx() as db:
        return db.execute(sql, args).rowcount


def clean(value):
    """데이터베이스에 넣을 수 없는 글자(빈 문자, 짝이 깨진 문자)를 뺀다."""
    if isinstance(value, str):
        return value.replace('\0', '').encode('utf-8', 'ignore').decode()
    if isinstance(value, dict):
        return {clean(key): clean(item) for key, item in value.items()}
    return [clean(item) for item in value] if isinstance(value, list) else value


def as_json(value):
    return Jsonb(clean(value))


# ---- 파일 ----
def disk():
    """PDF와 영상을 두는 디스크의 전체, 남은 공간(바이트)과 쓴 비율(%)."""
    space = shutil.disk_usage(FILES)
    return {'total': space.total, 'free': space.free, 'percent': round(100 * (1 - space.free / space.total), 1)}


def new_path(folder, ending):
    return f'{folder}/{uuid.uuid4().hex}{ending}'


def remove_file(path):
    """누가 보고 있는 파일은 윈도우가 못 지우게 한다. 적어 두었다가 서버를 다시 켤 때 지운다."""
    try:
        (FILES / path).unlink(missing_ok=True)
    except OSError:
        with open(LEFTOVERS, 'a', encoding='utf-8') as file:
            file.write(path + '\n')


def remove_leftovers():
    for left in (FILES / 'videos').glob('making-*'):
        remove_file(f'videos/{left.name}')
    if LEFTOVERS.is_file():
        paths = LEFTOVERS.read_text(encoding='utf-8').split()
        used = {row['path'] for row in many(backup.USED_FILES)}  # 백업을 되살리면 지우려던 파일을 다시 쓰기도 한다
        LEFTOVERS.unlink()
        for path in paths:
            if path not in used:
                remove_file(path)
