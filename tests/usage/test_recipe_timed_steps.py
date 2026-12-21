"""Recipe: steps that take time, with their duration and their failure."""

from __future__ import annotations

# --8<-- [start:imports]
import logging
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Annotated

import pytest

from storylog import Dimension, Event, Granularity, get_logger
from storylog.flows import Flow, exactly_one, init
from storylog.patterns.retry import ErrorType, error_type_of
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
ExportId = Annotated[str, Dimension("export_id", object_type="export", high_cardinality=True)]
ExportFormat = Annotated[str, Dimension("export_format", description="csv, xlsx or pdf")]
DurationMs = Annotated[
    int, Dimension("duration_ms", description="Wall time of the step, measured on one machine")
]


class ExportStarted(Event, name="export.started"):
    export_id: ExportId
    export_format: ExportFormat


class ExportCompleted(Event, name="export.completed", granularity=Granularity.MILESTONE):
    export_id: ExportId
    export_format: ExportFormat
    duration_ms: DurationMs


class ExportFailed(
    Event, name="export.failed", level=logging.ERROR, granularity=Granularity.MILESTONE
):
    export_id: ExportId
    export_format: ExportFormat
    duration_ms: DurationMs
    error_type: ErrorType


export = Flow(
    "export",
    case=ExportId,
    rules=(init(ExportStarted), exactly_one(ExportCompleted, ExportFailed)),
)
# --8<-- [end:events]


# --8<-- [start:stopwatch]
@contextmanager
def stopwatch(clock: Callable[[], float] = time.perf_counter) -> Generator[Callable[[], int]]:
    """Yields a function that returns the milliseconds since the block started."""
    start = clock()
    yield lambda: round((clock() - start) * 1000)


# --8<-- [end:stopwatch]


# --8<-- [start:code]
logger = get_logger(__name__)


def run_export(
    export_id: str,
    fmt: str,
    write: Callable[[], None],
    *,
    clock: Callable[[], float] = time.perf_counter,
) -> None:
    logger.info(ExportStarted(export_id=export_id, export_format=fmt))
    with stopwatch(clock) as elapsed_ms:
        try:
            write()
        except Exception as error:
            failed = ExportFailed(
                export_id=export_id,
                export_format=fmt,
                duration_ms=elapsed_ms(),
                error_type=error_type_of(error),
            )
            logger.exception(failed)  # ERROR, with the traceback
            raise
        done = ExportCompleted(export_id=export_id, export_format=fmt, duration_ms=elapsed_ms())
        logger.info(done)


# --8<-- [end:code]


# --8<-- [start:tests]
def ticking(step: float) -> Callable[[], float]:
    """A clock that moves ``step`` seconds every time it is read."""
    now = 0.0

    def clock() -> float:
        nonlocal now
        now += step
        return now

    return clock


def test_a_completed_export_reports_its_duration(events: CapturedEvents) -> None:
    run_export("ex-1", "csv", lambda: None, clock=ticking(0.4))

    events.assert_conforms(export)
    assert events.of(ExportCompleted) == [
        ExportCompleted(export_id="ex-1", export_format="csv", duration_ms=400)
    ]


def test_a_failed_export_is_one_error_with_a_traceback(events: CapturedEvents) -> None:
    def write() -> None:
        raise MemoryError

    with pytest.raises(MemoryError):
        run_export("ex-2", "xlsx", write, clock=ticking(1.5))

    events.assert_conforms(export)
    [failed] = events.captured[-1:]
    assert failed.level == logging.ERROR
    assert failed.event == ExportFailed(
        export_id="ex-2", export_format="xlsx", duration_ms=1500, error_type="MemoryError"
    )


# --8<-- [end:tests]
