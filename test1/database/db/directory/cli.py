"""사원·계정 관리 명령. 저장소 루트에서 `python -m database.db.directory.cli <명령>`으로 실행합니다.

결과 0 = 성공, 2 = 검수 오류 또는 실패. 오류 메시지는 표준 오류로만 출력합니다.
"""
import argparse
import getpass
import json
import sys

import psycopg

from .accounts import create_admin, reset_password, set_account_status, terminate_employee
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
    create = commands.add_parser('create-admin', help='서버 관리자 ID 생성 (WISYNC_MIGRATION_DATABASE_URL)')
    create.add_argument('admin_login_id')
    reset = commands.add_parser('reset-password', help='임시 비밀번호로 초기화 (사원 번호 또는 관리자 ID)')
    reset.add_argument('login')
    disable = commands.add_parser('disable', help='이용 정지 (사원 번호 또는 관리자 ID)')
    disable.add_argument('login')
    enable = commands.add_parser('enable', help='정지 해제 (사원 번호 또는 관리자 ID)')
    enable.add_argument('login')
    terminate = commands.add_parser('terminate', help='퇴사 처리 (사원 번호)')
    terminate.add_argument('employee_number')
    return parser


def report(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result['errors'] else 0


def ask_password(label):
    try:
        password = getpass.getpass(f'{label}: ')
        confirm = getpass.getpass(f'{label} 확인: ')
    except EOFError:
        raise DirectoryError('입력이 중단되었습니다. 대화형 터미널에서 다시 실행하세요.') from None
    if password != confirm:
        raise DirectoryError('비밀번호 확인이 일치하지 않습니다.')
    return password


def department(db, code, name):
    code, name = code.strip(), name.strip()
    if not code or not name or not code.isprintable() or not name.isprintable():
        raise DirectoryError('부서 코드와 이름에는 제어 문자 없이 값을 입력하세요.')
    db.execute('''
        INSERT INTO wisync.departments(code, name) VALUES (%s, %s)
        ON CONFLICT (code) DO UPDATE SET name=EXCLUDED.name
    ''', (code, name))


def run(argv=None):
    args = make_parser().parse_args(argv)
    variable = 'WISYNC_MIGRATION_DATABASE_URL' if args.command in ('migrate', 'create-admin') else 'DATABASE_URL'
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
                case 'create-admin':
                    create_admin(db, args.admin_login_id, ask_password('관리자 비밀번호'))
                case 'reset-password':
                    reset_password(db, args.login, ask_password('임시 비밀번호'))
                case 'disable':
                    set_account_status(db, args.login, 'disabled')
                case 'enable':
                    set_account_status(db, args.login, 'active')
                case 'terminate':
                    terminate_employee(db, args.employee_number)
        print('처리 완료')
        return 0
    except DirectoryError as exc:
        print(str(exc), file=sys.stderr)
    except OSError:
        print('CSV 파일 경로와 읽기 권한을 확인하세요.', file=sys.stderr)
    except psycopg.Error as exc:
        print(f'DB 작업 실패. 접속 설정·스키마·입력 제약을 확인하세요 (SQLSTATE {exc.sqlstate or "연결 오류"}).',
              file=sys.stderr)
        # 트리거·제약이 정한 안내 문구(P0001, 23505, 23514)만 덧붙인다. 행 값이 담긴 상세(DETAIL)는 출력하지 않는다.
        if exc.sqlstate in ('P0001', '23505', '23514') and exc.diag.message_primary:
            print(exc.diag.message_primary, file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(run())
