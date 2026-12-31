"""Windows 공개본의 로컬 시험 서버 준비. 표준 라이브러리만 사용한다."""
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess


def prepare(data, root):
    project = root.parent if (root.parent / ".git").exists() else root
    if data.is_relative_to(project) or (data / ".git").exists():
        raise SystemExit("WISYNC_DATA_DIR를 저장소 밖의 새 시험 폴더로 지정하세요.")
    marker = data / ".wisync-test1"
    if not marker.is_file() and any((data / n).exists() for n in
            ("postgres-data", "postgres-making", "postgres-password.txt", "venv", "files", "backups")):
        raise SystemExit("기존 자료를 보호하기 위해 중단했어요. 새 시험 폴더를 지정하세요.")
    data.mkdir(parents=True, exist_ok=True)
    marker.touch(exist_ok=True)
    if not (data / ".gitignore").exists():
        with (data / ".gitignore").open("x", encoding="utf-8") as ignore:
            ignore.write("*\n")
    env = data / ".env"
    if not env.exists():
        with env.open("x", encoding="utf-8") as out:
            out.write("WISYNC_HOST=127.0.0.1\nWISYNC_PORT=8000\nWISYNC_OLLAMA_PORT=11434\nWISYNC_VIDEO_STYLE=iso\n")


def check(data):
    if any(os.getenv(k) for k in ("DATABASE_URL", "WISYNC_MIGRATION_DATABASE_URL", "WISYNC_CONTENT_DIR",
                                  "WISYNC_BACKUP_DIR", "WISYNC_BASE_URL")) or os.getenv("WISYNC_HOST", "127.0.0.1") != "127.0.0.1":
        raise SystemExit("외부 DB·자료 경로 또는 네트워크 설정이 있어 중단했어요. README의 로컬 설정을 확인하세요.")
    try:
        port = int(os.getenv("WISYNC_PORT", "8000"))
        if not 1 <= port <= 65535:
            raise ValueError
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    except (ValueError, OSError):
        raise SystemExit("서버 포트를 쓸 수 없어요. .env의 WISYNC_PORT를 빈 포트로 바꾸세요.") from None
    pg = data / "postgres" / "bin"
    if not all((pg / (name + ".exe")).is_file() for name in ("initdb", "pg_ctl", "postgres")):
        raise SystemExit(f"PostgreSQL 16 이상 Windows ZIP의 pgsql 전체를 {pg.parent} 로 복사하세요. README 참고.")
    for tool in ("postgres", "initdb", "pg_ctl"):
        result = subprocess.run([pg / (tool + ".exe"), "--version"], capture_output=True, timeout=10)
        if result.returncode or not any(v.split(b".")[0].isdigit() and int(v.split(b".")[0]) >= 16
                                        for v in result.stdout.split()):
            raise SystemExit("PostgreSQL 16 이상 실행 파일과 DLL을 확인하세요.")
    cluster = data / "postgres-data"
    if cluster.exists() and ((cluster / "postmaster.pid").exists() or not (data / "postgres-password.txt").is_file()):
        raise SystemExit("시험 DB가 실행 중이거나 설정이 불완전해요. 파일을 지우지 말고 README를 확인하세요.")
    if not cluster.exists() and ((data / "postgres-making").exists() or (data / "postgres-password.txt").exists()):
        raise SystemExit("미완료 DB 준비 파일을 보존했어요. 새 시험 폴더에서 다시 준비하세요.")
    if not shutil.which(os.getenv("WISYNC_FFMPEG") or "ffmpeg"):
        print("영상용 FFmpeg를 찾지 못했어요. README의 영상 준비를 확인하세요.")
    try:
        client = http.client.HTTPConnection("127.0.0.1", int(os.getenv("WISYNC_OLLAMA_PORT", "11435")), timeout=2)
        try:
            client.request("GET", "/api/tags")
            models = json.loads(client.getresponse().read(1048576))["models"]
            if not any(item["name"] == "qwen3.5:9b" for item in models):
                raise ValueError
        finally:
            client.close()
    except (OSError, ValueError, OverflowError, KeyError, TypeError, http.client.HTTPException):
        print("로컬 Ollama 또는 qwen3.5:9b를 확인하지 못했어요. AI 기능은 README를 따라 준비하세요.")
