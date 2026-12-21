"""The quick start, end to end.

The application of docs/quickstart.md lives in ``quickstart/``, where its test runs
with the rest of the suite. These tests run it as the page does, in a folder of its
own: the lines it writes are the ones the page shows, and ``storylog check`` passes.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
PAGE = HERE.parents[1] / "docs" / "quickstart.md"
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")
SHOWN_TIME = "2026-12-20T21:22:42.676Z"  # the time on the page


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copytree(HERE / "quickstart" / "myapp", tmp_path / "myapp")
    return tmp_path


def run(project: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=project,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("log_format", ["json", "text"])
def test_the_page_shows_what_the_app_writes(project: Path, log_format: str) -> None:
    result = run(project, "-m", "myapp", STORYLOG_FORMAT=log_format)

    assert result.returncode == 0, result.stderr
    [line] = result.stderr.splitlines()
    assert TIME.sub(SHOWN_TIME, line) in PAGE.read_text(encoding="utf-8")


def test_storylog_check_passes(project: Path) -> None:
    result = run(project, "-m", "storylog", "check", "myapp", "--taxonomy", "myapp.events")

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[0] == "no findings"
