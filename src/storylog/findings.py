"""Findings reported by the taxonomy and call-site checks."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

__all__ = ["CODES", "Finding", "Report", "Severity", "display_path", "github_annotation"]

CODES = frozenset(
    {
        *(f"EL10{n}" for n in range(7)),
        *(f"EL20{n}" for n in range(1, 7)),
        "EL301",
        "EL302",
        *(f"EL40{n}" for n in range(1, 5)),
    }
)
"""Every code the checks report: EL100-EL106, EL201-EL206, EL301-EL302, EL401-EL404."""


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Finding:
    """One problem, with a stable code such as ``EL201``."""

    code: str
    severity: Severity
    message: str
    path: str | None = None
    line: int | None = None

    def __str__(self) -> str:
        location = _display_location(self.path, self.line)
        prefix = f"{location}: " if location else ""
        return f"{prefix}{self.code} {self.severity}: {self.message}"


@dataclass(frozen=True, slots=True)
class Report:
    """All findings of one check run, sorted by location."""

    findings: tuple[Finding, ...] = ()

    @property
    def errors(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity is Severity.ERROR)

    @property
    def warnings(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity is Severity.WARNING)

    @property
    def ok(self) -> bool:
        """True when there are no errors. Warnings do not fail a report."""
        return not self.errors

    def codes(self) -> list[str]:
        return [f.code for f in self.findings]

    def format(self) -> str:
        return "\n".join(str(f) for f in self.findings) or "no findings"


def display_path(path: str | Path) -> str:
    """A path relative to the working folder when it is inside it, with forward slashes."""
    shown = Path(path)
    with suppress(ValueError):
        shown = shown.relative_to(Path.cwd())
    return shown.as_posix()


def github_annotation(finding: Finding) -> str:
    """The finding as a GitHub Actions workflow command, shown inline on pull requests."""
    properties: list[str] = []
    if finding.path is not None:
        properties.append(f"file={_escape_property(display_path(finding.path))}")
        if finding.line is not None:
            properties.append(f"line={finding.line}")
    properties.append(f"title={_escape_property(finding.code)}")
    return f"::{finding.severity} {','.join(properties)}::{_escape_data(finding.message)}"


def _escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value: str) -> str:
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def _display_location(path: str | None, line: int | None) -> str:
    if path is None:
        return ""
    shown = display_path(path)
    return f"{shown}:{line}" if line is not None else shown
