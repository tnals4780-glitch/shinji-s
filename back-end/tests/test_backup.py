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
