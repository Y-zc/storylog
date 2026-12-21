import logging

import pytest
from shop.telemetry.context import RequestContext
from shop.telemetry.events import CartSubmitted, PaymentDeclined

from storylog import Event, bind_context, get_logger
from storylog.testing import CapturedEvents, capture_events

logger = get_logger(__name__)
DECLINED = PaymentDeclined(order_id="o-1", payment_provider="adyen", decline_reason="fraud")


def test_fixture_captures_events_in_order(events: CapturedEvents) -> None:
    logger.info(CartSubmitted(customer_id="c-1", item_count=1))
    logger.warning(DECLINED)
    logging.getLogger(__name__).info("not an event")

    assert events.names() == ["cart.submitted", "payment.declined"]
    assert events.of(PaymentDeclined) == [DECLINED]
    assert len(events.of(Event)) == 2
    assert [c.level for c in events.captured] == [logging.INFO, logging.WARNING]
    assert {c.logger for c in events.captured} == {__name__}


def test_fixture_records_the_bound_context(events: CapturedEvents) -> None:
    with bind_context(RequestContext(correlation_id="req-1")):
        logger.warning(DECLINED)
    logger.warning(DECLINED)

    assert [c.context for c in events.captured] == [{"correlation_id": "req-1"}, {}]


def test_level_mismatches_are_collected() -> None:
    with capture_events() as captured:
        logger.info(DECLINED)
    [mismatch] = captured.level_mismatches()
    assert mismatch.level == logging.INFO


def test_clear(events: CapturedEvents) -> None:
    logger.info(CartSubmitted(customer_id="c-1", item_count=1))
    events.clear()
    assert len(events) == 0


def test_capture_restores_the_logger() -> None:
    root = logging.getLogger()
    before = (root.level, list(root.handlers))
    with capture_events(level=logging.WARNING) as captured:
        logger.info(CartSubmitted(customer_id="c-1", item_count=1))
    assert len(captured) == 0
    assert (root.level, list(root.handlers)) == before


def test_assert_conforms_reports_broken_cases(events: CapturedEvents) -> None:
    from shop.telemetry.events import OrderPlaced
    from shop.telemetry.flows import checkout

    with bind_context(RequestContext(correlation_id="req-9")):
        logger.info(OrderPlaced(order_id="o-1", customer_id="c-1", item_count=1))
    with pytest.raises(AssertionError, match="init"):
        events.assert_conforms(checkout)


def test_assert_conforms_needs_a_case(events: CapturedEvents) -> None:
    from shop.telemetry.flows import checkout

    with pytest.raises(AssertionError, match="no case"):
        events.assert_conforms(checkout)
