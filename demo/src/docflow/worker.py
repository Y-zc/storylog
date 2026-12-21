"""The worker: takes jobs off the queue until it is told to stop."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from docflow.infrastructure.ocr import FakeOcr
from docflow.infrastructure.store import Store
from docflow.services.processing import process


def run(
    store: Store,
    ocr: FakeOcr,
    stop: threading.Event,
    *,
    poll_s: float = 0.02,
    clock: Callable[[], float] = time.time,
) -> None:
    while not stop.is_set():
        message = store.receive(clock())
        if message is None:
            stop.wait(poll_s)
            continue
        process(message, store, ocr, clock=clock)


def drain(store: Store, ocr: FakeOcr, *, clock: Callable[[], float] = time.time) -> int:
    """Process every job that is visible now, and the redeliveries they cause."""
    processed = 0
    while (message := store.receive(clock())) is not None:
        process(message, store, ocr, clock=clock)
        processed += 1
    return processed
