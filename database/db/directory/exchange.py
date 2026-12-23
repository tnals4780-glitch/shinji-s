"""기업별 인사 시스템 사원 파일(CSV·JSON)을 표준 사원 명단으로 바꿔 반입합니다.

- 설치(DB) 하나에 인사 원본 하나만 등록합니다(wisync.exchange_installation). 파일이 대상 기업을 고를 수 없습니다.
- 교환 형식 버전 1은 변하지 않는 사번을 원본 식별자로 씁니다.
- 같은 배치 ID나 같은 파일 내용은 다시 반영하지 않습니다(wisync.exchange_receipt).
"""
import csv
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path

from .postgres import DirectoryError
from .roster import MAX_BYTES, MAX_ROWS, REQUIRED, apply_plan, make_plan

# 기업 프로필별 원본 열 이름 → 표준 열 이름
PROFILES = {
    'A': {'EMP_NO': 'employee_number', 'DEPT_CD': 'department_code', 'EMP_NM': 'name', 'LOGIN_ID': 'login_id'},
    'B': {'사번': 'employee_number', '부서코드': 'department_code', '성명': 'name', '로그인ID': 'login_id'},
}
VERSIONS = {'1'}
BATCH_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
FILENAME = re.compile(r'[\w-]+\.(csv|json)')


def unique_object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise DirectoryError('JSON 중복 키가 있습니다.')
    return dict(pairs)


def records(text, kind):
    """(행 번호, 원본 항목) 목록. CSV 행 번호는 머리글을 1행으로 셉니다."""
    if kind == '.csv':
        reader = csv.DictReader(io.StringIO(text, newline=''), strict=True)
        header = reader.fieldnames or []
        if len(header) != len(set(header)):
            raise DirectoryError('CSV 중복 열')
        return ((reader.line_num, item) for item in reader)
    if kind == '.json':
        data = json.loads(text, object_pairs_hook=unique_object)
        if not isinstance(data, list):
            raise DirectoryError('JSON 배열이 필요합니다.')
        return enumerate(data, 1)
    raise DirectoryError('CSV 또는 JSON만 허용합니다.')


def parse(raw, kind, profile):
    """원본 바이트를 표준 열 이름의 (행 번호, 값) 목록으로 바꿉니다. 형식이 하나라도 어긋나면 전체를 거절합니다."""
    if len(raw) > MAX_BYTES:
        raise DirectoryError('5,000,000바이트 초과')
    keys = PROFILES[profile]
    entries = []
    try:
        for line, item in records(raw.decode('utf-8-sig'), kind):
            if len(entries) >= MAX_ROWS:
                raise DirectoryError('10,000행 초과')
            # 비밀번호 같은 허용되지 않은 열이나 다른 기업 양식 열이 있으면 거절합니다.
            if (not isinstance(item, dict) or set(item) - keys.keys()
                    or not REQUIRED <= {keys[key] for key in item}):
                raise DirectoryError(f'{line}행 필수 열 누락 또는 허용되지 않은 열')
            values = {}
            for key, value in item.items():
                if not isinstance(value, str) or not value.isprintable() or value != value.strip():
                    raise DirectoryError(f'{line}행 문자열 형식, 제어 문자 또는 양끝 공백 오류')
                values[keys[key]] = value
            entries.append((line, values))
    except DirectoryError:
        raise
    except (UnicodeError, csv.Error, ValueError, RecursionError) as exc:
        raise DirectoryError('UTF-8 또는 파일 문법 오류') from exc
    if not entries:
        raise DirectoryError('빈 파일은 반입할 수 없습니다.')
    return entries


def inbox_file(inbox, filename):
    """수신 폴더 바로 아래의 일반 파일만 허용합니다(상위 경로·링크·하드링크 차단)."""
    root = Path(inbox)
    path = root / filename
    if (not root.is_absolute() or root.resolve() != root or path.resolve().parent != root
            or path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1):
        raise DirectoryError('허용되지 않은 수신 경로')
    with path.open('rb') as stream:
        return path, stream.read(MAX_BYTES + 1)


def identity_errors(db, entries, changes):
    """같은 사번만으로 기존 사원과 자동 연결하지 않습니다. 대응표가 있고 재직 중일 때만 반영합니다."""
    numbers = [values['employee_number'] for _, values in entries]
    links = {row['source_id']: row for row in db.execute('''
        SELECT i.source_id, i.employee_id, e.employment_status
        FROM wisync.exchange_identity i JOIN wisync.employees e ON e.employee_id=i.employee_id
        WHERE i.source_id=ANY(%s)''', (numbers,))}
    errors = []
    for change in changes:
        old, link = change['prior'], links.get(change['values'][0])
        if (old or link) and not (old and link and old[0] == link['employee_id']
                                  and link['employment_status'] == 'employed'):
            errors.append({'line': change['line'], 'reason': '기존 사원 대응 또는 재직 상태 확인 필요'})
    return links, errors


def exchange(db, filename, batch, *, version, approval=None):
    if version not in VERSIONS or not BATCH_ID.fullmatch(batch):
        raise DirectoryError('지원 버전 또는 배치 ID 오류')
    if not FILENAME.fullmatch(filename):
        raise DirectoryError('수신 폴더 안의 단일 파일명만 허용합니다.')
    with db.transaction():
        if approval is None:
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        else:
            db.execute("SET LOCAL lock_timeout='5s'")
            db.execute('''LOCK TABLE wisync.departments, wisync.employees, wisync.user_accounts
                          IN SHARE ROW EXCLUSIVE MODE''')
        cfg = db.execute('''SELECT singleton, company, source_system, profile, inbox, employee_width, department_width
                             FROM wisync.exchange_installation''').fetchone()
        if not cfg:
            raise DirectoryError('설치별 인사 원본을 먼저 등록하세요.')
        path, raw = inbox_file(cfg['inbox'], filename)
        entries = parse(raw, path.suffix, cfg['profile'])
        digest = hashlib.sha256(raw).hexdigest()
        scope = (cfg['company'], cfg['source_system'])
        receipts = db.execute('''SELECT batch_key, file_sha256, import_batch_id FROM wisync.exchange_receipt
                                 WHERE batch_key=%s OR file_sha256=%s''', (batch, digest)).fetchall()
        if any(receipt['file_sha256'] != digest for receipt in receipts):
            raise DirectoryError('이미 사용한 배치 ID의 내용이 달라졌습니다.')
        if receipts and approval is not None and receipts[0]['batch_key'] != batch:
            raise DirectoryError('검수 후 다른 배치로 반영된 파일입니다. 미리보기를 다시 실행하세요.')
        if receipts:
            return {'status': 'duplicate', 'batch_id': receipts[0]['import_batch_id'], 'errors': [],
                    'changes': [], 'insert': 0, 'update': 0, 'unchanged': 0}
        changes, errors = make_plan(db, entries, cfg['employee_width'], cfg['department_width'])
        links, mismatched = identity_errors(db, entries, changes)
        errors += mismatched
        review = [cfg, version, batch, filename, digest, changes, errors, links]
        token = hashlib.sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()
        # 대응이 보류된 행은 반영 가능 건수에 포함하지 않습니다.
        invalid = {error['line'] for error in errors}
        changes = [change for change in changes if change['line'] not in invalid]
        counts = Counter(change['action'] for change in changes)
        result = {'status': 'preview', 'errors': errors,
                  'changes': [{key: change[key] for key in ('line', 'action', 'fields')} for change in changes],
                  **{action: counts[action] for action in ('insert', 'update', 'unchanged')}}
        if approval is None:
            # 오류가 있으면 승인 값을 주지 않습니다.
            return result if errors else {**result, 'approval': token}
        if errors or token != approval:
            raise DirectoryError('오류 또는 검수 후 변경 발생. 미리보기를 다시 실행하세요.')
        applied = apply_plan(db, changes, errors, digest, result)
        db.execute('''INSERT INTO wisync.exchange_identity(company, source_system, source_id, employee_id)
                      SELECT %s, %s, employee_number, employee_id FROM wisync.employees WHERE employee_number=ANY(%s)''',
                   (*scope, [change['values'][0] for change in changes if change['action'] == 'insert']))
        db.execute('''INSERT INTO wisync.exchange_receipt
                      (company, source_system, batch_key, schema_version, file_sha256, import_batch_id)
                      VALUES (%s, %s, %s, %s, %s, %s)''',
                   (*scope, batch, version, digest, applied['batch_id']))
        return applied
