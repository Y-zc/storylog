<!-- Generated from docs/cookbook/rejections.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Rejections and failures

A request can end three ways: it worked, the client got something wrong (4xx), or we did (5xx). Only the last should wake anyone up. Since a level belongs to an event, that is three events.

The pattern ships with storylog, in `storylog.patterns.rejection`. This recipe applies it to HTTP requests. The code uses these imports:

```python
import logging
from collections.abc import Callable
from typing import Annotated, ClassVar

from storylog import Dimension, Event, Granularity, LogContext, bind_context, get_logger
from storylog.flows import Flow
from storylog.patterns.rejection import Failed, HttpRoute, Rejected, StatusCode, outcome_rules
from storylog.patterns.retry import error_type_of
from storylog.testing import CapturedEvents
```

## Events and rules

```python
CorrelationId = Annotated[
    str, Dimension("correlation_id", object_type="request", high_cardinality=True)
]


class RequestContext(LogContext):
    correlation_id: CorrelationId


class RequestCompleted(Event, name="http.request.completed", granularity=Granularity.MILESTONE):
    http_route: HttpRoute
    status_code: StatusCode


class RequestRejected(Rejected, name="http.request.rejected"):
    """4xx: the client's mistake. INFO and MILESTONE, inherited, with error_type."""

    http_route: HttpRoute
    status_code: StatusCode


class RequestFailed(Failed, name="http.request.failed"):
    """5xx: our mistake. ERROR and MILESTONE, inherited, with error_type."""

    http_route: HttpRoute
    status_code: StatusCode


http_request = Flow(
    "http_request",
    case=CorrelationId,
    rules=outcome_rules(RequestCompleted, rejected=RequestRejected, failed=RequestFailed),
)
```

- **`Rejected`** is INFO and **`Failed`** is ERROR, both milestones with `error_type`. The success event is the application's own.
- **`outcome_rules`** says a request ends exactly one way.
- **`HttpRoute` and `StatusCode`** ship with the pattern. `is_client_error(status)` tells a 4xx from the rest, for code that only has the status.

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
