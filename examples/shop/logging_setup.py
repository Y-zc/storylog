"""Logging configuration: storylog's filters and formatter on one handler."""

from __future__ import annotations

import logging
from typing import TextIO

from shop.resilience import install_retry_hooks
from storylog import basic_config
from storylog.formatters import Format


def configure(
    stream: TextIO | None = None,
    *,
    level: int = logging.INFO,
    detail_rate: float = 1.0,
    log_format: Format | None = "json",
) -> logging.Handler:
    """Log every record, keeping retry details for ``detail_rate`` of requests.

    ``log_format=None`` lets the STORYLOG_FORMAT environment variable choose.
    """
    handler = basic_config(
        format=log_format,
        stream=stream,
        level=level,
        sample_by="correlation_id",
        rates={"detail": detail_rate},
    )
    install_retry_hooks()
    return handler
