<!-- Generated from docs/cookbook/testing.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Testing

Typed events make logging testable like any other output: assert on objects, not on strings. This recipe collects the ways to do it, from one assertion to the static checks over a whole package. It uses the password reset from the tutorial, and the shop example from the repository for the checks that need a package. The code uses these imports:

```python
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
```

## One story among many

`events.trace(flow, case)` gives the names of one case's events, in order, in the flow's vocabulary. Other cases logged in the same test do not get in the way.

```python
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
```

## What a failure looks like

`assert_conforms` fails with a report: how many cases conform, which rules broke, the first violations and the variants seen. It also fails when no case of the flow was captured at all, because a check over nothing is almost always a broken test.

```python
def test_what_a_broken_story_looks_like(events: CapturedEvents) -> None:
    logger.info(ResetCompleted(reset_id="rst-x", user_id="u-1"))  # completed out of nowhere

    with pytest.raises(AssertionError) as failure:
        events.assert_conforms(password_reset)

    assert str(failure.value).splitlines()[:3] == [
        "flow password_reset: 1 cases, 0 conforming (0%)",
        "  broken rules:",
        "       1  init(password_reset.requested)",
    ]
```

## Levels

The `events` fixture fails a test at teardown when an event was logged at a level other than its own. Mark a test that does so on purpose:

```python
@pytest.mark.storylog_any_level  # without it, the fixture fails this test at teardown
def test_a_wrong_level_is_caught(events: CapturedEvents) -> None:
    logger.error(ResetExpired(reset_id="rst-y", age_minutes=45))  # declared WARNING

    [mismatch] = events.level_mismatches()
    assert mismatch.level == logging.ERROR
    assert mismatch.event.level == logging.WARNING
```

## Without pytest

`capture_events` is a context manager and works with any test framework.

```python
class PasswordResetTest(unittest.TestCase):
    def test_expiry(self) -> None:
        with capture_events() as events:
            reset_id, token = request_reset("u-3", channel="email", now=NOW)
            complete_reset(reset_id, token, now=NOW + timedelta(hours=1))

        assert events.of(ResetExpired) == [ResetExpired(reset_id=reset_id, age_minutes=60)]
        events.assert_conforms(password_reset)
```

## Static checks

Two tests guard the whole taxonomy and every logger call in a package. The first builds the registry, which validates the taxonomy. The second scans the source code without running it: string messages, events logged at the wrong level, events defined outside the taxonomy, and events that are never logged. `unlogged` lists the events that legitimately have no call site, with the reason.

```python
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
```

When the project keeps its settings in `pyproject.toml` or `storylog.toml`, `check_project()` runs the check with them, so the test, the git hook and the CI job cannot drift apart:

```python
def test_logging_follows_the_project_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(PROJECT)  # pytest usually runs from the project root already
    report = check_project()  # package, taxonomy, unlogged and [check] from the settings
    assert report.ok, report.format()
    assert not report.warnings, report.format()
```

The same check runs from the command line as `storylog check`, which suits CI and coding agents. It reads the package, the taxonomy and `unlogged` from the settings, here `[tool.storylog]` in `pyproject.toml`:

```python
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
```

The codes are listed in Check codes, and Pre-commit and CI runs the same check in git hooks and GitHub Actions. For a codebase that does not use storylog yet, `python -m storylog audit myapp` lists every logger call that logs a plain string, as a to-do list for its taxonomy.
