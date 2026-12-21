from __future__ import annotations

import logging
from typing import Annotated

import pytest

from storylog import Dimension, Event, Granularity
from storylog.flows import Flow
from storylog.patterns.retry import AttemptFailed
from storylog.patterns.timeout import Deadline, TimedOut, timeout_rules
from storylog.testing import CapturedEvents

CallId = Annotated[str, Dimension("call_id", object_type="call")]


class CallAttemptFailed(AttemptFailed, name="test.call.attempt_failed"):
    call_id: CallId


class CallAnswered(Event, name="test.call.answered"):
    call_id: CallId


class CallCached(Event, name="test.call.cached"):
    call_id: CallId


class CallTimedOut(TimedOut, name="test.call.timed_out"):
    call_id: CallId


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_timed_out_is_a_warning_milestone() -> None:
    assert CallTimedOut.level == logging.WARNING
    assert CallTimedOut.granularity is Granularity.MILESTONE


def test_a_deadline_measures_from_its_creation() -> None:
    clock = FakeClock()
    deadline = Deadline(2.0, clock=clock)
    clock.now += 0.75

    assert deadline.elapsed() == pytest.approx(0.75)
    assert deadline.remaining() == pytest.approx(1.25)
    assert not deadline.expired()
    assert deadline.fields() == {"deadline_ms": 2000, "elapsed_ms": 750}


def test_a_passed_deadline_has_nothing_left() -> None:
    clock = FakeClock()
    deadline = Deadline(1.0, clock=clock)
    clock.now += 1.5

    assert deadline.expired()
    assert deadline.remaining() == 0.0
    assert deadline.elapsed_ms() == 1500


def test_a_deadline_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        Deadline(0)


FLOW = Flow(
    "call",
    case=CallId,
    rules=timeout_rules(
        CallTimedOut, succeeded=(CallAnswered, CallCached), attempt_failed=CallAttemptFailed
    ),
)


def failed(attempt: int) -> CallAttemptFailed:
    return CallAttemptFailed(
        call_id="c-1", attempt=attempt, error_type="TimeoutError", retry_delay_ms=100
    )


def timed_out() -> CallTimedOut:
    return CallTimedOut(call_id="c-1", deadline_ms=1000, elapsed_ms=1000)


def check(*events: Event) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context: dict[str, object] = {}

    return [v.rule for v in FLOW.check([Seen(e) for e in events]).violations]


ONE_OUTCOME = "exactly_one(test.call.answered | test.call.cached | test.call.timed_out)"


def test_the_rules_accept_a_finished_operation() -> None:
    assert check(CallAnswered(call_id="c-1")) == []
    assert check(CallCached(call_id="c-1")) == []
    assert check(failed(1), CallAnswered(call_id="c-1")) == []
    assert check(failed(1), failed(2), timed_out()) == []
    assert check(timed_out()) == []


def test_the_rules_catch_an_operation_without_one_outcome() -> None:
    assert check(failed(1)) == [
        "response(test.call.attempt_failed, test.call.attempt_failed | test.call.answered | "
        "test.call.cached | test.call.timed_out)",
        ONE_OUTCOME,
    ]
    assert check(CallAnswered(call_id="c-1"), timed_out()) == [ONE_OUTCOME]
    assert check(CallAnswered(call_id="c-1"), CallAnswered(call_id="c-1")) == [ONE_OUTCOME]


def test_the_rules_without_attempts() -> None:
    rules = timeout_rules(CallTimedOut, succeeded=CallAnswered)
    assert [str(rule) for rule in rules] == [
        "exactly_one(test.call.answered | test.call.timed_out)"
    ]


def test_the_events_are_logged_and_captured(events: CapturedEvents) -> None:
    clock = FakeClock()
    deadline = Deadline(0.5, clock=clock)
    clock.now += 0.5
    logging.getLogger("test").warning(CallTimedOut(call_id="c-9", **deadline.fields()))

    assert events.of(CallTimedOut) == [CallTimedOut(call_id="c-9", deadline_ms=500, elapsed_ms=500)]
