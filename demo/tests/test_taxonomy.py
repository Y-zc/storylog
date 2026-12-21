"""The taxonomy is checked like code: every call site, every event, the catalog."""

from __future__ import annotations

from pathlib import Path

import pytest
from storylog.cli import main as storylog

ROOT = Path(__file__).parents[1]


@pytest.fixture(autouse=True)
def _in_the_project(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)  # storylog reads [tool.storylog] from here


def test_every_logger_call_logs_a_known_event(capsys: pytest.CaptureFixture[str]) -> None:
    assert storylog(["check"]) == 0
    assert "no findings" in capsys.readouterr().out


def test_nothing_logs_a_plain_string(capsys: pytest.CaptureFixture[str]) -> None:
    assert storylog(["audit"]) == 0
    assert "0 plain-string calls" in capsys.readouterr().out


def test_the_committed_catalog_is_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    assert storylog(["catalog", "--check"]) == 0, capsys.readouterr().out
