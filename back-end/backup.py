"""자동 백업과 되살리기. 이 PC에서만 쓰는 데이터베이스(local_db)일 때만 한다.

서버가 켜져 있는 동안 하루에 한 번, 데이터베이스 전체와 파일 폴더를 같은 시점으로 백업한다. 꺼져 있어 거른 것은 다음에 켤 때 바로 한다.
회사의 PostgreSQL은 데이터베이스 담당이 database/docs/manual 11장대로 백업한다.
되살리기: 서버를 끄고 python back-end/start.py restore
"""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, suppress
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

import local_db

FILES = Path(os.environ.get('WISYNC_CONTENT_DIR') or local_db.DATA / 'files')  # store.FILES와 같다. 되살릴 때는 store를 부를 수 없다
FOLDER = Path(os.environ.get('WISYNC_BACKUP_DIR') or local_db.DATA / 'backups')
DAY, KEEP = 24 * 60 * 60, 14  # 하루에 한 번, 최근 14개만 남긴다
KEEP_BEFORE = 3  # 되살리기 전의 자료는 최근 3번 것만 남긴다
SPARE = 500 * 1024 * 1024  # 백업한 뒤에도 디스크에 남겨 둘 공간
NAME = re.compile(r'WI-Sync \d{4}-\d\d-\d\d \d{6}')
DUMP, INFO = 'wisync.dump', 'info.json'
BEFORE = re.compile(r'(?:wisync|files)_before_(\d{8}_\d{6})')
USED_FILES = '''SELECT source_path AS path FROM wisync.manuals UNION ALL SELECT file_path FROM wisync.content_videos
                UNION ALL SELECT file_path FROM wisync.content_games'''  # 데이터베이스가 쓰는 파일
problem = ''  # 마지막 백업이 실패한 까닭. 서버 상태 화면에 보인다


class BackupError(Exception):
    """화면에 그대로 보여 줘도 되는 문제."""


class MissingFiles(BackupError):
    """되살릴 데이터베이스가 쓰는 파일이 백업에 없다."""


def tool(name, address, *args, cwd):
    """PostgreSQL 프로그램을 부른다. 비밀번호는 명령에 적지 않고, 파일은 cwd 안의 이름으로만 적는다."""
    to = conninfo_to_dict(address)
    done = subprocess.run([local_db.PROGRAM / name, '-w', '-h', to['host'], '-p', str(to['port']), '-U', to['user'], '-d', to['dbname'], *args],
                          cwd=cwd, env={**os.environ, 'PGPASSWORD': to['password']}, stdin=subprocess.DEVNULL, capture_output=True)
    if done.returncode:
        raise RuntimeError(f'{name} 실패: {done.stderr.decode("utf-8", "replace").strip()}')


def counts(db):
    """표마다 든 줄 수. 되살린 뒤 백업할 때와 같은지 견준다."""
    tables = db.execute("""SELECT table_schema, table_name FROM information_schema.tables
                           WHERE table_schema IN ('wisync', 'wisync_server') AND table_type = 'BASE TABLE' ORDER BY 1, 2""").fetchall()
    return {f'{schema}.{table}': db.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(schema, table))).fetchone()[0]
            for schema, table in tables}


def absent(db, folder):
    """데이터베이스가 쓰는데 folder에 없는 파일."""
    return [path for path, in db.execute(USED_FILES) if not (folder / path).is_file()]


def backups():
    """끝까지 마친 백업. 새것부터. info의 missing이 0이 아니면 파일이 빠진 백업이다."""
    found = []
    for folder in FOLDER.iterdir() if FOLDER.is_dir() else ():
        if NAME.fullmatch(folder.name):
            try:
                found.append((folder, json.loads((folder / INFO).read_text(encoding='utf-8'))))
            except (OSError, ValueError):  # 손댄 폴더는 쓰지도 지우지도 않는다
                pass
    return sorted(found, key=lambda one: one[0].name, reverse=True)


# ---- 백업 ----
def same(one, other):
    try:
        a, b = one.stat(), other.stat()
    except OSError:
        return False
    return a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) < 3  # USB의 파일 시스템은 시각을 2초 단위로 적기도 한다


def content():
    """백업할 파일의 (경로, FILES 안의 이름). 만드는 중인 영상은 뺀다."""
    return [(path, path.relative_to(FILES)) for path in FILES.rglob('*') if path.is_file() and not path.name.startswith('making-')]


def copy_files(to, before):
    """지난 백업에 같은 파일이 있으면 자리를 더 쓰지 않게 이어 붙인다(하드 링크). 안 되는 디스크면 복사한다."""
    for path, name in content():
        copy, old = to / name, before and before / name
        if same(path, copy):
            continue
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.unlink(missing_ok=True)  # 덮어쓰면 이어 붙인 지난 백업까지 바뀐다
        if old and same(path, old):
            try:
                os.link(old, copy)
                continue
            except OSError:
                pass
        try:
            shutil.copy2(path, copy)
        except FileNotFoundError:  # 그사이 지운 영상. 꼭 있어야 하는 파일인지는 make가 따로 본다
            pass


def make():
    """백업 하나를 만들고 그 폴더를 돌려준다. 다 마치기 전에는 이름이 making-으로 시작한다."""
    address = os.environ['WISYNC_MIGRATION_DATABASE_URL']
    FOLDER.mkdir(parents=True, exist_ok=True)
    for left in FOLDER.glob('making-WI-Sync *'):
        shutil.rmtree(left)
    last = next((folder / 'files' for folder, _ in backups()), None)
    now = time.time()
    folder = FOLDER / time.strftime('WI-Sync %Y-%m-%d %H%M%S', time.localtime(now))
    making = FOLDER / f'making-{folder.name}'
    with psycopg.connect(address) as db:
        size = db.execute('SELECT pg_database_size(current_database())').fetchone()[0]
    size += sum(path.stat().st_size for path, name in content() if not (last and same(path, last / name)))
    if shutil.disk_usage(FOLDER).free < size + SPARE:
        raise BackupError('백업할 디스크에 남은 공간이 모자라요.')
    try:
        (making / 'files').mkdir(parents=True)
        copy_files(making / 'files', last)  # 데이터베이스를 뜨는 사이에 지워질 파일까지 담으려고 앞뒤로 한 번씩 한다
        with psycopg.connect(address) as db:
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            snapshot = db.execute('SELECT pg_export_snapshot()').fetchone()[0]  # 줄 수, 파일 이름, 백업이 모두 같은 시점이 된다
            rows = counts(db)
            wanted = [path for path, in db.execute(USED_FILES)]
            tool('pg_dump', address, '-Fc', f'--snapshot={snapshot}', '-f', DUMP, cwd=making)
        copy_files(making / 'files', last)
        missing = [path for path in wanted if not (making / 'files' / path).is_file()]
        if missing:
            logging.warning('백업: 데이터베이스에는 있는데 파일 폴더에 없는 파일이 있어요. %s', ', '.join(missing))
        (making / INFO).write_text(json.dumps({'created': now, 'rows': rows, 'missing': len(missing)}, ensure_ascii=False, indent=1), encoding='utf-8')
        making.rename(folder)
    except BaseException:
        shutil.rmtree(making, ignore_errors=True)
        raise
    done = backups()
    whole = next((old for old, info in done if not info['missing']), None)  # 파일이 빠진 백업이 이어져도 마지막 온전한 백업은 남긴다
    for old, _ in done[KEEP:]:
        if old != whole:
            shutil.rmtree(old, ignore_errors=True)
    return folder


def used():
    """관리자도 없는 새 데이터베이스는 백업하지 않는다. 빈 백업이 있으면 첫 자료의 백업이 하루 늦어진다."""
    with psycopg.connect(os.environ['WISYNC_MIGRATION_DATABASE_URL']) as db:
        return db.execute('SELECT EXISTS (SELECT 1 FROM wisync.user_accounts)').fetchone()[0]


def keep_making():
    global problem
    while True:
        try:
            last = next((info['created'] for _, info in backups()), 0)
            if time.time() - last >= DAY and used():
                make()
            problem = ''
        except Exception as err:
            logging.exception('자동 백업을 하지 못했어요. 한 시간 뒤에 다시 해요.')
            problem = str(err) if isinstance(err, BackupError) else f'백업 폴더({FOLDER})에 저장하지 못했어요. 폴더가 있는 디스크가 연결되어 있는지 확인해 주세요.'
            time.sleep(60 * 60)
        time.sleep(10 * 60)


def start():
    threading.Thread(target=keep_making, daemon=True).start()


def state():
    """서버 상태 화면에 보일 것."""
    done = backups()
    whole = next((info['created'] for _, info in done if not info['missing']), None)
    try:
        apart = os.stat(FOLDER).st_dev != os.stat(local_db.DATA).st_dev
    except OSError:
        apart = False
    return {'last': done[0][1]['created'] if done else None, 'whole': whole, 'count': len(done), 'missing': done[0][1]['missing'] if done else 0,
            'folder': str(FOLDER), 'apart': apart, 'problem': problem, 'keep': KEEP}


# ---- 되살리기 ----
@contextmanager
def making_database(admin, ready):
    """되살릴 wisync_restore를 만든다. 끝까지 못 하면 여기서 만든 데이터베이스와 파일 사본(ready)을 지운다. 지금 자료는 건드리지 않는다."""
    admin.execute('CREATE DATABASE wisync_restore OWNER wisync_owner')
    try:
        yield
    except BaseException:  # Ctrl+C로 그만둔 때도 지운다. 지우지 못하면 다음 되살리기가 지운다
        with suppress(psycopg.Error):
            admin.execute('DROP DATABASE IF EXISTS wisync_restore WITH (FORCE)')
        shutil.rmtree(ready, ignore_errors=True)
        raise


def restore(folder, info, without_files=False):
    """새 데이터베이스에 되살려 줄 수와 파일을 확인한 뒤 이름을 바꿔 넘긴다. 지금 것은 지우지 않고 이름만 바꿔 남긴다(database/docs/manual 11.2절).

    백업에 빠진 파일이 있으면 아무것도 바꾸지 않고 멈춘다. without_files는 사람이 알고도 되살리겠다고 한 때만 True다.
    """
    owner = conninfo_to_dict(os.environ['WISYNC_MIGRATION_DATABASE_URL'])
    new = psycopg.conninfo.make_conninfo(**{**owner, 'dbname': 'wisync_restore'})
    stamp = time.strftime('%Y%m%d_%H%M%S')
    ready, kept = FILES.with_name(f'{FILES.name}_restoring'), FILES.with_name(f'{FILES.name}_before_{stamp}')
    with psycopg.connect(local_db.url('postgres', owner['port'], 'postgres'), autocommit=True) as admin:
        admin.execute('DROP DATABASE IF EXISTS wisync_restore')  # 되살리다 멈춘 것
        shutil.rmtree(ready, ignore_errors=True)
        with making_database(admin, ready):
            admin.execute('REVOKE CONNECT ON DATABASE wisync_restore FROM PUBLIC')  # 이름을 바꿔도 권한은 따라간다
            admin.execute('GRANT CONNECT ON DATABASE wisync_restore TO wisync_app')
            tool('pg_restore', new, '--exit-on-error', '--single-transaction', DUMP, cwd=folder)
            with psycopg.connect(new) as db:
                if counts(db) != info['rows']:
                    raise BackupError('되살린 줄 수가 백업할 때와 달라요. 지금 자료는 그대로예요. 다른 날짜의 백업으로 해 보세요.')
                lost = absent(db, folder / 'files')
                if lost and not without_files:
                    raise MissingFiles('\n'.join([f'이 백업에는 PDF나 영상 {len(lost)}개가 빠져 있어서 멈췄어요. 지금 자료는 그대로예요.', *(f'- {path}' for path in lost[:10]),
                                                  *([f'- 그 밖에 {len(lost) - 10}개'] if len(lost) > 10 else [])]))
                db.execute('DELETE FROM wisync.account_sessions')  # 그 뒤에 로그아웃한 로그인이 되살아나지 않게 한다
            shutil.copytree(folder / 'files', ready)
            if FILES.exists():
                FILES.rename(kept)
            try:
                ready.rename(FILES)
                with admin.transaction():
                    admin.execute(sql.SQL('ALTER DATABASE wisync RENAME TO {}').format(sql.Identifier(f'wisync_before_{stamp}')))
                    admin.execute('ALTER DATABASE wisync_restore RENAME TO wisync')
            except BaseException:  # 데이터베이스와 파일이 서로 다른 때의 것이 되지 않게 되돌린다
                if FILES.exists():
                    FILES.rename(ready)
                if kept.exists():
                    kept.rename(FILES)
                raise
    return kept, f'wisync_before_{stamp}'


def clean_before():
    """되살리기 전의 자료는 최근 KEEP_BEFORE번 것만 남긴다. 서버가 이름을 붙인 것만 지운다. 지우지 못한 이름을 돌려준다."""
    left = []
    with psycopg.connect(local_db.url('postgres', conninfo_to_dict(os.environ['WISYNC_MIGRATION_DATABASE_URL'])['port'], 'postgres'), autocommit=True) as admin:
        databases = {found[1]: name for name, in admin.execute('SELECT datname FROM pg_database').fetchall()
                     if name.startswith('wisync_') and (found := BEFORE.fullmatch(name))}
        folders = {path.name[-15:]: path for path in FILES.parent.iterdir()
                   if path.is_dir() and path.name.startswith(f'{FILES.name}_before_') and BEFORE.fullmatch(f'files{path.name[len(FILES.name):]}')}
        for stamp in sorted({*databases, *folders}, reverse=True)[KEEP_BEFORE:]:
            try:
                if stamp in databases:
                    admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(databases[stamp])))
            except psycopg.Error:
                left.append(databases[stamp])
            try:
                if stamp in folders:
                    shutil.rmtree(folders[stamp])
            except OSError:
                left.append(str(folders[stamp]))
    return left


def main():
    if not local_db.start():
        sys.exit('회사의 데이터베이스를 쓰고 있어요. 되살리기는 데이터베이스 담당에게 요청해 주세요(database/docs/manual 11.2절).')
    try:
        found = backups()
        if not found:
            sys.exit(f'백업이 없어요. 찾은 곳: {FOLDER}')
        print(f'\n백업 폴더: {FOLDER}')
        for number, (folder, info) in enumerate(found, 1):
            print(f"{number}. {time.strftime('%Y-%m-%d %H:%M', time.localtime(info['created']))}"
                  f" · 직원 {info['rows']['wisync.employees']}명, 매뉴얼 {info['rows']['wisync.manuals']}개"
                  f"{' · 파일이 빠진 백업' if info['missing'] else ''}")
        print('\n고른 백업 뒤에 생긴 가입, 매뉴얼, 점수는 되살린 뒤에 보이지 않아요. 지금 자료는 지우지 않고 따로 남겨 둬요.')
        print(f'따로 남겨 둔 자료는 최근 {KEEP_BEFORE}번 것까지만 두고, 더 오래된 것은 되살린 뒤에 지워요.')
        chosen = input('되살릴 번호 (그만두려면 그냥 Enter): ').strip()
        if not chosen.isdecimal() or not 1 <= int(chosen) <= len(found):
            sys.exit('그만뒀어요. 바뀐 것은 없어요.')
        chosen = found[int(chosen) - 1]
        try:
            files, database = restore(*chosen)
        except MissingFiles as err:
            print(f'\n{err}\n다른 날짜의 백업으로 해 보세요. 온전한 백업이 없을 때만, 빠진 채로 되살릴 수 있어요. 그러면 그 PDF와 영상은 볼 수 없어요.')
            if input('빠진 채로 되살리려면 "빠진 채로"라고 적어 주세요 (그만두려면 그냥 Enter): ').strip() != '빠진 채로':
                sys.exit('그만뒀어요. 바뀐 것은 없어요.')
            files, database = restore(*chosen, without_files=True)
        print(f'\n되살렸어요. 이제 서버를 켜고 다시 로그인해 주세요.\n되살리기 전 자료는 데이터베이스 {database}'
              f'{f"와 폴더 {files}" if files.exists() else ""}에 남아 있어요.')
        try:
            left = clean_before()
        except (OSError, psycopg.Error) as err:
            left = [str(err)]
        if left:
            print('오래된 자료 가운데 지우지 못한 것이 있어요. 그대로 써도 돼요.', *left, sep='\n- ')
    except (BackupError, RuntimeError, OSError, psycopg.Error) as err:
        sys.exit(f'되살리지 못했어요. 지금 자료는 그대로예요.\n{err}')
    finally:
        local_db.stop()


if __name__ == '__main__':
    main()
