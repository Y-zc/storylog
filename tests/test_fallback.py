from __future__ import annotations

import logging
from typing import Annotated

import pytest

from storylog import Dimension, Event, Granularity
from storylog.flows import Flow
from storylog.patterns.fallback import (
    PRIMARY,
    AnsweredBy,
    FallbackUsed,
    Unavailable,
    fallback_rules,
)

LookupId = Annotated[str, Dimension("lookup_id", object_type="lookup")]


class LookupFallbackUsed(FallbackUsed, name="test.lookup.fallback_used"):
    pass


class LookupAnswered(Event, name="test.lookup.answered"):
    lookup_id: LookupId
    answered_by: AnsweredBy


class LookupUnavailable(Unavailable, name="test.lookup.unavailable"):
    lookup_id: LookupId


FLOW = Flow(
    "lookup",
    case=LookupId,
    rules=fallback_rules(
        LookupFallbackUsed, answered=LookupAnswered, unavailable=LookupUnavailable
    ),
)


def used(fallback: str = "cache") -> LookupFallbackUsed:
    return LookupFallbackUsed(fallback=fallback, error_type="ConnectionError")


def answered(by: str) -> LookupAnswered:
    return LookupAnswered(lookup_id="l", answered_by=by)


UNAVAILABLE = LookupUnavailable(lookup_id="l", error_type="KeyError")


def check(*events: Event, flow: Flow = FLOW) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context = {"lookup_id": "l"}

    return [v.rule for v in flow.check([Seen(e) for e in events]).violations]


def test_levels_and_granularity_follow_the_pattern() -> None:
    assert LookupFallbackUsed.level == logging.WARNING
    assert LookupFallbackUsed.granularity is Granularity.STEP
    assert LookupUnavailable.level == logging.ERROR
    assert LookupUnavailable.granularity is Granularity.MILESTONE


def test_the_rules_accept_the_normal_stories() -> None:
    assert check(answered(PRIMARY)) == []
    assert check(used(), answered("cache")) == []
    assert check(used(), UNAVAILABLE) == []


def test_the_rules_catch_broken_stories() -> None:
    assert check(UNAVAILABLE) == ["precedence(test.lookup.fallback_used, test.lookup.unavailable)"]
    assert check(used(), used("default"), answered("default")) == [
        "at_most(test.lookup.fallback_used, 1)"
    ]
    assert check(used()) == ["exactly_one(test.lookup.answered | test.lookup.unavailable)"]


def test_several_fallbacks() -> None:
    flow = Flow(
        "lookup",
        case=LookupId,
        rules=fallback_rules(
            LookupFallbackUsed,
            answered=LookupAnswered,
            unavailable=LookupUnavailable,
            max_fallbacks=2,
        ),
    )
    assert check(used(), used("default"), answered("default"), flow=flow) == []


def test_at_least_one_fallback() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        fallback_rules(
            LookupFallbackUsed,
            answered=LookupAnswered,
            unavailable=LookupUnavailable,
            max_fallbacks=0,
        )
