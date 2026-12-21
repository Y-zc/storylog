"""Recipe: web apps. One story per request, across middleware, background tasks and services."""

from __future__ import annotations

import asyncio
import contextvars

from storylog.asgi import ASGIApp, Receive, Scope, Send

# isort: split
# --8<-- [start:imports]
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

# --8<-- [end:imports]

# --8<-- [start:events]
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
# --8<-- [end:events]


# --8<-- [start:context]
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


# --8<-- [end:context]


# --8<-- [start:apps]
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


# --8<-- [end:apps]


def separate_process(app: ASGIApp) -> ASGIApp:
    """Run an app in a fresh context, as in its own process: only the headers cross."""

    async def run(scope: Scope, receive: Receive, send: Send) -> None:
        async def call() -> None:
            await app(scope, receive, send)

        await asyncio.get_running_loop().create_task(call(), context=contextvars.Context())

    return run


# --8<-- [start:tests]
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


# --8<-- [end:tests]
