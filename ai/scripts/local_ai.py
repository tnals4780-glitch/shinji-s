"""Bootstrap the isolated Windows Ollama instance used by WI-sync."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "ai" / "models" / "ollama"
HOST = "127.0.0.1"
PORT = 11435
MODEL = "qwen3.5:9b"
DIGEST = "56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90"
# Only import the exact local manifest verified on the development machine.
CACHE_MANIFEST = "85879493124988ce76ff36a6ac583504cc8d893727db6a0c4f9992a079e6ca49"
MANIFEST = Path("manifests/registry.ollama.ai/library/qwen3.5/9b")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def import_cache(source, target):
    manifest = source / MANIFEST
    if (target / MANIFEST).exists() or not manifest.is_file():
        return
    raw = manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CACHE_MANIFEST:
        return
    data = json.loads(raw)
    files = [Path("blobs") / part["digest"].replace(":", "-")
             for part in [data["config"], *data["layers"]]]
    if not all((source / name).is_file() for name in files):
        return
    print("Copying local Qwen3.5 cache and checking SHA-256...", flush=True)
    (target / "blobs").mkdir(parents=True, exist_ok=True)
    for name in files:
        dest = target / name
        expected = name.name.removeprefix("sha256-")
        if dest.exists():
            if sha256(dest) != expected:
                raise ValueError(f"Invalid cached file: {dest}")
            continue
        partial = dest.with_suffix(".partial")
        shutil.copyfile(source / name, partial)
        if sha256(partial) != expected:
            raise ValueError(f"Invalid source file: {name}")
        partial.replace(dest)
    path = target / MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as out:
        out.write(raw)


def model_digest(client):
    response = client.get("/api/tags")
    response.raise_for_status()
    for model in response.json()["models"]:
        if model["name"] == MODEL:
            return model["digest"]
    return None


def ensure_model(client, command, env, allow_pull):
    digest = model_digest(client)
    if digest is None and allow_pull:
        if (STORE / MANIFEST).exists():
            raise ValueError("Existing model unreadable. Check access and ai/models/ollama/server.log.")
        print(f"Downloading {MODEL} (~6.6 GB)...", flush=True)
        subprocess.run([command, "pull", MODEL], env=env, check=True)
        digest = model_digest(client)
    if digest is None:
        raise ValueError("Missing model. Run scripts/setup.ps1 first.")
    # Ollama can report the local wrapper digest instead of the registry digest.
    if digest not in (DIGEST, CACHE_MANIFEST):
        raise ValueError(f"Unexpected {MODEL} digest {digest}. Expected {DIGEST}. "
                         "Check the team model version before continuing.")
    print(f"Model OK: {MODEL} {digest[:12]}", flush=True)


def smoke_test(client):
    response = client.post("/api/chat", timeout=180, json={
        "model": MODEL, "stream": False, "think": False, "keep_alive": 0,
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 16},
    })
    response.raise_for_status()
    data = response.json()
    if not data.get("done") or not data["message"]["content"].strip():
        raise ValueError("Empty or incomplete inference response.")
    print("Inference OK", flush=True)


def run(mode):
    command = shutil.which("ollama.exe") or str(
        Path(os.environ["LOCALAPPDATA"]) / "Programs/Ollama/ollama.exe")
    if not Path(command).is_file():
        raise FileNotFoundError("Ollama missing. Run scripts/setup.ps1.")
    with socket.socket() as probe:
        try:
            probe.bind((HOST, PORT))
        except OSError as exc:
            raise RuntimeError(f"Port {PORT} unavailable. Stop the previous WI-sync server first.") from exc
    STORE.mkdir(parents=True, exist_ok=True)
    if mode != "start":
        source = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models")
        import_cache(source, STORE)
    env = dict(os.environ, OLLAMA_HOST=f"{HOST}:{PORT}", OLLAMA_MODELS=str(STORE),
               OLLAMA_NUM_PARALLEL="1", OLLAMA_CONTEXT_LENGTH="4096", OLLAMA_NO_CLOUD="1")
    url = f"http://{HOST}:{PORT}"
    log = STORE / "server.log"
    with log.open("ab") as output, httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
        server = subprocess.Popen([command, "serve"], env=env, stdout=output,
                                  stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            deadline = time.monotonic() + 45
            while True:
                if server.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"Server startup failed. See {log}")
                try:
                    client.get("/api/version").raise_for_status()
                    break
                except httpx.TransportError:
                    time.sleep(0.3)
            ensure_model(client, command, env, mode != "start")
            if mode == "setup":
                smoke_test(client)
            if mode == "start":
                print(f"WI-sync Ollama: {url} (Ctrl+C to stop)", flush=True)
                while server.poll() is None:
                    time.sleep(0.5)
                raise RuntimeError(f"Server exited. See {log}")
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["setup", "download", "start"])
    try:
        run(parser.parse_args().mode)
    except KeyboardInterrupt:
        sys.exit(0 if sys.argv[1] == "start" else 130)
    except (OSError, ValueError, KeyError, RuntimeError, httpx.HTTPError, subprocess.SubprocessError) as exc:
        sys.exit(f"WI-sync: {exc}")
