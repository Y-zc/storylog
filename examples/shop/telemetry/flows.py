"""The shop's flows: what may happen within a request, and within a payment."""

from shop.telemetry.dimensions import CorrelationId, OrderId
from shop.telemetry.events import (
    CartSubmitted,
    OrderPlaced,
    PaymentAuthorizationAttemptFailed,
    PaymentAuthorizationExhausted,
    PaymentAuthorized,
    PaymentDeclined,
)
from storylog.flows import Flow, exactly_one, init, precedence, succession
from storylog.patterns.retry import retry_rules

AUTHORIZATION_ATTEMPTS = 3
"""The retry budget for payment authorization. Part of the flow, so the code reads it here."""

checkout = Flow(
    "checkout",
    case=CorrelationId,
    rules=(
        init(CartSubmitted),
        exactly_one(OrderPlaced, PaymentDeclined, PaymentAuthorizationExhausted),
        precedence(PaymentAuthorized, OrderPlaced),
    ),
)

payment = Flow(
    "payment",
    case=OrderId,
    rules=(
        retry_rules(
            PaymentAuthorizationAttemptFailed,
            succeeded=(PaymentAuthorized, PaymentDeclined),
            exhausted=PaymentAuthorizationExhausted,
            max_attempts=AUTHORIZATION_ATTEMPTS,
        ),
        exactly_one(PaymentAuthorized, PaymentDeclined, PaymentAuthorizationExhausted),
        succession(PaymentAuthorized, OrderPlaced),
    ),
)
