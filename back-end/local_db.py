"""이 PC에서만 쓰는 PostgreSQL을 서버와 함께 켜고 끈다.

DATABASE_URL이 있으면 회사의 PostgreSQL을 쓰므로 아무 일도 하지 않는다.
없으면 자료 폴더의 postgres 폴더에 있는 프로그램으로 postgres-data에 저장한다. 다른 PC에서는 접속할 수 없다.
"""
import os
import secrets
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql

DATA = Path(os.environ.get('WISYNC_DATA_DIR') or Path.home() / 'WI-Sync')
PROGRAM = DATA / 'postgres' / 'bin'
CLUSTER = DATA / 'postgres-data'
PASSWORD = DATA / 'postgres-password.txt'
LOG = DATA / 'postgres.log'  # 켜고 끈 기록
SERVER_LOG = DATA / 'postgres-server.log'  # 데이터베이스가 직접 쓰는 기록. 켜져 있는 동안 다른 프로그램은 쓸 수 없다
MISSING = f'''PostgreSQL이 없어요. 둘 중 하나를 해 주세요.
1. 회사의 PostgreSQL을 쓰려면 {DATA / '.env'}에 DATABASE_URL을 적어 주세요.
2. 이 PC에서만 쓰려면 PostgreSQL 16 이상(시험은 17과 19) 윈도우용 zip을 받아, 그 안의 pgsql 폴더를 {DATA / 'postgres'}로 옮겨 주세요.
   받는 곳: https://www.enterprisedb.com/download-postgresql-binaries'''


def run(name, *args):
    # 새로 켜진 데이터베이스가 출력 통로를 물고 있으면 끝나지 않으므로 결과는 파일로 받는다
    with open(LOG, 'a', encoding='utf-8') as log:
        return subprocess.run([PROGRAM / name, *map(str, args)], stdin=subprocess.DEVNULL, stdout=log, stderr=log).returncode


def make_cluster():
    making = DATA / 'postgres-making'  # 만들다 끊기면 다음에 처음부터 다시 만든다
    shutil.rmtree(making, ignore_errors=True)
    PASSWORD.write_text(secrets.token_urlsafe(24), encoding='utf-8')
    if run('initdb', '-D', making, '-U', 'postgres', '-A', 'scram-sha-256', f'--pwfile={PASSWORD}', '-E', 'UTF8', '--locale=C'):
        sys.exit(f'데이터베이스를 만들지 못했어요. 자세한 내용: {LOG}')
    making.rename(CLUSTER)


def free_port():
    for port in (55432, 0):
        with socket.socket() as one:
            try:
                one.bind(('127.0.0.1', port))
                return one.getsockname()[1]
            except OSError:
                pass


def url(user, port, name='wisync'):
    return f'host=127.0.0.1 port={port} dbname={name} user={user} password={PASSWORD.read_text(encoding="utf-8")}'


def make_database(port):
    """역할과 데이터베이스는 database/docs/manual 2.2절과 같게 만든다. 이미 있으면 그대로 둔다."""
    with psycopg.connect(url('postgres', port, 'postgres'), autocommit=True) as db:
        password = sql.Literal(PASSWORD.read_text(encoding='utf-8'))
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='wisync_app'").fetchone():
            with db.transaction():
                for line in ('CREATE ROLE wisync_owner LOGIN PASSWORD {}', 'CREATE ROLE wisync_app_runtime NOLOGIN',
                             'CREATE ROLE wisync_directory_operator NOLOGIN',
                             'CREATE ROLE wisync_app LOGIN PASSWORD {} IN ROLE wisync_app_runtime',
                             # 사원 명단을 다룰 때만 골라 쓰는 권한
                             'GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE'):
                    db.execute(sql.SQL(line).format(password) if '{}' in line else line)
        if not db.execute("SELECT 1 FROM pg_database WHERE datname='wisync'").fetchone():
            db.execute('CREATE DATABASE wisync OWNER wisync_owner')
        db.execute('REVOKE CONNECT ON DATABASE wisync FROM PUBLIC')
        db.execute('GRANT CONNECT ON DATABASE wisync TO wisync_app')


def only_one():
    """같은 자료 폴더로 서버를 두 번 켜지 않게 한다. 창을 닫거나 서버가 갑자기 꺼지면 잠금은 윈도우가 푼다."""
    global lock
    lock = open(DATA / 'server.lock', 'w')
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit('WI-Sync 서버가 이미 켜져 있어요. 켜져 있는 서버 창을 그대로 쓰거나, 그 창을 닫은 뒤 다시 켜 주세요.')


running = False  # 서버가 직접 켠 데이터베이스를 쓰는지


def start():
    """켰으면 True. 이때는 서버를 끌 때 stop을 부른다."""
    global running
    only_one()  # 켜져 있는 서버의 데이터베이스와 하던 작업을 건드리기 전에 본다
    if os.environ.get('DATABASE_URL'):
        return False
    if not any((PROGRAM / name).is_file() for name in ('initdb.exe', 'initdb')):
        sys.exit(MISSING)
    if not CLUSTER.exists():
        print('데이터베이스를 처음 만들고 있어요. 1분쯤 걸릴 수 있어요.', flush=True)
        make_cluster()
    if run('pg_ctl', 'status', '-D', CLUSTER):
        port = free_port()
        if run('pg_ctl', 'start', '-w', '-D', CLUSTER, '-l', SERVER_LOG, '-o', f'-p {port} -c listen_addresses=127.0.0.1'):
            sys.exit(f'데이터베이스를 켜지 못했어요. 자세한 내용: {SERVER_LOG}')
    else:  # 지난번에 창을 닫아 데이터베이스만 켜져 있던 경우. 넷째 줄이 포트 번호다
        port = int((CLUSTER / 'postmaster.pid').read_text(encoding='utf-8', errors='replace').splitlines()[3])
    make_database(port)
    os.environ['DATABASE_URL'] = url('wisync_app', port)
    os.environ['WISYNC_MIGRATION_DATABASE_URL'] = url('wisync_owner', port)
    running = True
    return True


def stop():
    run('pg_ctl', 'stop', '-m', 'fast', '-w', '-D', CLUSTER)
