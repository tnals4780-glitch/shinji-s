"""시험용 임시 PostgreSQL 서버. 배포용 모듈에서 쓰지 않는다."""
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

DATABASE = Path(__file__).resolve().parents[2] / "database"
SQL = DATABASE / "migrations" / "postgresql"


def find_bin():
    """WISYNC_TEST_PG_BIN, PATH, Windows 기본 설치 폴더 순서로 initdb를 찾는다."""
    found = os.environ.get("WISYNC_TEST_PG_BIN") or os.path.dirname(shutil.which("initdb") or "")
    if found:
        return Path(found)
    installed = sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin/initdb.exe"))
    return installed[-1].parent if installed else None


class TempPostgres:
    """새 임시 폴더에 만든 서버. stop()은 이 서버만 멈추고 폴더를 지운다."""

    def __init__(self, bin_dir):
        self.bin = Path(bin_dir)
        self.dir = Path(tempfile.mkdtemp(prefix="wisync-pg-")).resolve()
        self.data = self.dir / "data"
        self.passwords = {name: secrets.token_hex(16) for name in ("postgres", "wisync_owner", "wisync_app")}
        self._saved = {name: value for name, value in os.environ.items() if name.upper().startswith("PG")}
        self._started = False
        self._handed = []

    def start(self):
        for name in self._saved:
            del os.environ[name]
        # 사용자의 저장된 접속 정보를 읽지 않도록 없는 경로를 가리킨다.
        os.environ["PGPASSFILE"] = str(self.dir / "none" / "pgpass")
        os.environ["PGSERVICEFILE"] = str(self.dir / "none" / "service")
        password_file = self.dir / "password"
        password_file.write_text(self.passwords["postgres"], encoding="ascii")
        self._run("initdb", "-D", self.data, "-U", "postgres", "-E", "UTF8", "--locale=C",
                  "--auth=scram-sha-256", "-c", "scram_iterations=1", f"--pwfile={password_file}")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        if self.port == 5432:
            raise RuntimeError("5432 포트는 쓰지 않는다")
        with (self.data / "postgresql.conf").open("a", encoding="utf-8") as config:
            config.write(f"\nport = {self.port}\nlisten_addresses = '127.0.0.1'\nunix_socket_directories = ''\n"
                         "fsync = off\n")
        self._started = True
        self._run("pg_ctl", "start", "-w", "-D", self.data, "-l", self.dir / "server.log")
        self._prepare()
        return self

    def stop(self):
        try:
            if self._started and (self.data / "postmaster.pid").exists():
                self._run("pg_ctl", "stop", "-w", "-m", "immediate", "-D", self.data)
        finally:
            for name in [name for name in os.environ if name.upper().startswith("PG")]:
                del os.environ[name]
            os.environ.update(self._saved)
            shutil.rmtree(self.dir)

    def _run(self, tool, *arguments, **environment):
        # 서버가 물려받은 파이프 때문에 멈추지 않도록 출력은 파일로 받는다.
        with (self.dir / "tool.log").open("w+b") as log:
            done = subprocess.run([str(self.bin / tool), *map(str, arguments)], stdin=subprocess.DEVNULL,
                                  stdout=log, stderr=log, env={**os.environ, **environment})
            log.seek(0)
            output = log.read().decode("utf-8", "replace")
        if done.returncode:
            raise RuntimeError(f"{tool} 실패: {output}")
        return output

    def _open(self, user, database):
        return psycopg.connect(host="127.0.0.1", port=self.port, dbname=database, user=user,
                               password=self.passwords[user], passfile=os.environ["PGPASSFILE"],
                               client_encoding="UTF8", options="-c client_min_messages=warning",
                               connect_timeout=10, row_factory=dict_row)

    def verify(self):
        """이 포트의 서버가 직접 띄운 임시 서버인지 확인하고 시작 시각을 돌려준다."""
        if self.port == 5432:
            raise RuntimeError("5432 포트는 쓰지 않는다")
        with self._open("postgres", "postgres") as db:
            row = db.execute("""SELECT current_setting('data_directory') AS dir, inet_server_port() AS port,
                                       pg_postmaster_start_time()::text AS started""").fetchone()
        if row["port"] == 5432 or Path(row["dir"]).resolve() != self.data:
            raise RuntimeError("임시 서버가 아니므로 중단한다")
        return row["started"]

    def connect(self, user="wisync_app", database="wisync"):
        # 앱 역할은 data_directory를 볼 수 없어서, 관리자로 확인한 서버와 시작 시각이 같은지 본다.
        started = self.verify()
        db = self._open(user, database)
        try:
            row = db.execute("SELECT pg_postmaster_start_time()::text AS started, session_user AS name").fetchone()
            if row != {"started": started, "name": user}:
                raise RuntimeError("임시 서버가 아니므로 중단한다")
            db.commit()
        except BaseException:
            db.close()
            raise
        self._handed.append(db)
        return db

    def open_connections(self):
        """connect()로 내준 연결 가운데 아직 닫지 않은 수."""
        self._handed = [db for db in self._handed if not db.closed]
        return len(self._handed)

    def app_transactions(self):
        """서버가 본, 앱 역할이 열어 둔 트랜잭션 수."""
        with self._open("postgres", "postgres") as db:
            return db.execute("""SELECT count(*) AS n FROM pg_stat_activity
                                 WHERE usename = 'wisync_app' AND xact_start IS NOT NULL""").fetchone()["n"]

    def psql(self, user, database, *arguments):
        self.verify()
        return self._run("psql", "-X", "-w", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", self.port,
                         "-U", user, "-d", database, *arguments,
                         PGPASSWORD=self.passwords[user], PGCLIENTENCODING="UTF8")

    def _prepare(self):
        """database/docs/manual/README.md 2.2·3.1의 역할, 마이그레이션, 권한 순서 그대로."""
        for sql in (f"CREATE ROLE wisync_owner LOGIN PASSWORD '{self.passwords['wisync_owner']}'",
                    "CREATE DATABASE wisync OWNER wisync_owner",
                    "CREATE ROLE wisync_app_runtime NOLOGIN",
                    "CREATE ROLE wisync_directory_operator NOLOGIN",
                    f"CREATE ROLE wisync_app LOGIN PASSWORD '{self.passwords['wisync_app']}' "
                    "IN ROLE wisync_app_runtime",
                    "REVOKE CONNECT ON DATABASE wisync FROM PUBLIC",
                    "GRANT CONNECT ON DATABASE wisync TO wisync_app"):
            self.psql("postgres", "postgres", "-c", sql)
        self.psql("wisync_owner", "wisync", "-c", "CREATE SCHEMA wisync")
        for path in sorted(SQL.glob("*.sql")):
            self.psql("wisync_owner", "wisync", "-1", "-f", path)
        for name in ("exchange.sql", "app.sql", "directory_004.sql"):
            self.psql("wisync_owner", "wisync", "-f", SQL / "grants" / name)
