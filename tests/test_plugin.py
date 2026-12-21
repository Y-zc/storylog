import pytest

LEVELS_MODULE = """
import logging
from typing import Annotated

import pytest

from storylog import Dimension, Event, get_logger

Code = Annotated[str, Dimension("code")]


class Flagged(Event, name="thing.flagged", level=logging.WARNING):
    code: Code


logger = get_logger("app")


def test_declared_level(events):
    logger.warning(Flagged(code="a"))


def test_wrong_level(events):
    logger.info(Flagged(code="a"))


@pytest.mark.storylog_any_level
def test_wrong_level_allowed(events):
    logger.info(Flagged(code="a"))
"""


def test_events_fixture_fails_on_the_wrong_level(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(LEVELS_MODULE)
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(passed=3, errors=1)
    result.stdout.fnmatch_lines(
        [
            "*ERROR at teardown of test_wrong_level*",
            "*thing.flagged logged at INFO, declared WARNING*",
        ]
    )
