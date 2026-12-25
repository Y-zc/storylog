from __future__ import annotations

import logging
from typing import Annotated

from storylog import Dimension, Event, Granularity
from storylog.flows import Flow
from storylog.patterns.batch import (
    BatchFinished,
    BatchStarted,
    ItemFailed,
    ItemSucceeded,
    batch_rules,
    item_rules,
)

RunId = Annotated[str, Dimension("run_id", object_type="run")]
ItemId = Annotated[str, Dimension("item_id", object_type="item")]


class RunStarted(BatchStarted, name="test.run.started"):
    run_id: RunId


class RunFinished(BatchFinished, name="test.run.finished"):
    run_id: RunId


class ItemDone(ItemSucceeded, name="test.run.item.done"):
    run_id: RunId
    item_id: ItemId


class ItemSkipped(ItemSucceeded, name="test.run.item.skipped"):
    run_id: RunId
    item_id: ItemId


class ItemBroken(ItemFailed, name="test.run.item.broken"):
    run_id: RunId
    item_id: ItemId


RUN = Flow("run", case=RunId, rules=batch_rules(RunStarted, RunFinished))
ITEM = Flow("item", case=ItemId, rules=item_rules((ItemDone, ItemSkipped), ItemBroken))

STARTED = RunStarted(run_id="r", item_count=2)
FINISHED = RunFinished(run_id="r", item_count=2, failed_count=1)


def done(item: str) -> ItemDone:
    return ItemDone(run_id="r", item_id=item)


def broken(item: str) -> ItemBroken:
    return ItemBroken(run_id="r", item_id=item)


def check(flow: Flow, *events: Event) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context: dict[str, object] = {}

    return [v.rule for v in flow.check([Seen(e) for e in events]).violations]


def test_levels_and_granularity_follow_the_pattern() -> None:
    assert (RunStarted.level, RunStarted.granularity) == (logging.INFO, Granularity.MILESTONE)
    assert (RunFinished.level, RunFinished.granularity) == (logging.INFO, Granularity.MILESTONE)
    assert (ItemDone.level, ItemDone.granularity) == (logging.INFO, Granularity.DETAIL)
    assert (ItemBroken.level, ItemBroken.granularity) == (logging.WARNING, Granularity.STEP)


def test_the_rules_accept_a_batch_and_its_items() -> None:
    story = (STARTED, done("a"), broken("b"), FINISHED)
    assert check(RUN, *story) == []
    assert check(ITEM, *story) == []
    assert check(ITEM, ItemSkipped(run_id="r", item_id="c")) == []


def test_the_rules_catch_an_unfinished_batch() -> None:
    assert check(RUN, STARTED, done("a")) == [
        "end(test.run.finished)",
        "exactly_one(test.run.finished)",
    ]


def test_the_rules_catch_a_batch_without_a_start() -> None:
    assert check(RUN, done("a"), FINISHED) == ["init(test.run.started)"]


def test_the_rules_catch_an_item_with_two_outcomes() -> None:
    assert check(ITEM, done("a"), broken("a")) == [
        "exactly_one(test.run.item.done | test.run.item.skipped | test.run.item.broken)"
    ]
