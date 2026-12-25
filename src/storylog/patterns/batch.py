"""Batches: what to log when one job processes many items.

A batch job tells two stories at once: the batch's (started, finished, how many
failed) and each item's (succeeded or failed). Give the item events both object
dimensions, the batch's and the item's, and declare a flow per story; the same
events serve both.

The pattern has four abstract events and two dimensions:

- ``BatchStarted`` and ``BatchFinished`` (INFO, milestone). The finish carries the
  counts, so the outline alone says how the batch went.
- ``ItemSucceeded`` (INFO, detail): there are many, and they are routine.
- ``ItemFailed`` (WARNING, step): it survives sampling at the step tier. Add a
  short fixed code for the reason.
- ``ItemCount`` and ``FailedCount``.

Subclass the events, add the batch's id to all four and the item's id to the item
events, and declare the rules with ``batch_rules`` and ``item_rules``::

    class ImportStarted(BatchStarted, name="import.started"):
        batch_id: BatchId

    class RowRejected(ItemFailed, name="import.row.rejected"):
        batch_id: BatchId
        row_id: RowId
        reject_reason: RejectReason
"""

from __future__ import annotations

import logging
from typing import Annotated

from storylog.dimension import Dimension
from storylog.event import Event
from storylog.flows import EventTypes, Rule, end, exactly_one, init
from storylog.granularity import Granularity

__all__ = [
    "BatchFinished",
    "BatchStarted",
    "FailedCount",
    "ItemCount",
    "ItemFailed",
    "ItemSucceeded",
    "batch_rules",
    "item_rules",
]

ItemCount = Annotated[int, Dimension("item_count", description="Items in the batch")]
FailedCount = Annotated[int, Dimension("failed_count", description="Items that failed")]


class BatchStarted(Event, abstract=True, level=logging.INFO, granularity=Granularity.MILESTONE):
    """A batch started, with the number of items it holds."""

    item_count: ItemCount


class BatchFinished(Event, abstract=True, level=logging.INFO, granularity=Granularity.MILESTONE):
    """A batch finished. ``failed_count`` of its ``item_count`` items failed."""

    item_count: ItemCount
    failed_count: FailedCount


class ItemSucceeded(Event, abstract=True, level=logging.INFO, granularity=Granularity.DETAIL):
    """One item of a batch was processed."""


class ItemFailed(Event, abstract=True, level=logging.WARNING, granularity=Granularity.STEP):
    """One item of a batch failed; the batch goes on."""


def _tuple(types: EventTypes) -> tuple[type[Event], ...]:
    return types if isinstance(types, tuple) else (types,)


def batch_rules(started: type[BatchStarted], finished: type[BatchFinished]) -> tuple[Rule, ...]:
    """The flow rules of one batch within a case keyed by the batch's id.

    The batch's story opens with ``started``, closes with ``finished``, and
    finishes exactly once. Item events in between belong to the story too.
    """
    return (init(started), end(finished), exactly_one(finished))


def item_rules(succeeded: EventTypes, failed: EventTypes) -> tuple[Rule, ...]:
    """The flow rules of one item within a case keyed by the item's id.

    Every item ends exactly once: it succeeded or it failed.
    """
    return (exactly_one(*_tuple(succeeded), *_tuple(failed)),)
