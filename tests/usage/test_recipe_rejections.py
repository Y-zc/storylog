"""Recipe: requests the client got wrong versus requests we got wrong."""

from __future__ import annotations

from logsetup import JsonLog

# isort: split
# --8<-- [start:imports]
import logging
from collections.abc import Callable
from typing import Annotated, ClassVar

from storylog import Dimension, Event, Granularity, LogContext, bind_context, get_logger
from storylog.flows import Flow, exactly_one
from storylog.patterns.retry import ErrorType, error_type_of
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
CorrelationId = Annotated[
    str, Dimension("correlation_id", object_type="request", high_cardinality=True)
]
HttpRoute = Annotated[str, Dimension("http_route", alias="http.route")]
StatusCode = Annotated[int, Dimension("status_code", alias="http.response.status_code")]


class RequestContext(LogContext):
    correlation_id: CorrelationId


class RequestCompleted(Event, name="http.request.completed", granularity=Granularity.MILESTONE):
    http_route: HttpRoute
    status_code: StatusCode


class RequestRejected(Event, name="http.request.rejected", granularity=Granularity.MILESTONE):
    """4xx: the client's mistake. Routine for us, so INFO."""

    http_route: HttpRoute
    status_code: StatusCode
    error_type: ErrorType


class RequestFailed(
    Event, name="http.request.failed", level=logging.ERROR, granularity=Granularity.MILESTONE
):
    """5xx: our mistake. Someone should look, so ERROR."""

    http_route: HttpRoute
    status_code: StatusCode
    error_type: ErrorType


http_request = Flow(
    "http_request",
    case=CorrelationId,
    rules=(exactly_one(RequestCompleted, RequestRejected, RequestFailed),),
)
# --8<-- [end:events]


# --8<-- [start:code]
logger = get_logger(__name__)


class ClientError(Exception):
    status_code: ClassVar[int] = 400


class NotFoundError(ClientError):
    status_code = 404


def handle(correlation_id: str, route: str, endpoint: Callable[[], object]) -> int:
    """A framework's error handling, reduced to its logging. Returns the status."""
    with bind_context(RequestContext(correlation_id=correlation_id)):
        try:
            endpoint()
        except ClientError as error:
            rejected = RequestRejected(
                http_route=route, status_code=error.status_code, error_type=error_type_of(error)
            )
            logger.info(rejected)
            return error.status_code
        except Exception as error:
            failed = RequestFailed(
                http_route=route, status_code=500, error_type=error_type_of(error)
            )
            logger.exception(failed)
            return 500
        logger.info(RequestCompleted(http_route=route, status_code=200))
        return 200


# --8<-- [end:code]


# --8<-- [start:tests]
def missing_order() -> object:
    raise NotFoundError


def broken_order() -> object:
    return 1 / 0


def test_one_event_per_request_at_the_level_it_deserves(events: CapturedEvents) -> None:
    assert handle("req-1", "/orders/{id}", lambda: {"id": "o-1"}) == 200
    assert handle("req-2", "/orders/{id}", missing_order) == 404
    assert handle("req-3", "/orders/{id}", broken_order) == 500

    events.assert_conforms(http_request)
    assert [(c.event.name, logging.getLevelName(c.level)) for c in events.captured] == [
        ("http.request.completed", "INFO"),
        ("http.request.rejected", "INFO"),
        ("http.request.failed", "ERROR"),
    ]


def test_the_log_uses_opentelemetry_keys(json_log: JsonLog) -> None:
    handle("req-3", "/orders/{id}", broken_order)

    [line] = json_log.records()
    assert line["message"] == "http.request.failed"
    assert line["http.route"] == "/orders/{id}"
    assert line["http.response.status_code"] == 500
    assert line["error.type"] == "ZeroDivisionError"
    assert "ZeroDivisionError" in line["exc_info"]


# --8<-- [end:tests]
