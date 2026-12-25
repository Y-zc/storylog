<!-- Generated from docs/cookbook/duplicates.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Duplicates

Webhooks, queues and retrying clients deliver the same message more than once. A handler that is idempotent processes it once and ignores the rest; the logs should show both, and a flow can prove that nothing was processed twice.

The pattern ships with storylog, in `storylog.patterns.duplicate`. This recipe handles webhook deliveries. The code uses these imports:

```python
from collections.abc import Callable
from typing import Annotated

from storylog import Dimension, Event, Granularity, get_logger
from storylog.flows import Flow
from storylog.patterns.duplicate import DuplicateIgnored, duplicate_rules
from storylog.testing import CapturedEvents
```

## Events and rules

```python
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
```

The case is the idempotency key: the delivery id the sender repeats on every redelivery. All deliveries of one message then form one story, which may contain one `webhook.processed` and any number of `webhook.duplicate_ignored` after it.

- **`DuplicateIgnored`** is INFO and a step. Redeliveries are normal, so an ignored duplicate alerts nobody, but it stays in the outline of the story.
- **`duplicate_rules`** says the message is processed at most once, and a duplicate is only ignored after it was processed. An ignored duplicate without a processed message before it means the handler lost its record of what it did.

## Code

```python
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
```

## Tests

```python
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
```

The second test is the point of the recipe: a handler that forgets the check produces a story the flow rejects, with a message that says what went wrong. Run the same flow over production logs with `python -m storylog report` to find duplicates that slipped through.

## Pitfalls

- **Logging duplicates as errors.** Redelivery is how at-least-once delivery works. INFO is right; the count of `webhook.duplicate_ignored` tells you how often it happens.
- **Using your own id as the case.** An id you generate on arrival is different for every delivery, so duplicates never meet in one case. Use the sender's id.
