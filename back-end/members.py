"""직원 관리: 목록, 가입 승인·거절, 이용 정지·해제, 처리 기록. 관리자만 쓴다. 화면은 admin.js."""
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import admin_user
from store import find_member, repo, set_state

router = APIRouter(prefix='/members')

# 할 일 → (기록에 남길 이름, 할 수 있는 지금 상태, 바뀔 상태)
ACTIONS = {
    'ok': ('가입 승인', ('wait', 'no'), 'on'),
    'no': ('가입 거절', ('wait',), 'no'),
    'stop': ('이용 정지', ('on',), 'off'),
    'open': ('정지 해제', ('off',), 'on'),
}


class Action(BaseModel):
    email: str = Field(max_length=254)
    action: Literal['ok', 'no', 'stop', 'open']
    reason: str = Field('', max_length=100)


@router.get('')
def members(admin=Depends(admin_user)):
    return {
        'members': repo.many('''SELECT m.name, u.email, u.role, m.state, m.joined, m.last_login AS last
                                FROM members m JOIN users u ON u.username=m.username ORDER BY m.joined DESC'''),
        'logs': repo.many('''SELECT created AS at, actor_name AS who, action AS what, target_name AS target, reason AS why
                             FROM member_log ORDER BY member_log_id DESC LIMIT 100'''),
    }


@router.post('/action')
def act(form: Action, admin=Depends(admin_user)):
    what, allowed, state = ACTIONS[form.action]
    reason = form.reason.strip()
    if form.action != 'ok' and not reason:
        raise HTTPException(400, '사유를 적어 주세요.')
    with repo.connect(write=True) as db:
        member = find_member(db, form.email)
        if not member or member['role'] == 'admin':
            raise HTTPException(404, '직원을 찾지 못했어요. 목록을 새로고침해 주세요.')
        if member['state'] not in allowed:
            raise HTTPException(409, '그사이 직원의 상태가 바뀌었어요. 목록을 다시 확인해 주세요.')
        set_state(db, member['username'], state)
        if state != 'on':  # 바로 로그아웃
            db.execute('DELETE FROM sessions WHERE username=?', (member['username'],))
        db.execute('''INSERT INTO member_log(created, actor_username, actor_name, action, target_username, target_name, reason)
                      VALUES (?,?,?,?,?,?,?)''',
                   (time.time(), admin['username'], admin['name'], what, member['username'], member['name'], reason or '-'))
    return {'done': f"{member['name']} · {what} 처리했어요."}
