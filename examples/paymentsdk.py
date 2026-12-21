"""Stands in for a third-party payment library that logs plain strings."""

import logging

logger = logging.getLogger(__name__)


class DeclinedError(Exception):
    """The provider answered and said no. Retrying will not help."""


class Gateway:
    """A payment provider that can be unreachable for its first ``outages`` calls."""

    def __init__(self, provider: str, *, limit_cents: int, outages: int = 0) -> None:
        self.provider = provider
        self.limit_cents = limit_cents
        self._outages = outages

    def authorize(self, amount_cents: int) -> None:
        logger.info("authorizing %s cents with %s", amount_cents, self.provider)
        if self._outages > 0:
            self._outages -= 1
            msg = f"{self.provider} is unreachable"
            raise ConnectionError(msg)
        if amount_cents > self.limit_cents:
            msg = "limit_exceeded"
            raise DeclinedError(msg)
