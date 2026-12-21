"""Settings for the storylog tools, read from a file. Every setting has a default.

storylog reads the nearest ``storylog.toml``, or the nearest ``pyproject.toml`` with a
``[tool.storylog]`` table, looking in the working folder and then its parents. In
``storylog.toml`` the tables have no ``tool.storylog`` prefix::

    package = "myapp"
    taxonomy = "myapp.telemetry"

    [report]
    granularity = "step"   # our logs sample details

The settings configure the tools: the checks, the reports, reading logs, exports and
the agent skills. What an event means (its name, level, granularity and fields) is
code, in the taxonomy, and no file changes it: the same class must mean the same thing
in every project and every environment that imports it.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from storylog.callsites import DEFAULT_LOGGER_PATTERN
from storylog.findings import CODES
from storylog.formatters import LogFormat
from storylog.granularity import Granularity
from storylog.taxonomy import DEFAULT_NAME_PATTERN

__all__ = [
    "CONFIG_FILE",
    "DESCRIPTIONS",
    "CatalogSettings",
    "CheckSettings",
    "Config",
    "ConfigError",
    "ExportSettings",
    "LogSettings",
    "ReportSettings",
    "SkillSettings",
    "find_config",
    "load_config",
    "read_config",
    "relative_to_source",
    "render_config",
]

CONFIG_FILE = "storylog.toml"
_PYPROJECT = "pyproject.toml"


class ConfigError(ValueError):
    """A settings file holds an unknown key or a value of the wrong type."""


@dataclass(frozen=True, slots=True)
class CheckSettings:
    """``[check]``: the static checks of ``storylog check`` and ``check_package``."""

    name_pattern: str = DEFAULT_NAME_PATTERN
    logger_pattern: str = DEFAULT_LOGGER_PATTERN
    strict: bool = False
    ignore: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReportSettings:
    """``[report]``: flow reports from log files."""

    granularity: Granularity = Granularity.DETAIL
    top: int = 5
    strict: bool = False


@dataclass(frozen=True, slots=True)
class LogSettings:
    """``[logs]``: how your logs are written, for reading them back."""

    message_key: str = "message"
    time_key: str = "time"
    format: LogFormat = "auto"


@dataclass(frozen=True, slots=True)
class ExportSettings:
    """``[export]``: event log exports."""

    case: str | None = None


@dataclass(frozen=True, slots=True)
class CatalogSettings:
    """``[catalog]``: where ``storylog catalog`` writes the event catalog."""

    output: Path | None = None


@dataclass(frozen=True, slots=True)
class SkillSettings:
    """``[skills]``: where the agent skills are installed and checked."""

    dest: Path = Path(".agents/skills")


@dataclass(frozen=True, slots=True)
class Config:
    """All settings, with paths resolved against the file they came from."""

    package: str | None = None
    taxonomy: str | None = None
    pythonpath: tuple[Path, ...] = ()
    unlogged: Mapping[str, str] = field(default_factory=dict[str, str])
    check: CheckSettings = CheckSettings()
    report: ReportSettings = ReportSettings()
    logs: LogSettings = LogSettings()
    export: ExportSettings = ExportSettings()
    catalog: CatalogSettings = CatalogSettings()
    skills: SkillSettings = SkillSettings()
    source: Path | None = None

    def extend_sys_path(self) -> None:
        """Make ``pythonpath`` importable, as pytest does with its own setting."""
        for folder in reversed(self.pythonpath):
            entry = str(folder)
            if entry not in sys.path:
                sys.path.insert(0, entry)


def find_config(start: Path | None = None) -> Path | None:
    """The settings file that applies in ``start`` (default: the working folder).

    The nearest folder wins. Within a folder, ``storylog.toml`` comes before
    ``pyproject.toml``, and a ``pyproject.toml`` only counts if it has ``[tool.storylog]``.
    """
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        own = folder / CONFIG_FILE
        if own.is_file():
            return own
        pyproject = folder / _PYPROJECT
        if pyproject.is_file() and _has_tool_table(pyproject):
            return pyproject
    return None


def load_config(start: Path | None = None, *, path: Path | None = None) -> Config:
    """The settings that apply in ``start``, or those of ``path``; defaults if there are none."""
    source = path or find_config(start)
    return Config() if source is None else read_config(source)


def read_config(path: Path) -> Config:
    """The settings in one file: ``[tool.storylog]`` in a ``pyproject.toml``, else the whole file.

    So ``--config ci.toml`` reads a file written like storylog.toml.
    """
    path = path.resolve()
    with path.open("rb") as file:
        data = tomllib.load(file)
    if path.name != _PYPROJECT:
        table, prefix, where = data, "", f"{path}"
    else:
        table = data.get("tool", {}).get("storylog", {})
        prefix, where = "tool.storylog.", f"{path} [tool.storylog]"
    if not isinstance(table, dict):
        msg = f"{where} must be a table"
        raise ConfigError(msg)
    return _config(cast("dict[str, object]", table), path, where, prefix)


def _config(table: dict[str, object], source: Path, where: str, prefix: str) -> Config:
    _known(table, ["package", "taxonomy", "pythonpath", "unlogged", *_SECTIONS], where)
    sections = {
        name: read(_table(table, name, where), f"{source} [{prefix}{name}]", source.parent)
        for name, read in _SECTIONS.items()
    }
    return Config(
        package=_string(table, "package", where),
        taxonomy=_string(table, "taxonomy", where),
        pythonpath=tuple(
            (source.parent / folder).resolve() for folder in _strings(table, "pythonpath", where)
        ),
        unlogged=_reasons(_table(table, "unlogged", where), where),
        check=cast("CheckSettings", sections["check"]),
        report=cast("ReportSettings", sections["report"]),
        logs=cast("LogSettings", sections["logs"]),
        export=cast("ExportSettings", sections["export"]),
        catalog=cast("CatalogSettings", sections["catalog"]),
        skills=cast("SkillSettings", sections["skills"]),
        source=source,
    )


def _check(table: dict[str, object], where: str, _base: Path) -> CheckSettings:
    _known(table, ["name-pattern", "logger-pattern", "strict", "ignore"], where)
    defaults = CheckSettings()
    ignore = _strings(table, "ignore", where)
    unknown = sorted(set(ignore) - CODES)
    if unknown:
        msg = f"{where}: ignore names unknown codes: {', '.join(unknown)}"
        raise ConfigError(msg)
    return CheckSettings(
        name_pattern=_pattern(table, "name-pattern", where) or defaults.name_pattern,
        logger_pattern=_pattern(table, "logger-pattern", where) or defaults.logger_pattern,
        strict=_bool(table, "strict", where, defaults.strict),
        ignore=tuple(ignore),
    )


def _report(table: dict[str, object], where: str, _base: Path) -> ReportSettings:
    _known(table, ["granularity", "top", "strict"], where)
    defaults = ReportSettings()
    tier = _string(table, "granularity", where)
    names = [g.name.lower() for g in Granularity]
    if tier is not None and tier not in names:
        msg = f"{where}: granularity must be one of {', '.join(names)}, got {tier!r}"
        raise ConfigError(msg)
    top = table.get("top", defaults.top)
    if not isinstance(top, int) or isinstance(top, bool) or top < 1:
        msg = f"{where}: top must be a whole number of at least 1"
        raise ConfigError(msg)
    return ReportSettings(
        granularity=Granularity[tier.upper()] if tier else defaults.granularity,
        top=top,
        strict=_bool(table, "strict", where, defaults.strict),
    )


_LOG_FORMATS: dict[str, LogFormat] = {"auto": "auto", "json": "json", "text": "text"}


def _logs(table: dict[str, object], where: str, _base: Path) -> LogSettings:
    _known(table, ["message-key", "time-key", "format"], where)
    defaults = LogSettings()
    log_format = _string(table, "format", where)
    if log_format is not None and log_format not in _LOG_FORMATS:
        msg = f"{where}: format must be one of auto, json, text, got {log_format!r}"
        raise ConfigError(msg)
    return LogSettings(
        message_key=_string(table, "message-key", where, required=True) or defaults.message_key,
        time_key=_string(table, "time-key", where, required=True) or defaults.time_key,
        format=_LOG_FORMATS[log_format] if log_format else defaults.format,
    )


def _export(table: dict[str, object], where: str, _base: Path) -> ExportSettings:
    _known(table, ["case"], where)
    return ExportSettings(case=_string(table, "case", where))


def _catalog(table: dict[str, object], where: str, base: Path) -> CatalogSettings:
    _known(table, ["output"], where)
    output = _string(table, "output", where, required=True)
    return CatalogSettings(output=base / output if output else None)


def _skills(table: dict[str, object], where: str, base: Path) -> SkillSettings:
    _known(table, ["dest"], where)
    dest = _string(table, "dest", where, required=True)
    return SkillSettings(dest=base / (dest or SkillSettings().dest))


_SECTIONS = {
    "check": _check,
    "report": _report,
    "logs": _logs,
    "export": _export,
    "catalog": _catalog,
    "skills": _skills,
}


def _has_tool_table(path: Path) -> bool:
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError):
        return False
    tool = data.get("tool")
    return isinstance(tool, dict) and "storylog" in tool


def _known(table: Mapping[str, object], keys: Iterable[str], where: str) -> None:
    unknown = sorted(set(table) - set(keys))
    if unknown:
        msg = f"{where}: unknown keys: {', '.join(unknown)}"
        raise ConfigError(msg)


def _table(table: Mapping[str, object], key: str, where: str) -> dict[str, object]:
    value = table.get(key, {})
    if not isinstance(value, dict):
        msg = f"{where}: {key} must be a table"
        raise ConfigError(msg)
    return cast("dict[str, object]", value)


def _string(
    table: Mapping[str, object], key: str, where: str, *, required: bool = False
) -> str | None:
    value = table.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        msg = f"{where}: {key} must be a{' non-empty' if required else ''} string"
        raise ConfigError(msg)
    return value


def _bool(table: Mapping[str, object], key: str, where: str, default: bool) -> bool:
    value = table.get(key, default)
    if not isinstance(value, bool):
        msg = f"{where}: {key} must be true or false"
        raise ConfigError(msg)
    return value


def _pattern(table: Mapping[str, object], key: str, where: str) -> str | None:
    value = _string(table, key, where, required=True)
    if value is not None:
        try:
            re.compile(value)
        except re.error as error:
            msg = f"{where}: {key} is not a regular expression: {error}"
            raise ConfigError(msg) from error
    return value


def _strings(table: Mapping[str, object], key: str, where: str) -> list[str]:
    value = table.get(key, [])
    msg = f"{where}: {key} must be a list of strings"
    if not isinstance(value, list):
        raise ConfigError(msg)
    items: list[str] = []
    for item in cast("list[object]", value):
        if not isinstance(item, str):
            raise ConfigError(msg)
        items.append(item)
    return items


def _reasons(table: Mapping[str, object], where: str) -> dict[str, str]:
    reasons: dict[str, str] = {}
    for name, reason in table.items():
        if not isinstance(reason, str) or not reason.strip():
            msg = f"{where}: unlogged maps event names to non-empty reasons"
            raise ConfigError(msg)
        reasons[name] = reason
    return reasons


def relative_to_source(config: Config, path: Path) -> str:
    """A path as it would be written in the settings file: relative to the file's folder."""
    base = config.source.parent if config.source else Path.cwd()
    return Path(os.path.relpath(path, base)).as_posix()


DESCRIPTIONS: dict[str, str] = {
    "package": "The package whose logger calls the checks scan, such as myapp.",
    "taxonomy": "The package or module that defines the events, contexts and flows.",
    "pythonpath": "Folders to import from, relative to this file, if the project is not installed.",
    "unlogged": "Events with no call site in the package, each with the reason.",
    "check.name-pattern": "The regular expression every event name must match.",
    "check.logger-pattern": "The regular expression for names that hold loggers.",
    "check.strict": "Fail on warnings too, not only on errors.",
    "check.ignore": 'Check codes to leave out, such as ["EL203"].',
    "report.granularity": "The finest tier to check: detail, step or milestone. "
    "Use step when details are sampled.",
    "report.top": "How many variants and violations to show per flow.",
    "report.strict": "Exit with 1 when a flow rule is broken.",
    "logs.message-key": "The JSON key that holds the event name. structlog's JSON uses event.",
    "logs.time-key": "The JSON key of the timestamp. structlog's TimeStamper uses timestamp.",
    "logs.format": "json, text (storylog's TextFormatter), or auto to tell them apart per line.",
    "export.case": "The case dimension for XES and CSV exports, such as order_id.",
    "catalog.output": "Where storylog catalog writes the event catalog, relative to this file.",
    "skills.dest": "Where the agent skills are installed, relative to this file. "
    "Claude Code reads .claude/skills.",
}
"""One line per setting, used by ``storylog config --defaults`` and the docs."""


def render_config(config: Config, *, comments: bool = False) -> str:
    """``config`` as a storylog.toml file: what ``storylog config`` prints.

    Unset settings are commented out. With ``comments``, each setting gets its
    description from ``DESCRIPTIONS``, and the header says the file lists defaults.
    """
    lines: list[str] = []
    if comments:
        lines += [
            "# storylog.toml: every setting, with its default. Each is optional.",
            "# In pyproject.toml, put the same keys under [tool.storylog] and",
            "# the tables under [tool.storylog.check], [tool.storylog.report] and so on.",
        ]
    elif config.source is None:
        lines.append("# No storylog.toml or [tool.storylog] found: these are the defaults.")
    else:
        table = " [tool.storylog]" if config.source.name == _PYPROJECT else ""
        from storylog.findings import display_path

        lines.append(
            f"# Settings from {display_path(config.source)}{table}, with defaults for the rest."
        )

    def setting(key: str, value: object, example: object = None) -> None:
        name = key.rpartition(".")[2]
        if comments:
            if lines[-1] and not lines[-1].startswith("["):
                lines.append("")
            lines.append(f"# {DESCRIPTIONS[key]}")
        if value is None:
            unset = "" if comments else "  # not set"
            lines.append(f"# {name} = {_toml(example)}{unset}")
        else:
            lines.append(f"{name} = {_toml(value)}")

    lines.append("")
    setting("package", config.package, "myapp")
    setting("taxonomy", config.taxonomy, "myapp.telemetry")
    setting("pythonpath", [relative_to_source(config, folder) for folder in config.pythonpath])
    lines += ["", "[unlogged]"]
    if comments:
        lines.append(f"# {DESCRIPTIONS['unlogged']}")
    if config.unlogged:
        lines += [f"{_key(name)} = {_toml(reason)}" for name, reason in config.unlogged.items()]
    else:
        lines.append('# "payment.refunded" = "logged by the refund worker"')
    check, report, logs = config.check, config.report, config.logs
    lines += ["", "[check]"]
    setting("check.name-pattern", check.name_pattern)
    setting("check.logger-pattern", check.logger_pattern)
    setting("check.strict", check.strict)
    setting("check.ignore", list(check.ignore))
    lines += ["", "[report]"]
    setting("report.granularity", report.granularity.name.lower())
    setting("report.top", report.top)
    setting("report.strict", report.strict)
    lines += ["", "[logs]"]
    setting("logs.message-key", logs.message_key)
    setting("logs.time-key", logs.time_key)
    setting("logs.format", logs.format)
    lines += ["", "[export]"]
    setting("export.case", config.export.case, "order_id")
    lines += ["", "[catalog]"]
    output = config.catalog.output
    setting(
        "catalog.output",
        relative_to_source(config, output) if output else None,
        "docs/events.md",
    )
    lines += ["", "[skills]"]
    setting("skills.dest", relative_to_source(config, config.skills.dest))
    return "\n".join(lines) + "\n"


_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


def _key(name: str) -> str:
    return name if _BARE_KEY.fullmatch(name) else _toml(name)


def _toml(value: object) -> str:
    match value:
        case bool():
            return "true" if value else "false"
        case int():
            return str(value)
        case str() if "\\" in value and "'" not in value and value.isprintable():
            return f"'{value}'"  # a literal string keeps regular expressions readable
        case str():
            return json.dumps(value, ensure_ascii=False)
        case list():
            return "[" + ", ".join(_toml(item) for item in cast("list[object]", value)) + "]"
        case _:
            msg = f"cannot write {value!r} as TOML"
            raise TypeError(msg)
