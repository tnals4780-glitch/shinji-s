"""자동 백업과 되살리기 시험. 임시 폴더에 새로 만든 PostgreSQL만 쓴다.

실행: python -B back-end/tests/test_backup.py
WISYNC_TEST_PG_BIN에 PostgreSQL의 bin 폴더를 적는다. 서버 모듈을 부르지 않으므로 다른 시험과 따로 돌려도 된다.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'back-end'), str(ROOT / 'ai' / 'tests')]
from pg_temp import TempPostgres, find_bin  # noqa: E402
import backup  # noqa: E402


@unittest.skipUnless(find_bin(), 'PostgreSQL 서버 도구(initdb)가 없어 시험하지 못함')
class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = TempPostgres(find_bin())
        cls.addClassCleanup(cls.server.stop)
        cls.server.start()
        cls.server.psql('wisync_owner', 'wisync', '-f', ROOT / 'back-end' / 'tables.sql')
        cls.server.psql('postgres', 'postgres', '-c', 'ALTER DATABASE wisync RENAME TO blank')

    def fresh_database(self):
        """시험마다 표만 있는 wisync로 다시 시작한다."""
        with psycopg.connect(self.server_url('postgres'), autocommit=True) as db:
            for name, in db.execute("SELECT datname FROM pg_database WHERE datname LIKE 'wisync%'").fetchall():
                db.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
            db.execute('CREATE DATABASE wisync OWNER wisync_owner TEMPLATE blank')

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='wisync-backup-시험 ')
        self.addCleanup(folder.cleanup)
        self.files, self.folder = Path(folder.name) / 'files', Path(folder.name) / '백업'
        (self.files / 'manuals').mkdir(parents=True)
        (self.files / 'videos').mkdir()

        def url(user, port, name='wisync'):
            return f'host=127.0.0.1 port={port} dbname={name} user={user} password={self.server.passwords[user]}'
        self.owner = url('wisync_owner', self.server.port)
        for change in (mock.patch.multiple(backup, FILES=self.files, FOLDER=self.folder, SPARE=0),
                       mock.patch.object(backup, 'local_db', SimpleNamespace(PROGRAM=find_bin(), DATA=Path(folder.name), url=url)),
                       mock.patch.dict(os.environ, {'WISYNC_MIGRATION_DATABASE_URL': self.owner})):
            change.start()
            self.addCleanup(change.stop)
        self.fresh_database()
        self.add('하나')

    def add(self, name):
        (self.files / 'manuals' / f'{name}.pdf').write_bytes(name.encode() * 100)
        with psycopg.connect(self.owner) as db:
            db.execute("INSERT INTO wisync.departments (code, name) VALUES (%s, %s)", (name, name))

    def departments(self):
        with psycopg.connect(self.owner) as db:
            return {name for name, in db.execute('SELECT name FROM wisync.departments')}

    def names(self, folder):
        return {path.stem for path in (folder / 'manuals').iterdir()}

    def test_restore(self):
        (self.files / 'videos' / 'making-1.mp4').write_bytes(b'x')
        made = backup.make()
        self.assertFalse((made / 'files' / 'videos' / 'making-1.mp4').exists())
        self.add('둘')
        kept, _ = backup.restore(*backup.backups()[0])
        self.assertEqual(self.departments(), {'하나'})
        self.assertEqual(self.names(self.files), {'하나'})
        self.assertEqual(self.names(kept), {'하나', '둘'})  # 되살리기 전 것도 남는다
        with psycopg.connect(self.server_url('postgres')) as db:
            left = [name for name, in db.execute("SELECT datname FROM pg_database WHERE datname LIKE 'wisync%'")]
        self.assertEqual(len(left), 2)
        self.assertNotIn('wisync_restore', left)
        with self.server.connect('wisync_app') as db:  # 권한도 함께 돌아온다
            db.execute('SELECT count(*) FROM wisync.manuals')

    def server_url(self, user):
        return backup.local_db.url(user, self.server.port, 'postgres')

    def test_wrong_count_changes_nothing(self):
        made = backup.make()
        info = json.loads((made / backup.INFO).read_text(encoding='utf-8'))
        info['rows']['wisync.departments'] += 1
        self.add('둘')
        with self.assertRaises(backup.BackupError):
            backup.restore(made, info)
        self.assertEqual(self.departments(), {'하나', '둘'})
        self.assertEqual(self.names(self.files), {'하나', '둘'})

    def test_failed_swap_goes_back(self):
        made = backup.make()
        self.add('둘')
        busy = psycopg.connect(self.owner)  # 누가 접속해 있으면 이름을 바꿀 수 없다
        self.addCleanup(busy.close)
        with self.assertRaises(psycopg.Error):
            backup.restore(*backup.backups()[0])
        busy.close()
        self.assertEqual(self.departments(), {'하나', '둘'})
        self.assertEqual(self.names(self.files), {'하나', '둘'})
        backup.restore(*backup.backups()[0])  # 다시 하면 된다
        self.assertEqual(self.departments(), {'하나'})
        self.assertTrue(made.is_dir())

    def test_same_files_share_space_and_old_ones_go(self):
        when = iter(range(1_800_000_000, 1_900_000_000, backup.DAY))
        with mock.patch.object(backup, 'KEEP', 2), mock.patch.object(backup.time, 'time', lambda: next(when)):
            first = backup.make()
            second = backup.make()
            one, two = (folder / 'files' / 'manuals' / '하나.pdf' for folder in (first, second))
            self.assertTrue(one.samefile(two))
            (self.files / 'manuals' / '하나.pdf').write_bytes(b'new')
            (self.folder / '내 폴더').mkdir()
            third = backup.make()
        self.assertEqual((third / 'files' / 'manuals' / '하나.pdf').read_bytes(), b'new')
        self.assertEqual(two.read_bytes(), '하나'.encode() * 100)  # 지난 백업은 바뀌지 않는다
        self.assertEqual({path.name for path in self.folder.iterdir()}, {second.name, third.name, '내 폴더'})

    # ---- 파일이 빠진 백업 ----
    def named_files(self):
        """부서마다 같은 이름의 PDF를 쓰는 것으로 본다. 진짜 표로 찾는 것은 test_scan_pdf.py의 LeftoverTest가 본다."""
        return mock.patch.object(backup, 'USED_FILES', "SELECT 'manuals/' || name || '.pdf' AS path FROM wisync.departments")

    def test_backup_without_a_file_stops_the_restore(self):
        with self.named_files():
            self.add('둘')
            (self.files / 'manuals' / '둘.pdf').unlink()
            backup.make()
            folder, info = backup.backups()[0]
            self.assertEqual((info['missing'], backup.state()['whole']), (1, None))
            self.add('셋')
            with self.assertRaisesRegex(backup.MissingFiles, '둘.pdf'):
                backup.restore(folder, info)
            self.assertEqual((self.departments(), self.names(self.files)), ({'하나', '둘', '셋'}, {'하나', '셋'}))
            backup.restore(folder, info, without_files=True)  # 사람이 알고도 고른 때만
            self.assertEqual((self.departments(), self.names(self.files)), ({'하나', '둘'}, {'하나'}))

    def test_restore_program_asks_before_leaving_files_out(self):
        def answer(*lines):
            local = backup.local_db
            with mock.patch.multiple(local, start=lambda: True, stop=lambda: None, create=True), mock.patch('builtins.print') as told, \
                    mock.patch('builtins.input', side_effect=lines):
                try:
                    backup.main()
                except SystemExit as stop:
                    return str(stop)
                return ' '.join(str(one.args[0]) for one in told.call_args_list)
        with self.named_files():
            self.add('둘')
            (self.files / 'manuals' / '둘.pdf').unlink()
            backup.make()
            self.add('셋')
            self.assertIn('그만뒀어요', answer('1', ''))
            self.assertNotIn('wisync_restore', self.databases())
            self.assertEqual(self.departments(), {'하나', '둘', '셋'})
            told = answer('1', '빠진 채로')
            self.assertIn('파일이 빠진 백업', told)
            self.assertIn('되살렸어요', told)
            self.assertEqual(self.departments(), {'하나', '둘'})

    def test_file_lost_after_the_backup_stops_the_restore(self):
        with self.named_files():
            made = backup.make()
            (made / 'files' / 'manuals' / '하나.pdf').unlink()
            with self.assertRaises(backup.MissingFiles):
                backup.restore(*backup.backups()[0])

    def test_last_whole_backup_is_kept(self):
        when = iter(range(1_800_000_000, 1_900_000_000, backup.DAY))
        with self.named_files(), mock.patch.object(backup, 'KEEP', 2), mock.patch.object(backup.time, 'time', lambda: next(when)):
            old, whole = backup.make(), backup.make()
            (self.files / 'manuals' / '하나.pdf').unlink()
            made = [backup.make() for _ in range(3)]
            self.assertEqual({path.name for path in self.folder.iterdir()}, {whole.name, *(one.name for one in made[-2:])})
            self.assertEqual(backup.state()['whole'], 1_800_000_000 + backup.DAY)
            self.assertFalse(old.exists())

    def test_stopped_restore_leaves_nothing_behind(self):
        """어디에서 그만두어도 그 되살리기가 만든 데이터베이스와 파일 사본은 지우고, 다른 데이터베이스와 지금 자료는 그대로 둔다."""
        made = backup.make()
        self.add('둘')
        folder, info = backup.backups()[0]
        wrong = {**info, 'rows': {}}
        with psycopg.connect(self.server_url('postgres'), autocommit=True) as db:
            db.execute('CREATE DATABASE wisync_restore_mine')
            before = self.databases()
        copy, tool = backup.shutil.copytree, backup.tool

        def stopped(function):
            def run(*args, **more):
                function(*args, **more)
                raise KeyboardInterrupt
            return run
        for name, change, given in (('줄 수가 다름', mock.patch.object(backup, 'KEEP', 14), wrong),
                                    ('되살리는 중 Ctrl+C', mock.patch.object(backup, 'tool', stopped(tool)), info),
                                    ('파일을 옮기는 중 Ctrl+C', mock.patch.object(backup.shutil, 'copytree', stopped(copy)), info)):
            with self.subTest(name), change, self.assertRaises((backup.BackupError, KeyboardInterrupt)):
                backup.restore(folder, given)
            self.assertEqual(self.databases(), before)
        with self.subTest('이름을 바꾸지 못함'), psycopg.connect(self.owner), self.assertRaises(psycopg.Error):
            backup.restore(folder, info)
        self.assertEqual(self.databases(), before)
        self.assertEqual({path.name for path in self.files.parent.iterdir()}, {'files', '백업'})
        self.assertEqual((self.departments(), self.names(self.files)), ({'하나', '둘'}, {'하나', '둘'}))
        self.assertTrue(made.is_dir())

    def databases(self):
        with psycopg.connect(self.server_url('postgres')) as db:
            return {name for name, in db.execute('SELECT datname FROM pg_database')}

    # ---- 되살린 뒤 ----
    def test_restored_database_is_closed_to_other_roles(self):
        self.server.psql('postgres', 'postgres', '-c', 'DROP ROLE IF EXISTS outsider')
        self.server.psql('postgres', 'postgres', '-c', 'CREATE ROLE outsider')
        backup.make()
        backup.restore(*backup.backups()[0])
        with psycopg.connect(self.server_url('postgres')) as db:
            can = db.execute("SELECT has_database_privilege('outsider', 'wisync', 'CONNECT'), has_database_privilege('wisync_app', 'wisync', 'CONNECT')").fetchone()
        self.assertEqual(can, (False, True))

    def test_only_recent_old_data_is_kept(self):
        stamps = [f'2026010{day}_120000' for day in range(1, 6)]
        with psycopg.connect(self.server_url('postgres'), autocommit=True) as db:
            for name in (*(f'wisync_before_{stamp}' for stamp in stamps), 'wisync_before_mine'):
                db.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        names = [*(f'files_before_{stamp}' for stamp in stamps[1:]), 'files_before_내 것']
        for name in names:
            (self.files.parent / name).mkdir()
        self.assertEqual(backup.clean_before(), [])
        with psycopg.connect(self.server_url('postgres')) as db:
            left = {name for name, in db.execute("SELECT datname FROM pg_database WHERE datname LIKE 'wisync%'")}
        self.assertEqual(left, {'wisync', 'wisync_before_mine', *(f'wisync_before_{stamp}' for stamp in stamps[-3:])})
        self.assertEqual({path.name for path in self.files.parent.glob('files*')}, {'files', 'files_before_내 것', *(f'files_before_{stamp}' for stamp in stamps[-3:])})

    def test_no_space_leaves_nothing(self):
        with mock.patch.object(backup, 'SPARE', 10 ** 18), self.assertRaises(backup.BackupError):
            backup.make()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_failed_dump_leaves_nothing(self):
        with mock.patch.object(backup, 'tool', side_effect=RuntimeError('끊김')), self.assertRaises(RuntimeError):
            backup.make()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertIsNone(backup.state()['last'])


if __name__ == '__main__':
    unittest.main()
