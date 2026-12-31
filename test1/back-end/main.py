"""WI-Sync 서버. API(/api)와 화면(/assets)을 한 주소에서 내보낸다. 켤 때는 start.py를 쓴다."""
import logging
import os
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import local_db

OWN_DATABASE = local_db.start()  # 아래의 store가 데이터베이스에 접속하므로 먼저 켠다
try:
    import auth
    import backup
    import courses
    import manuals
    import members
    import questions
    import reviews
    import stands
    import status
except Exception as err:
    if OWN_DATABASE:
        local_db.stop()
    if type(err).__name__ != 'DirectoryError' and not isinstance(err, psycopg.Error):
        raise
    hint = ' 접속 주소와 권한을 확인해 주세요.' if isinstance(err, psycopg.Error) else ''
    raise SystemExit(f'데이터베이스를 준비하지 못했어요.{hint}\n{err}') from None

FRONTEND = Path(__file__).resolve().parents[1] / 'front-end'


class HideDisconnects(logging.Filter):
    """영상을 보다가 창을 닫으면 윈도우의 asyncio가 남기는 연결 끊김 기록을 서버 창에 보이지 않게 한다."""

    def filter(self, record):
        return not (record.exc_info and isinstance(record.exc_info[1], ConnectionError))


logging.getLogger('asyncio').addFilter(HideDisconnects())
app = FastAPI(title='WI-Sync', docs_url=None, redoc_url=None, openapi_url=None)


class BodyLimit:
    """받을 수 있는 크기를 정한다. 큰 것은 관리자의 PDF 올리기, 명단 올리기, 내용 확인 저장뿐이고 받기 전에 로그인을 확인한다."""
    SMALL, LARGE = 1024 * 1024, manuals.MAX_BYTES + 100_000

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request, path = Request(scope), scope['path']
        length = request.headers.get('content-length', '')
        length = int(length) if length.isdigit() else 0
        large = path in ('/api/manuals', '/api/manuals/info', '/api/members/import') or path.startswith('/api/manuals/') and path.endswith('/review')
        limit = self.SMALL
        if large and length > self.SMALL:
            try:
                auth.admin_user(await run_in_threadpool(auth.current_user, request.cookies.get(auth.COOKIE, '')))
            except HTTPException as err:
                return await JSONResponse({'detail': err.detail}, status_code=err.status_code)(scope, receive, send)
            limit = self.LARGE
        text = '50MB 이하 파일만 올릴 수 있어요.' if large else '보낸 내용이 너무 커요.'
        if length > limit:
            return await JSONResponse({'detail': text}, status_code=413)(scope, receive, send)
        got = 0

        async def counted():  # 크기를 알리지 않고 나눠 보내는 요청은 받으면서 센다
            nonlocal got
            message = await receive()
            got += len(message.get('body', b''))
            if got > limit:
                raise HTTPException(413, text)
            return message

        await self.app(scope, counted, send)


app.add_middleware(BodyLimit)


@app.middleware('http')
async def protect(request, call_next):
    # 다른 사이트가 로그인한 사람의 브라우저로 요청을 보내는 것을 막는다
    origin = request.headers.get('origin')
    if request.method not in ('GET', 'HEAD') and origin and urlsplit(origin).netloc != request.headers.get('host'):
        return JSONResponse({'detail': '허용하지 않은 주소에서 온 요청이에요.'}, status_code=403)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store' if request.url.path.startswith('/api') else 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'  # 첫 관리자 주소의 코드가 밖으로 나가지 않게
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
    return response


@app.exception_handler(psycopg.OperationalError)
def database_down(request, err):
    logging.error('데이터베이스에 연결하지 못했어요. %s', err)
    return JSONResponse({'detail': '데이터베이스에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.'}, status_code=503)


@app.exception_handler(RequestValidationError)
def bad_input(request, err):
    # 기본 답은 받은 글을 그대로 돌려주다가 깨진 글자에서 멈춘다. 어느 칸인지만 서버 창에 남긴다
    logging.warning('받을 수 없는 입력: %s %s', request.url.path, [(one['loc'], one['type']) for one in err.errors()][:5])
    return JSONResponse({'detail': '입력한 내용을 읽지 못했어요. 너무 길거나 쓸 수 없는 글자가 있는지 확인해 주세요.'}, status_code=400)


@app.exception_handler(psycopg.DataError)
def bad_text(request, err):
    return JSONResponse({'detail': '저장할 수 없는 글자가 들어 있어요. 입력한 내용을 확인해 주세요.'}, status_code=400)


app.include_router(auth.router, prefix='/api')
app.include_router(members.router, prefix='/api')
app.include_router(manuals.router, prefix='/api')
app.include_router(reviews.router, prefix='/api')
app.include_router(courses.router, prefix='/api')
app.include_router(stands.router, prefix='/api')
app.add_exception_handler(stands.Refused, stands.refused)
app.include_router(questions.router, prefix='/api')
app.include_router(status.router, prefix='/api')


@app.api_route('/api/{path:path}', methods=['GET', 'POST', 'PUT', 'DELETE'])
def not_yet(path: str):
    return JSONResponse({'detail': '아직 쓸 수 없는 기능이에요.'}, status_code=501)


@app.get('/')
def home():
    # 여기서 #/login을 붙이면 주소에 적힌 화면(/#/results)이 지워진다. 화면이 없으면 router.js가 로그인을 연다
    return RedirectResponse(auth.PAGE + ('' if auth.has_admin() else '#/setup'))


app.mount('/assets', StaticFiles(directory=FRONTEND))


class BrowserServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if not self.started:
            return
        address = f'http://localhost:{status.PORT}'
        print(f'접속 주소: {address}  |  종료: Ctrl+C', flush=True)
        opened = address
        if not auth.has_admin():
            if not os.environ.get(auth.store.OWNER_URL):
                print('관리자가 없어요. 서버 담당자에게 create-admin을 요청하세요.')
            else:
                opened = f'{address}{auth.PAGE}#/setup?setup={auth.SETUP_CODE}'
                print('첫 관리자 설정은 자동으로 열린 브라우저에서 하세요. 설정 주소를 공유하지 마세요.', flush=True)
        if os.environ.get('WISYNC_OPEN') != '0' or opened != address:
            threading.Thread(target=open_browser, args=(opened,), daemon=True).start()


def open_browser(url):
    try:
        if webbrowser.open(url):
            return
    except Exception:
        pass
    print('기본 브라우저를 지정하고 서버를 다시 시작하세요.', flush=True)


if __name__ == '__main__':
    try:
        manuals.start()
        if OWN_DATABASE:
            backup.start()
        BrowserServer(uvicorn.Config(app, host=status.HOST, port=status.PORT, access_log=False)).run()
    finally:
        if OWN_DATABASE:
            local_db.stop()
