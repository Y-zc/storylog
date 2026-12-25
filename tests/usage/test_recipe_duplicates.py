"""Recipe: duplicate deliveries, made visible and checked with an idempotency key."""

from __future__ import annotations

# --8<-- [start:imports]
from collections.abc import Callable
from typing import Annotated

from storylog import Dimension, Event, Granularity, get_logger
from storylog.flows import Flow
from storylog.patterns.duplicate import DuplicateIgnored, duplicate_rules
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
DeliveryId = Annotated[
    str,
    Dimension(
        "delivery_id",
        object_type="webhook_delivery",
        high_cardinality=True,
        description="The sender's id for a delivery; the same on every redelivery",
    ),
]
WebhookTopic = Annotated[str, Dimension("webhook_topic", description="Such as invoice.paid")]


class WebhookProcessed(Event, name="webhook.processed", granularity=Granularity.MILESTONE):
    delivery_id: DeliveryId
    webhook_topic: WebhookTopic


class WebhookDuplicateIgnored(DuplicateIgnored, name="webhook.duplicate_ignored"):
    """INFO and STEP, inherited: redeliveries are normal."""

    delivery_id: DeliveryId
    webhook_topic: WebhookTopic


webhook_delivery = Flow(
    "webhook_delivery",
    case=DeliveryId,  # one case per idempotency key, however often it arrives
    rules=duplicate_rules(WebhookProcessed, WebhookDuplicateIgnored),
)
# --8<-- [end:events]

# --8<-- [start:code]
Payload = dict[str, object]


logger = get_logger(__name__)


class WebhookHandler:
    def __init__(self, apply: Callable[[Payload], None]) -> None:
        self._apply = apply
        self._processed: set[str] = set()  # in production: a unique key in your database

    def handle(self, delivery_id: str, topic: str, payload: Payload) -> None:
        if delivery_id in self._processed:
            logger.info(WebhookDuplicateIgnored(delivery_id=delivery_id, webhook_topic=topic))
            return
        self._apply(payload)
        self._processed.add(delivery_id)
        logger.info(WebhookProcessed(delivery_id=delivery_id, webhook_topic=topic))


# --8<-- [end:code]


# --8<-- [start:tests]
def test_redeliveries_are_ignored(events: CapturedEvents) -> None:
    applied: list[Payload] = []
    handler = WebhookHandler(applied.append)

    for _ in range(3):
        handler.handle("dlv-1", "invoice.paid", {"invoice": "inv-9"})

    assert len(applied) == 1
    events.assert_conforms(webhook_delivery)
    assert events.names() == [
        "webhook.processed",
        "webhook.duplicate_ignored",
        "webhook.duplicate_ignored",
    ]


def test_the_flow_catches_a_handler_without_the_check(events: CapturedEvents) -> None:
    def naive_handle(delivery_id: str, topic: str) -> None:
        logger.info(WebhookProcessed(delivery_id=delivery_id, webhook_topic=topic))

    naive_handle("dlv-2", "invoice.paid")
    naive_handle("dlv-2", "invoice.paid")

    report = events.report(webhook_delivery)
    assert not report.ok
    assert [v.message for v in report.violations] == [
        "webhook.processed occurs 2 times, expected at most 1"
    ]


# --8<-- [end:tests]
