"""서버 켜기: python back-end/start.py
백업 되살리기: python back-end/start.py restore

처음 한 번은 자료 폴더 안에 가상환경을 만들고 필요한 패키지를 설치한다.
자료 폴더(가상환경, 데이터베이스, PDF와 영상, .env)는 저장소 밖에 둔다.
WISYNC_DATA_DIR로 정하고, 정하지 않으면 사용자 폴더의 WI-Sync를 쓴다.
"""
import os
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
DESKTOP = sys.argv[1:] == ['--desktop']
DATA = Path(os.environ.get('WISYNC_DATA_DIR') or Path.home() / ('WI-Sync-test1' if DESKTOP else 'WI-Sync')).resolve()


def read_env(path):
    """KEY=값 줄만 읽는다. 이미 정해진 환경변수가 우선한다."""
    if not path.is_file():
        return
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        key, sep, value = line.partition('=')
        if sep and value.strip() and not key.lstrip().startswith('#'):
            os.environ.setdefault(key.strip(), value.strip())


def prepare_python():
    folder = DATA / 'venv'
    python = folder / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    root = HERE.parent
    lists = [root / 'requirements.txt', *(root / name / 'requirements.txt' for name in ('back-end', 'ai', 'database'))]
    wanted = '\n'.join(path.read_text(encoding='utf-8') for path in lists)
    done = folder / 'installed.txt'  # 설치를 마친 목록. 목록이 바뀌면 다시 설치한다
    if not python.is_file() or not done.is_file() or done.read_text(encoding='utf-8') != wanted:
        print('처음 켜는 준비를 하고 있어요. 1~2분 걸릴 수 있어요.', flush=True)
        if not python.is_file():
            venv.create(folder, with_pip=True)
        subprocess.run([python, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check',
                        '-r', lists[0]], check=True)
        done.write_text(wanted, encoding='utf-8')
    return python


def main():
    if sys.version_info < (3, 10):
        sys.exit('Python 3.10 이상이 필요해요.')
    if DESKTOP:
        import desktop
        desktop.prepare(DATA, HERE.parent)
    DATA.mkdir(parents=True, exist_ok=True)
    read_env(DATA / '.env')
    os.environ['WISYNC_DATA_DIR'] = str(DATA)
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'  # 저장소 안에 __pycache__를 만들지 않는다
    os.environ['PYTHONUTF8'] = '1'
    print(f'자료 폴더: {DATA}', flush=True)
    if DESKTOP:
        try:
            desktop.check(DATA)
        except (OSError, subprocess.SubprocessError):
            sys.exit('로컬 도구를 실행할 수 없어요. PostgreSQL 바이너리와 권한을 확인하세요.')
    try:
        python = prepare_python()
    except (OSError, subprocess.CalledProcessError) as err:
        sys.exit(f'준비하지 못했어요. 인터넷 연결을 확인하고 다시 켜 주세요.\n{err}')
    # 같은 콘솔의 서버도 Ctrl+C를 받는다. 서버가 DB를 닫기 전에 강제 종료하지 않는다.
    child = subprocess.Popen([python, HERE / ('backup.py' if sys.argv[1:] == ['restore'] else 'main.py')])
    try:
        sys.exit(child.wait())
    except KeyboardInterrupt:
        print('서버가 종료될 때까지 기다려 주세요.', flush=True)
        sys.exit(child.wait())


if __name__ == '__main__':
    main()
