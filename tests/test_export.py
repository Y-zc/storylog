from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta

import pytest
from shop.telemetry.dimensions import CorrelationId, OrderId
from shop.telemetry.events import (
    CartSubmitted,
    OrderPlaced,
    PaymentAuthorizationAttemptFailed,
    PaymentAuthorized,
)

from storylog import EventRegistry
from storylog.export import to_ocel, to_rows, to_xes
from storylog.parse import LoggedEvent

START = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
CONTEXT: dict[str, object] = {"correlation_id": "req-1"}


@pytest.fixture(scope="module")
def registry() -> EventRegistry:
    return EventRegistry.from_package("shop.telemetry")


def logged() -> list[LoggedEvent]:
    events = [
        CartSubmitted(customer_id="c-1", item_count=2),
        PaymentAuthorizationAttemptFailed(
            attempt=1, error_type="ConnectionError", retry_delay_ms=50
        ),
        PaymentAuthorized(
            order_id="o-1", amount_cents=2500, currency="EUR", payment_provider="adyen"
        ),
        OrderPlaced(order_id="o-1", customer_id="c-1", item_count=2),
    ]
    contexts = [CONTEXT, {**CONTEXT, "order_id": "o-1"}, CONTEXT, CONTEXT]
    return [
        LoggedEvent(event=e, time=START + timedelta(seconds=i), context=c)
        for i, (e, c) in enumerate(zip(events, contexts, strict=True))
    ]


def test_rows_use_pm4py_column_names() -> None:
    rows = to_rows(logged(), case=OrderId)
    assert [row["concept:name"] for row in rows] == [
        "payment.authorization.attempt_failed",
        "payment.authorized",
        "order.placed",
    ]
    assert {row["case:concept:name"] for row in rows} == {"o-1"}
    assert rows[0]["time:timestamp"] == START + timedelta(seconds=1)
    assert rows[0]["attempt"] == 1


def test_xes_has_one_trace_per_case_with_typed_attributes() -> None:
    root = ET.fromstring(to_xes(logged(), case=CorrelationId))
    ns = {"x": "http://www.xes-standard.org/"}
    traces = root.findall("x:trace", ns)
    assert len(traces) == 1
    names = [e.find("x:string[@key='concept:name']", ns) for e in traces[0].findall("x:event", ns)]
    assert [n.get("value") for n in names if n is not None] == [
        "cart.submitted",
        "payment.authorization.attempt_failed",
        "payment.authorized",
        "order.placed",
    ]
    attempt = traces[0].find("x:event/x:int[@key='attempt']", ns)
    assert attempt is not None
    assert attempt.get("value") == "1"


def test_xes_needs_timestamps() -> None:
    item = LoggedEvent(
        event=CartSubmitted(customer_id="c", item_count=1), time=None, context=CONTEXT
    )
    with pytest.raises(ValueError, match="timestamp"):
        to_xes([item], case=CorrelationId)


def test_ocel_relates_events_to_every_object(registry: EventRegistry) -> None:
    document = to_ocel(logged(), registry)
    json.dumps(document)  # serializable as it is
    objects = {(o["id"], o["type"]) for o in document["objects"]}
    assert objects == {
        ("request:req-1", "request"),
        ("customer:c-1", "customer"),
        ("order:o-1", "order"),
    }
    placed = document["events"][3]
    assert placed["type"] == "order.placed"
    assert {r["qualifier"] for r in placed["relationships"]} == {
        "correlation_id",
        "order_id",
        "customer_id",
    }
    assert placed["attributes"] == [{"name": "item_count", "value": 2}]
    failed = document["events"][1]
    assert {a["name"] for a in failed["attributes"]} == {"attempt", "error_type", "retry_delay_ms"}
    types = {t["name"]: t for t in document["eventTypes"]}
    assert {"name": "item_count", "type": "integer"} in types["order.placed"]["attributes"]
