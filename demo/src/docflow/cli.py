"""The ``docflow`` command: run the API, the worker, traffic, or the whole demo."""

from __future__ import annotations

import argparse
import signal
import threading
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from types import FrameType

# With these, a run meets every scenario of the traffic mix at least once.
COUNT, SEED = 60, 6


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="docflow", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    api = commands.add_parser("api", help="serve the HTTP API")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    commands.add_parser("worker", help="process queued documents until stopped")
    load = commands.add_parser("traffic", help="send a seeded mix of documents to an API")
    load.add_argument("--url", default="http://127.0.0.1:8000")
    for command in (load, demo := commands.add_parser("demo", help="run everything, then report")):
        command.add_argument("--count", type=int, default=COUNT)
        command.add_argument("--seed", type=int, default=SEED)
    demo.add_argument("--directory", type=Path, help="where to keep the logs; default: runs/<time>")
    args = parser.parse_args(argv)

    match args.command:
        case "api":
            return _api(args.host, args.port)
        case "worker":
            return _worker()
        case "traffic":
            from docflow import traffic

            sent, outcomes = traffic.run(args.url, count=args.count, seed=args.seed)
            _summary(sent, outcomes)
            return 0
        case _:
            return _demo(args.directory, count=args.count, seed=args.seed)


def _api(host: str, port: int) -> int:
    import uvicorn

    from docflow.api import create_app
    from docflow.infrastructure.store import Store
    from docflow.logging_setup import configure_logging
    from docflow.settings import Settings

    settings = Settings.from_env()
    configure_logging(settings.log_config, log_file=settings.log_file)
    # log_config=None: uvicorn keeps the logging configured above.
    uvicorn.run(create_app(Store(settings.database)), host=host, port=port, log_config=None)
    return 0


def _worker() -> int:
    from docflow.infrastructure.ocr import FakeOcr
    from docflow.infrastructure.store import Store
    from docflow.logging_setup import configure_logging
    from docflow.services.processing import install_retry_hooks
    from docflow.settings import Settings
    from docflow.worker import run

    settings = Settings.from_env()
    configure_logging(settings.log_config, log_file=settings.log_file)
    install_retry_hooks()
    stop = threading.Event()

    def finish(signum: int, frame: FrameType | None) -> None:
        stop.set()  # let the current job end, then stop

    for stop_signal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(stop_signal, finish)
    run(Store(settings.database), FakeOcr(), stop)
    return 0


def _demo(directory: Path | None, *, count: int, seed: int) -> int:
    from storylog.cli import main as storylog

    from docflow.demo import run_demo

    directory = directory or Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S")
    run = run_demo(directory, count=count, seed=seed)
    _summary(run.sent, run.outcomes)
    logs = [str(path) for path in run.logs]
    print(f"\nlogs in {directory}\n")
    code = storylog(["report", *logs])
    storylog(["export", *logs, "--format", "ocel", "-o", str(directory / "docflow.jsonocel")])
    storylog(["export", *logs, "--format", "xes", "-o", str(directory / "documents.xes")])
    storylog(["export", *logs, "--format", "csv", "-o", str(directory / "events.csv")])
    print(
        f"\nexports in {directory}: docflow.jsonocel (OCEL 2.0), documents.xes (XES), "
        "events.csv (one row per event)"
    )
    return code


def _summary(sent: Sequence[object], outcomes: dict[str, str]) -> None:
    counts = Counter(outcomes.values())
    print(
        f"{len(sent)} documents sent: {len(outcomes)} accepted "
        f"({counts['processed']} processed, {counts['failed']} failed), "
        f"{len(sent) - len(outcomes)} rejected"
    )
