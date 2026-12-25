"""Timed steps: what to log for a step that takes long enough to matter.

For an export, a report or a migration, log when it starts and how it ends, and
put the duration on the outcome.

The pattern has three abstract events and one dimension:

- ``StepStarted`` (INFO, step): makes running steps visible. A start without an
  outcome is a step still running, or one that died without a word.
- ``StepCompleted`` (INFO, milestone) and ``StepFailed`` (ERROR, milestone):
  both carry ``duration_ms``, the failure too, because how long a step ran before
  it failed is often the clue. The failure also carries ``error_type``.
- ``DurationMs``: wall time measured on one machine with a monotonic clock, by
  ``stopwatch``.

Subclass the events per step, add the case, and declare the rules with
``timed_step_rules``::

    class ExportStarted(StepStarted, name="export.started"):
        export_id: ExportId

    with stopwatch() as elapsed_ms:
        ...
        logger.info(ExportCompleted(export_id=export_id, duration_ms=elapsed_ms()))
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Annotated

from storylog.dimension import Dimension
from storylog.event import Event
from storylog.flows import EventTypes, Rule, exactly_one, init
from storylog.granularity import Granularity
from storylog.patterns.retry import ErrorType

__all__ = [
    "DurationMs",
    "StepCompleted",
    "StepFailed",
    "StepStarted",
    "stopwatch",
    "timed_step_rules",
]

DurationMs = Annotated[
    int, Dimension("duration_ms", description="Wall time of the step, measured on one machine")
]


class StepStarted(Event, abstract=True, level=logging.INFO, granularity=Granularity.STEP):
    """A long step started."""


class StepCompleted(Event, abstract=True, level=logging.INFO, granularity=Granularity.MILESTONE):
    """A long step completed after ``duration_ms``."""

    duration_ms: DurationMs


class StepFailed(Event, abstract=True, level=logging.ERROR, granularity=Granularity.MILESTONE):
    """A long step failed after ``duration_ms``. Log it with ``logger.exception``."""

    duration_ms: DurationMs
    error_type: ErrorType


@contextmanager
def stopwatch(clock: Callable[[], float] = time.perf_counter) -> Generator[Callable[[], int]]:
    """Yields a function that returns the milliseconds since the block started.

    ``clock`` defaults to ``time.perf_counter``, which is monotonic; pass a fake
    one in tests.
    """
    start = clock()
    yield lambda: round((clock() - start) * 1000)


def timed_step_rules(
    started: type[StepStarted], *, completed: EventTypes, failed: EventTypes
) -> tuple[Rule, ...]:
    """The flow rules of one step within a case.

    The step's story opens with ``started`` and ends exactly once, completed or
    failed.
    """
    outcomes = (
        *(completed if isinstance(completed, tuple) else (completed,)),
        *(failed if isinstance(failed, tuple) else (failed,)),
    )
    return (init(started), exactly_one(*outcomes))
