"""사원·계정 관리 명령. 저장소 루트에서 `python -m database.db.directory.cli <명령>`으로 실행합니다.

결과 0 = 성공, 2 = 검수 오류 또는 실패. 오류 메시지는 표준 오류로만 출력합니다.
"""
import argparse
import getpass
import json
import sys

import psycopg

from .accounts import activate_account, disable_account, grant_role, issue_account, terminate_employee
from .exchange import exchange
from .postgres import DirectoryError, connect, migrate
from .roster import roster


def make_parser():
    parser = argparse.ArgumentParser(description='WI-Sync 사원 및 계정 관리')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('migrate', help='PostgreSQL 마이그레이션 적용 (WISYNC_MIGRATION_DATABASE_URL)')
    department = commands.add_parser('department', help='부서 등록 또는 이름 변경')
    department.add_argument('code')
    department.add_argument('name')
    import_csv = commands.add_parser('import', help='표준 양식 사원 CSV 미리보기 및 승인')
    import_csv.add_argument('csv')
    import_csv.add_argument('--approve')
    for key in ('employee', 'department'):
        import_csv.add_argument(f'--{key}-width', type=int, choices=range(1, 65))
    exchange_file = commands.add_parser('exchange', help='기업별 사원 CSV·JSON 미리보기 및 승인')
    exchange_file.add_argument('filename')
    exchange_file.add_argument('--batch', required=True)
    exchange_file.add_argument('--version', required=True)
    exchange_file.add_argument('--approve')
    issue = commands.add_parser('issue', help='학습자 계정 발급')
    issue.add_argument('employee_number')
    issue.add_argument('login_id')
    issue.add_argument('--reissue', action='store_true')
    issue_admin = commands.add_parser('issue-admin', help='재직 사원에게 관리자 계정 발급')
    issue_admin.add_argument('employee_number')
    issue_admin.add_argument('login_id')
    commands.add_parser('activate', help='활성화 코드로 비밀번호 설정')
    disable = commands.add_parser('disable')
    disable.add_argument('login_id')
    terminate = commands.add_parser('terminate')
    terminate.add_argument('employee_number')
    grant = commands.add_parser('grant')
    grant.add_argument('login_id')
    grant.add_argument('role', choices=('admin', 'educator', 'learner'))
    return parser


def report(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result['errors'] else 0


def activate(db):
    try:
        token = getpass.getpass('활성화 코드: ')
        password = getpass.getpass('새 비밀번호: ')
        confirm = getpass.getpass('비밀번호 확인: ')
    except EOFError:
        raise DirectoryError('입력이 중단되었습니다. 대화형 터미널에서 다시 실행하세요.') from None
    if password != confirm:
        raise DirectoryError('비밀번호 확인이 일치하지 않습니다.')
    if not activate_account(db, token, password):
        raise DirectoryError('만료되었거나 사용할 수 없는 활성화 코드입니다.')


def department(db, code, name):
    code, name = code.strip(), name.strip()
    if not code or not name or not code.isprintable() or not name.isprintable():
        raise DirectoryError('부서 코드와 이름에는 제어 문자 없이 값을 입력하세요.')
    db.execute('''
        INSERT INTO wisync.departments(code, name) VALUES (%s, %s)
        ON CONFLICT (code) DO UPDATE SET name=EXCLUDED.name
    ''', (code, name))


def issue_admin(db, employee_number, login_id):
    with db.transaction():
        token = issue_account(db, employee_number, login_id)
        if not grant_role(db, login_id, 'admin'):
            raise DirectoryError('관리자 권한을 부여하지 못해 계정 발급을 취소했습니다.')
    return token


def run(argv=None):
    args = make_parser().parse_args(argv)
    variable = 'WISYNC_MIGRATION_DATABASE_URL' if args.command == 'migrate' else 'DATABASE_URL'
    try:
        with connect(variable) as db:
            match args.command:
                case 'migrate':
                    migrate(db)
                case 'department':
                    department(db, args.code, args.name)
                case 'import':
                    return report(roster(db, args.csv, approval=args.approve,
                                         employee_width=args.employee_width,
                                         department_width=args.department_width))
                case 'exchange':
                    return report(exchange(db, args.filename, args.batch,
                                           version=args.version, approval=args.approve))
                case 'issue':
                    token = issue_account(db, args.employee_number, args.login_id, reissue=args.reissue)
                    print(f'일회용 활성화 코드 (24시간 유효): {token}')
                    return 0
                case 'issue-admin':
                    token = issue_admin(db, args.employee_number, args.login_id)
                    print(f'일회용 관리자 활성화 코드 (24시간 유효): {token}')
                    return 0
                case 'activate':
                    activate(db)
                case 'disable':
                    disable_account(db, args.login_id)
                case 'terminate':
                    terminate_employee(db, args.employee_number)
                case 'grant':
                    if not grant_role(db, args.login_id, args.role):
                        raise DirectoryError('계정 상태 또는 이미 부여된 역할을 확인하세요.')
        print('처리 완료')
        return 0
    except DirectoryError as exc:
        print(str(exc), file=sys.stderr)
    except OSError:
        print('CSV 파일 경로와 읽기 권한을 확인하세요.', file=sys.stderr)
    except psycopg.Error as exc:
        print(f'DB 작업 실패. 접속 설정·스키마·입력 제약을 확인하세요 (SQLSTATE {exc.sqlstate or "연결 오류"}).',
              file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(run())
