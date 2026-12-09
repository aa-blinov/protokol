"""Built-in manager for running a local llama-server (GGUF) from inside Protokol."""

from __future__ import annotations

import atexit
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import httpx

import config
import settings

DEFAULT_GGUF_NAME = "qwen2.5-3b-instruct-q4_k_m.gguf"
DEFAULT_GGUF_URL = (
    "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf"
)

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_running_port: int | None = None
_running_model: str = ""
_dl_state: dict[str, Any] = {
    "active": False,
    "model": "",
    "downloaded_mb": 0.0,
    "total_mb": 0.0,
    "error": "",
}


def llm_dir() -> Path:
    return config.MODELS_DIR / "llm"


def find_llama_server() -> str | None:
    for candidate in (
        shutil.which("llama-server"),
        "/opt/homebrew/bin/llama-server",
        "/usr/local/bin/llama-server",
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def find_ollama() -> str | None:
    for candidate in (
        shutil.which("ollama"),
        "/opt/homebrew/bin/ollama",
        "/usr/local/bin/ollama",
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def list_gguf_files() -> list[dict[str, Any]]:
    folder = llm_dir()
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.gguf")):
        if path.is_file():
            out.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "size_mb": round(path.stat().st_size / (1024 * 1024), 1),
                }
            )
    return out


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def is_running() -> bool:
    return _proc is not None and _proc.poll() is None


def status() -> dict[str, Any]:
    running = is_running()
    return {
        "llama_server_available": bool(find_llama_server()),
        "ollama_available": bool(find_ollama()),
        "running": running,
        "port": _running_port if running else None,
        "base_url": f"http://127.0.0.1:{_running_port}/v1" if (running and _running_port) else "",
        "model": _running_model if running else "",
        "gguf_files": list_gguf_files(),
        "default_gguf": DEFAULT_GGUF_NAME,
        "downloading": dict(_dl_state),
    }


def start_download(url: str = DEFAULT_GGUF_URL, filename: str = DEFAULT_GGUF_NAME) -> dict[str, Any]:
    with _lock:
        if _dl_state["active"]:
            return dict(_dl_state)
        target_dir = llm_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / Path(filename).name
        if target.is_file() and target.stat().st_size > 1_000_000:
            return {"active": False, "model": target.name, "downloaded_mb": round(target.stat().st_size / 1048576, 1), "total_mb": round(target.stat().st_size / 1048576, 1), "error": ""}
        _dl_state.update({"active": True, "model": target.name, "downloaded_mb": 0.0, "total_mb": 0.0, "error": ""})

    def _worker() -> None:
        part = target.with_suffix(".gguf.part")
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or 0)
                _dl_state["total_mb"] = round(total / 1048576, 1) if total else 0.0
                done = 0
                with part.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        fh.write(chunk)
                        done += len(chunk)
                        _dl_state["downloaded_mb"] = round(done / 1048576, 1)
            part.replace(target)
        except Exception as exc:
            _dl_state["error"] = str(exc)
            part.unlink(missing_ok=True)
        finally:
            _dl_state["active"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return dict(_dl_state)


def start_server(model_path: str = "") -> dict[str, Any]:
    global _proc, _running_port, _running_model
    binary = find_llama_server()
    if not binary:
        raise RuntimeError("llama-server не найден. Установите llama.cpp и добавьте llama-server в PATH.")

    files = list_gguf_files()
    chosen = Path(model_path) if model_path else (Path(files[0]["path"]) if files else None)
    if not chosen or not chosen.is_file():
        raise FileNotFoundError("Нет скачанной GGUF-модели. Нажмите «Скачать Qwen2.5 3B».")

    with _lock:
        if is_running():
            return status()
        port = _free_port()
        _proc = subprocess.Popen(
            [binary, "-m", str(chosen), "--host", "127.0.0.1", "--port", str(port), "-c", "8192", "-ngl", "99"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _running_port = port
        _running_model = chosen.stem

    base_url = f"http://127.0.0.1:{port}/v1"
    for _ in range(30):
        if _proc.poll() is not None:
            raise RuntimeError("llama-server завершился при запуске")
        try:
            resp = httpx.get(f"{base_url}/models", timeout=1.0)
            if resp.status_code == 200:
                data = resp.json().get("data") or []
                if data and isinstance(data[0], dict) and data[0].get("id"):
                    _running_model = str(data[0]["id"])
                settings.save("", _running_model, base_url)
                return status()
        except httpx.HTTPError:
            time.sleep(0.5)

    stop_server()
    raise RuntimeError("llama-server не ответил вовремя")


def stop_server() -> dict[str, Any]:
    global _proc, _running_port, _running_model
    with _lock:
        if _proc is not None and _proc.poll() is None:
            _proc.terminate()
            try:
                _proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _proc.kill()
        _proc = None
        _running_port = None
        _running_model = ""
    return status()


atexit.register(stop_server)
