"""WI-Sync 서버. API(/api)와 화면(/assets)을 한 주소에서 내보낸다. 켤 때는 start.py를 쓴다."""
import logging
import os
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import auth
import courses
import manuals
import members
import reviews
from store import has_admin

FRONTEND = Path(__file__).resolve().parents[1] / 'front-end'
HOST = os.environ.get('WISYNC_HOST') or '127.0.0.1'
PORT = int(os.environ.get('WISYNC_PORT') or 8000)


class HideDisconnects(logging.Filter):
    """영상을 보다가 창을 닫으면 윈도우의 asyncio가 남기는 연결 끊김 기록을 서버 창에 보이지 않게 한다."""

    def filter(self, record):
        return not (record.exc_info and isinstance(record.exc_info[1], ConnectionError))


logging.getLogger('asyncio').addFilter(HideDisconnects())
app = FastAPI(title='WI-Sync', docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware('http')
async def protect(request, call_next):
    # 다른 사이트가 로그인한 사람의 브라우저로 요청을 보내는 것을 막는다
    origin = request.headers.get('origin')
    if request.method not in ('GET', 'HEAD') and origin and urlsplit(origin).netloc != request.headers.get('host'):
        return JSONResponse({'detail': '허용하지 않은 주소에서 온 요청이에요.'}, status_code=403)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store' if request.url.path.startswith('/api') else 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'  # 인증 링크 주소가 밖으로 나가지 않게
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
    return response


app.include_router(auth.router, prefix='/api')
app.include_router(members.router, prefix='/api')
app.include_router(manuals.router, prefix='/api')
app.include_router(reviews.router, prefix='/api')
app.include_router(courses.router, prefix='/api')


@app.api_route('/api/{path:path}', methods=['GET', 'POST', 'PUT', 'DELETE'])
def not_yet(path: str):
    return JSONResponse({'detail': '아직 만들지 않은 기능이에요. 다음 단계에서 서버에 추가할 예정이에요.'}, status_code=501)


@app.get('/')
def home():
    return RedirectResponse(auth.PAGE + ('#/login' if has_admin() else '#/setup'))


app.mount('/assets', StaticFiles(directory=FRONTEND))


if __name__ == '__main__':
    address = f'http://localhost:{PORT}'
    if has_admin():
        opened = address
        print(f'\n접속 주소: {address}')
    else:
        opened = f'{address}{auth.PAGE}?setup={auth.SETUP_CODE}#/setup'
        print(f'\n아직 관리자가 없어요. 아래 "첫 관리자 만들기" 주소를 여세요. (다른 사람에게 보내지 마세요)\n{opened}')
    print('끄려면 이 창에서 Ctrl+C를 누르거나 창을 닫으세요.\n', flush=True)
    if os.environ.get('WISYNC_OPEN') != '0':
        threading.Timer(1.5, webbrowser.open, [opened]).start()
    manuals.start()
    uvicorn.run(app, host=HOST, port=PORT, access_log=False)
