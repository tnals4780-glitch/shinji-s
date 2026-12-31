"""서버를 켤 때의 준비 시험: 인터넷 없이 설치, 코드와 데이터베이스의 번호, 직원 관리 권한, 바꾸기 전 백업.
임시 폴더에 새로 만든 PostgreSQL과 지어낸 패키지만 쓴다.

실행: python -B back-end/tests/test_start.py
WISYNC_TEST_PG_BIN에 PostgreSQL의 bin 폴더를 적는다. 서버 모듈은 따로 띄운 프로그램에서만 부른다.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'back-end'), str(ROOT / 'ai' / 'tests'), str(ROOT)]
from pg_temp import TempPostgres, find_bin  # noqa: E402
import start  # noqa: E402
from database.db.directory import accounts  # noqa: E402

LATER = '999_시험용.sql'


class OfflineTest(unittest.TestCase):
    """인터넷 주소를 닫힌 포트로 바꿔 두고 진짜 pip로 설치한다."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='wisync-start-시험 ')
        self.addCleanup(folder.cleanup)
        self.data, code = Path(folder.name) / '자료 폴더', Path(folder.name) / 'back-end'
        self.data.mkdir()
        code.mkdir()
        self.list = code / 'requirements.txt'
        self.list.write_text('wisync-fake>=1,<2\n', encoding='utf-8')
        env = {key: value for key, value in os.environ.items() if not key.upper().startswith('PIP_')}
        env.update(PIP_INDEX_URL='http://127.0.0.1:1/simple', PIP_RETRIES='0', PIP_CONFIG_FILE=os.devnull)
        for change in (mock.patch.multiple(start, DATA=self.data, WHEELS=self.data / 'wheelhouse', HERE=code),
                       mock.patch.dict(os.environ, env, clear=True)):
            change.start()
            self.addCleanup(change.stop)

    def wheel(self, version):
        start.WHEELS.mkdir(exist_ok=True)
        info = f'wisync_fake-{version}.dist-info'
        with zipfile.ZipFile(start.WHEELS / f'wisync_fake-{version}-py3-none-any.whl', 'w') as made:
            made.writestr('wisync_fake.py', f'version = {version!r}\n')
            made.writestr(f'{info}/METADATA', f'Metadata-Version: 2.1\nName: wisync-fake\nVersion: {version}\n')
            made.writestr(f'{info}/WHEEL', 'Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
            made.writestr(f'{info}/RECORD', '')

    def installed(self, python):
        return subprocess.run([python, '-c', 'import wisync_fake; print(wisync_fake.version)'], capture_output=True, text=True).stdout.strip()

    def test_installs_from_the_folder(self):
        with self.assertRaises(subprocess.CalledProcessError):  # 폴더가 없으면 인터넷에서 받으려다 실패한다
            start.prepare_python()
        self.wheel('1.0')
        python = start.prepare_python()
        self.assertEqual(self.installed(python), '1.0')
        with mock.patch.object(subprocess, 'run', side_effect=AssertionError('다시 설치함')):
            start.prepare_python()  # 목록이 그대로면 설치하지 않는다
        self.list.write_text('wisync-fake>=2\n', encoding='utf-8')
        with mock.patch.object(sys, 'argv', ['start.py']), self.assertRaises(SystemExit) as stopped:  # 새 목록에 맞는 파일이 없다
            start.main()
        self.assertIn('wheelhouse', str(stopped.exception))
        self.assertNotIn('인터넷 연결을 확인', str(stopped.exception))
        self.wheel('2.0')
        self.assertEqual(self.installed(start.prepare_python()), '2.0')


@unittest.skipUnless(find_bin(), 'PostgreSQL 서버 도구(initdb)가 없어 시험하지 못함')
class DatabaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = TempPostgres(find_bin())
        cls.addClassCleanup(cls.server.stop)
        cls.server.start()

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='wisync-start-시험 ')
        self.addCleanup(folder.cleanup)
        self.folder, self.backups = Path(folder.name), Path(folder.name) / '백업'
        self.code = self.folder / 'code'
        ignore = shutil.ignore_patterns('__pycache__', 'tests', 'docs')
        for name in ('back-end', 'database'):
            shutil.copytree(ROOT / name, self.code / name, ignore=ignore)
        self.later = self.code / 'database' / 'migrations' / 'postgresql' / LATER
        with psycopg.connect(self.url('postgres', 'postgres'), autocommit=True) as db:
            db.execute('DROP DATABASE IF EXISTS wisync WITH (FORCE)')
            db.execute('CREATE DATABASE wisync OWNER wisync_owner')
            db.execute('GRANT CONNECT ON DATABASE wisync TO wisync_app')
            db.execute('GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE')

    def url(self, user, name='wisync'):
        return f'host=127.0.0.1 port={self.server.port} dbname={name} user={user} password={self.server.passwords[user]}'

    def owner(self, sql, args=None):
        with psycopg.connect(self.url('wisync_owner')) as db:
            done = db.execute(sql, args)
            return done.fetchall() if done.description else None

    def python(self, *args, owner=True):
        env = {**os.environ, 'DATABASE_URL': self.url('wisync_app'), 'WISYNC_MIGRATION_DATABASE_URL': self.url('wisync_owner') if owner else '',
               'WISYNC_DATA_DIR': str(self.folder / 'data'), 'WISYNC_CONTENT_DIR': '', 'WISYNC_BACKUP_DIR': str(self.backups),
               'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
        done = subprocess.run([sys.executable, '-B', *args], cwd=self.code / 'back-end', env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8')
        return done.returncode == 0, done.stdout + done.stderr

    def start(self, owner=True, own=False):
        """서버가 켤 때처럼 store를 부른다: (켜졌는지, 창의 글). own은 서버가 직접 켠 데이터베이스인지."""
        code = f'import local_db; from pathlib import Path; local_db.running = {own}; local_db.PROGRAM = Path({str(find_bin())!r}); import store; store.pool.close()'
        return self.python('-c', code, owner=owner)

    def made(self):
        return [path for path in self.backups.iterdir() if (path / 'info.json').is_file()] if self.backups.is_dir() else []

    def has_later(self):
        return self.owner("SELECT to_regclass('wisync.later') IS NOT NULL")[0][0]

    def installed(self):
        """처음 설치하고 관리자를 하나 만든 데이터베이스."""
        good, text = self.start(own=True)
        self.assertTrue(good, text)
        self.assertEqual(self.made(), [])  # 자료가 없으면 백업하지 않는다
        with psycopg.connect(self.url('wisync_owner'), row_factory=dict_row) as db:
            accounts.create_admin(db, 'reviewer', 'Test-Only-1234')

    def test_backup_before_a_new_number(self):
        self.installed()
        self.assertTrue(self.start(own=True)[0])
        self.assertEqual(self.made(), [])  # 적용할 번호가 없으면 평소처럼 켠다
        self.later.write_text('CREATE TABLE wisync.later (id int);\n', encoding='utf-8')
        self.backups.write_text('폴더가 아님', encoding='utf-8')
        good, text = self.start(own=True)
        self.assertEqual((good, self.has_later()), (False, False), text)
        self.assertIn('백업하지 못했어요', text)
        self.backups.unlink()
        good, text = self.start(own=True)
        self.assertEqual((good, self.has_later(), len(self.made())), (True, True, 1), text)
        rows = json.loads((self.made()[0] / 'info.json').read_text(encoding='utf-8'))['rows']
        self.assertNotIn('wisync.later', rows)  # 바꾸기 전의 것이다
        self.assertEqual(rows['wisync.user_accounts'], 1)
        self.assertTrue(self.start(own=True)[0])
        self.assertEqual(len(self.made()), 1)

    def test_backup_before_new_tables(self):
        self.installed()
        tables = self.code / 'back-end' / 'tables.sql'
        old = tables.read_text(encoding='utf-8')
        tables.write_text(old + '\nCREATE TABLE wisync_server.later (id int);\n', encoding='utf-8')
        self.backups.write_text('폴더가 아님', encoding='utf-8')
        good, text = self.start(own=True)
        self.assertFalse(good)
        self.assertIn('백업하지 못했어요', text)
        self.assertFalse(self.owner("SELECT to_regclass('wisync_server.later') IS NOT NULL")[0][0])
        self.backups.unlink()
        self.assertTrue(self.start(own=True)[0])
        self.assertEqual(len(self.made()), 1)
        self.assertNotIn('wisync_server.later', json.loads((self.made()[0] / 'info.json').read_text(encoding='utf-8'))['rows'])
        tables.write_text(old, encoding='utf-8', newline='\r\n')
        self.assertTrue(self.start(own=True)[0])
        tables.write_text(old, encoding='utf-8', newline='\n')  # 줄바꿈만 다르면 같은 파일로 본다
        for _ in range(2):
            self.assertTrue(self.start(own=True)[0])
        self.assertEqual(len(self.made()), 2)

    def test_old_code_does_not_start(self):
        self.installed()
        self.owner('GRANT SELECT (name) ON wisync.schema_migrations TO wisync_app_runtime')
        good, text = self.start(owner=False)
        self.assertTrue(good and '확인하지 못했어요' not in text, text)
        self.later.write_text('CREATE TABLE wisync.later (id int);\n', encoding='utf-8')
        self.assertTrue(self.start()[0])
        self.later.unlink()  # 예전 코드
        for owner in (True, False):
            good, text = self.start(owner=owner, own=owner)
            self.assertFalse(good)
            self.assertIn(f'이 코드에 없는 번호: {LATER}', text)
        self.assertEqual(self.made(), [])
        self.assertIn(f'{LATER}을 이 코드가 몰라요', self.python('check_db.py', 'after')[1])

    def test_missing_number_does_not_start(self):
        self.installed()
        self.owner('GRANT SELECT ON wisync.schema_migrations TO wisync_app_runtime')
        self.later.write_text('CREATE TABLE wisync.later (id int);\n', encoding='utf-8')
        good, text = self.start(owner=False)
        self.assertEqual((good, self.has_later()), (False, False))
        self.assertIn(f'{LATER}을 적용하지 않았어요', text)

    def test_unreadable_record_is_told(self):
        """앱 계정에 기록을 읽을 권한이 없으면 견줄 수 없다. 켜기는 하고 창에 알린다."""
        self.installed()
        self.owner('REVOKE ALL ON wisync.schema_migrations FROM wisync_app_runtime')
        good, text = self.start(owner=False)
        self.assertTrue(good and '확인하지 못했어요' in text, text)
        self.assertNotIn('확인하지 못했어요', self.start()[1])

    def test_directory_role_is_needed(self):
        self.installed()
        self.assertTrue(self.python('check_db.py', 'after')[0])
        for lost in ('REVOKE wisync_directory_operator FROM wisync_app', 'GRANT wisync_directory_operator TO wisync_app WITH INHERIT TRUE, SET FALSE'):
            with psycopg.connect(self.url('postgres', 'postgres'), autocommit=True) as db:
                db.execute(lost)
            good, text = self.start(owner=False)
            self.assertFalse(good, lost)
            self.assertIn('직원 관리 권한', text)
            good, text = self.python('check_db.py', 'after')
            self.assertTrue(not good and '앱 서버 계정 wisync_app에 직원 관리 권한' in text, text)
        with psycopg.connect(self.url('postgres', 'postgres'), autocommit=True) as db:  # 한 계정에만 권한이 있다
            db.execute('GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE')
            db.execute('CREATE ROLE wisync_app_2 LOGIN IN ROLE wisync_app_runtime')
            try:
                good, text = self.python('check_db.py', 'after')
            finally:
                db.execute('DROP ROLE wisync_app_2')
        self.assertFalse(good)
        self.assertIn('앱 서버 계정 wisync_app_2에 직원 관리 권한', text)
        self.assertNotIn('wisync_app에 직원', text)


if __name__ == '__main__':
    unittest.main()
