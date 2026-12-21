from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

import pytest
import stamina

from storylog import Dimension, Event, bind_context
from storylog.flows import Flow
from storylog.patterns.retry import (
    AttemptFailed,
    RetriesExhausted,
    StaminaRetryHook,
    error_type_of,
    retry_rules,
)
from storylog.testing import CapturedEvents

JobId = Annotated[str, Dimension("job_id", object_type="job")]


class FetchFailed(AttemptFailed, name="test.fetch.attempt_failed"):
    pass


class FetchExhausted(RetriesExhausted, name="test.fetch.exhausted"):
    job_id: JobId


class Fetched(Event, name="test.fetched"):
    job_id: JobId


FLOW = Flow(
    "fetch",
    case=JobId,
    rules=retry_rules(FetchFailed, succeeded=Fetched, exhausted=FetchExhausted, max_attempts=3),
)


def failed(attempt: int) -> FetchFailed:
    return FetchFailed(attempt=attempt, error_type="TimeoutError", retry_delay_ms=10)


def check(*events: Event) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context = {"job_id": "j"}

    return [v.rule for v in FLOW.check([Seen(e) for e in events]).violations]


def test_levels_and_granularity_follow_the_pattern() -> None:
    assert FetchFailed.level == 20
    assert FetchExhausted.level == 40
    assert FetchFailed.granularity.name == "DETAIL"
    assert FetchExhausted.granularity.name == "MILESTONE"


def test_retry_rules_accept_the_normal_stories() -> None:
    assert check(Fetched(job_id="j")) == []
    assert check(failed(1), Fetched(job_id="j")) == []
    exhausted = FetchExhausted(job_id="j", attempt=3, error_type="TimeoutError")
    assert check(failed(1), failed(2), exhausted) == []


def test_retry_rules_catch_broken_stories() -> None:
    assert check(failed(1)) == [
        "response(test.fetch.attempt_failed, test.fetch.attempt_failed | test.fetched | "
        "test.fetch.exhausted)"
    ]
    assert "at_most(test.fetch.attempt_failed, 2)" in check(
        failed(1), failed(2), failed(3), Fetched(job_id="j")
    )
    exhausted = FetchExhausted(job_id="j", attempt=3, error_type="TimeoutError")
    assert "precedence(test.fetch.attempt_failed, test.fetch.exhausted)" in check(exhausted)


def test_error_type_of() -> None:
    assert error_type_of(TimeoutError()) == "TimeoutError"
    assert error_type_of(QuotaError()) == f"{__name__}.QuotaError"


class QuotaError(Exception):
    pass


@stamina.retry(on=ConnectionError, attempts=3)
def fetch(outages: list[int]) -> str:
    if outages[0] > 0:
        outages[0] -= 1
        msg = "down"
        raise ConnectionError(msg)
    return "ok"


@pytest.fixture
def hooked() -> Iterator[None]:
    stamina.instrumentation.set_on_retry_hooks([StaminaRetryHook({fetch: FetchFailed})])
    with stamina.set_testing(True, attempts=3):
        yield
    stamina.instrumentation.set_on_retry_hooks(None)


@pytest.mark.usefixtures("hooked")
def test_stamina_hook_logs_one_event_per_scheduled_retry(events: CapturedEvents) -> None:
    with bind_context(_JobContext(job_id="j-1")):
        assert fetch([2]) == "ok"

    assert events.of(FetchFailed) == [
        FetchFailed(attempt=1, error_type="ConnectionError", retry_delay_ms=0),
        FetchFailed(attempt=2, error_type="ConnectionError", retry_delay_ms=0),
    ]
    assert {c.logger for c in events.captured} == {f"{__name__}.fetch"}
    assert all(c.context == {"job_id": "j-1"} for c in events.captured)


def test_hook_rejects_events_it_cannot_fill() -> None:
    class NeedsJob(AttemptFailed, name="test.needs_job"):
        job_id: JobId

    with pytest.raises(ValueError, match="job_id"):
        StaminaRetryHook({"anything": NeedsJob})


def test_hook_accepts_stamina_names() -> None:
    hook = StaminaRetryHook({f"{__name__}.fetch": FetchFailed})
    hook(_Details(name="somewhere.else"))  # not mapped: ignored without error


class _Details:
    def __init__(self, name: str) -> None:
        self.name = name
        self.retry_num = 1
        self.wait_for = 0.0
        self.caused_by: BaseException = ConnectionError()


from storylog import LogContext  # noqa: E402


class _JobContext(LogContext):
    job_id: JobId
