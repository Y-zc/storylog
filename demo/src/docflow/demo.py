"""The whole thing, end to end: the API and the worker as two processes, traffic, logs.

``docflow demo`` and the end-to-end test both run this. Each process writes its own
JSON lines log with the production logging configuration: sampled, and through a
queue. ``storylog report`` then merges the two logs into one story per request and
per document.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx2

from docflow import traffic
from docflow.settings import LOGGING


@dataclass(frozen=True, slots=True)
class Run:
    directory: Path
    logs: tuple[Path, Path]
    sent: list[traffic.Sent]
    outcomes: dict[str, str]


def run_demo(directory: Path, *, count: int = 60, seed: int = 6) -> Run:
    directory.mkdir(parents=True, exist_ok=True)
    api_log, worker_log = directory / "api.log", directory / "worker.log"
    environment = {
        **os.environ,
        "DOCFLOW_DATABASE": str(directory / "docflow.sqlite3"),
        "DOCFLOW_LOG_CONFIG": str(LOGGING / "prod.toml"),
    }
    port = _free_port()
    command = [sys.executable, "-m", "docflow"]
    api = subprocess.Popen(
        [*command, "api", "--port", str(port)],
        env={**environment, "DOCFLOW_LOG_FILE": str(api_log)},
    )
    worker = subprocess.Popen(
        [*command, "worker"], env={**environment, "DOCFLOW_LOG_FILE": str(worker_log)}
    )
    try:
        url = f"http://127.0.0.1:{port}"
        _wait_until_healthy(url)
        sent, outcomes = traffic.run(url, count=count, seed=seed)
    finally:
        for process in (api, worker):
            process.terminate()
        for process in (api, worker):
            process.wait(timeout=15)
    return Run(directory, (api_log, worker_log), sent, outcomes)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _wait_until_healthy(url: str, *, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            if httpx2.get(f"{url}/healthz", timeout=1).status_code == 200:
                return
        except httpx2.TransportError:
            pass
        if time.monotonic() > deadline:
            msg = f"the API did not answer at {url} within {timeout_s} s"
            raise TimeoutError(msg)
        time.sleep(0.1)
