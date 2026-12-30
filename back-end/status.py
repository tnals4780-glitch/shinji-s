"""서버 상태(저장 공간, 데이터베이스, LLM 연결, 접속 주소)와 다른 PC에서 접속할 주소. 화면은 admin.js의 서버 상태."""
import os
import socket
import time

from fastapi import APIRouter, Depends

import llm
import local_db
import questions
import store
from auth import admin_user

HOST = os.environ.get('WISYNC_HOST') or '127.0.0.1'
PORT = int(os.environ.get('WISYNC_PORT') or 8000)
router = APIRouter()


def network_addresses():
    """같은 와이파이의 PC나 휴대폰에서 열 주소. 이 PC에서만 열리게 켰으면 빈 목록."""
    if HOST in ('127.0.0.1', 'localhost', '::1'):
        return []
    found = [HOST] if HOST not in ('0.0.0.0', '::') else []
    if not found:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as one:
            try:
                one.connect(('192.0.2.1', 9))  # 실제로 보내지는 않고, 밖으로 나갈 때 쓰는 이 PC의 주소만 알아낸다
                found = [one.getsockname()[0]]
            except OSError:  # 인터넷이 없는 공유기
                try:
                    found = [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
                except OSError:
                    pass
    return [f'http://{address}:{PORT}' for address in dict.fromkeys(found) if not address.startswith(('127.', '169.254.'))]


def files_size():
    size = 0
    for folder in ('manuals', 'videos'):
        with os.scandir(store.FILES / folder) as files:
            for file in files:
                try:
                    size += file.stat().st_size
                except OSError:  # 세는 사이에 지워진 파일
                    pass
    return size


@router.get('/status')
def status(admin=Depends(admin_user)):
    began = time.perf_counter()
    database = store.one("SELECT current_setting('server_version') AS version")
    database['milliseconds'] = round((time.perf_counter() - began) * 1000)
    database['size'] = store.one('SELECT pg_database_size(current_database()) AS size')['size']
    database['own'] = local_db.running
    waiting = store.one("""SELECT (SELECT count(*) FROM wisync.manuals m JOIN wisync_server.manual_work w ON w.manual_id = m.manual_id
                                   WHERE w.deleted_at IS NULL AND m.status IN ('waiting', 'converting')) AS manuals,
                                  (SELECT count(*) FROM wisync.generations WHERE status IN ('waiting', 'generating')) AS courses""")
    return {'checked': time.time(), 'disk': {**store.disk(), 'files': files_size(), 'busy': store.BUSY, 'full': store.FULL},
<<<<<<< HEAD
            'database': database, 'llm': {'connected': llm.is_on(), 'content': llm.can_generate, **waiting}, 'addresses': network_addresses()}
=======
            'database': database, 'llm': {'connected': bool(llm.module), 'problem': questions.ai_note() if llm.module else '',
                                         'content': llm.can_generate, **waiting}, 'addresses': network_addresses()}
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
