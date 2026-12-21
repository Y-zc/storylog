"""Where docflow keeps its data and its logs, from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

LOGGING = Path(__file__).resolve().parents[2] / "logging"


@dataclass(frozen=True, slots=True)
class Settings:
    database: Path
    log_config: Path
    log_file: Path | None

    @classmethod
    def from_env(cls) -> Settings:
        log_file = os.environ.get("DOCFLOW_LOG_FILE")
        return cls(
            database=Path(os.environ.get("DOCFLOW_DATABASE", "docflow.sqlite3")),
            log_config=Path(os.environ.get("DOCFLOW_LOG_CONFIG", LOGGING / "dev.toml")),
            log_file=Path(log_file) if log_file else None,
        )
