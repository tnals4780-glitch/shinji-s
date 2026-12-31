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
DATA = Path(os.environ.get('WISYNC_DATA_DIR') or Path.home() / 'WI-Sync').resolve()
WHEELS = DATA / 'wheelhouse'  # 인터넷이 없는 서버용. 미리 받은 설치 파일이 있으면 여기서만 설치한다(front-end/README.md)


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
    lists = [path for path in (HERE / 'requirements.txt', HERE.parent / 'ai/requirements.txt') if path.is_file()]  # 뒤는 LLM 담당의 기능에 필요하다
    wanted = '\n'.join(path.read_text(encoding='utf-8') for path in lists)
    done = folder / 'installed.txt'  # 설치를 마친 목록. 목록이 바뀌면 다시 설치한다
    if not python.is_file() or not done.is_file() or done.read_text(encoding='utf-8') != wanted:
        print('처음 켜는 준비를 하고 있어요. 1~2분 걸릴 수 있어요.', flush=True)
        venv.create(folder, with_pip=True)
        offline = ('--no-index', '--find-links', WHEELS) if WHEELS.is_dir() else ()
        subprocess.run([python, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', *offline,
                        *(part for path in lists for part in ('-r', path))], check=True)
        done.write_text(wanted, encoding='utf-8')
    return python


def main():
    if sys.version_info < (3, 10):
        sys.exit('Python 3.10 이상이 필요해요.')
    DATA.mkdir(parents=True, exist_ok=True)
    read_env(DATA / '.env')
    os.environ['WISYNC_DATA_DIR'] = str(DATA)
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'  # 저장소 안에 __pycache__를 만들지 않는다
    os.environ['PYTHONUTF8'] = '1'
    print(f'자료 폴더: {DATA}', flush=True)
    try:
        python = prepare_python()
    except (OSError, subprocess.CalledProcessError) as err:
        if WHEELS.is_dir():
            sys.exit(f'준비하지 못했어요. {WHEELS} 폴더에 필요한 설치 파일이 없거나 이 PC의 Python {sys.version_info[0]}.{sys.version_info[1]}과 맞지 않아요. '
                     '인터넷이 되는 PC에서 다시 받아 폴더를 바꿔 주세요. 이 PC에서 인터넷이 되면 폴더를 지우고 켜도 돼요. '
                     f'받는 법: front-end/README.md의 "인터넷이 없는 서버"\n{err}')
        sys.exit('준비하지 못했어요. 인터넷 연결을 확인하고 다시 켜 주세요. '
                 f'인터넷이 없는 서버는 front-end/README.md의 "인터넷이 없는 서버"를 봐 주세요.\n{err}')
    try:
        sys.exit(subprocess.run([python, HERE / ('backup.py' if sys.argv[1:] == ['restore'] else 'main.py')]).returncode)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
