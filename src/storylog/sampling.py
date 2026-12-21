"""Case sampling: keep or drop whole stories, tier by tier."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

from storylog.dimension import Dimension, dimension_of
from storylog.event import Event
from storylog.granularity import Granularity
from storylog.structured import fields_of

__all__ = ["CaseSampler", "case_score"]


def case_score(case: object) -> float:
    """A stable number in [0, 1) for a case id, the same in every process and service.

    It hashes ``str(case)`` with BLAKE2b, so any service that knows the case id can
    reach the same decision without coordinating.
    """
    digest = hashlib.blake2b(str(case).encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2**64


class CaseSampler:
    """Decide per case which granularity tiers reach the log.

    Milestones are always kept, so every case keeps its outline and flow statistics
    stay unbiased. Finer tiers are kept for a fraction of cases, chosen by
    ``case_score``. Because the score of a case is the same for every tier, a case
    whose details are kept also keeps its steps::

        sampler = CaseSampler(CorrelationId, rates={Granularity.DETAIL: 0.1})
        handler.addFilter(EventFilter(sampler=sampler))

    Events that carry no case id, in their fields or in a bound context, are kept.

    ``case`` is a dimension type or just its name, and the rates' keys are
    Granularity members or their names, so a sampler can come from a settings file:
    ``CaseSampler("correlation_id", rates={"detail": 0.1})``.
    """

    def __init__(
        self, case: object, *, rates: Mapping[Granularity, float] | Mapping[str, float]
    ) -> None:
        self.case: Dimension = Dimension(case) if isinstance(case, str) else dimension_of(case)
        resolved = dict.fromkeys(Granularity, 1.0)
        for key, rate in rates.items():
            tier = _tier(key)
            if not 0.0 <= rate <= 1.0:
                msg = f"the rate for {tier.name} must be between 0 and 1, got {rate}"
                raise ValueError(msg)
            resolved[tier] = rate
        if resolved[Granularity.MILESTONE] != 1.0:
            msg = "milestones are always kept; leave Granularity.MILESTONE out of rates"
            raise ValueError(msg)
        if resolved[Granularity.DETAIL] > resolved[Granularity.STEP]:
            msg = "details cannot be kept for more cases than steps"
            raise ValueError(msg)
        self.rates: dict[Granularity, float] = resolved

    def keeps(self, case: object, granularity: Granularity) -> bool:
        """True when events of this tier are kept for this case id."""
        rate = self.rates[granularity]
        return rate >= 1.0 or case_score(case) < rate

    def keep(self, event: Event, context: Mapping[str, object]) -> bool:
        """True when this event should reach the log, given the bound context."""
        if self.rates[event.granularity] >= 1.0:
            return True
        name = self.case.name
        case = fields_of(event).get(name)
        if case is None:
            case = context.get(name)
        if case is None:
            return True
        return self.keeps(case, event.granularity)


def _tier(key: Granularity | str) -> Granularity:
    if isinstance(key, Granularity):
        return key
    try:
        return Granularity[key.upper()]
    except KeyError:
        names = ", ".join(g.name.lower() for g in Granularity)
        msg = f"unknown granularity {key!r}; use one of {names}"
        raise ValueError(msg) from None
