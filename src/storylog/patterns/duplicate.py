"""Duplicates: what to log when the same message may arrive more than once.

Webhooks, queues and retrying clients deliver the same message more than once. An
idempotent handler processes it once and ignores the rest; the logs should show
both, and a flow can prove that nothing was processed twice.

The case is the idempotency key, such as the delivery id a sender repeats on every
redelivery, so all deliveries of one message form one story. The pattern has one
abstract event:

- ``DuplicateIgnored`` (INFO, step): a delivery was recognised as already
  processed and skipped. Redeliveries are normal, so it alerts nobody.

Subclass it per message type, add the idempotency key and what identifies the
message, and declare the rules with ``duplicate_rules``::

    class WebhookDuplicateIgnored(DuplicateIgnored, name="webhook.duplicate_ignored"):
        delivery_id: DeliveryId
"""

from __future__ import annotations

import logging

from storylog.event import Event
from storylog.flows import EventTypes, Rule, at_most, precedence
from storylog.granularity import Granularity

__all__ = ["DuplicateIgnored", "duplicate_rules"]


class DuplicateIgnored(Event, abstract=True, level=logging.INFO, granularity=Granularity.STEP):
    """A delivery that was already processed arrived again and was skipped."""


def duplicate_rules(processed: EventTypes, ignored: type[DuplicateIgnored]) -> tuple[Rule, ...]:
    """The flow rules of one message within a case keyed by its idempotency key.

    - The message is processed at most once: one of ``processed``, at most once.
    - A duplicate is only ignored after the message was processed.
    """
    return (at_most(processed, 1), precedence(processed, ignored))
