"""첫 관리자 만들기, 사원 번호로 가입, 로그인·로그아웃, 비밀번호 변경. 화면은 setup.js, signup.js, login.js, account.js.

직원은 회사가 등록한 사원 번호로, 관리자는 따로 만든 관리자 ID로 로그인한다.
가입하면 계정을 정지(disabled)로 만들고 wisync_server.signup_requests에 넣는다. 관리자가 직원 관리에서 승인해야 로그인할 수 있다(검토 20번).
"""
import hashlib
import os
import re
import secrets
import threading
import time
from typing import Annotated

import psycopg
from fastapi import APIRouter, Cookie, Depends, HTTPException, Path, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import store
from database.db.directory import accounts
from database.db.directory.postgres import DirectoryError, connect

BASE_URL = (os.environ.get('WISYNC_BASE_URL') or f"http://localhost:{os.environ.get('WISYNC_PORT') or 8000}").rstrip('/')
PAGE = '/assets/pages/prototype/index.html'
COOKIE = 'wisync_session'
SESSION_SECONDS = 12 * 3600
LOCK_SECONDS = 600
LOGIN_TRIES, PLACE_TRIES, SIGNUP_TRIES = 5, 30, 20  # 한 사람에게 틀린 횟수, 한 PC에서 모두 합해 틀린 횟수, 없는 번호로 가입한 횟수

SETUP_CODE = secrets.token_urlsafe(24)  # 관리자가 없을 때 첫 설정 창에만 전달하는 값. 서버를 켤 때마다 바뀐다
# 로그인 칸에는 사원 번호나 관리자 ID를 넣는다. 관리자는 사원이 아니어서 이름 대신 ID를 보여 준다
ACCOUNT = '''SELECT a.account_id AS id, coalesce(e.employee_number, a.admin_login_id) AS username,
                    coalesce(e.name, a.admin_login_id) AS name, a.password_hash AS digest, a.must_change_password AS must_change,
                    CASE a.role_code WHEN 'server_admin' THEN 'admin' ELSE 'learner' END AS role,
                    a.status = 'active' AND coalesce(e.employment_status, 'employed') = 'employed' AS usable,
                    EXISTS (SELECT 1 FROM wisync_server.signup_requests r WHERE r.account_id = a.account_id) AS waiting
             FROM wisync.user_accounts a LEFT JOIN wisync.employees e ON e.employee_id = a.employee_id'''

Key = Annotated[int, Path(ge=1, lt=2**63)]  # 주소에 들어가는 매뉴얼·교육 자료 번호
router = APIRouter()
NO_USER_DIGEST = accounts.HASHER.hash(secrets.token_urlsafe(16))  # 없는 번호도 확인에 같은 시간이 걸리게
lock = threading.Lock()
tries = {}      # (하는 일, 접속한 PC, 로그인 칸의 값) → 최근에 틀린 때 목록


class Signup(BaseModel):
    number: str = Field(max_length=64)
    password: str = Field(max_length=180)
    agree: bool = False


class Setup(BaseModel):
    code: str = Field(max_length=100)
    admin_id: str = Field(max_length=64)
    password: str = Field(max_length=180)


class Login(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=180)
    new_password: str | None = Field(None, max_length=180)


class Password(BaseModel):
    current: str = Field(max_length=180)
    new: str = Field(max_length=180)


# database의 안내 문구를 화면의 말투로 바꾼다. 없는 문구는 그대로 보여 준다
WORDING = {
    '비밀번호는 영문과 숫자를 섞어 12~128자로 입력하세요.': '비밀번호는 영문과 숫자를 섞어 12~128자로 정해 주세요.',
    '관리자 ID는 영문 소문자로 시작하는 3~64자(영문·숫자·._-)여야 합니다.':
        '관리자 ID는 영문 소문자로 시작하는 3~64자로 정해 주세요. 영문, 숫자, . _ - 를 쓸 수 있어요.',
    'CSV 열 개수가 헤더와 다릅니다.': '칸 수가 첫 줄과 달라요.',
    'employee_number 값이 비어 있거나 길이·문자 규칙에 맞지 않습니다.': '사원 번호가 비어 있거나 너무 길어요.',
    'name 값이 비어 있거나 길이·문자 규칙에 맞지 않습니다.': '이름이 비어 있거나 너무 길어요.',
    'department_code 값이 비어 있거나 길이·문자 규칙에 맞지 않습니다.': '부서가 비어 있거나 너무 길어요.',
    '같은 사번이 CSV에서 중복됩니다.': '파일에 같은 사원 번호가 두 번 있어요.',
    '활성 상태의 등록 부서를 찾을 수 없습니다.': '쓸 수 없는 부서예요. 부서 이름을 확인해 주세요.',
}
EASY_WORDS = ('password', 'passw0rd', 'p@ssw0rd', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm', 'qwerty', 'qwer', 'asdf', 'zxcv', 'admin', 'welcome',
              'letmein', 'iloveyou', 'wisync', 'wi-sync', 'company', 'login', 'test', 'user', '1q2w3e4r', '1q2w3e', '1q2w')


def worded(text):
    return WORDING.get(str(text), str(text))


def is_easy(password, login):
    """누구나 먼저 넣어 볼 비밀번호: 로그인 번호가 들어 있거나, 흔한 낱말과 이어진 글자(1234, abcd, 1111)를 빼면 남는 것이 거의 없거나 숫자뿐이다."""
    left = password.lower()
    if len(login) >= 3 and login.lower() in left:
        return True
    for word in EASY_WORDS:
        left = left.replace(word, ' ')
    kept, run = '', ''
    for letter in left + '\0':
        if run and ord(letter) - ord(run[-1]) in ((0, 1) if len(run) == 1 else (ord(run[-1]) - ord(run[-2]),)):
            run += letter
            continue
        kept += run if len(run) < 3 else ''
        run = letter
    kept = re.sub(r'[^a-z0-9가-힣]', '', kept)
    return len(kept) < 4 or kept.isdigit()


def hashed(password, login):
    try:
        digest = accounts.hash_password(password)
    except DirectoryError as err:
        raise HTTPException(400, worded(err)) from None
    if is_easy(password, login):
        raise HTTPException(400, '쉽게 알아맞힐 수 있는 비밀번호예요. 사원 번호, password, 1234처럼 흔한 글자를 빼고 정해 주세요.')
    return digest


# ---- 여러 번 틀리면 잠시 막기 ----
def note_try(kind, place, who, limit, text):
    """시도를 먼저 세고 확인한다. 동시에 여러 번 보내도 정한 횟수를 넘기지 못한다."""
    now = time.time()
    with lock:
        for key in list(tries):
            tries[key] = [at for at in tries[key] if now - at < LOCK_SECONDS]
            if not tries[key]:
                del tries[key]
        times = tries.setdefault((kind, place, who), [])
        if len(times) >= limit:
            raise HTTPException(429, text)
        times.append(now)


def forget_try(kind, place):
    """방금 센 한 번을 뺀다."""
    with lock:
        if tries.get((kind, place, '')):
            tries[(kind, place, '')].pop()


def note_login(username, place):
    """ID와 접속한 PC를 함께 센다. ID만 세면 누구나 일부러 틀려서 다른 사람(특히 관리자)을 못 들어오게 할 수 있다.

    번호를 바꿔 가며 같은 비밀번호를 넣어 보는 것도 막으려고 PC에서 틀린 횟수도 모두 합해 센다.
    """
    text = '이 기기에서 여러 번 틀려 잠시 로그인할 수 없어요. 10분 뒤 다시 시도해 주세요.'
    note_try('place', place, '', PLACE_TRIES, text)  # 먼저 본다. 막힌 PC가 번호를 바꿔 가며 목록을 늘리지 못한다
    try:
        note_try('login', place, username.lower(), LOGIN_TRIES, text)
    except HTTPException:  # 한 번호가 막힌 뒤의 시도까지 세면 같은 PC의 다른 사람도 막힌다
        forget_try('place', place)
        raise


def wrong_login(text, username, place):
    """틀렸다는 안내. 곧 막히면 몇 번 남았는지 함께 알린다(없는 번호도 똑같이 세므로 가입한 번호인지는 드러나지 않는다)."""
    with lock:
        left = min(LOGIN_TRIES - len(tries.get(('login', place, username.lower()), [])), PLACE_TRIES - len(tries.get(('place', place, ''), [])))
    if left <= 0:
        return f'{text} 여러 번 틀려서 10분 동안 이 기기에서 로그인할 수 없어요.'
    return f'{text} {left}번 더 틀리면 10분 동안 로그인할 수 없어요.' if left <= 3 else text


def forget_tries(username, place=None):
    """로그인하면 그 PC에서 센 것만, 관리자가 초기화하면(place 없이) 모든 PC에서 센 것을 지운다."""
    with lock:
        for key in [key for key in tries if key[0] == 'login' and key[2] == username.lower() and place in (None, key[1])]:
            del tries[key]
        if place and tries.get(('place', place, '')):  # 맞힌 것은 틀린 횟수에서 뺀다
            tries[('place', place, '')].pop()


# ---- 첫 관리자 ----
def has_admin():
    return store.one("SELECT 1 FROM wisync.user_accounts WHERE role_code='server_admin'") is not None


@router.get('/setup')
def setup_needed():
    return {'needed': not has_admin()}


@router.post('/setup')
def setup(form: Setup):
    if not secrets.compare_digest(form.code.encode(), SETUP_CODE.encode()):
        raise HTTPException(403, '서버를 다시 시작하고 자동으로 열린 첫 관리자 설정 창을 사용하세요.')
    if not os.environ.get(store.OWNER_URL):
        raise HTTPException(503, '이 서버에서는 관리자를 만들 수 없어요. 서버 담당자가 database의 create-admin 명령으로 만들어 주세요.')
    try:
        login = accounts.normalize_admin_login(form.admin_id)
        hashed(form.password, login)
        with connect(store.OWNER_URL) as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext('wisync first admin'))")
            if db.execute("SELECT 1 FROM wisync.user_accounts WHERE role_code='server_admin'").fetchone():
                raise HTTPException(409, '관리자가 이미 있어요. 로그인해 주세요.')
            accounts.create_admin(db, login, form.password)
            # 본인이 직접 정한 비밀번호라 처음 로그인할 때 바꾸지 않아도 된다
            db.execute('UPDATE wisync.user_accounts SET must_change_password=false WHERE admin_login_id=%s', (login,))
    except DirectoryError as err:
        raise HTTPException(400, worded(err)) from None
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, '사원 번호와 같은 관리자 ID는 쓸 수 없어요.') from None
    return {'username': login}


# ---- 가입 ----
@router.post('/signup')
def signup(form: Signup, request: Request):
    if not form.agree:
        raise HTTPException(400, '필수 항목에 동의해 주세요.')
    number, place = form.number.strip(), request.client.host
    # 번호를 마구 넣어 보는 것을 막는다. 등록된 번호를 넣은 것은 세지 않는다. 비밀번호 계산은 오래 걸리므로 그보다 먼저 센다
    note_try('signup', place, '', SIGNUP_TRIES, '잠시 가입할 수 없어요. 10분 뒤 다시 시도해 주세요.')
    try:
        digest = hashed(form.password, number)
    except HTTPException:  # 비밀번호 규칙에 안 맞은 것은 번호를 넣어 본 것이 아니다
        forget_try('signup', place)
        raise
    unknown = HTTPException(404, '등록되지 않은 사원 번호예요. 번호를 다시 확인해 주세요. 맞는 번호라면 회사 관리자에게 등록을 요청해 주세요.')
    with store.tx() as db:
        employee = db.execute('SELECT employee_id, name, employment_status FROM wisync.employees WHERE employee_number=%s',
                              (number,)).fetchone()
        if not employee:
            raise unknown
        forget_try('signup', place)
        try:
            account = db.execute('INSERT INTO wisync.user_accounts(employee_id, password_hash) VALUES (%s, %s) RETURNING account_id',
                                 (employee['employee_id'], digest)).fetchone()['account_id']
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, '이미 가입한 사원 번호예요. 비밀번호를 잊었거나 직접 가입한 적이 없다면 회사 관리자에게 알려 주세요.') from None
        except psycopg.errors.CheckViolation:  # 퇴사한 사원은 데이터베이스가 막는다
            raise HTTPException(403, '가입할 수 없는 사원 번호예요. 회사 관리자에게 문의해 주세요.') from None
        except psycopg.errors.ForeignKeyViolation:  # 그사이 관리자가 등록을 지웠다
            raise unknown from None
        # 그사이 관리자가 번호를 바꿨으면 가입하지 않는다. 계정을 넣은 뒤에는 끝날 때까지 아무도 번호를 바꿀 수 없다
        if not db.execute('SELECT 1 FROM wisync.employees WHERE employee_id=%s AND employee_number=%s',
                          (employee['employee_id'], number)).fetchone():
            raise unknown
        # 관리자가 승인할 때까지 쓰지 못하게 한다. 앱은 계정을 넣을 때 status를 정할 수 없어 넣은 뒤 바꾼다
        db.execute("UPDATE wisync.user_accounts SET status='disabled' WHERE account_id=%s", (account,))
        db.execute('INSERT INTO wisync_server.signup_requests(account_id, place) VALUES (%s, %s)', (account, place or ''))
    return {'username': number, 'name': employee['name'], 'waiting': True}


# ---- 로그인 ----
def token_digest(token):
    return hashlib.sha256(token.encode()).digest()


def current_user(wisync_session: str = Cookie('')):
    user = store.one(f'''{ACCOUNT} JOIN wisync.account_sessions s ON s.account_id = a.account_id
                         WHERE s.digest=%s AND s.expires_at > now()''', (token_digest(wisync_session),))
    if not user or not user['usable']:
        raise HTTPException(401, '로그인이 필요해요.')
    return user


def admin_user(user=Depends(current_user)):
    if user['role'] != 'admin':
        raise HTTPException(403, '관리자만 할 수 있어요.')
    return user


def public(user):
    return {'username': user['username'], 'name': user['name'], 'role': user['role']}


def find_account(username):
    return store.one(f'{ACCOUNT} WHERE e.employee_number=%s OR a.admin_login_id=lower(%s)', (username, username))


def new_session(db, account, response):
    """로그인 쿠키를 만든다. 표에는 쿠키 값의 해시만 저장한다."""
    token = secrets.token_urlsafe(32)
    db.execute('DELETE FROM wisync.account_sessions WHERE expires_at < now()')
    db.execute('INSERT INTO wisync.account_sessions(digest, account_id, expires_at) VALUES (%s, %s, now() + make_interval(secs => %s))',
               (token_digest(token), account, SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite='lax',
                        secure=BASE_URL.startswith('https://'))


def set_password(db, user, digest):
    """확인한 비밀번호가 그대로일 때만 바꾸고, 다른 기기의 로그인은 모두 끝낸다."""
    if not db.execute('''UPDATE wisync.user_accounts SET password_hash=%s, must_change_password=false
                         WHERE account_id=%s AND password_hash=%s''', (digest, user['id'], user['digest'])).rowcount:
        raise HTTPException(409, '방금 비밀번호가 바뀌었어요. 다시 로그인해 주세요.')
    db.execute('DELETE FROM wisync.account_sessions WHERE account_id=%s', (user['id'],))


@router.post('/login')
def login(form: Login, request: Request, response: Response):
    username, place = form.username.strip(), request.client.host
    note_login(username, place)
    user = find_account(username)
    if not accounts.password_matches(user['digest'] if user else NO_USER_DIGEST, form.password) or not user:
        raise HTTPException(401, wrong_login('사원 번호 또는 비밀번호가 맞지 않아요.', username, place))
    forget_tries(username, place)
    if user['waiting']:
        return JSONResponse({'detail': '가입 신청을 받았어요. 관리자 승인을 기다리고 있어요. 승인되면 로그인할 수 있어요.',
                             'code': 'waiting'}, status_code=403)
    if not user['usable']:
        return JSONResponse({'detail': '이용이 정지된 계정이에요. 회사 관리자에게 문의해 주세요.', 'code': 'off'}, status_code=403)
    digest = None
    if user['must_change']:
        if not form.new_password:
            return JSONResponse({'detail': '임시 비밀번호예요. 앞으로 쓸 새 비밀번호를 정해 주세요.', 'code': 'new_password'}, status_code=409)
        if form.new_password == form.password:
            raise HTTPException(400, '임시 비밀번호와 다른 비밀번호로 정해 주세요.')
        digest = hashed(form.new_password, user['username'])
    with store.tx() as db:
        if digest:
            set_password(db, user, digest)
        # 비밀번호를 확인하는 사이에 정지하거나 초기화했으면 로그인하지 않는다
        if not db.execute('''UPDATE wisync.user_accounts SET last_login_at=now()
                             WHERE account_id=%s AND status='active' AND password_hash=%s''',
                          (user['id'], digest or user['digest'])).rowcount:
            raise HTTPException(401, '방금 계정이 바뀌었어요. 다시 로그인해 주세요.')
        new_session(db, user['id'], response)
    return public(user)


@router.get('/session')
def session(user=Depends(current_user)):
    return public(user)


@router.post('/logout')
def logout(response: Response, wisync_session: str = Cookie('')):
    store.execute('DELETE FROM wisync.account_sessions WHERE digest=%s', (token_digest(wisync_session),))
    response.delete_cookie(COOKIE)
    return {'ok': True}


# ---- 내 정보 ----
@router.get('/me')
def me(user=Depends(current_user)):
    with store.directory() as db:
        more = db.execute('''SELECT coalesce(d.name, '') AS department, extract(epoch FROM a.created_at)::float8 AS joined,
                                    extract(epoch FROM a.last_login_at)::float8 AS last,
                                    (SELECT count(*) FROM wisync.account_sessions s
                                     WHERE s.account_id = a.account_id AND s.expires_at > now()) AS devices
                             FROM wisync.user_accounts a LEFT JOIN wisync.employees e ON e.employee_id = a.employee_id
                             LEFT JOIN wisync.departments d ON d.department_id = e.department_id
                             WHERE a.account_id=%s''', (user['id'],)).fetchone()
    return {**public(user), **more}


@router.post('/me/logout-others')
def logout_others(user=Depends(current_user), wisync_session: str = Cookie('')):
    """지금 이 브라우저만 남기고 다른 기기의 로그인을 모두 끝낸다."""
    return {'done': store.execute('DELETE FROM wisync.account_sessions WHERE account_id=%s AND digest<>%s',
                                  (user['id'], token_digest(wisync_session)))}


@router.post('/me/password')
def change_password(form: Password, request: Request, response: Response, user=Depends(current_user)):
    note_login(user['username'], request.client.host)
    if not accounts.password_matches(user['digest'], form.current):
        raise HTTPException(400, wrong_login('지금 비밀번호가 맞지 않아요.', user['username'], request.client.host))
    forget_tries(user['username'], request.client.host)
    if form.new == form.current:
        raise HTTPException(400, '지금과 다른 비밀번호로 정해 주세요.')
    digest = hashed(form.new, user['username'])
    with store.tx() as db:
        set_password(db, user, digest)
        new_session(db, user['id'], response)
    return {'ok': True}
