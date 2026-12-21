"""Recipe: a deadline across attempts that may each time out."""

from __future__ import annotations

# --8<-- [start:imports]
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Protocol

from storylog import Dimension, Event, Granularity, get_logger
from storylog.flows import Flow
from storylog.patterns.retry import AttemptFailed, error_type_of
from storylog.patterns.timeout import Deadline, ElapsedMs, TimedOut, timeout_rules
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
QuoteId = Annotated[str, Dimension("quote_id", object_type="quote", high_cardinality=True)]


class QuoteAttemptFailed(AttemptFailed, name="shipping.quote.attempt_failed"):
    quote_id: QuoteId


class QuoteReceived(Event, name="shipping.quote.received", granularity=Granularity.MILESTONE):
    quote_id: QuoteId
    elapsed_ms: ElapsedMs


class QuoteTimedOut(TimedOut, name="shipping.quote.timed_out"):
    """WARNING and MILESTONE, inherited: the caller falls back to a flat rate.

    Fields: deadline_ms, elapsed_ms, and the case.
    """

    quote_id: QuoteId


shipping_quote = Flow(
    "shipping_quote",
    case=QuoteId,
    rules=timeout_rules(QuoteTimedOut, succeeded=QuoteReceived, attempt_failed=QuoteAttemptFailed),
)
# --8<-- [end:events]


# --8<-- [start:code]
class Carrier(Protocol):
    def quote(self, quote_id: str, *, timeout: float) -> Decimal: ...


logger = get_logger(__name__)

DEADLINE = 2.0  # seconds for the whole quote, retries included
ATTEMPT_TIMEOUT = 0.8
RETRY_DELAY = 0.1


def ms(seconds: float) -> int:
    return round(seconds * 1000)


def fetch_quote(
    carrier: Carrier,
    quote_id: str,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Decimal | None:
    """The carrier's price, or None when the deadline passes first."""
    deadline = Deadline(DEADLINE, clock=clock)
    attempt = 0
    while True:
        attempt += 1
        try:
            price = carrier.quote(quote_id, timeout=min(ATTEMPT_TIMEOUT, deadline.remaining()))
        except TimeoutError as error:
            if deadline.remaining() <= RETRY_DELAY:
                logger.warning(QuoteTimedOut(quote_id=quote_id, **deadline.fields()))
                return None
            failed = QuoteAttemptFailed(
                quote_id=quote_id,
                attempt=attempt,
                error_type=error_type_of(error),
                retry_delay_ms=ms(RETRY_DELAY),
            )
            logger.info(failed)
            sleep(RETRY_DELAY)
        else:
            logger.info(QuoteReceived(quote_id=quote_id, elapsed_ms=deadline.elapsed_ms()))
            return price


# --8<-- [end:code]


# --8<-- [start:tests]
class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class SlowCarrier:
    """Times out on the first ``slow_attempts`` calls, then answers in 50 ms."""

    def __init__(self, clock: FakeClock, *, slow_attempts: int) -> None:
        self.clock = clock
        self.slow_attempts = slow_attempts

    def quote(self, quote_id: str, *, timeout: float) -> Decimal:
        if self.slow_attempts > 0:
            self.slow_attempts -= 1
            self.clock.sleep(timeout)
            raise TimeoutError
        self.clock.sleep(0.05)
        return Decimal("4.95")


def test_one_slow_attempt(events: CapturedEvents) -> None:
    clock = FakeClock()
    carrier = SlowCarrier(clock, slow_attempts=1)

    assert fetch_quote(carrier, "q-1", clock=clock, sleep=clock.sleep) == Decimal("4.95")

    events.assert_conforms(shipping_quote)
    assert events.of(QuoteReceived) == [QuoteReceived(quote_id="q-1", elapsed_ms=950)]


def test_the_deadline_passes(events: CapturedEvents) -> None:
    clock = FakeClock()
    carrier = SlowCarrier(clock, slow_attempts=10)

    assert fetch_quote(carrier, "q-2", clock=clock, sleep=clock.sleep) is None

    events.assert_conforms(shipping_quote)
    assert events.names() == [
        "shipping.quote.attempt_failed",  # 0.8 s, then a 0.1 s pause
        "shipping.quote.attempt_failed",  # 0.8 s, then a 0.1 s pause
        "shipping.quote.timed_out",  # the last attempt gets the 0.2 s that are left
    ]
    assert events.of(QuoteTimedOut) == [
        QuoteTimedOut(quote_id="q-2", deadline_ms=2000, elapsed_ms=2000)
    ]


# --8<-- [end:tests]
