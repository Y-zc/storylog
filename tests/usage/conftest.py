"""Fixtures for the usage suite.

The usage suite is the source of every code example in the docs and the agent
skills: the examples are sections of these tests, so they run on every test run.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator

import pytest
from logsetup import JsonLog, configure_logging


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """Each usage test may configure logging as an application does; undo it after."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.fixture
def json_log() -> JsonLog:
    """Logging configured as in the tutorial, writing JSON lines to memory."""
    stream = io.StringIO()
    configure_logging(stream)
    return JsonLog(stream)
