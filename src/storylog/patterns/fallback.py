"""Fallbacks: what to log when another source answers for a failed one.

A fallback keeps the service up: a cached exchange rate when the rates API is
down, a flat shipping rate when the carrier times out. The logs should still say
which answers were degraded and why.

The pattern has two abstract events and two dimensions:

- ``FallbackUsed`` (WARNING, step): the primary failed and a fallback is tried.
  It says why (``error_type``, shared with the retry pattern) and which fallback.
- ``Unavailable`` (ERROR, milestone): no source could answer, fallbacks included.
- ``Fallback`` (a short fixed name such as ``cache``, ``flat_rate`` or
  ``default``) and ``AnsweredBy`` (``primary`` or a fallback's name). Give the
  success outcome ``answered_by``, so "how many answers came from the cache" is a
  count over one event.

Subclass the events per operation, add the case, and declare the rules with
``fallback_rules``::

    class RateFallbackUsed(FallbackUsed, name="fx.rate.fallback_used"):
        conversion_id: ConversionId

    class RateUnavailable(Unavailable, name="fx.rate.unavailable"):
        conversion_id: ConversionId
"""

from __future__ import annotations

import logging
from typing import Annotated, Final

from storylog.dimension import Dimension
from storylog.event import Event
from storylog.flows import EventTypes, Rule, at_most, exactly_one, precedence
from storylog.granularity import Granularity
from storylog.patterns.retry import ErrorType

__all__ = [
    "PRIMARY",
    "AnsweredBy",
    "Fallback",
    "FallbackUsed",
    "Unavailable",
    "fallback_rules",
]

PRIMARY: Final = "primary"
"""The ``answered_by`` value of an answer that needed no fallback."""

Fallback = Annotated[
    str, Dimension("fallback", description="Which fallback was used, such as cache or default")
]
AnsweredBy = Annotated[
    str,
    Dimension("answered_by", description="Where the answer came from: primary or a fallback"),
]


class FallbackUsed(Event, abstract=True, level=logging.WARNING, granularity=Granularity.STEP):
    """The primary source failed and a fallback is tried.

    Log one per fallback tried. ``error_type`` is why the source before it failed.
    """

    fallback: Fallback
    error_type: ErrorType


class Unavailable(Event, abstract=True, level=logging.ERROR, granularity=Granularity.MILESTONE):
    """No source could answer, fallbacks included. ``error_type`` is the last failure."""

    error_type: ErrorType


def fallback_rules(
    used: type[FallbackUsed],
    *,
    answered: EventTypes,
    unavailable: type[Unavailable],
    max_fallbacks: int = 1,
) -> tuple[Rule, ...]:
    """The flow rules of one operation with fallbacks within a case.

    - The operation ends exactly once: with one of ``answered`` or ``unavailable``.
    - At most ``max_fallbacks`` fallbacks are tried.
    - The operation gives up only after trying a fallback.
    """
    if max_fallbacks < 1:
        msg = "max_fallbacks must be at least 1"
        raise ValueError(msg)
    outcomes = answered if isinstance(answered, tuple) else (answered,)
    return (
        exactly_one(*outcomes, unavailable),
        at_most(used, max_fallbacks),
        precedence(used, unavailable),
    )
