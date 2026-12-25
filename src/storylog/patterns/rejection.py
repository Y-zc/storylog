"""Rejections and failures: whose fault was a failed request, the client's or ours?

A request can end three ways: it worked, the client got something wrong (an HTTP
4xx, a validation error, a refused command), or we did (an HTTP 5xx, a bug, a
dependency down). Only the last should wake anyone up. Since a level belongs to an
event, that is three events.

The pattern has two abstract events and two HTTP dimensions:

- ``Rejected`` (INFO, milestone): the client's mistake. Routine for us.
- ``Failed`` (ERROR, milestone): our mistake. Someone should look. Log it with
  ``logger.exception`` so the traceback comes along.
- Both carry ``error_type``, shared with the retry pattern.
- ``HttpRoute`` (the route template, not the path, to keep it low-cardinality)
  and ``StatusCode``, written under OpenTelemetry's ``http.route`` and
  ``http.response.status_code`` so logs line up with traces and metrics.

The success event is the application's own. Subclass the events, and declare the
rule with ``outcome_rules``::

    class RequestRejected(Rejected, name="http.request.rejected"):
        http_route: HttpRoute
        status_code: StatusCode
"""

from __future__ import annotations

import logging
from typing import Annotated

from storylog.dimension import Dimension
from storylog.event import Event
from storylog.flows import EventTypes, Rule, exactly_one
from storylog.granularity import Granularity
from storylog.patterns.retry import ErrorType

__all__ = [
    "Failed",
    "HttpRoute",
    "Rejected",
    "StatusCode",
    "is_client_error",
    "outcome_rules",
]

HttpRoute = Annotated[
    str,
    Dimension(
        "http_route", alias="http.route", description="The route template, such as /orders/{id}"
    ),
]
StatusCode = Annotated[
    int, Dimension("status_code", alias="http.response.status_code", description="HTTP status")
]


class Rejected(Event, abstract=True, level=logging.INFO, granularity=Granularity.MILESTONE):
    """The request ended with the client's mistake, such as an HTTP 4xx."""

    error_type: ErrorType


class Failed(Event, abstract=True, level=logging.ERROR, granularity=Granularity.MILESTONE):
    """The request ended with our mistake, such as an HTTP 5xx."""

    error_type: ErrorType


def is_client_error(status_code: int) -> bool:
    """Whether an HTTP status is the client's mistake (4xx), to log as a rejection."""
    return 400 <= status_code < 500


def outcome_rules(
    completed: EventTypes, *, rejected: EventTypes, failed: EventTypes
) -> tuple[Rule, ...]:
    """The flow rule of one request within a case: it ends exactly one way."""
    outcomes = tuple(
        t
        for types in (completed, rejected, failed)
        for t in (types if isinstance(types, tuple) else (types,))
    )
    return (exactly_one(*outcomes),)
