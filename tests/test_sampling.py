from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from shop.telemetry.context import RequestContext
from shop.telemetry.dimensions import CorrelationId
from shop.telemetry.events import CartSubmitted, PaymentAuthorizationAttemptFailed

from storylog import CaseSampler, EventFilter, Granularity, bind_context, get_logger
from storylog.sampling import case_score

FAILED = PaymentAuthorizationAttemptFailed(attempt=1, error_type="TimeoutError", retry_delay_ms=10)


def test_case_score_is_stable_and_spread() -> None:
    assert case_score("req-1") == case_score("req-1")
    scores = [case_score(f"req-{n}") for n in range(2000)]
    assert all(0 <= s < 1 for s in scores)
    assert 0.45 < sum(s < 0.5 for s in scores) / len(scores) < 0.55


def test_milestones_are_always_kept() -> None:
    sampler = CaseSampler(CorrelationId, rates={Granularity.STEP: 0.0, Granularity.DETAIL: 0.0})
    assert sampler.keep(CartSubmitted(customer_id="c", item_count=1), {"correlation_id": "x"})
    assert not sampler.keep(FAILED, {"correlation_id": "x"})


def test_a_kept_detail_implies_kept_steps() -> None:
    sampler = CaseSampler(CorrelationId, rates={Granularity.STEP: 0.5, Granularity.DETAIL: 0.2})
    for n in range(500):
        case = f"req-{n}"
        if sampler.keeps(case, Granularity.DETAIL):
            assert sampler.keeps(case, Granularity.STEP)


def test_events_without_a_case_are_kept() -> None:
    sampler = CaseSampler(CorrelationId, rates={Granularity.DETAIL: 0.0})
    assert sampler.keep(FAILED, {})


@pytest.mark.parametrize(
    "rates",
    [
        {Granularity.MILESTONE: 0.5},
        {Granularity.STEP: 0.1, Granularity.DETAIL: 0.5},
        {Granularity.DETAIL: 1.5},
    ],
)
def test_invalid_rates(rates: dict[Granularity, float]) -> None:
    with pytest.raises(ValueError, match=r"milestones|details|between"):
        CaseSampler(CorrelationId, rates=rates)


class ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def sampled() -> Iterator[ListHandler]:
    logger = logging.getLogger("test_sampling")
    handler = ListHandler()
    handler.addFilter(
        EventFilter(sampler=CaseSampler(CorrelationId, rates={Granularity.DETAIL: 0.0}))
    )
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    yield handler
    logger.removeHandler(handler)


def test_event_filter_drops_sampled_tiers(sampled: ListHandler) -> None:
    logger = get_logger("test_sampling")
    with bind_context(RequestContext(correlation_id="req-1")):
        logger.info(CartSubmitted(customer_id="c", item_count=1))
        logger.info(FAILED)
    assert sampled.messages == ["cart.submitted"]


def test_a_sampler_from_plain_values() -> None:
    by_name = CaseSampler("correlation_id", rates={"step": 0.5, "detail": 0.2})
    by_type = CaseSampler(CorrelationId, rates={Granularity.STEP: 0.5, Granularity.DETAIL: 0.2})
    assert by_name.case.name == "correlation_id"
    assert by_name.rates == by_type.rates
    context = {"correlation_id": "req-7"}
    assert by_name.keep(FAILED, context) == by_type.keep(FAILED, context)


def test_an_unknown_tier_name_is_named() -> None:
    with pytest.raises(ValueError, match="unknown granularity 'details'"):
        CaseSampler("correlation_id", rates={"details": 0.1})
