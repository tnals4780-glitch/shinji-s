"""설치·DB·HTTP 호출 없이 실행기 동작을 검사한다."""
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "back-end"))
import desktop
import start


class DesktopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "한글 시험"
        env = patch.dict(os.environ, {"WISYNC_DATA_DIR": str(self.data)}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_config_preserved(self):
        desktop.prepare(self.data, ROOT)
        config = self.data / ".env"
        config.write_text("WISYNC_PORT=9001", encoding="utf8")
        desktop.prepare(self.data, ROOT)
        start.read_env(config)
        self.assertEqual(os.getenv("WISYNC_PORT"), "9001")

    def test_existing_database(self):
        (self.data / "postgres-data").mkdir(parents=True)
        with self.assertRaises(SystemExit):
            desktop.prepare(self.data, ROOT)
        self.assertFalse((self.data / ".env").exists())

    def test_external_database(self):
        os.environ["DATABASE_URL"] = "blocked"
        with self.assertRaisesRegex(SystemExit, "외부"):
            desktop.check(self.data)

    def test_busy_port(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            os.environ["WISYNC_PORT"] = str(sock.getsockname()[1])
            with self.assertRaisesRegex(SystemExit, "포트"):
                desktop.check(self.data)

    def test_tools(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            os.environ["WISYNC_PORT"] = str(sock.getsockname()[1])
        with self.assertRaisesRegex(SystemExit, "PostgreSQL"):
            desktop.check(self.data)
        pg = self.data / "postgres/bin"
        pg.mkdir(parents=True)
        for name in ("pg_ctl", "initdb", "postgres"):
            (pg / (name + ".exe")).touch()
        with patch("desktop.subprocess.run") as run, patch("desktop.http.client.HTTPConnection") as http:
            run.return_value.returncode = 0
            run.return_value.stdout = b"postgres (PostgreSQL) 17.4"
            http.return_value.getresponse.return_value.read.return_value = b'{"models":[{"name":"qwen3.5:9b"}]}'
            desktop.check(self.data)
            self.assertEqual(run.call_count, 3)
            http.return_value.request.assert_called_once_with("GET", "/api/tags")

    def test_venv_cache(self):
        def fake_create(folder, **kwargs):
            exe = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            exe.parent.mkdir(parents=True)
            exe.touch()
        with patch.object(start, "DATA", self.data), patch("start.venv.create", side_effect=fake_create) as create, patch("start.subprocess.run") as pip:
            start.prepare_python()
            start.prepare_python()
            create.assert_called_once()
            pip.assert_called_once()
            (self.data / "venv/installed.txt").write_text("old", encoding="utf8")
            start.prepare_python()
            self.assertEqual(pip.call_count, 2)
            create.assert_called_once()
