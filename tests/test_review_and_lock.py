"""Run against a disposable cluster with the installed backend dependencies.

python tests/test_review_and_lock.py --postgres-dir PATH --data-root PATH
PATHs point to the PostgreSQL program directory (bin/lib/share) and an existing
scratch directory outside the repository. Synthetic fixtures and logs remain.
"""
import argparse
from contextlib import ExitStack
import csv
from io import StringIO
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request


def ports():
    with ExitStack() as sockets:
        listeners = [sockets.enter_context(socket.socket()) for _ in range(2)]
        for listener in listeners:
            listener.bind(('127.0.0.1', 0))
        return [listener.getsockname()[1] for listener in listeners]


def wait_for(check, seconds=45):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.15)
    raise AssertionError('Timed out waiting for isolated server')


def synthetic_pdf(lines):
    pages = ' '.join(f'{4 + i * 2} 0 R' for i in range(len(lines)))
    objects = ['<< /Type /Catalog /Pages 2 0 R >>',
               f'<< /Type /Pages /Kids [{pages}] /Count {len(lines)} >>',
               '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    for i, line in enumerate(lines):
        stream = f'BT /F1 14 Tf 72 700 Td ({line}) Tj ET'
        objects.extend([
            '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            f'/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + i * 2} 0 R >>',
            f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream',
        ])
    parts = [b'%PDF-1.4\n']
    offsets = []
    length = len(parts[0])
    for i, obj in enumerate(objects, 1):
        part = f'{i} 0 obj\n{obj}\nendobj\n'.encode('ascii')
        offsets.append(length)
        parts.append(part)
        length += len(part)
    count = len(objects) + 1
    xref = ''.join(f'{offset:010d} 00000 n \n' for offset in offsets)
    parts.append((f'xref\n0 {count}\n0000000000 65535 f \n{xref}'
                  f'trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{length}\n%%EOF\n').encode('ascii'))
    return b''.join(parts)


class IsolatedServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = Path(tempfile.mkdtemp(prefix='wisync-regression-', dir=options.data_root))
        cls.addClassCleanup(cls.stop_database)
        cls.cluster = cls.data / 'postgres-data'
        cls.pidfile = cls.cluster / 'postmaster.pid'
        cls.program = cls.data / 'postgres'
        for directory in ('bin', 'lib', 'share'):
            shutil.copytree(options.postgres_dir / directory, cls.program / directory)
        cls.environment = {
            name: value for name, value in os.environ.items()
            if not name.upper().startswith(('WISYNC', 'DATABASE', 'PG', 'OLLAMA', 'PYTHON',
                                            'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY'))
        }
        cls.environment.update(WISYNC_DATA_DIR=str(cls.data), WISYNC_CONTENT_DIR=str(cls.data / 'files'),
                               WISYNC_HOST='127.0.0.1', WISYNC_OPEN='0', WISYNC_OLLAMA_PORT='1',
                               PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', NO_PROXY='127.0.0.1')
        cls.first_port, cls.second_port = ports()
        cls.password = 'Synthetic-Aa9-' + secrets.token_hex(8)
        cls.client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        cls.primary, out = cls.launch('first', cls.first_port)
        cls.ready(cls.primary, out)
        cls.database = cls.pidfile.read_text(encoding='utf-8').splitlines()
        if Path(cls.database[1]).resolve() != cls.cluster.resolve():
            raise AssertionError('Non-test PostgreSQL data directory')
        log = (cls.data / 'postgres-server.log').read_text(encoding='utf-8', errors='replace')
        if not re.search(r'127\.0\.0\.1.*' + cls.database[3], log):
            raise AssertionError('Expected PostgreSQL loopback listener')
        setup = re.search(r'setup=([A-Za-z0-9_-]+)', out.read_text(encoding='utf-8'))
        status, _ = cls.request('/setup', body={'code': setup[1], 'admin_id': 'test-admin', 'password': cls.password})
        if status != 200:
            raise AssertionError(f'Synthetic administrator setup returned {status}')

    @classmethod
    def launch(cls, name, port):
        log = cls.data / f'{name}.log'
        env = dict(cls.environment, WISYNC_PORT=str(port), WISYNC_BASE_URL=f'http://127.0.0.1:{port}')
        kwargs = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
        with log.open('wb') as output:
            process = subprocess.Popen([sys.executable, '-Bu', options.repo / 'back-end/main.py'],
                                       env=env, stdout=output, stderr=output, **kwargs)
        cls.addClassCleanup(cls.stop, process)
        return process, log

    @classmethod
    def stop(cls, process):
        if process.poll() is None:
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT if os.name == 'nt' else signal.SIGINT)
                process.wait(timeout=25)
            except (OSError, subprocess.TimeoutExpired):
                process.terminate()
                process.wait(timeout=10)

    @classmethod
    def stop_database(cls):
        if cls.pidfile.exists():
            ctl = cls.program / 'bin' / ('pg_ctl.exe' if os.name == 'nt' else 'pg_ctl')
            subprocess.run([ctl, 'stop', '-D', cls.cluster, '-m', 'fast', '-w'],
                           env=cls.environment, timeout=30, check=True, capture_output=True)

    @classmethod
    def request(cls, endpoint, *, method=None, body=None, port=None):
        location = f'http://127.0.0.1:{port or cls.first_port}/api{endpoint}'
        request = Request(location, data=None if body is None else json.dumps(body).encode(),
                          headers={'Content-Type': 'application/json'}, method=method)
        try:
            response = cls.client.open(request, timeout=2)
        except HTTPError as error:
            response = error
        with response:
            text = response.read().decode('utf-8-sig')
            return response.status, text if endpoint.endswith('.csv') else json.loads(text)

    @classmethod
    def ready(cls, process, log):
        def check():
            if process.poll() is not None:
                raise AssertionError(f'Server exited with {process.returncode}; inspect {log.name} in {cls.data}')
            try:
                return cls.request('/setup')[0] == 200
            except URLError:
                return False
        wait_for(check, 75)

    def login(self):
        status, _ = self.request('/login', body={'username': 'test-admin', 'password': self.password})
        self.assertEqual(status, 200)

    def test_held_source_edit_and_approval(self):
        self.login()
        sample = self.data / 'sample'
        sample.mkdir()
        (sample / 'manual.pdf').write_bytes(synthetic_pdf(['Inspect the cover.', 'Inspect the cover.', 'Close the panel.']))
        # The sample endpoint requires these files to exist. This test stops at approval.
        (sample / 'video.mp4').touch()
        (sample / 'content.json').write_text('{}', encoding='utf-8')
        (sample / 'info.json').write_text(json.dumps({
            'process': 'Synthetic regression manual', 'version': 'Test', 'revision_date': '2026-01-01',
        }), encoding='utf-8')
        issue = 'Confirm cover text'
        reason = 'Awaiting synthetic inspection'
        (sample / 'steps.json').write_text(json.dumps({'steps': [
            dict(title='Cover', detail='Inspect the cover', locator='PDF 1쪽', quote='Inspect the cover.', issues=[issue]),
            dict(title='Panel', detail='Close the panel', locator='PDF 3쪽', quote='Close the panel.'),
        ]}), encoding='utf-8')
        status, manual = self.request('/manuals/sample', method='POST')
        self.assertEqual(status, 200, manual)
        endpoint = f"/manuals/{manual['id']}"

        def read():
            status, doc = self.request(endpoint)
            self.assertEqual(status, 200, doc)
            return doc

        def review(doc, steps, **flags):
            return self.request(endpoint + '/review', method='PUT',
                                body=dict(revision=doc['revision'], steps=steps, **flags))

        initial = wait_for(lambda: doc if (doc := read())['outline'] else None)
        first, other = initial['outline']
        status, held = review(initial, [dict(first, holds={issue: reason}), other])
        self.assertEqual(status, 200, held)
        held_first, other = held['outline']
        edited = dict(held_first, id=1, quote='Inspect the cover', locator='PDF 2쪽')
        status, result = review(held, [edited, other])
        self.assertEqual(status, 200, result)
        current = read()
        first, second = current['outline']
        self.assertEqual((first['issues'], first['holds']), ([issue], {issue: reason}))
        self.assertEqual((first['id'], first['quote'], first['locator']), (1, 'Inspect the cover', 'PDF 2쪽'))
        self.assertEqual(second, other)
        self.assertEqual(current['revision'], held['revision'] + 1)

        status, _ = review(current, [first, second], approve=True)
        self.assertEqual(status, 409)
        id_missing = {name: value for name, value in first.items() if name != 'id'}
        id_missing.update(quote='Inspect the cover.', locator='PDF 1쪽')
        status, _ = review(current, [id_missing, second])
        self.assertEqual(status, 409)
        self.assertEqual(read(), current)

        resolved = dict(first, issues=[], holds={}, confirmed={issue: 'Checked the second synthetic page'})
        status, cleared = review(current, [resolved, second])
        self.assertEqual(status, 200, cleared)
        self.assertEqual(cleared['outline'][0]['issues'], [])
        self.assertEqual(cleared['outline'][0]['holds'], {})
        status, approved = review(cleared, cleared['outline'], approve=True)
        self.assertEqual(status, 200, approved)
        self.assertEqual(read()['status'], 'approved')

        status, log = self.request(endpoint + '/review-log.csv')
        self.assertEqual(status, 200)
        entries = list(csv.reader(StringIO(log)))[1:]
        self.assertEqual([(row[2], row[5]) for row in entries],
                         [('보류', issue), ('수정', '원문 근거'), ('수정', '원문 위치'),
                          ('확인', issue), ('승인', '')])
        self.assertEqual([row[6:8] for row in entries[1:3]],
                         [['Inspect the cover.', 'Inspect the cover'], ['PDF 1쪽', 'PDF 2쪽']])

    def test_same_folder_rejects_second_server_and_allows_restart(self):
        self.login()
        self.assertEqual(self.request('/manuals')[0], 200)
        second, log = self.launch('second', self.second_port)

        def rejected():
            if second.poll() is not None:
                return True
            try:
                status, _ = self.request('/setup', port=self.second_port)
            except URLError:
                return False
            self.fail(f'Second server accepted HTTP traffic on a different port: {status}')

        wait_for(rejected)
        self.assertNotEqual(second.returncode, 0)
        self.assertIn('이미 켜져 있어요', log.read_text(encoding='utf-8'))
        self.assertEqual(self.pidfile.read_text().splitlines()[0], self.database[0])
        self.assertEqual(self.request('/session')[0], 200)
        self.login()
        self.assertEqual(self.request('/manuals')[0], 200)
        self.stop(self.primary)
        wait_for(lambda: not self.pidfile.exists(), 25)
        self.assertIn('Application shutdown complete', (self.data / 'first.log').read_text(encoding='utf-8'))

        restarted, log = self.launch('restart', self.first_port)
        self.ready(restarted, log)
        self.login()
        self.assertEqual(self.request('/manuals')[0], 200)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--postgres-dir', required=True, type=Path)
    parser.add_argument('--data-root', required=True, type=Path)
    parser.add_argument('--repo', default=Path(__file__).resolve().parents[1], type=Path)
    options, unittest_args = parser.parse_known_args()
    options.repo = options.repo.resolve()
    options.data_root = options.data_root.resolve(strict=True)
    options.postgres_dir = options.postgres_dir.resolve(strict=True)
    if options.data_root.is_relative_to(options.repo):
        parser.error('--data-root must be outside the repository')
    if not all((options.postgres_dir / part).is_dir() for part in ('bin', 'lib', 'share')):
        parser.error('--postgres-dir must contain bin, lib and share')
    unittest.main(argv=[sys.argv[0], *unittest_args])
