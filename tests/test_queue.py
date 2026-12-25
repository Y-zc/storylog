from __future__ import annotations

import logging
from typing import Annotated

from storylog import Dimension, Event, Granularity
from storylog.flows import Flow
from storylog.patterns.queue import Enqueued, Processed, handoff_rules, wait_ms

TaskId = Annotated[str, Dimension("task_id", object_type="task")]


class TaskEnqueued(Enqueued, name="test.task.enqueued"):
    task_id: TaskId


class TaskProcessed(Processed, name="test.task.processed"):
    task_id: TaskId


FLOW = Flow("task", case=TaskId, rules=handoff_rules(TaskEnqueued, TaskProcessed))

ENQUEUED = TaskEnqueued(task_id="t", queue_name="tasks")
PROCESSED = TaskProcessed(task_id="t", queue_name="tasks", queue_wait_ms=5, delivery_count=1)


def check(*events: Event) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context: dict[str, object] = {}

    return [v.rule for v in FLOW.check([Seen(e) for e in events]).violations]


def test_levels_and_granularity_follow_the_pattern() -> None:
    assert TaskEnqueued.level == logging.INFO
    assert TaskEnqueued.granularity is Granularity.STEP
    assert TaskProcessed.level == logging.INFO
    assert TaskProcessed.granularity is Granularity.MILESTONE


def test_the_rules_accept_a_hand_off() -> None:
    assert check(ENQUEUED, PROCESSED) == []


def test_the_rules_catch_a_lost_or_unexpected_message() -> None:
    rule = "succession(test.task.enqueued, test.task.processed)"
    assert check(ENQUEUED) == [rule]
    assert check(PROCESSED) == [rule]
    assert check(PROCESSED, ENQUEUED) == [rule]


def test_the_wait_in_milliseconds() -> None:
    assert wait_ms(100.0, 100.25) == 250
    assert wait_ms(100.0, 100.0) == 0


def test_a_consumer_clock_behind_the_producer_gives_no_negative_wait() -> None:
    assert wait_ms(100.0, 99.5) == 0
