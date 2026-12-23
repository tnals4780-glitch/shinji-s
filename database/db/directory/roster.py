"""표준 양식 사원 명단 CSV를 미리보기로 검수한 뒤 한 트랜잭션에서 반영합니다.

표준 양식 머리글: employee_number, department_code, name, login_id(선택)
"""
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

from .accounts import normalize_login
from .postgres import DirectoryError

REQUIRED = {'employee_number', 'department_code', 'name'}
OPTIONAL = {'login_id'}
MAX_BYTES = 5_000_000
MAX_ROWS = 10_000
LIMITS = (('employee_number', 64), ('department_code', 64), ('name', 120))


def read_csv(path):
    with Path(path).open('rb') as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise DirectoryError('CSV 파일은 5 MB 이하여야 합니다.')
    try:
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
        header = reader.fieldnames or []
        if (len(header) != len(set(header)) or not REQUIRED <= set(header)
                or set(header) - (REQUIRED | OPTIONAL)):
            raise DirectoryError('CSV 헤더를 양식과 맞추고 비밀번호 등 추가 열을 제거하세요.')
        entries = []
        for values in reader:
            if len(entries) >= MAX_ROWS:
                raise DirectoryError('CSV 한 파일당 최대 10,000행을 처리할 수 있습니다.')
            # 열 수가 맞지 않는 행은 빈 값으로 남겨 검수 목록에 사유를 표시합니다.
            broken = None in values or any(value is None for value in values.values())
            entries.append((reader.line_num, {} if broken else
                            {key: value.strip() for key, value in values.items()}))
    except (UnicodeError, csv.Error) as exc:
        raise DirectoryError('UTF-8 CSV 형식과 따옴표를 확인하세요.') from exc
    if not entries:
        raise DirectoryError('등록할 사원 행이 없습니다.')
    return hashlib.sha256(raw).hexdigest(), entries


def make_plan(db, entries, employee_width, department_width):
    """행별 추가·수정·변경 없음 계획과 검수 사유 목록을 만듭니다. DB는 바꾸지 않습니다."""
    valid = [data for _, data in entries if data]
    departments = {row['code']: row for row in db.execute(
        'SELECT department_id, code, active FROM wisync.departments WHERE code = ANY(%s)',
        ([data['department_code'] for data in valid],))}
    employees = {row['employee_number']: row for row in db.execute(
        '''SELECT e.employee_id, e.employee_number, e.name, e.department_id, a.login_id
           FROM wisync.employees e LEFT JOIN wisync.user_accounts a ON a.employee_id=e.employee_id
           WHERE e.employee_number = ANY(%s)''',
        ([data['employee_number'] for data in valid],))}
    suggestions = {}
    for line, data in entries:
        if data.get('login_id'):
            try:
                suggestions[line] = normalize_login(data['login_id'])
            except DirectoryError:
                suggestions[line] = None
    occupied = {row['login_id']: row['employee_id'] for row in db.execute(
        'SELECT login_id, employee_id FROM wisync.user_accounts WHERE login_id = ANY(%s)',
        ([login for login in suggestions.values() if login],))}
    context = {
        'departments': departments, 'employees': employees, 'suggestions': suggestions,
        'occupied': occupied, 'numbers': Counter(data['employee_number'] for data in valid),
        'logins': Counter(login for login in suggestions.values() if login),
        'widths': (('employee_number', employee_width), ('department_code', department_width)),
    }
    changes, issues = [], []
    for line, data in entries:
        found = [{'line': line, 'reason': reason} for reason in row_issues(line, data, context)]
        if found:
            issues.extend(found)
            continue
        old = employees.get(data['employee_number'])
        department_id = departments[data['department_code']]['department_id']
        prior = None if not old else (old['employee_id'], old['name'], old['department_id'], old['login_id'])
        fields = [] if old is None else [
            key for key, new in (('name', data['name']), ('department_id', department_id))
            if old[key] != new
        ]
        action = 'insert' if old is None else 'update' if fields else 'unchanged'
        changes.append({'line': line, 'action': action, 'fields': fields, 'prior': prior,
                        'values': (data['employee_number'], data['name'], department_id)})
    return changes, issues


def row_issues(line, data, context):
    if not data:
        yield 'CSV 열 개수가 헤더와 다릅니다.'
        return
    for key, limit in LIMITS:
        value = data[key]
        if not value or len(value) > limit or not value.isprintable():
            yield f'{key} 값이 비어 있거나 길이·문자 규칙에 맞지 않습니다.'
    for key, width in context['widths']:
        if width and data[key] and len(data[key]) != width:
            yield f'{key} 길이가 기준과 다릅니다. 앞자리 0이 유실되었는지 확인하세요.'
    if context['numbers'][data['employee_number']] > 1:
        yield '같은 사번이 CSV에서 중복됩니다.'
    department = context['departments'].get(data['department_code'])
    if data['department_code'] and (not department or not department['active']):
        yield '활성 상태의 등록 부서를 찾을 수 없습니다.'
    if line not in context['suggestions']:
        return
    login = context['suggestions'][line]
    if not login:
        yield '로그인 아이디 후보의 형식이 잘못되었습니다.'
        return
    old = context['employees'].get(data['employee_number'])
    occupied = context['occupied']
    if context['logins'][login] > 1 or (login in occupied and (not old or occupied[login] != old['employee_id'])):
        yield '로그인 아이디가 중복됩니다.'
    if old and old['login_id'] and old['login_id'] != login:
        yield '기존 계정 아이디와 다릅니다. 계정 변경은 별도 절차를 사용하세요.'


def roster(db, path, *, approval=None, employee_width=None, department_width=None):
    """approval 없이 부르면 읽기 전용 미리보기, 미리보기의 approval 값을 넘기면 반영합니다."""
    file_hash, entries = read_csv(path)
    with db.transaction():
        if approval is None:
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        else:
            db.execute('''
                LOCK TABLE wisync.departments, wisync.employees, wisync.user_accounts
                IN SHARE ROW EXCLUSIVE MODE
            ''')
        changes, issues = make_plan(db, entries, employee_width, department_width)
        review = {'file': file_hash, 'changes': changes, 'issues': issues,
                  'employee_width': employee_width, 'department_width': department_width}
        token = hashlib.sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()
        if approval is not None and approval != token:
            raise DirectoryError('파일 또는 DB 상태가 달라졌습니다. 미리보기를 다시 실행하세요.')
        counts = Counter(item['action'] for item in changes)
        result = {
            'status': 'preview', 'approval': token, 'errors': issues,
            'changes': [{key: item[key] for key in ('line', 'action', 'fields')} for item in changes],
            'insert': counts['insert'], 'update': counts['update'], 'unchanged': counts['unchanged'],
        }
        if approval is None:
            return result
        return apply_plan(db, changes, issues, file_hash, result)


def apply_plan(db, changes, issues, file_hash, result):
    """오류가 하나라도 있으면 아무 행도 바꾸지 않고 거절 이력만 남깁니다."""
    counts = Counter(item['action'] for item in changes)
    status = 'rejected' if issues else 'applied'
    if not issues:
        for change in changes:
            number, name, department_id = change['values']
            if change['action'] == 'insert':
                db.execute('''
                    INSERT INTO wisync.employees(employee_number, name, department_id) VALUES (%s, %s, %s)
                ''', (number, name, department_id))
            elif change['action'] == 'update':
                db.execute('''
                    UPDATE wisync.employees SET name=%s, department_id=%s, updated_at=CURRENT_TIMESTAMP
                    WHERE employee_number=%s
                ''', (name, department_id, number))
    applied = {key: 0 if issues else counts[key] for key in ('insert', 'update', 'unchanged')}
    batch = db.execute('''
        INSERT INTO wisync.employee_import_batches
            (file_sha256, status, inserted_count, updated_count, unchanged_count, error_count)
        VALUES (%s, %s, %s, %s, %s, %s) RETURNING import_batch_id
    ''', (file_hash, status, applied['insert'], applied['update'], applied['unchanged'],
          len(issues))).fetchone()
    return {**result, 'status': status, 'batch_id': batch['import_batch_id']}
