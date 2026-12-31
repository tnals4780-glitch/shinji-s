"""직원 관리: 사원 명단 등록, 이용 정지·해제, 비밀번호 초기화, 퇴사, 관리자 추가·넘기기, 처리 기록. 관리자만 쓴다. 화면은 admin.js.

명단 확인과 저장은 데이터베이스 담당의 roster.py를, 계정 처리는 accounts.py를 그대로 쓴다.
직원 상태: none 가입 전 → wait 가입 승인 대기 → on 이용 중 ↔ off 정지, left 퇴사
승인 대기는 계정이 정지(disabled)이고 wisync_server.signup_requests에 있는 것이다(검토 20번). 거절하면 계정을 지워 none으로 돌아간다.
"""
import csv
import hashlib
import io
import json
import os
import re
import secrets
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

import store
from auth import admin_user, forget_tries, worded
from database.db.directory import accounts, roster
from database.db.directory.postgres import DirectoryError, connect

router = APIRouter(prefix='/members')

# 할 일 → (끝난 뒤의 안내, 할 수 있는 지금 상태, 처리 기록의 종류)
ACTIONS = {
    'stop': ('{} 님의 이용을 정지했어요.', ('on',), 'disable'),
    'open': ('{} 님의 정지를 해제했어요.', ('off',), 'enable'),
    'reset': ('{} 님의 비밀번호를 초기화했어요.', ('on', 'off'), 'password_reset'),
    'leave': ('{} 님을 퇴사 처리했어요.', ('none', 'on', 'off'), 'disable'),
    'back': ('{} 님의 퇴사를 취소했어요.', ('left',), None),
    'remove': ('{} 님의 등록을 지웠어요.', ('none',), None),
    'approve': ('{} 님의 가입을 승인했어요. 이제 로그인할 수 있어요.', ('wait',), 'enable'),
    'reject': ('{} 님의 가입을 거절했어요. 같은 사원 번호로 다시 가입할 수 있어요.', ('wait',), None),
}
APPROVED = '가입 승인'
# 승인을 기다리는 직원: 사원 번호, 이름, 계정, 가입한 때
WAITING = '''SELECT e.employee_number AS number, e.name, a.account_id, extract(epoch FROM r.requested_at)::float8 AS requested
             FROM wisync_server.signup_requests r JOIN wisync.user_accounts a ON a.account_id = r.account_id
             JOIN wisync.employees e ON e.employee_id = a.employee_id'''
STATE = '''CASE WHEN e.employment_status = 'terminated' THEN 'left' WHEN a.account_id IS NULL THEN 'none'
                WHEN a.status = 'active' THEN 'on' ELSE 'off' END'''
COLUMNS = {'employee_number': ('사원번호', '사번', 'employee_number'), 'name': ('이름', '성명', 'name'),
           'department_code': ('부서', '부서명', 'department', 'department_code')}
MAX_PROBLEMS = 50
ADDED = '관리자 추가'
NUMBER = re.compile(r'[0-9A-Za-z가-힣][0-9A-Za-z가-힣._-]*')
BAD_NUMBER = '사원 번호는 한글, 영문, 숫자와 . _ - 만 쓸 수 있어요. 띄어쓰기는 빼 주세요.'


class Person(BaseModel):
    number: str = Field(max_length=64)
    name: str = Field(max_length=120)
    department: str = Field(max_length=64)


class Edit(Person):
    new_number: str = Field(max_length=64)


class NewAdmin(BaseModel):
    admin_id: str = Field(max_length=64)


class Action(BaseModel):
    number: str = Field(max_length=64)
    action: Literal['stop', 'open', 'reset', 'leave', 'back', 'hand', 'remove', 'approve', 'reject']
    reason: str = Field('', max_length=100)


def done_name(kind, why):
    """처리 기록에 보일 이름. 기록의 종류는 셋뿐이라 퇴사, 관리자 넘기기, 관리자 추가는 서버가 사유 앞에 붙인 글로 알아본다."""
    if kind == 'disable' and why.startswith('퇴사: '):
        return {'what': '퇴사 처리', 'why': why.removeprefix('퇴사: ')}
    if kind == 'disable' and why.startswith('관리자 넘김('):
        return {'what': '관리자 넘기기', 'why': why}
    if kind == 'enable' and why.startswith(APPROVED):
        return {'what': APPROVED, 'why': why.removeprefix(APPROVED).removeprefix(': ')}
    if kind == 'password_reset' and why == ADDED:
        return {'what': '관리자 추가', 'why': '새 관리자'}
    return {'what': {'disable': '이용 정지', 'enable': '정지 해제', 'password_reset': '비밀번호 초기화'}[kind], 'why': why}


@router.get('')
def members(admin=Depends(admin_user)):
    waiting = {row['number']: row['requested'] for row in store.many(WAITING)}  # 명단 담당 권한으로는 이 표를 읽지 않는다
    with store.directory() as db:
        people = db.execute(f'''
            SELECT e.name, e.employee_number AS number, d.name AS department, 'learner' AS role, {STATE} AS state,
                   extract(epoch FROM a.created_at)::float8 AS joined, extract(epoch FROM a.last_login_at)::float8 AS last,
                   coalesce(a.must_change_password, false) AS temporary
            FROM wisync.employees e JOIN wisync.departments d ON d.department_id = e.department_id
            LEFT JOIN wisync.user_accounts a ON a.employee_id = e.employee_id
            UNION ALL
            SELECT a.admin_login_id, a.admin_login_id, '', 'admin', CASE a.status WHEN 'active' THEN 'on' ELSE 'off' END,
                   extract(epoch FROM a.created_at)::float8, extract(epoch FROM a.last_login_at)::float8, a.must_change_password
            FROM wisync.user_accounts a WHERE a.employee_id IS NULL
            ORDER BY role, number''').fetchall()
        can_remove = db.execute("SELECT has_table_privilege('wisync.employees', 'DELETE') AS yes").fetchone()['yes']
    for person in people:
        if person['role'] == 'learner' and person['state'] == 'off' and person['number'] in waiting:
            person['state'], person['requested'] = 'wait', waiting[person['number']]
    logs = store.many('''SELECT extract(epoch FROM l.created_at)::float8 AS at, coalesce(w.admin_login_id, '') AS who, l.action AS what,
                                coalesce(e.name, t.admin_login_id) AS target, l.reason AS why
                         FROM wisync.account_admin_logs l
                         JOIN wisync.user_accounts w ON w.account_id = l.actor_account_id
                         JOIN wisync.user_accounts t ON t.account_id = l.target_account_id
                         LEFT JOIN wisync.employees e ON e.employee_id = t.employee_id
                         ORDER BY l.admin_log_id DESC LIMIT 100''')
    return {'members': people, 'waiting': sum(person['state'] == 'wait' for person in people), 'can_remove': can_remove, 'logs': [{**row, **done_name(row['what'], row['why'])} for row in logs]}


# ---- 사원 명단 등록 ----
def read_people(raw):
    """엑셀에서 저장한 CSV를 읽어 (줄 번호, 값) 목록으로 만든다. 첫 줄은 사원 번호, 이름, 부서."""
    if len(raw) > roster.MAX_BYTES:
        raise HTTPException(413, '5MB 이하 파일만 올릴 수 있어요.')
    for encoding in ('utf-8-sig', 'cp949'):  # 윈도우 엑셀의 "CSV (쉼표로 분리)"는 cp949로 저장한다
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise HTTPException(400, 'CSV 파일이 아니에요. 엑셀에서 "CSV UTF-8"로 저장해 올려 주세요.')
    try:
        reader = csv.reader(io.StringIO(text, newline=''), strict=True)
        header = [''.join(name.split()).lower() for name in next(reader, [])]
        places = {key: next((header.index(name) for name in names if name in header), None) for key, names in COLUMNS.items()}
        if None in places.values():
            raise HTTPException(400, '첫 줄에 사원 번호, 이름, 부서 칸이 모두 있어야 해요.')
        entries = []
        for row in reader:
            if any(cell.strip() for cell in row):
                entries.append((reader.line_num, {key: row[place].strip() for key, place in places.items()}
                                if len(row) == len(header) else {}))
    except csv.Error:
        raise HTTPException(400, 'CSV 파일을 읽지 못했어요. 엑셀에서 "CSV UTF-8"로 다시 저장해 주세요.') from None
    if not entries:
        raise HTTPException(400, '등록할 직원이 없어요. 둘째 줄부터 직원을 적어 주세요.')
    if len(entries) > roster.MAX_ROWS:
        raise HTTPException(400, f'한 번에 {roster.MAX_ROWS:,}명까지 등록할 수 있어요.')
    return entries


def use_departments(db, entries):
    """부서 이름을 부서 코드로 바꾼다. 처음 보는 부서는 이름을 코드로 써서 만들고, 만든 이름을 돌려준다."""
    codes, new = {}, []
    for row in db.execute('SELECT code, name FROM wisync.departments ORDER BY department_id DESC'):
        codes[row['name']] = row['code']
    codes.update({row['code']: row['code'] for row in db.execute('SELECT code FROM wisync.departments')})
    for _, data in entries:
        name = data.get('department_code', '')
        if name and name not in codes and len(name) <= 64 and name.isprintable():
            db.execute('INSERT INTO wisync.departments(code, name) VALUES (%s, %s)', (name, name))
            codes[name] = name
            new.append(name)
        if data:
            data['department_code'] = codes.get(name, name)
    return new


def register(raw, entries, approval=None, ask=True):
    """ask면 먼저 확인할 내용만 돌려주고, 받은 approval을 다시 보내면 저장한다. ask가 아니면(한 명 등록) 새 번호만 받는다."""
    with store.directory() as db:
        db.execute('LOCK TABLE wisync.departments, wisync.employees IN SHARE ROW EXCLUSIVE MODE')
        # 이미 있는 번호를 실수로 덮어쓰지 않게 한다. 동시에 등록해도 알 수 있게 잠근 뒤에 본다
        if not ask and db.execute('SELECT 1 FROM wisync.employees WHERE employee_number = ANY(%s)',
                                  ([data['employee_number'] for _, data in entries],)).fetchone():
            raise HTTPException(409, '이미 등록된 사원 번호예요.')
        departments = use_departments(db, entries)
        changes, issues = roster.make_plan(db, entries, None, None)
        count = {kind: sum(one['action'] == kind for one in changes) for kind in ('insert', 'update', 'unchanged')}
        problems = [{'line': one['line'], 'reason': worded(one['reason'])} for one in issues]
        # 이미 등록한 번호는 예전 것이라도 고칠 수 있게 두고, 새 번호만 모양을 본다
        problems += [{'line': one['line'], 'reason': BAD_NUMBER} for one in changes
                     if one['action'] == 'insert' and not NUMBER.fullmatch(one['values'][0])]
        problems.sort(key=lambda one: one['line'])
        teams = {row['department_id']: row['name'] for row in db.execute('SELECT department_id, name FROM wisync.departments')}
        # 이미 등록한 사람의 이름이나 부서가 바뀌면 누가 어떻게 바뀌는지 모두 알린다. 번호를 잘못 적으면 다른 사람이 될 수 있다
        updates = [{'number': one['values'][0], 'name': [one['prior'][1], one['values'][1]],
                    'department': [teams.get(one['prior'][2], ''), teams.get(one['values'][2], '')]}
                   for one in changes if one['action'] == 'update']
        file_hash = hashlib.sha256(raw).hexdigest()
        token = hashlib.sha256(json.dumps([file_hash, departments, problems, updates, [
            (one['line'], one['action'], one['fields']) for one in changes]]).encode()).hexdigest()
        if ask and approval is None or problems:
            db.rollback()  # 확인만 하고 아무것도 저장하지 않는다
            lengths = {len(data['employee_number']) for _, data in entries if data}
            return {'saved': False, 'approval': '' if problems else token, 'count': count, 'departments': departments,
                    'problems': problems[:MAX_PROBLEMS], 'problem_count': len(problems), 'mixed_lengths': len(lengths) > 1, 'updates': updates,
                    'examples': [{'number': one['values'][0], 'name': one['values'][1]} for one in changes[:3]]}
        if ask and approval != token:
            raise HTTPException(409, '그사이 명단이 바뀌었어요. 파일을 다시 골라 확인해 주세요.')
        try:
            roster.apply_plan(db, changes, [], file_hash, {})
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, '관리자 ID와 같은 사원 번호가 있어요. 번호를 확인해 주세요.') from None
    return {'saved': True, 'count': count}


@router.post('/import')
def import_people(file: UploadFile = File(), approval: str | None = Form(None), admin=Depends(admin_user)):
    raw = file.file.read(roster.MAX_BYTES + 1)
    result = register(raw, read_people(raw), approval)
    if result['saved']:
        count = result['count']
        result['done'] = f"직원 {count['insert']}명을 새로 등록하고 {count['update']}명의 정보를 바꿨어요."
    return result


@router.post('/add')
def add_person(form: Person, admin=Depends(admin_user)):
    data = {'employee_number': form.number.strip(), 'name': form.name.strip(), 'department_code': form.department.strip()}
    if not all(data.values()):
        raise HTTPException(400, '사원 번호, 이름, 부서를 모두 적어 주세요.')
    result = register(json.dumps(data).encode(), [(1, data)], ask=False)
    if not result['saved']:
        raise HTTPException(400, result['problems'][0]['reason'])
    return {'done': f"{data['name']} 직원을 등록했어요. 이제 사원 번호로 가입할 수 있어요."}


@router.post('/edit')
def edit_person(form: Edit, admin=Depends(admin_user)):
    """이름과 부서를 고친다. 사원 번호는 로그인에 쓰므로 가입하기 전에만 바꿀 수 있다."""
    number, new, name, team = form.number.strip(), form.new_number.strip(), form.name.strip(), form.department.strip()
    if not (new and name and team):
        raise HTTPException(400, '사원 번호, 이름, 부서를 모두 적어 주세요.')
    if new != number and not NUMBER.fullmatch(new):
        raise HTTPException(400, BAD_NUMBER)
    if not name.isprintable() or not team.isprintable():
        raise HTTPException(400, '이름과 부서에 쓸 수 없는 글자가 있어요.')
    with store.directory() as db:
        db.execute('LOCK TABLE wisync.departments, wisync.employees IN SHARE ROW EXCLUSIVE MODE')
        # 가입하는 중이면 끝날 때까지 기다린 뒤에 상태를 본다
        db.execute('SELECT 1 FROM wisync.employees WHERE employee_number=%s FOR UPDATE', (number,))
        now = db.execute(f'''SELECT e.employee_id, {STATE} AS state FROM wisync.employees e
                             LEFT JOIN wisync.user_accounts a ON a.employee_id = e.employee_id
                             WHERE e.employee_number=%s''', (number,)).fetchone()
        if not now:
            raise HTTPException(404, '직원을 찾지 못했어요. 목록을 새로고침해 주세요.')
        if new != number and now['state'] != 'none':
            raise HTTPException(409, '이미 가입한 직원은 사원 번호를 바꿀 수 없어요. 이름과 부서만 고칠 수 있어요.')
        data = {'department_code': team}
        use_departments(db, [(1, data)])
        try:
            changed = db.execute('''UPDATE wisync.employees e SET employee_number=%s, name=%s, department_id=d.department_id, updated_at=now()
                                    FROM wisync.departments d WHERE e.employee_id=%s AND d.code=%s AND d.active''',
                                 (new, name, now['employee_id'], data['department_code'])).rowcount
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, '이미 쓰고 있는 번호예요. 다른 직원이나 관리자 ID와 같지 않은지 확인해 주세요.') from None
        if not changed:
            raise HTTPException(400, '쓸 수 없는 부서예요. 부서 이름을 확인해 주세요.')
    return {'done': f'{name} 님의 정보를 고쳤어요.'}


def remove_person(number):
    """잘못 등록한 사람을 지운다. 가입한 적이 없어 남길 기록이 없을 때만 된다."""
    with store.directory() as db:
        try:
            gone = db.execute('''DELETE FROM wisync.employees e WHERE employee_number=%s AND employment_status='employed'
                                 AND NOT EXISTS (SELECT 1 FROM wisync.user_accounts a WHERE a.employee_id = e.employee_id)
                                 RETURNING name''', (number,)).fetchone()
        except psycopg.errors.InsufficientPrivilege:  # 데이터베이스에 새 권한 파일(directory_004.sql)을 아직 실행하지 않았다
            raise HTTPException(503, '이 서버에서는 화면에서 지울 수 없어요. 그만둔 직원이면 "퇴사 처리"를, 번호나 이름이 틀렸다면 "고치기"를 눌러 주세요.') from None
        except (psycopg.errors.ForeignKeyViolation, psycopg.errors.RestrictViolation) as err:
            if err.diag.table_name != 'user_accounts':
                raise HTTPException(409, '회사 인사 시스템의 사원 파일로 들어온 직원이라 지울 수 없어요. 그만둔 직원이면 "퇴사 처리"를 눌러 주세요.') from None
            gone = None  # 그사이 가입했다
        if not gone:
            raise HTTPException(409, '그사이 직원의 상태가 바뀌었어요. 목록을 다시 확인해 주세요.')
    return {'done': ACTIONS['remove'][0].format(gone['name']), 'password': ''}


# ---- 직원 한 명 처리 ----
def temporary_password():
    """읽고 옮겨 적기 쉬운 임시 비밀번호. 헷갈리는 글자(i, l, o, 0, 1)는 뺀다."""
    letters, digits = 'abcdefghjkmnpqrstuvwxyz', '23456789'
    return '-'.join(''.join(secrets.choice(kind) for _ in range(4)) for kind in (letters, digits, letters))


@router.post('/action')
def act(form: Action, admin=Depends(admin_user)):
    number, reason = form.number.strip(), form.reason.strip()
    if form.action == 'remove':
        return remove_person(number)
    if form.action in ('approve', 'reject'):
        return answer_signup(form.action, number, reason, admin)
    if not reason:
        raise HTTPException(400, '사유를 적어 주세요.')
    if form.action == 'hand' or store.one('SELECT 1 FROM wisync.user_accounts WHERE admin_login_id=%s', (number,)):
        return act_on_admin(form.action, number, reason, admin)
    if store.one(f'{WAITING} WHERE e.employee_number=%s', (number,)):
        raise HTTPException(409, '가입 승인을 기다리는 직원이에요. 먼저 가입을 승인하거나 거절해 주세요.')
    done, allowed, logged = ACTIONS[form.action]
    password = temporary_password() if form.action == 'reset' else ''
    with store.directory() as db:
        employee = db.execute('SELECT employee_id, name FROM wisync.employees WHERE employee_number=%s FOR UPDATE',
                              (number,)).fetchone()
        if not employee:
            raise HTTPException(404, '직원을 찾지 못했어요. 목록을 새로고침해 주세요.')
        now = db.execute(f'''SELECT {STATE} AS state, a.account_id FROM wisync.employees e
                             LEFT JOIN wisync.user_accounts a ON a.employee_id = e.employee_id
                             WHERE e.employee_id=%s''', (employee['employee_id'],)).fetchone()
        if now['state'] not in allowed:
            raise HTTPException(409, '그사이 직원의 상태가 바뀌었어요. 목록을 다시 확인해 주세요.')
        if form.action in ('stop', 'open'):
            accounts.set_account_status(db, number, 'disabled' if form.action == 'stop' else 'active')
        elif form.action == 'reset':
            accounts.reset_password(db, number, password)
        elif form.action == 'leave':
            accounts.terminate_employee(db, number)
        else:  # 잘못 누른 퇴사를 되돌린다. 계정은 정지된 채로 두고 관리자가 따로 푼다
            db.execute("UPDATE wisync.employees SET employment_status='employed', updated_at=now() WHERE employee_id=%s",
                       (employee['employee_id'],))
        if logged and now['account_id']:
            db.execute('SET LOCAL ROLE NONE')  # 처리 기록은 서버의 권한으로 남긴다
            db.execute('INSERT INTO wisync.account_admin_logs(target_account_id, actor_account_id, action, reason) VALUES (%s, %s, %s, %s)',
                       (now['account_id'], admin['id'], logged, f'퇴사: {reason}'[:100] if form.action == 'leave' else reason))
    if password:
        forget_tries(number)
    return {'done': done.format(employee['name']), 'password': password}


def answer_signup(action, number, reason, admin):
    """가입 승인: 계정을 쓰게 하고 기록을 남긴다. 가입 거절: 계정을 지운다(사원 등록은 남아 다시 가입할 수 있다).
    요청 줄을 먼저 지우거나 함께 지워서, 두 관리자가 동시에 눌러도 한 번만 처리된다."""
    done, _, logged = ACTIONS[action]
    changed = HTTPException(409, '그사이 직원의 상태가 바뀌었어요. 목록을 다시 확인해 주세요.')
    with store.tx() as db:
        target = db.execute(f'{WAITING} WHERE e.employee_number=%s', (number,)).fetchone()
        if not target:
            raise changed
        if action == 'reject':
            if not db.execute('SELECT wisync_server.reject_signup(%s) AS gone', (target['account_id'],)).fetchone()['gone']:
                raise changed
        else:
            if not db.execute('DELETE FROM wisync_server.signup_requests WHERE account_id=%s', (target['account_id'],)).rowcount:
                raise changed
            try:
                db.execute("UPDATE wisync.user_accounts SET status='active' WHERE account_id=%s", (target['account_id'],))
            except psycopg.errors.CheckViolation:  # 그사이 퇴사 처리됐다(006 트리거)
                raise HTTPException(409, '퇴사한 직원이라 가입을 승인할 수 없어요. 목록을 다시 확인해 주세요.') from None
            db.execute('INSERT INTO wisync.account_admin_logs(target_account_id, actor_account_id, action, reason) VALUES (%s, %s, %s, %s)',
                       (target['account_id'], admin['id'], logged, (f'{APPROVED}: {reason}' if reason else APPROVED)[:100]))
    return {'done': done.format(target['name']), 'password': ''}


# ---- 관리자 추가와 넘기기 ----
@router.post('/admins')
def add_admin(form: NewAdmin, admin=Depends(admin_user)):
    """임시 비밀번호를 가진 관리자를 만든다. 관리자 ID는 표를 만드는 계정만 넣을 수 있어 그 접속을 쓴다."""
    if not os.environ.get(store.OWNER_URL):
        raise HTTPException(503, '이 서버에서는 화면에서 관리자를 추가할 수 없어요. 서버 담당자에게 관리자 ID를 만들어 달라고 부탁해 주세요.')
    password = temporary_password()
    try:
        login = accounts.normalize_admin_login(form.admin_id)
        with connect(store.OWNER_URL) as db:
            accounts.create_admin(db, login, password)
            write_log(db, login, admin, 'password_reset', ADDED)
    except DirectoryError as err:
        raise HTTPException(400, worded(err)) from None
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, '이미 있는 관리자 ID이거나 사원 번호와 같아요. 다른 ID로 정해 주세요.') from None
    return {'done': f'관리자를 추가했어요: {login}', 'password': password}


def write_log(db, target, admin, logged, reason):
    db.execute('''INSERT INTO wisync.account_admin_logs(target_account_id, actor_account_id, action, reason)
                  SELECT account_id, %s, %s, %s FROM wisync.user_accounts WHERE admin_login_id=%s''',
               (admin['id'], logged, reason[:100], target))


def act_on_admin(action, number, reason, admin):
    """다른 관리자를 정지·해제·초기화하거나(number가 그 관리자), 내 일을 다른 관리자에게 넘긴다(number가 받을 사람)."""
    if action not in ('stop', 'open', 'reset', 'hand'):
        raise HTTPException(400, '관리자에게는 할 수 없는 일이에요.')
    if number == admin['username']:
        raise HTTPException(409, '내 계정에는 할 수 없어요. 비밀번호는 내 정보에서 바꾸고, 그만둘 때는 다른 관리자에게 넘겨 주세요.')
    password = temporary_password() if action == 'reset' else ''
    with store.directory() as db:
        # 두 관리자가 동시에 서로를 정지해 아무도 남지 않는 일을 막는다. 차례를 기다린 뒤 내가 아직 관리자인지 다시 본다
        db.execute("SELECT pg_advisory_xact_lock(hashtext('wisync admins'))")
        now = {row['id']: row for row in db.execute('''SELECT admin_login_id AS id, status, must_change_password AS temporary
                                                       FROM wisync.user_accounts WHERE admin_login_id IS NOT NULL''')}
        if now[admin['username']]['status'] != 'active':
            raise HTTPException(401, '로그인이 필요해요.')
        target = now.get(number)
        if not target:
            raise HTTPException(404, '관리자를 찾지 못했어요. 목록을 새로고침해 주세요.')
        if (target['status'] == 'active') == (action == 'open'):
            raise HTTPException(409, '그사이 관리자의 상태가 바뀌었어요. 목록을 다시 확인해 주세요.')
        if action == 'hand':
            if target['temporary']:
                raise HTTPException(409, '받을 관리자가 아직 로그인하지 않았어요. 새 비밀번호를 정한 뒤에 넘길 수 있어요.')
            accounts.set_account_status(db, admin['username'], 'disabled')
        elif action == 'reset':
            accounts.reset_password(db, number, password)
        else:
            accounts.set_account_status(db, number, 'disabled' if action == 'stop' else 'active')
        db.execute('SET LOCAL ROLE NONE')  # 처리 기록은 서버의 권한으로 남긴다
        if action == 'hand':
            write_log(db, admin['username'], admin, 'disable', f'관리자 넘김({number}): {reason}')
        else:
            write_log(db, number, admin, ACTIONS[action][2], reason)
    if password:
        forget_tries(number)
    return {'done': f'관리자를 {number}에게 넘겼어요.' if action == 'hand' else ACTIONS[action][0].format(number),
            'password': password}
