"""Logging: configured from one TOML file per environment, with storylog's formatters."""

from __future__ import annotations

import atexit
import logging
import logging.config
import logging.handlers
import tomllib
from pathlib import Path
from typing import Any


def configure_logging(config: Path, *, log_file: Path | None = None) -> None:
    """Load a ``dictConfig`` from a TOML file, and start its queue listeners.

    ``log_file`` replaces the ``filename`` of the file handlers, so one configuration
    serves every process.
    """
    with config.open("rb") as file:
        settings: dict[str, Any] = tomllib.load(file)
    if log_file is not None:
        for handler in settings.get("handlers", {}).values():
            if "filename" in handler:
                handler["filename"] = str(log_file)
    logging.config.dictConfig(settings)
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.handlers.QueueHandler) and handler.listener is not None:
            handler.listener.start()
            atexit.register(handler.listener.stop)
