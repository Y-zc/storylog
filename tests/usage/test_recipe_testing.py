"""Recipe: testing with events, from one assertion to the static checks.

Uses the password reset from the tutorial, and the shop example for the checks that
need a package.
"""

from __future__ import annotations

from test_tutorial import (
    NOW,
    ResetCompleted,
    ResetExpired,
    complete_reset,
    password_reset,
    request_reset,
)

# isort: split
# --8<-- [start:imports]
import io
import logging
import unittest
from datetime import timedelta
from pathlib import Path

import pytest

from storylog import EventRegistry, get_logger
from storylog.checks import check_package, check_project
from storylog.cli import main
from storylog.testing import CapturedEvents, capture_events

# --8<-- [end:imports]

logger = get_logger(__name__)


# --8<-- [start:one-case]
def test_one_story_among_many(events: CapturedEvents) -> None:
    first, token = request_reset("u-1", channel="email", now=NOW)
    second, _ = request_reset("u-2", channel="sms", now=NOW)
    complete_reset(first, token, now=NOW + timedelta(minutes=3))

    assert events.trace(password_reset, first) == [
        "password_reset.requested",
        "password_reset.link_sent",
        "password_reset.completed",
    ]
    assert events.trace(password_reset, second) == [
        "password_reset.requested",
        "password_reset.link_sent",
    ]


# --8<-- [end:one-case]


# --8<-- [start:failure]
def test_what_a_broken_story_looks_like(events: CapturedEvents) -> None:
    logger.info(ResetCompleted(reset_id="rst-x", user_id="u-1"))  # completed out of nowhere

    with pytest.raises(AssertionError) as failure:
        events.assert_conforms(password_reset)

    assert str(failure.value).splitlines()[:3] == [
        "flow password_reset: 1 cases, 0 conforming (0%)",
        "  broken rules:",
        "       1  init(password_reset.requested)",
    ]


# --8<-- [end:failure]


def test_no_case_is_a_failure_too(events: CapturedEvents) -> None:
    with pytest.raises(AssertionError, match="no case of flow 'password_reset' was captured"):
        events.assert_conforms(password_reset)


# --8<-- [start:levels]
@pytest.mark.storylog_any_level  # without it, the fixture fails this test at teardown
def test_a_wrong_level_is_caught(events: CapturedEvents) -> None:
    logger.error(ResetExpired(reset_id="rst-y", age_minutes=45))  # declared WARNING

    [mismatch] = events.level_mismatches()
    assert mismatch.level == logging.ERROR
    assert mismatch.event.level == logging.WARNING


# --8<-- [end:levels]


# --8<-- [start:unittest]
class PasswordResetTest(unittest.TestCase):
    def test_expiry(self) -> None:
        with capture_events() as events:
            reset_id, token = request_reset("u-3", channel="email", now=NOW)
            complete_reset(reset_id, token, now=NOW + timedelta(hours=1))

        assert events.of(ResetExpired) == [ResetExpired(reset_id=reset_id, age_minutes=60)]
        events.assert_conforms(password_reset)


# --8<-- [end:unittest]


# --8<-- [start:static]
def test_the_taxonomy_is_valid() -> None:
    registry = EventRegistry.from_package("shop.telemetry")  # raises TaxonomyError if not
    assert "order.placed" in registry


def test_logging_follows_the_taxonomy() -> None:
    report = check_package(
        "shop",
        taxonomy="shop.telemetry",
        unlogged={
            "payment.authorization.attempt_failed": "logged by the stamina retry hook",
            "payment.refunded": "logged by the refund worker, not part of this example",
        },
    )
    assert report.ok, report.format()
    assert not report.warnings, report.format()


# --8<-- [end:static]

PROJECT = Path(__file__).parent / "ci_example"  # a project with [tool.storylog] settings


# --8<-- [start:static-project]
def test_logging_follows_the_project_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(PROJECT)  # pytest usually runs from the project root already
    report = check_project()  # package, taxonomy, unlogged and [check] from the settings
    assert report.ok, report.format()
    assert not report.warnings, report.format()


# --8<-- [end:static-project]


# --8<-- [start:static-cli]
PYPROJECT = """
[tool.storylog]
package = "shop"
taxonomy = "shop.telemetry"

[tool.storylog.unlogged]
"payment.authorization.attempt_failed" = "logged by the stamina retry hook"
"""


def test_the_same_check_from_the_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    monkeypatch.chdir(tmp_path)  # a project whose pyproject.toml has [tool.storylog]

    out = io.StringIO()
    code = main(["check"], stdout=out)  # the shell command: storylog check

    assert code == 0  # warnings do not fail the check unless --strict
    assert out.getvalue().splitlines()[-1] == "0 errors, 1 warnings"
    assert "EL301 warning: event 'payment.refunded'" in out.getvalue()


# --8<-- [end:static-cli]
