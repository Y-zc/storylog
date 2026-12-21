"""Pytest plugin, registered through the ``pytest11`` entry point."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest

from storylog.testing import CapturedEvents, capture_events

_ANY_LEVEL = "storylog_any_level"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        f"{_ANY_LEVEL}: allow events to be logged at levels other than their declared level",
    )


@pytest.fixture
def events(request: pytest.FixtureRequest) -> Iterator[CapturedEvents]:
    """Events logged during the test, as typed objects.

    The test fails at teardown when an event was logged at a level other than its
    declared level, unless it is marked ``@pytest.mark.storylog_any_level``.

    Example::

        def test_place_order(events):
            place_order(order_id="o-123", items=["a", "b", "c"])
            assert events.of(OrderPlaced) == [OrderPlaced(order_id="o-123", item_count=3)]
    """
    with capture_events() as captured:
        yield captured
    if request.node.get_closest_marker(_ANY_LEVEL) is not None:
        return
    mismatches = captured.level_mismatches()
    if mismatches:
        lines = [
            f"  {c.event.name} logged at {logging.getLevelName(c.level)}, "
            f"declared {logging.getLevelName(c.event.level)} (logger {c.logger!r})"
            for c in mismatches
        ]
        pytest.fail("events logged at the wrong level:\n" + "\n".join(lines), pytrace=False)
