"""Retry instrumentation: stamina logs a typed event for every scheduled retry."""

import stamina

from shop.checkout import authorize
from shop.telemetry.events import PaymentAuthorizationAttemptFailed
from storylog.patterns.retry import StaminaRetryHook

RETRY_HOOK = StaminaRetryHook({authorize: PaymentAuthorizationAttemptFailed})


def install_retry_hooks() -> None:
    stamina.instrumentation.set_on_retry_hooks([RETRY_HOOK])
