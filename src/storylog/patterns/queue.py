"""Queue hand-offs: what to log when work moves through a queue.

When work moves to a queue, it usually moves to another thread, process or
machine. The producer logs the hand-off, the consumer logs the work, and
``storylog.propagation`` carries the producer's contexts in the message headers
so both sides tell one story.

The pattern has two abstract events and three dimensions:

- ``Enqueued`` (INFO, step): the producer handed a message to a queue. Log it
  before the hand-off, or a fast consumer's events come first.
- ``Processed`` (INFO, milestone): the consumer finished the message.
- ``QueueName``, ``QueueWaitMs`` (enqueued to picked up, from ``wait_ms``) and
  ``DeliveryCount`` (1 on the first delivery, more on redeliveries, which pairs
  with ``storylog.patterns.duplicate``).

Subclass the events per message type, add its id as the case, and declare the
rules with ``handoff_rules``::

    class JobEnqueued(Enqueued, name="job.enqueued"):
        job_id: JobId

    class JobProcessed(Processed, name="job.processed"):
        job_id: JobId
"""

from __future__ import annotations

import logging
from typing import Annotated

from storylog.dimension import Dimension
from storylog.event import Event
from storylog.flows import EventTypes, Rule, succession
from storylog.granularity import Granularity

__all__ = [
    "DeliveryCount",
    "Enqueued",
    "Processed",
    "QueueName",
    "QueueWaitMs",
    "handoff_rules",
    "wait_ms",
]

QueueName = Annotated[str, Dimension("queue_name", description="The queue or topic")]
QueueWaitMs = Annotated[
    int,
    Dimension("queue_wait_ms", description="Milliseconds from enqueued to picked up"),
]
DeliveryCount = Annotated[
    int, Dimension("delivery_count", description="1 on the first delivery, more on redeliveries")
]


class Enqueued(Event, abstract=True, level=logging.INFO, granularity=Granularity.STEP):
    """The producer handed a message to a queue."""

    queue_name: QueueName


class Processed(Event, abstract=True, level=logging.INFO, granularity=Granularity.MILESTONE):
    """The consumer finished a message."""

    queue_name: QueueName
    queue_wait_ms: QueueWaitMs
    delivery_count: DeliveryCount


def wait_ms(enqueued_at: float, picked_up_at: float) -> int:
    """Milliseconds a message waited, from two timestamps in seconds.

    The producer and the consumer may read different clocks, which can make the
    difference negative; it is clamped to 0. Treat waits across machines as estimates.
    """
    return max(0, round((picked_up_at - enqueued_at) * 1000))


def handoff_rules(enqueued: EventTypes, processed: EventTypes) -> tuple[Rule, ...]:
    """The flow rules of one message within a case keyed by its id.

    Every enqueued message is processed, and nothing is processed that was not
    enqueued first. A request flow across both sides needs its own rules, such as
    ``precedence(enqueued, processed)``, because a request may enqueue several jobs.
    """
    return (succession(enqueued, processed),)
