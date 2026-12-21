"""Recipe: steps that take time, with their duration and their failure."""

from __future__ import annotations

# --8<-- [start:imports]
import logging
import time
from collections.abc import Callable
from typing import Annotated

import pytest

from storylog import Dimension, get_logger
from storylog.flows import Flow
from storylog.patterns.retry import error_type_of
from storylog.patterns.timed_step import (
    StepCompleted,
    StepFailed,
    StepStarted,
    stopwatch,
    timed_step_rules,
)
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
ExportId = Annotated[str, Dimension("export_id", object_type="export", high_cardinality=True)]
ExportFormat = Annotated[str, Dimension("export_format", description="csv, xlsx or pdf")]


class ExportStarted(StepStarted, name="export.started"):
    """INFO and STEP, inherited."""

    export_id: ExportId
    export_format: ExportFormat


class ExportCompleted(StepCompleted, name="export.completed"):
    """INFO and MILESTONE, inherited. Fields: duration_ms, and the case."""

    export_id: ExportId
    export_format: ExportFormat


class ExportFailed(StepFailed, name="export.failed"):
    """ERROR and MILESTONE, inherited. Fields: duration_ms, error_type, and the case."""

    export_id: ExportId
    export_format: ExportFormat


export = Flow(
    "export",
    case=ExportId,
    rules=timed_step_rules(ExportStarted, completed=ExportCompleted, failed=ExportFailed),
)
# --8<-- [end:events]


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
