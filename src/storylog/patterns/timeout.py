"""Timeouts: what to log when an operation has a deadline.

A timeout is a failure with a clock, and it comes in two kinds. One attempt can
time out and be retried: that is a failed attempt like any other, logged with the
retry pattern's ``AttemptFailed`` and ``error_type="TimeoutError"``. The whole
operation can run out of time: that is an outcome, logged once as ``TimedOut``.

The pattern has one abstract event and two dimensions:

- ``TimedOut`` (WARNING, milestone): the deadline passed before the operation
  finished. Choose ERROR in the subclass when nothing can take over.
- ``DeadlineMs`` (the budget for the whole operation) and ``ElapsedMs`` (the time
  spent when the event was logged). Give the success outcome ``elapsed_ms`` too, so
  the log answers "how close was it" without a join.

``Deadline`` measures both on a monotonic clock, and ``timeout_rules`` declares the
rules of one operation::

    class QuoteTimedOut(TimedOut, name="shipping.quote.timed_out"):
        quote_id: QuoteId

    deadline = Deadline(2.0)
    ...
    logger.warning(QuoteTimedOut(quote_id=quote_id, **deadline.fields()))
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Annotated, TypedDict

from storylog.dimension import Dimension
from storylog.event import Event
from storylog.flows import EventTypes, Rule, exactly_one, response
from storylog.granularity import Granularity
from storylog.patterns.retry import AttemptFailed

__all__ = [
    "Deadline",
    "DeadlineMs",
    "ElapsedMs",
    "TimedOut",
    "TimeoutFields",
    "timeout_rules",
]

DeadlineMs = Annotated[
    int, Dimension("deadline_ms", description="Milliseconds allowed for the whole operation")
]
ElapsedMs = Annotated[
    int, Dimension("elapsed_ms", description="Milliseconds spent when the event was logged")
]


class TimedOut(Event, abstract=True, level=logging.WARNING, granularity=Granularity.MILESTONE):
    """The deadline passed before the operation finished.

    A timed-out attempt that is retried is not a ``TimedOut``: log the retry
    pattern's ``AttemptFailed`` with ``error_type="TimeoutError"`` instead.
    """

    deadline_ms: DeadlineMs
    elapsed_ms: ElapsedMs


class TimeoutFields(TypedDict):
    """The fields that ``TimedOut`` adds, as ``Deadline.fields()`` returns them."""

    deadline_ms: int
    elapsed_ms: int


def _ms(seconds: float) -> int:
    return round(seconds * 1000)


class Deadline:
    """A budget for one operation, measured on a monotonic clock from its creation.

    ``clock`` defaults to ``time.monotonic``; pass a fake one in tests.
    """

    def __init__(self, seconds: float, *, clock: Callable[[], float] = time.monotonic) -> None:
        if seconds <= 0:
            msg = "a deadline must be positive"
            raise ValueError(msg)
        self.seconds = seconds
        self._clock = clock
        self._start = clock()

    def elapsed(self) -> float:
        """Seconds since the operation started."""
        return self._clock() - self._start

    def remaining(self) -> float:
        """Seconds left before the deadline, never negative."""
        return max(0.0, self.seconds - self.elapsed())

    def expired(self) -> bool:
        """Whether the deadline has passed."""
        return self.elapsed() >= self.seconds

    @property
    def deadline_ms(self) -> int:
        """The whole budget in milliseconds."""
        return _ms(self.seconds)

    def elapsed_ms(self) -> int:
        """Milliseconds since the operation started."""
        return _ms(self.elapsed())

    def fields(self) -> TimeoutFields:
        """``deadline_ms`` and ``elapsed_ms``, the fields of a ``TimedOut`` event."""
        return {"deadline_ms": self.deadline_ms, "elapsed_ms": self.elapsed_ms()}


def timeout_rules(
    timed_out: type[TimedOut],
    *,
    succeeded: EventTypes,
    attempt_failed: type[AttemptFailed] | None = None,
) -> tuple[Rule, ...]:
    """The flow rules of one operation with a deadline within a case.

    - The operation ends exactly once: with one of ``succeeded`` or with ``timed_out``.
    - With ``attempt_failed``, every failed attempt is followed by another attempt
      or by an outcome, so a retry never trails off without an end.

    The rules are not the retry pattern's: running out of time is not the same as
    running out of attempts, and a timed-out operation may have had only one.
    """
    outcomes = succeeded if isinstance(succeeded, tuple) else (succeeded,)
    rules: list[Rule] = [exactly_one(*outcomes, timed_out)]
    if attempt_failed is not None:
        rules.insert(0, response(attempt_failed, (attempt_failed, *outcomes, timed_out)))
    return tuple(rules)
