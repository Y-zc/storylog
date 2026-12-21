import logging

from shop.telemetry.dimensions import (
    AmountCents,
    Currency,
    DeclineReason,
    OrderId,
    PaymentProvider,
)
from storylog import Event, Granularity
from storylog.patterns.retry import AttemptFailed, RetriesExhausted


class PaymentAuthorized(Event, name="payment.authorized"):
    order_id: OrderId
    amount_cents: AmountCents
    currency: Currency
    payment_provider: PaymentProvider


class PaymentDeclined(
    Event, name="payment.declined", level=logging.WARNING, granularity=Granularity.MILESTONE
):
    order_id: OrderId
    payment_provider: PaymentProvider
    decline_reason: DeclineReason


class PaymentAuthorizationAttemptFailed(AttemptFailed, name="payment.authorization.attempt_failed"):
    """Logged by the stamina hook; the order id comes from the bound OrderContext."""


class PaymentAuthorizationExhausted(RetriesExhausted, name="payment.authorization.exhausted"):
    order_id: OrderId
    payment_provider: PaymentProvider


class PaymentRefunded(Event, name="payment.refunded", granularity=Granularity.MILESTONE):
    order_id: OrderId
    amount_cents: AmountCents
    currency: Currency
