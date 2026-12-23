"""첫 관리자 만들기, 회원가입, 이메일 인증, 로그인·로그아웃. 화면은 setup.js, signup.js, login.js."""
import os
import re
import secrets
import threading
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import mail
from store import find_member, has_admin, new_token, normalize_email, repo, set_state, token_hash

BASE_URL = (os.environ.get('WISYNC_BASE_URL') or f"http://localhost:{os.environ.get('WISYNC_PORT') or 8000}").rstrip('/')
PAGE = '/assets/pages/prototype/index.html'
COOKIE = 'wisync_session'
SESSION_SECONDS = 12 * 3600
VERIFY_SECONDS = 24 * 3600
MAIL_WAIT = 60          # 같은 주소로 인증 메일을 다시 보낼 수 있는 간격
MAX_FAILS, LOCK_SECONDS = 5, 600

SETUP_CODE = secrets.token_urlsafe(24)  # 관리자가 없을 때 서버 창에만 보여 주는 값. 서버를 켤 때마다 바뀐다

router = APIRouter()
hasher = PasswordHasher()
NO_USER_DIGEST = hasher.hash(secrets.token_urlsafe(16))  # 없는 이메일도 확인에 같은 시간이 걸리게
lock = threading.Lock()
fails = {}      # 이메일 → 최근에 틀린 때 목록
mailed = {}     # 이메일 → 마지막으로 인증 메일을 보낸 때


class Signup(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=180)
    name: str = Field(max_length=50)
    agree: bool = False
    news: bool = False


class Setup(BaseModel):
    code: str = Field(max_length=100)
    email: str = Field(max_length=254)
    password: str = Field(max_length=180)
    name: str = Field(max_length=50)


class Login(BaseModel):
    username: str = Field(max_length=254)
    password: str = Field(max_length=180)


class Token(BaseModel):
    token: str = Field(max_length=100)


class Resend(BaseModel):
    email: str = Field('', max_length=254)
    token: str = Field('', max_length=100)


def checked(form):
    """가입 칸을 확인하고 (이메일, 이름, 비밀번호 해시)를 돌려준다."""
    email, name = normalize_email(form.email), form.name.strip()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        raise HTTPException(400, '이메일 형식이 맞지 않아요.')
    if not name or not name.isprintable():
        raise HTTPException(400, '이름을 적어 주세요.')
    if len(form.password) < 12 or not re.search('[A-Za-z]', form.password) or not re.search(r'\d', form.password):
        raise HTTPException(400, '비밀번호는 영문과 숫자를 섞어 12자 이상이에요.')
    return email, name, hasher.hash(form.password)


def add_member(db, email, name, digest, role, state, news=False):
    db.execute('INSERT INTO users(username, digest, role, email, email_key) VALUES (?,?,?,?,?)',
               (email, digest, role, email, email))
    db.execute('INSERT INTO members(username, name, state, joined, news) VALUES (?,?,?,?,?)',
               (email, name, state, time.time(), int(news)))
    set_state(db, email, state)


def claim_mail(email):
    """같은 주소로 메일이 몰리지 않게 1분에 한 번만 보낸다."""
    now = time.time()
    with lock:
        for key in [key for key, at in mailed.items() if now - at > MAIL_WAIT]:
            del mailed[key]
        if email in mailed:
            raise HTTPException(429, '방금 인증 메일을 보냈어요. 1분 뒤에 다시 시도해 주세요.')
        mailed[email] = now


def send_verification(email, token):
    link = f'{BASE_URL}{PAGE}?verify={token}#/verify'
    sent = mail.send(email, '[WI-Sync] 이메일 인증',
                     f'아래 링크를 눌러 이메일 인증을 마쳐 주세요. 24시간 동안 쓸 수 있어요.\n{link}\n\n'
                     '가입한 적이 없다면 이 메일을 무시해 주세요.')
    if not sent:
        with lock:
            mailed.pop(email, None)
        raise HTTPException(502, '인증 메일을 보내지 못했어요. 잠시 뒤 다시 시도하거나 관리자에게 알려 주세요.')
    return {'email': email, 'mail_server': bool(mail.HOST)}


# ---- 첫 관리자 ----
@router.get('/setup')
def setup_needed():
    return {'needed': not has_admin()}


@router.post('/setup')
def setup(form: Setup):
    if not secrets.compare_digest(form.code.encode(), SETUP_CODE.encode()):
        raise HTTPException(403, '서버 창에 나온 "첫 관리자 만들기" 주소로 다시 열어 주세요.')
    email, name, digest = checked(form)
    with repo.connect(write=True) as db:
        if db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            raise HTTPException(409, '관리자가 이미 있어요. 로그인해 주세요.')
        if find_member(db, email):
            raise HTTPException(409, '이미 가입된 이메일이에요.')
        add_member(db, email, name, digest, 'admin', 'on')
    return {'email': email}


# ---- 회원가입과 이메일 인증 ----
@router.post('/signup')
def signup(form: Signup):
    if not form.agree:
        raise HTTPException(400, '필수 항목에 동의해 주세요.')
    email, name, digest = checked(form)
    with repo.connect(write=True) as db:
        old = find_member(db, email)
        # 인증 전이면 처음부터 다시 가입할 수 있다. 앞서 적은 비밀번호와 받은 링크는 못 쓰게 된다
        if old and old['state'] != 'verify':
            raise HTTPException(409, '이미 가입된 이메일이에요.')
        claim_mail(email)
        if old:
            db.execute('DELETE FROM users WHERE username=?', (old['username'],))
        add_member(db, email, name, digest, 'learner', 'verify', form.news)
        token = new_token(db, 'email_verifications', email, VERIFY_SECONDS)
    return send_verification(email, token)


@router.post('/signup/verify')
def verify(form: Token):
    with repo.connect(write=True) as db:
        row = db.execute('''SELECT v.username, v.expires, m.state FROM email_verifications v
                            JOIN members m ON m.username=v.username WHERE v.token=?''',
                         (token_hash(form.token),)).fetchone()
        # 이미 인증을 마친 링크를 다시 누르면 오류 대신 마쳤다고 알려 준다
        if row and row['state'] != 'verify':
            return {'ok': True}
        if not row or row['expires'] < time.time():
            raise HTTPException(410, '링크가 만료됐어요. 인증 메일을 다시 받아 주세요.')
        set_state(db, row['username'], 'wait')
    return {'ok': True}


@router.post('/signup/resend')
def resend(form: Resend):
    """이메일이나 만료된 링크의 토큰으로 다시 보낸다. 가입하지 않은 이메일이어도 같은 답을 준다."""
    email = normalize_email(form.email)
    if form.token:
        row = repo.one('SELECT username FROM email_verifications WHERE token=?', (token_hash(form.token),))
        email = row['username'] if row else email
    if not email:
        raise HTTPException(410, '이 링크로는 다시 보낼 수 없어요. 회원가입을 다시 해 주세요.')
    claim_mail(email)
    with repo.connect(write=True) as db:
        member = find_member(db, email)
        if not member or member['state'] != 'verify':
            return {'email': email, 'mail_server': bool(mail.HOST)}
        db.execute('DELETE FROM email_verifications WHERE username=?', (member['username'],))
        token = new_token(db, 'email_verifications', member['username'], VERIFY_SECONDS)
    return send_verification(member['email'], token)


# ---- 로그인 ----
def current_user(wisync_session: str = Cookie('')):
    user = repo.one('''SELECT u.username, u.role, m.name, m.state FROM sessions s
                       JOIN users u ON u.username=s.username JOIN members m ON m.username=u.username
                       WHERE s.token=? AND s.expires>?''', (token_hash(wisync_session), time.time()))
    if not user or user['state'] != 'on':
        raise HTTPException(401, '로그인이 필요해요.')
    return user


def admin_user(user=Depends(current_user)):
    if user['role'] != 'admin':
        raise HTTPException(403, '관리자만 할 수 있어요.')
    return user


def public(user):
    return {'username': user['username'], 'name': user['name'], 'role': user['role']}


def note_try(email):
    """시도를 먼저 세고 확인한다. 동시에 여러 번 보내도 5번을 넘기지 못한다."""
    now = time.time()
    with lock:
        for key in [key for key, times in fails.items() if now - times[-1] > LOCK_SECONDS]:
            del fails[key]
        times = fails.setdefault(email, [])
        if len(times) >= MAX_FAILS:
            raise HTTPException(429, '잠시 로그인할 수 없어요. 10분 뒤 다시 시도해 주세요.')
        times.append(now)


def right_password(digest, password):
    try:
        return hasher.verify(digest, password)
    except (VerificationError, InvalidHashError):
        return False


@router.post('/login')
def login(form: Login, response: Response):
    email = normalize_email(form.username)
    note_try(email)
    with repo.connect() as db:
        member = find_member(db, email)
    if not right_password(member['digest'] if member else NO_USER_DIGEST, form.password) or not member:
        raise HTTPException(401, '이메일 또는 비밀번호가 맞지 않아요.')
    with lock:
        fails.pop(email, None)
    with repo.connect(write=True) as db:
        # 비밀번호를 확인하는 사이에 정지됐을 수 있어 상태는 여기서 다시 읽는다
        member = find_member(db, email)
        if not member or member['state'] != 'on':
            text = {'verify': '이메일 인증을 먼저 마쳐 주세요.', 'wait': '관리자의 승인을 기다리는 중이에요.',
                    'no': '가입이 거절됐어요. 회사 관리자에게 문의해 주세요.',
                    'off': '이용이 정지된 계정이에요. 회사 관리자에게 문의해 주세요.'}
            state = member['state'] if member else 'no'
            return JSONResponse({'detail': text[state], 'code': state}, status_code=403)
        db.execute('UPDATE members SET last_login=? WHERE username=?', (time.time(), member['username']))
        token = new_token(db, 'sessions', member['username'], SESSION_SECONDS)
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite='lax',
                        secure=BASE_URL.startswith('https://'))
    return public(member)


@router.get('/session')
def session(user=Depends(current_user)):
    return public(user)


@router.post('/logout')
def logout(response: Response, wisync_session: str = Cookie('')):
    repo.execute('DELETE FROM sessions WHERE token=?', (token_hash(wisync_session),))
    response.delete_cookie(COOKIE)
    return {'ok': True}
