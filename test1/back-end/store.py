"""저장: PostgreSQL 연결과 파일 폴더.

계정, 사원, 매뉴얼, 교육 자료, 점수는 데이터베이스 담당의 wisync 표에 둔다(database/docs/manual).
그 구조에 아직 자리가 없는 값만 tables.sql의 wisync_server 표에 둔다.
PDF와 영상은 파일 폴더에 두고 표에는 그 안의 경로만 적는다.
"""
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
import check_db  # noqa: E402
from database.db.directory.postgres import DirectoryError, connect, migrate  # noqa: E402

DATA = Path(os.environ.get('WISYNC_DATA_DIR') or Path.home() / 'WI-Sync')
FILES = Path(os.environ.get('WISYNC_CONTENT_DIR') or DATA / 'files')
for _folder in ('manuals', 'videos'):
    (FILES / _folder).mkdir(parents=True, exist_ok=True)
LEFTOVERS = DATA / 'files-to-delete.txt'
BUSY, FULL = 80, 95  # 저장 공간이 이만큼(%) 차면 서버 상태에 표시하고, 새 업로드를 막는다

OWNER_URL = check_db.OWNER_URL  # 표를 만들고 관리자를 넣을 때만 쓰는 접속. 운영 데이터베이스에서는 비워 둔다
GRANTS = ROOT / 'database' / 'migrations' / 'postgresql' / 'grants'


def prepare():
    """표와 권한을 준비한다. 표를 만드는 접속 주소가 있을 때만 한다."""
    with connect(OWNER_URL) as db:
        if db.execute("SELECT to_regclass('wisync.schema_migrations') AS made").fetchone()['made']:
            names = {row['name'][:3] for row in db.execute('SELECT name FROM wisync.schema_migrations')}
            if names and '004' not in names:
                # 004는 예전 계정을 지운다. 쓰던 데이터베이스는 사람이 백업하고 직접 적용해야 한다
                raise DirectoryError('쓰던 데이터베이스예요. database/docs/manual의 3장대로 백업하고 적용한 뒤 다시 켜 주세요.')
        if problems := check_db.old_values(db):
            raise DirectoryError('\n'.join(['예전 값이 새 규칙에 맞지 않아 옮기지 않았어요. 바꾼 것은 없어요. 아래 값을 고친 뒤 다시 켜 주세요. '
                                            '고치는 법: front-end/README.md의 "운영 데이터베이스에 반영하기"', *(f'- {one}' for one in problems[:20]),
                                            *([f'- 그 밖에 {len(problems) - 20}개'] if len(problems) > 20 else [])]))
        migrate(db)
        db.commit()
        db.autocommit = True
        for path in (GRANTS / 'exchange.sql', GRANTS / 'app.sql', GRANTS / 'directory_004.sql',
                     Path(__file__).with_name('tables.sql')):
            db.execute(path.read_text(encoding='utf-8'))


if os.environ.get(OWNER_URL):
    prepare()
if not os.environ.get('DATABASE_URL'):
    raise DirectoryError('데이터베이스 접속 주소(DATABASE_URL)가 없어요.')
pool = ConnectionPool(os.environ['DATABASE_URL'], min_size=2, max_size=12, timeout=10, open=False,
                      check=ConnectionPool.check_connection, kwargs={'row_factory': dict_row})
pool.open(wait=True, timeout=15)
with pool.connection() as _db:
    _problems = check_db.not_ready(_db)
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
    """서버를 켤 때: 만들다 멈춘 영상(making-*.mp4)과 AI가 영상을 만들며 쓰던 임시 폴더(wisync-comic-*, wisync-video-*)를 치운다.
    이 서버만 영상을 만들고, 켤 때는 아직 아무것도 만들지 않으므로 남은 것은 모두 끊긴 것이다."""
    for left in (FILES / 'videos').glob('making-*'):
        remove_file(f'videos/{left.name}')
    for left in [*(FILES / 'videos').glob('wisync-comic-*'), *(FILES / 'videos').glob('wisync-video-*')]:
        if left.is_dir():
            shutil.rmtree(left, ignore_errors=True)
    if LEFTOVERS.is_file():
        paths = LEFTOVERS.read_text(encoding='utf-8').split()
        LEFTOVERS.unlink()
        for path in paths:
            remove_file(path)
