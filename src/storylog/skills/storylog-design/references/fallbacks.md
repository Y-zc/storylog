<!-- Generated from docs/cookbook/fallbacks.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Fallbacks

A fallback answers when the primary source cannot: a cached exchange rate when the rates API is down, a flat shipping rate when the carrier times out. The service stays up, and the logs should still say which answers were degraded and why.

The code uses these imports:

```python
import logging
from decimal import Decimal
from typing import Annotated, Protocol

import pytest

from storylog import Dimension, Event, Granularity, get_logger
from storylog.flows import Flow, at_most, exactly_one, precedence
from storylog.patterns.retry import ErrorType, error_type_of
from storylog.testing import CapturedEvents
```

## Events and rules

```python
ConversionId = Annotated[
    str, Dimension("conversion_id", object_type="conversion", high_cardinality=True)
]
CurrencyPair = Annotated[str, Dimension("currency_pair", description="Such as EUR/USD")]
Fallback = Annotated[str, Dimension("fallback", description="Which fallback was used")]
AnsweredBy = Annotated[str, Dimension("answered_by", description="live or a fallback's name")]


class RateFallbackUsed(Event, name="fx.rate.fallback_used", level=logging.WARNING):
    conversion_id: ConversionId
    currency_pair: CurrencyPair
    fallback: Fallback
    error_type: ErrorType  # why the primary failed; shared with the retry pattern


class RateFound(Event, name="fx.rate.found", granularity=Granularity.MILESTONE):
    conversion_id: ConversionId
    currency_pair: CurrencyPair
    answered_by: AnsweredBy  # the outcome says where it came from


class RateUnavailable(
    Event, name="fx.rate.unavailable", level=logging.ERROR, granularity=Granularity.MILESTONE
):
    conversion_id: ConversionId
    currency_pair: CurrencyPair
    error_type: ErrorType


fx_rate = Flow(
    "fx_rate",
    case=ConversionId,
    rules=(
        exactly_one(RateFound, RateUnavailable),
        at_most(RateFallbackUsed, 1),
        precedence(RateFallbackUsed, RateUnavailable),  # give up only after the fallback
    ),
)
```

- **`fx.rate.fallback_used` is a WARNING step.** It records why the primary failed (`error_type`, shared with the retry pattern) and which fallback was used. Fallbacks have short fixed names: `cache`, `flat_rate`, `default`.
- **The outcome says where the answer came from.** `RateFound.answered_by` makes "how many answers came from the cache today" a count over one event, without pairing events.
- **Giving up is its own event,** at ERROR: `fx.rate.unavailable`.
- **The rules** say a conversion ends one way, uses the fallback at most once, and only gives up after trying it.

## Code

```python
class Rates(Protocol):
    def rate(self, pair: str) -> Decimal: ...


logger = get_logger(__name__)


def find_rate(conversion_id: str, pair: str, *, live: Rates, cache: Rates) -> Decimal:
    try:
        rate = live.rate(pair)
    except ConnectionError as error:
        fallback = RateFallbackUsed(
            conversion_id=conversion_id,
            currency_pair=pair,
            fallback="cache",
            error_type=error_type_of(error),
        )
        logger.warning(fallback)
    else:
        logger.info(RateFound(conversion_id=conversion_id, currency_pair=pair, answered_by="live"))
        return rate

    try:
        rate = cache.rate(pair)
    except KeyError as error:
        unavailable = RateUnavailable(
            conversion_id=conversion_id, currency_pair=pair, error_type=error_type_of(error)
        )
        logger.error(unavailable)
        raise
    logger.info(RateFound(conversion_id=conversion_id, currency_pair=pair, answered_by="cache"))
    return rate
```

## Tests

```python
class LiveRates:
    def __init__(self, *, up: bool) -> None:
        self.up = up

    def rate(self, pair: str) -> Decimal:
        if not self.up:
            raise ConnectionError("rates API unreachable")
        return Decimal("1.0841")


class CachedRates:
    def __init__(self, rates: dict[str, Decimal]) -> None:
        self.rates = rates

    def rate(self, pair: str) -> Decimal:
        return self.rates[pair]


def test_the_cache_answers_when_the_api_is_down(events: CapturedEvents) -> None:
    cache = CachedRates({"EUR/USD": Decimal("1.0830")})

    rate = find_rate("cv-1", "EUR/USD", live=LiveRates(up=False), cache=cache)

    assert rate == Decimal("1.0830")
    events.assert_conforms(fx_rate)
    assert events.names() == ["fx.rate.fallback_used", "fx.rate.found"]
    assert [found.answered_by for found in events.of(RateFound)] == ["cache"]


def test_no_answer_at_all(events: CapturedEvents) -> None:
    with pytest.raises(KeyError):
        find_rate("cv-2", "EUR/JPY", live=LiveRates(up=False), cache=CachedRates({}))

    events.assert_conforms(fx_rate)
    assert events.names() == ["fx.rate.fallback_used", "fx.rate.unavailable"]
```

## Pitfalls

- **A silent fallback.** If the outcome looks the same either way, a dead primary goes unnoticed for weeks. Log the fallback and mark the outcome.
- **An ERROR for a handled failure.** The user got an answer; nothing needs fixing right now. WARNING says "look if it keeps happening".
- **Chains of fallbacks in one event.** If there are several fallbacks, log `fallback_used` once per fallback tried, and raise the `at_most` limit to match.
