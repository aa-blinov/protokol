#!/usr/bin/env python3
"""Concurrent load check for the local STT/masking pipeline.

Starts an isolated sidecar with the repository models, sends analyse/dictate/live
requests concurrently, samples the sidecar's peak RSS and prints one JSON report.
No provider key or network access is used.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_health(base_url: str, process: subprocess.Popen, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"sidecar exited with {process.returncode}")
        try:
            response = httpx.get(f"{base_url}/api/health", timeout=1.0)
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise TimeoutError("sidecar did not become healthy")


def request_once(client: httpx.Client, base_url: str, audio: bytes, workload: str, index: int) -> dict:
    started = time.perf_counter()
    if workload == "analyse":
        response = client.post(
            f"{base_url}/api/analyse",
            files={"file": ("load.wav", audio, "audio/wav")},
            data={"diarize": "true"},
            timeout=300.0,
        )
        stage = "http"
        detail = ""
        if response.status_code == 200:
            lines = [line for line in response.text.splitlines() if line.strip()]
            event = json.loads(lines[-1]) if lines else {}
            stage = event.get("stage", "missing")
            detail = event.get("message", "")
    elif workload == "dictate":
        response = client.post(
            f"{base_url}/api/dictate",
            files={"audio": ("load.wav", audio, "audio/wav")},
            data={"preset": "none"},
            timeout=300.0,
        )
        stage = "dictate"
        detail = ""
    else:
        response = client.post(
            f"{base_url}/api/transcribe/live",
            files={"file": ("load.wav", audio, "audio/wav")},
            data={"dual_channel": "false"},
            timeout=300.0,
        )
        stage = "live"
        detail = ""
    return {
        "index": index,
        "workload": workload,
        "status": response.status_code,
        "stage": stage,
        "seconds": round(time.perf_counter() - started, 3),
        "detail": detail[:200],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--requests", type=int, default=6)
    parser.add_argument("--workload", choices=("analyse", "mixed"), default="mixed")
    args = parser.parse_args()
    if args.concurrency < 1 or args.requests < args.concurrency:
        parser.error("requests must be >= concurrency >= 1")

    audio = args.audio.read_bytes()
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="protokol-load-") as tmp:
        log_path = Path(tmp) / "sidecar.log"
        env = os.environ.copy()
        env.update({
            "HOST": "127.0.0.1",
            "PORT": str(port),
            "PROTOKOL_ENV_FILE": str(Path(tmp) / "settings.env"),
            "PROTOKOL_LICENSING": "0",
            "MODELS_DIR": str(ROOT / "models"),
            "WEB_DIST_DIR": str(ROOT / "web" / "dist"),
            "INFERENCE_THREADS": "4",
        })
        with log_path.open("w") as log:
            process = subprocess.Popen(
                [sys.executable, str(ROOT / "api" / "main.py")],
                cwd=ROOT / "api",
                env=env,
                stdout=log,
                stderr=log,
            )
        try:
            wait_for_health(base_url, process)
            with httpx.Client(timeout=30.0) as client:
                baseline = client.get(f"{base_url}/api/diagnostics/resources").json()
            stop = threading.Event()
            peak = {"rss_mb": baseline.get("rss_mb", 0)}

            def sample() -> None:
                with httpx.Client(timeout=2.0) as client:
                    while not stop.is_set():
                        try:
                            current = client.get(f"{base_url}/api/diagnostics/resources").json()
                            peak["rss_mb"] = max(peak["rss_mb"], current.get("rss_mb", 0))
                        except httpx.HTTPError:
                            pass
                        stop.wait(0.2)

            sampler = threading.Thread(target=sample, daemon=True)
            sampler.start()
            workloads = [
                "analyse" if args.workload == "analyse" or index % 4 == 0 else
                "dictate" if index % 4 == 1 else "live"
                for index in range(args.requests)
            ]
            started = time.perf_counter()
            with httpx.Client(timeout=300.0) as load_client:
                with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                    futures = [
                        pool.submit(request_once, load_client, base_url, audio, workload, index)
                        for index, workload in enumerate(workloads)
                    ]
                    results = [future.result() for future in futures]
            elapsed = time.perf_counter() - started
            stop.set()
            sampler.join(timeout=2.0)
            failed = [
                result for result in results
                if result["status"] != 200 or result["stage"] in {"error", "missing"}
            ]
            report = {
                "audio_bytes": len(audio),
                "concurrency": args.concurrency,
                "requests": args.requests,
                "elapsed_seconds": round(elapsed, 3),
                "baseline_rss_mb": baseline.get("rss_mb"),
                "peak_rss_mb": peak["rss_mb"],
                "results": results,
                "failed": len(failed),
            }
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1 if failed else 0
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.returncode not in (0, -15):
                print(log_path.read_text(encoding="utf-8")[-4000:], file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
