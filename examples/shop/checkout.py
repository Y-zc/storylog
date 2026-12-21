"""The checkout journey: cart submitted, payment authorized (with retries), order placed."""

from __future__ import annotations

import uuid

import paymentsdk
import stamina

from shop.telemetry.context import OrderContext
from shop.telemetry.events import (
    CartSubmitted,
    OrderPlaced,
    PaymentAuthorizationExhausted,
    PaymentAuthorized,
    PaymentDeclined,
)
from shop.telemetry.flows import AUTHORIZATION_ATTEMPTS
from storylog import bind_context, get_logger
from storylog.patterns.retry import error_type_of

logger = get_logger(__name__)

PRICE_CENTS = 1_250


class CheckoutError(Exception):
    def __init__(self, order_id: str, reason: str) -> None:
        super().__init__(f"checkout of {order_id} failed: {reason}")
        self.order_id = order_id
        self.reason = reason


@stamina.retry(
    on=ConnectionError,
    attempts=AUTHORIZATION_ATTEMPTS,
    wait_initial=0.05,
    wait_max=0.2,
    wait_jitter=0.05,
)
def authorize(gateway: paymentsdk.Gateway, amount_cents: int) -> None:
    gateway.authorize(amount_cents)


def checkout(customer_id: str, items: list[str], gateway: paymentsdk.Gateway) -> str:
    """Place an order and return its id."""
    logger.info(CartSubmitted(customer_id=customer_id, item_count=len(items)))

    order_id = f"o-{uuid.uuid4().hex[:8]}"
    amount_cents = PRICE_CENTS * len(items)
    with bind_context(OrderContext(order_id=order_id)):
        try:
            authorize(gateway, amount_cents)
        except paymentsdk.DeclinedError as declined:
            logger.warning(
                PaymentDeclined(
                    order_id=order_id,
                    payment_provider=gateway.provider,
                    decline_reason=str(declined),
                )
            )
            raise CheckoutError(order_id, "declined") from declined
        except ConnectionError as error:
            logger.error(
                PaymentAuthorizationExhausted(
                    order_id=order_id,
                    payment_provider=gateway.provider,
                    attempt=AUTHORIZATION_ATTEMPTS,
                    error_type=error_type_of(error),
                )
            )
            raise CheckoutError(order_id, "provider unavailable") from error

        logger.info(
            PaymentAuthorized(
                order_id=order_id,
                amount_cents=amount_cents,
                currency="EUR",
                payment_provider=gateway.provider,
            )
        )
        logger.info(OrderPlaced(order_id=order_id, customer_id=customer_id, item_count=len(items)))
    return order_id
