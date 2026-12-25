from __future__ import annotations

import logging
from typing import Annotated

import pytest

from storylog import Dimension, Event, Granularity
from storylog.flows import Flow
from storylog.patterns.rejection import (
    Failed,
    HttpRoute,
    Rejected,
    StatusCode,
    is_client_error,
    outcome_rules,
)

CallId = Annotated[str, Dimension("call_id", object_type="call")]


class CallDone(Event, name="test.call.done"):
    call_id: CallId


class CallRefused(Rejected, name="test.call.refused"):
    call_id: CallId
    http_route: HttpRoute
    status_code: StatusCode


class CallBroke(Failed, name="test.call.broke"):
    call_id: CallId


FLOW = Flow(
    "call", case=CallId, rules=outcome_rules(CallDone, rejected=CallRefused, failed=CallBroke)
)

DONE = CallDone(call_id="c")
REFUSED = CallRefused(call_id="c", http_route="/x", status_code=422, error_type="ValueError")
BROKE = CallBroke(call_id="c", error_type="RuntimeError")


def check(*events: Event) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context: dict[str, object] = {}

    return [v.rule for v in FLOW.check([Seen(e) for e in events]).violations]


def test_levels_and_granularity_follow_the_pattern() -> None:
    assert (CallRefused.level, CallRefused.granularity) == (logging.INFO, Granularity.MILESTONE)
    assert (CallBroke.level, CallBroke.granularity) == (logging.ERROR, Granularity.MILESTONE)


def test_the_rules_accept_one_outcome() -> None:
    assert check(DONE) == []
    assert check(REFUSED) == []
    assert check(BROKE) == []


def test_the_rules_catch_two_outcomes() -> None:
    assert check(REFUSED, BROKE) == [
        "exactly_one(test.call.done | test.call.refused | test.call.broke)"
    ]


@pytest.mark.parametrize(
    ("status", "client"),
    [(200, False), (399, False), (400, True), (404, True), (499, True), (500, False)],
)
def test_client_errors_are_the_4xx(status: int, client: bool) -> None:
    assert is_client_error(status) is client
