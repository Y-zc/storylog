<!-- Generated from docs/cookbook/timed-steps.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Timed steps

For a step that takes long enough to matter (an export, a report, a migration), log when it starts and how it ends, and put the duration on the outcome.

The pattern ships with storylog, in `storylog.patterns.timed_step`. This recipe times an export. The code uses these imports:

```python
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
```

## Events and rules

```python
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
```

- **`StepStarted`** is INFO and a step. It makes running exports visible: a start without an outcome is an export still running, or one that died without a word.
- **`StepCompleted`** (INFO) and **`StepFailed`** (ERROR) are milestones. Both carry `duration_ms`, including the failure, because how long a step ran before it failed is often the clue.
- **`timed_step_rules`** says the story opens with the start and ends exactly once, completed or failed.

## A stopwatch

`stopwatch()` is a context manager that yields a function returning the milliseconds since the block started. It reads `time.perf_counter`, a monotonic clock; tests pass a fake one.

## Code

```python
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
```

`logger.exception` logs at ERROR, the level `ExportFailed` declares, and attaches the traceback.

## Tests

```python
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
```

## Why log a duration at all?

Process mining tools compute the time between events from their timestamps. An explicit `duration_ms` is still worth having: it is measured on one machine with a monotonic clock, it survives sampling of the start event, and it can be filtered on directly (`duration_ms > 60000`).
