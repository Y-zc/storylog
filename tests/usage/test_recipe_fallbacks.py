"""Recipe: answering from a fallback when the primary source fails."""

from __future__ import annotations

# --8<-- [start:imports]
import logging
from decimal import Decimal
from typing import Annotated, Protocol

import pytest

from storylog import Dimension, Event, Granularity, get_logger
from storylog.flows import Flow, at_most, exactly_one, precedence
from storylog.patterns.retry import ErrorType, error_type_of
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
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
# --8<-- [end:events]


# --8<-- [start:code]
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


# --8<-- [end:code]


# --8<-- [start:tests]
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


# --8<-- [end:tests]


def test_the_live_answer(events: CapturedEvents) -> None:
    find_rate("cv-3", "EUR/USD", live=LiveRates(up=True), cache=CachedRates({}))
    events.assert_conforms(fx_rate)
    assert events.names() == ["fx.rate.found"]
