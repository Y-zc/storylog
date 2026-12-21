<!-- Generated from docs/cookbook/rejections.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Rejections and failures

A request can end three ways: it worked, the client got something wrong (4xx), or we did (5xx). Only the last should wake anyone up. Since a level belongs to an event, that is three events.

The code uses these imports:

```python
import logging
from collections.abc import Callable
from typing import Annotated, ClassVar

from storylog import Dimension, Event, Granularity, LogContext, bind_context, get_logger
from storylog.flows import Flow, exactly_one
from storylog.patterns.retry import ErrorType, error_type_of
from storylog.testing import CapturedEvents
```

## Events and rules

```python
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
```

The dimensions use OpenTelemetry's attribute names as aliases (`http.route`, `http.response.status_code`, `error.type`), so the logs line up with traces and metrics from OpenTelemetry instrumentation. `http_route` is the route template, not the path, to keep it low-cardinality.

## Code

```python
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
```

Most frameworks let you do this once, in an exception handler or middleware.

## Tests

```python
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
```

## Pitfalls

- **Choosing the level from the status code at the call site.** `logger.log(level_for(status), RequestFinished(...))` makes one event mean three things, and the checks reject it (EL205). Split the event.
- **Logging a 404 as an error.** Clients ask for things that do not exist all the time. Alerting on it trains people to ignore alerts.
- **The raw path as a dimension.** `/orders/o-123` makes every line unique. Log the route template and put the id in its own dimension if you need it.
