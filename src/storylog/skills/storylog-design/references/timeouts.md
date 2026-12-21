<!-- Generated from docs/cookbook/timeouts.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Timeouts

A timeout is a failure with a clock. One attempt can time out and be retried; the whole operation can run out of time. Those are two different events: a timed-out attempt is a failed attempt like any other, and a passed deadline is an outcome.

The pattern ships with storylog, in `storylog.patterns.timeout`. This recipe fetches a shipping quote from a carrier, with a 2 second budget for the whole operation and at most 0.8 seconds per attempt. The code uses these imports:

```python
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Protocol

from storylog import Dimension, Event, Granularity, get_logger
from storylog.flows import Flow
from storylog.patterns.retry import AttemptFailed, error_type_of
from storylog.patterns.timeout import Deadline, ElapsedMs, TimedOut, timeout_rules
from storylog.testing import CapturedEvents
```

## Events and rules

```python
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
```

- **`QuoteAttemptFailed`** reuses the retry pattern's `AttemptFailed`, with `error_type="TimeoutError"`, and carries its case as a field because no hook logs it.
- **`TimedOut`** is WARNING and a milestone, because the caller can fall back to a flat rate (see Fallbacks). Pass `level=logging.ERROR` in the subclass if nothing can take over.
- **`deadline_ms` and `elapsed_ms`** are the pattern's dimensions. Both outcomes carry `elapsed_ms`, and the timeout carries the `deadline_ms` it missed, so the log answers "how close was it" without a join.
- **`timeout_rules`** returns the operation's rules: every failed attempt is followed by another attempt or an outcome, and the operation ends exactly once, answered or timed out. They are not the retry rules, because running out of time is not the same as running out of attempts.

## Code

```python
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
```

`Deadline` measures the operation on a monotonic clock from the moment it is created. `remaining()` gives each attempt what is left of the budget, and `fields()` gives the `TimedOut` event its `deadline_ms` and `elapsed_ms`. The clock and the sleep are parameters, which keeps the tests instant and exact.

## Tests

```python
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
```

The second test shows why the remaining budget matters: the last attempt gets the 200 ms that are left, not a full 800 ms.

## Pitfalls

- **One event for both kinds of timeout.** An attempt that times out is routine; a missed deadline is an outcome. Keep them apart, or nobody can tell retries from failures.
- **Durations from wall clock time.** Measure with a monotonic clock (`time.monotonic`, `time.perf_counter`); the time of day can jump.
- **Logging `timeout=True` on a generic failure.** Make the timeout its own outcome event, so it has its own level and its own count.
