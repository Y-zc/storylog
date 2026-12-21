"""The logging setups the tutorial and the recipes share.

The sections between ``--8<--`` markers are included in the docs and the agent skills.
"""

from __future__ import annotations

import io
import json
from typing import Any

# isort: split
# --8<-- [start:imports]
import logging
import logging.config
from typing import TextIO

from storylog import CaseSampler, ContextFilter, EventFilter, JsonFormatter

# --8<-- [end:imports]


# --8<-- [start:own-handler]
def configure_logging(stream: TextIO, *, sampler: CaseSampler | None = None) -> logging.Handler:
    """What basic_config does, for an application that builds its own handlers."""
    handler = logging.StreamHandler(stream)
    handler.addFilter(EventFilter(sampler=sampler))  # events become name + fields
    handler.addFilter(ContextFilter())  # bound contexts become fields too
    handler.setFormatter(JsonFormatter())  # or TextFormatter(), or your own
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return handler


# --8<-- [end:own-handler]


# --8<-- [start:dict-config]
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,  # the default, True, silences loggers made at import
    "filters": {
        "events": {"()": "storylog.EventFilter"},
        "context": {"()": "storylog.ContextFilter"},
    },
    "formatters": {
        "json": {"()": "storylog.JsonFormatter"},  # or storylog.TextFormatter
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "filters": ["events", "context"],
            "formatter": "json",
        },
    },
    "root": {"level": "INFO", "handlers": ["stdout"]},
}


def configure_from_dict() -> None:
    logging.config.dictConfig(LOGGING)


# --8<-- [end:dict-config]


class JsonLog:
    """What a test sees of a JSON lines log written to memory."""

    def __init__(self, stream: io.StringIO) -> None:
        self.stream = stream

    def lines(self) -> list[str]:
        return self.stream.getvalue().splitlines()

    def records(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.lines()]
