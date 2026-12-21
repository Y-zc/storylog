"""The shop example's own tests: what a user of storylog would write."""

from collections.abc import Iterator

import pytest
import stamina
from paymentsdk import Gateway
from shop.checkout import CheckoutError, checkout
from shop.resilience import install_retry_hooks
from shop.telemetry.context import RequestContext
from shop.telemetry.events import (
    OrderPlaced,
    PaymentAuthorizationAttemptFailed,
    PaymentAuthorizationExhausted,
    PaymentDeclined,
)
from shop.telemetry.flows import AUTHORIZATION_ATTEMPTS, payment
from shop.telemetry.flows import checkout as checkout_flow

from storylog import bind_context
from storylog.checks import check_package
from storylog.testing import CapturedEvents


@pytest.fixture(autouse=True)
def fast_retries() -> Iterator[None]:
    install_retry_hooks()
    with stamina.set_testing(True, attempts=AUTHORIZATION_ATTEMPTS):
        yield
    stamina.instrumentation.set_on_retry_hooks(None)


def gateway(outages: int = 0) -> Gateway:
    return Gateway("adyen", limit_cents=10_000, outages=outages)


def test_happy_path(events: CapturedEvents) -> None:
    with bind_context(RequestContext(correlation_id="req-1")):
        order_id = checkout("c-1", ["book", "mug"], gateway())

    assert events.trace(checkout_flow, "req-1") == [
        "cart.submitted",
        "payment.authorized",
        "order.placed",
    ]
    assert events.of(OrderPlaced) == [
        OrderPlaced(order_id=order_id, customer_id="c-1", item_count=2)
    ]
    events.assert_conforms(checkout_flow)
    events.assert_conforms(payment)


def test_recovered_outage(events: CapturedEvents) -> None:
    with bind_context(RequestContext(correlation_id="req-2")):
        order_id = checkout("c-1", ["book"], gateway(outages=2))

    assert events.trace(payment, order_id) == [
        "payment.authorization.attempt_failed",
        "payment.authorization.attempt_failed",
        "payment.authorized",
        "order.placed",
    ]
    assert [e.attempt for e in events.of(PaymentAuthorizationAttemptFailed)] == [1, 2]
    events.assert_conforms(payment)


def test_exhausted_retries(events: CapturedEvents) -> None:
    with (
        bind_context(RequestContext(correlation_id="req-3")),
        pytest.raises(CheckoutError) as raised,
    ):
        checkout("c-1", ["book"], gateway(outages=5))

    assert events.of(PaymentAuthorizationExhausted) == [
        PaymentAuthorizationExhausted(
            order_id=raised.value.order_id,
            payment_provider="adyen",
            attempt=AUTHORIZATION_ATTEMPTS,
            error_type="ConnectionError",
        )
    ]
    events.assert_conforms(checkout_flow)
    events.assert_conforms(payment)


def test_declined_payment(events: CapturedEvents) -> None:
    with (
        bind_context(RequestContext(correlation_id="req-4")),
        pytest.raises(CheckoutError) as raised,
    ):
        checkout("c-1", ["tv"] * 20, gateway())

    assert events.of(PaymentDeclined) == [
        PaymentDeclined(
            order_id=raised.value.order_id,
            payment_provider="adyen",
            decline_reason="limit_exceeded",
        )
    ]
    assert not events.of(OrderPlaced)
    events.assert_conforms(checkout_flow)


def test_taxonomy() -> None:
    report = check_package(
        "shop",
        taxonomy="shop.telemetry",
        unlogged={
            "payment.authorization.attempt_failed": "logged by the stamina retry hook",
            "payment.refunded": "logged by the refund worker, not part of this example",
        },
    )
    assert not report.findings, report.format()
