<!-- Generated from docs/cookbook/web-apps.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Web apps

A web request is the most common case in a service: everything logged while it is handled belongs to one story. Bind a request context once, in middleware, and every event carries it: in the endpoint, in the code it calls, in background tasks after the response. When the request calls another of your services, the context goes along in the headers, and the story continues there.

This recipe uses FastAPI, but `ContextMiddleware` is plain ASGI and works with any ASGI framework, such as Starlette or Litestar. storylog itself depends on none of them.

The code uses these imports:

```python
import uuid
from collections.abc import Iterator
from typing import Annotated

import httpx2
import pytest
from fastapi import BackgroundTasks, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from storylog import Dimension, Event, Granularity, LogContext, get_logger
from storylog.asgi import ContextMiddleware, IncomingRequest
from storylog.flows import Flow, init, precedence, response
from storylog.propagation import extract, inject, traceparent
from storylog.testing import CapturedEvents
```

## Events and rules

An orders service accepts an order and asks an inventory service to reserve stock. The flow is about one request, so its case is the correlation id, and its events come from both services.

```python
CorrelationId = Annotated[
    str, Dimension("correlation_id", object_type="request", high_cardinality=True)
]
TraceId = Annotated[str, Dimension("trace_id", alias="trace.id", high_cardinality=True)]
OrderId = Annotated[str, Dimension("order_id", object_type="order", high_cardinality=True)]
ItemCount = Annotated[int, Dimension("item_count")]


class RequestContext(LogContext):
    correlation_id: CorrelationId
    trace_id: TraceId | None = None


class OrderReceived(Event, name="order.received"):
    order_id: OrderId
    item_count: ItemCount


class StockReserved(Event, name="stock.reserved"):
    order_id: OrderId
    item_count: ItemCount


class OrderAccepted(Event, name="order.accepted", granularity=Granularity.MILESTONE):
    order_id: OrderId


class ConfirmationSent(Event, name="order.confirmation_sent"):
    order_id: OrderId


# One request, told by two services.
web_request = Flow(
    "web_request",
    case=CorrelationId,
    rules=(
        init(OrderReceived),
        precedence(StockReserved, OrderAccepted),
        response(OrderAccepted, ConfirmationSent),
    ),
)
```

## The request context

`ContextMiddleware` calls a function of yours for every request and binds what it returns. This one continues the caller's story when another of your services called, and otherwise starts one: from an `X-Correlation-Id` header if the client sent one, else a new id, with the trace id from the W3C `traceparent` header.

```python
def request_context(request: IncomingRequest) -> RequestContext:
    """Continue the caller's story when one of our services calls, else start one."""
    upstream = extract(request.headers, RequestContext)
    if upstream is not None:
        return upstream
    parent = traceparent(request.headers)
    return RequestContext(
        correlation_id=request.headers.get("x-correlation-id") or uuid.uuid4().hex,
        trace_id=parent.trace_id if parent else None,
    )
```

`extract()` returns None for a request without storylog's baggage, such as one from a browser, so the same function serves both.

## The apps

```python
logger = get_logger(__name__)


class NewOrder(BaseModel):
    order_id: str
    items: list[str]


def create_orders_app(inventory: httpx2.AsyncClient) -> FastAPI:
    app = FastAPI()
    app.add_middleware(ContextMiddleware, contexts=request_context)

    @app.post("/orders", status_code=202)
    async def place_order(order: NewOrder, background: BackgroundTasks) -> dict[str, str]:
        logger.info(OrderReceived(order_id=order.order_id, item_count=len(order.items)))
        # inject() carries this request's context to the inventory service.
        reply = await inventory.post("/reservations", json=order.model_dump(), headers=inject())
        reply.raise_for_status()
        logger.info(OrderAccepted(order_id=order.order_id))
        # Background tasks run after the response, still inside the request's context.
        background.add_task(send_confirmation, order.order_id)
        return {"status": "accepted"}

    return app


def send_confirmation(order_id: str) -> None:
    logger.info(ConfirmationSent(order_id=order_id))


def create_inventory_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(ContextMiddleware, contexts=request_context)

    @app.post("/reservations")
    def reserve(order: NewOrder) -> dict[str, str]:  # sync endpoints keep the context too
        logger.info(StockReserved(order_id=order.order_id, item_count=len(order.items)))
        return {"status": "reserved"}

    return app
```

Three things carry the context without any code of yours:

- **Async and sync endpoints.** An async endpoint runs in the middleware's task. A sync one, like `reserve`, runs in a worker thread that FastAPI starts with a copy of the context.
- **Background tasks.** They run after the response is sent, still inside the middleware, so `order.confirmation_sent` belongs to the same request.
- **Calls to your other services.** `inject()` writes the bound context into the W3C `baggage` header, and the other service's middleware reads it back with `extract()`.

## Tests

```python
@pytest.fixture
def orders() -> Iterator[TestClient]:
    transport = httpx2.ASGITransport(app=separate_process(create_inventory_app()))
    inventory = httpx2.AsyncClient(transport=transport, base_url="http://inventory")
    with TestClient(create_orders_app(inventory)) as client:
        yield client


def test_one_story_across_both_services(orders: TestClient, events: CapturedEvents) -> None:
    reply = orders.post(
        "/orders",
        json={"order_id": "o-1", "items": ["book", "mug"]},
        headers={"X-Correlation-Id": "req-42"},
    )

    assert reply.status_code == 202
    assert [captured.event.name for captured in events.captured] == [
        "order.received",
        "stock.reserved",
        "order.accepted",
        "order.confirmation_sent",
    ]
    assert {captured.context["correlation_id"] for captured in events.captured} == {"req-42"}
    events.assert_conforms(web_request)


def test_the_trace_id_comes_from_traceparent(orders: TestClient, events: CapturedEvents) -> None:
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    orders.post(
        "/orders",
        json={"order_id": "o-2", "items": ["pen"]},
        headers={"traceparent": f"00-{trace_id}-00f067aa0ba902b7-01"},
    )

    contexts = [captured.context for captured in events.captured]
    assert {context["trace_id"] for context in contexts} == {trace_id}
    assert len({context["correlation_id"] for context in contexts}) == 1  # a new id, shared
```

In the test, the inventory service runs in a fresh context (`separate_process`, a helper in `test_recipe_web_apps.py`), as it would in its own process, so the only way the correlation id can reach `stock.reserved` is through the headers. The first test then checks the request's flow across both services.

## Pitfalls

- **Binding in the endpoint instead of middleware.** Events logged before the endpoint runs, in dependencies or other middleware, then miss the context. Bind it in the outermost middleware you can.
- **Baggage to third parties.** `inject()` adds the bound values to whatever headers you pass it. Use it for calls to your own services; an external API has no use for your order ids.
- **A correlation id from the client.** Accepting `X-Correlation-Id` lets a client tie its own logs to yours, but it is input like any other. Keep the field a plain string, and do not use it for anything but correlation.
- **Logging the request itself.** An access log line per request is the web server's job. Log the events that tell what the request did, not that it arrived.
