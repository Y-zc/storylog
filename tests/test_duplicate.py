from __future__ import annotations

import logging
from typing import Annotated

from storylog import Dimension, Event, Granularity
from storylog.flows import Flow
from storylog.patterns.duplicate import DuplicateIgnored, duplicate_rules

MessageId = Annotated[str, Dimension("message_id", object_type="message")]


class MessageHandled(Event, name="test.message.handled"):
    message_id: MessageId


class MessageDuplicateIgnored(DuplicateIgnored, name="test.message.duplicate_ignored"):
    message_id: MessageId


FLOW = Flow(
    "message",
    case=MessageId,
    rules=duplicate_rules(MessageHandled, MessageDuplicateIgnored),
)

HANDLED = MessageHandled(message_id="m")
IGNORED = MessageDuplicateIgnored(message_id="m")


def check(*events: Event) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context: dict[str, object] = {}

    return [v.rule for v in FLOW.check([Seen(e) for e in events]).violations]


def test_levels_and_granularity_follow_the_pattern() -> None:
    assert MessageDuplicateIgnored.level == logging.INFO
    assert MessageDuplicateIgnored.granularity is Granularity.STEP


def test_the_rules_accept_redeliveries() -> None:
    assert check(HANDLED) == []
    assert check(HANDLED, IGNORED, IGNORED) == []


def test_the_rules_catch_double_processing() -> None:
    assert check(HANDLED, HANDLED) == ["at_most(test.message.handled, 1)"]


def test_the_rules_catch_a_lost_record() -> None:
    assert check(IGNORED) == ["precedence(test.message.handled, test.message.duplicate_ignored)"]
