"""The shop's events, one module per concept."""

from shop.telemetry.events.orders import CartSubmitted, OrderPlaced
from shop.telemetry.events.payments import (
    PaymentAuthorizationAttemptFailed,
    PaymentAuthorizationExhausted,
    PaymentAuthorized,
    PaymentDeclined,
    PaymentRefunded,
)

__all__ = [
    "CartSubmitted",
    "OrderPlaced",
    "PaymentAuthorizationAttemptFailed",
    "PaymentAuthorizationExhausted",
    "PaymentAuthorized",
    "PaymentDeclined",
    "PaymentRefunded",
]
