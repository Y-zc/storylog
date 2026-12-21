"""Static checks: run them from one test in your own suite.

Example::

    from storylog.checks import check_package

    def test_taxonomy() -> None:
        report = check_package("myapp", taxonomy="myapp.telemetry")
        assert report.ok, report.format()
"""

from __future__ import annotations

import functools
import importlib
import logging
from collections.abc import Collection, Mapping

from storylog.callsites import DEFAULT_LOGGER_PATTERN, LogCall, scan_package
from storylog.config import Config, load_config
from storylog.event import Event, is_abstract
from storylog.findings import Finding, Report, Severity
from storylog.registry import collect_contexts, collect_events, collect_flows
from storylog.taxonomy import (
    DEFAULT_NAME_PATTERN,
    source_location,
    validate_flows,
    validate_taxonomy,
)

__all__ = ["check_package", "check_project"]


def check_package(
    package: str,
    *,
    taxonomy: str,
    unlogged: Mapping[str, str] | None = None,
    name_pattern: str = DEFAULT_NAME_PATTERN,
    logger_pattern: str = DEFAULT_LOGGER_PATTERN,
    ignore: Collection[str] = (),
) -> Report:
    """Check the taxonomy and every logger call in ``package``.

    Args:
        package: The package whose source is scanned for logger calls.
        taxonomy: The package or module that defines the events, contexts and flows.
        unlogged: Events that may have no call site in ``package``, mapped to the
            reason, for example ``{"payment.refunded": "logged by the refund worker"}``.
        name_pattern: The regular expression every event name must match.
        logger_pattern: The regular expression that identifies logger receivers.
        ignore: Codes to leave out of the report, such as ``{"EL203"}``.

    Besides the taxonomy codes (EL100 to EL106) and the flow codes (EL401 to EL404),
    the call sites produce:
        EL201 (error): a logger receives a string message instead of an event.
        EL202 (error): a logged event is not defined under ``taxonomy``.
        EL203 (warning): the message is neither an event constructed in the call nor
            a local name that only ever holds one event class, so it cannot be verified.
        EL204 (error): positional arguments follow an event; the EventFilter drops them.
        EL205 (error): an event is logged at a level other than its declared level.
        EL206 (error): an abstract event is constructed in a logger call.
        EL301 (warning): a registered event is never logged.
        EL302 (warning): an ``unlogged`` entry is stale or names an unknown event.
    """
    allowed = dict(unlogged or {})
    for name, reason in allowed.items():
        if not reason.strip():
            msg = f"unlogged[{name!r}] needs a reason"
            raise ValueError(msg)

    registered = collect_events(taxonomy)
    contexts = collect_contexts(taxonomy)
    findings = [
        *validate_taxonomy(registered, contexts, name_pattern=name_pattern),
        *validate_flows(collect_flows(taxonomy), registered, contexts),
    ]
    registered_set = set(registered)
    logged: set[type[Event]] = set()

    for call in scan_package(package, logger_pattern=logger_pattern):
        if call.is_string:
            findings.append(
                _at(
                    call,
                    "EL201",
                    Severity.ERROR,
                    f"logger receives a string message ({call.source}); log an event instead",
                )
            )
            continue
        target = _resolve(call.constructor) if call.constructor is not None else None
        if not (isinstance(target, type) and issubclass(target, Event)):
            findings.append(
                _at(
                    call,
                    "EL203",
                    Severity.WARNING,
                    f"cannot verify the message ({call.source}); construct the event "
                    "in the logger call, or in a local name holding only that event",
                )
            )
            continue
        findings.extend(_check_event_call(call, target, taxonomy))
        if target in registered_set:
            logged.add(target)

    findings.extend(_coverage(registered, logged, allowed, package))
    kept = [finding for finding in findings if finding.code not in ignore]
    return Report(tuple(sorted(kept, key=_sort_key)))


def check_project(config: Config | None = None) -> Report:
    """``check_package`` with the project's settings: what ``storylog check`` runs.

    The settings come from the nearest storylog.toml or ``[tool.storylog]`` (see
    ``storylog.config``), unless ``config`` is given. Package and taxonomy are required.
    """
    config = config if config is not None else load_config()
    if config.package is None or config.taxonomy is None:
        where = config.source or "storylog.toml or [tool.storylog] in pyproject.toml"
        msg = f"set package and taxonomy in {where}"
        raise ValueError(msg)
    config.extend_sys_path()
    return check_package(
        config.package,
        taxonomy=config.taxonomy,
        unlogged=config.unlogged,
        name_pattern=config.check.name_pattern,
        logger_pattern=config.check.logger_pattern,
        ignore=config.check.ignore,
    )


def _check_event_call(call: LogCall, event: type[Event], taxonomy: str) -> list[Finding]:
    findings: list[Finding] = []
    label = f"{event.__qualname__}(...)"
    if is_abstract(event):
        message = f"{label} is abstract and cannot be logged; log a named subclass"
        return [_at(call, "EL206", Severity.ERROR, message)]
    if call.extra_args:
        findings.append(
            _at(
                call,
                "EL204",
                Severity.ERROR,
                f"positional arguments after {label} are dropped; make them event fields",
            )
        )
    if call.level is not None and call.level != event.level:
        findings.append(
            _at(
                call,
                "EL205",
                Severity.ERROR,
                f"{label} is declared at {logging.getLevelName(event.level)} "
                f"but logged at {logging.getLevelName(call.level)}",
            )
        )
    if event.__module__ != taxonomy and not event.__module__.startswith(f"{taxonomy}."):
        findings.append(
            _at(
                call,
                "EL202",
                Severity.ERROR,
                f"{event.__module__}.{event.__qualname__} ({event.name!r}) "
                f"is not defined under {taxonomy!r}",
            )
        )
    return findings


def _coverage(
    registered: tuple[type[Event], ...],
    logged: set[type[Event]],
    allowed: Mapping[str, str],
    package: str,
) -> list[Finding]:
    findings: list[Finding] = []
    for event in registered:
        if event in logged or event.name in allowed:
            continue
        path, line = source_location(event)
        findings.append(
            Finding(
                "EL301",
                Severity.WARNING,
                f"event {event.name!r} ({event.__qualname__}) is never logged in {package!r}",
                path,
                line,
            )
        )
    known_names = {event.name for event in registered}
    logged_names = {event.name for event in logged}
    for name in allowed:
        if name not in known_names:
            message = f"unlogged names an unknown event {name!r}"
            findings.append(Finding("EL302", Severity.WARNING, message))
        elif name in logged_names:
            message = f"unlogged entry {name!r} is stale: it is logged"
            findings.append(Finding("EL302", Severity.WARNING, message))
    return findings


def _at(call: LogCall, code: str, severity: Severity, message: str) -> Finding:
    return Finding(code, severity, message, str(call.path), call.line)


def _sort_key(finding: Finding) -> tuple[str, int, str]:
    return (finding.path or "", finding.line or 0, finding.code)


@functools.cache
def _resolve(dotted: str) -> object | None:
    """Import the longest module prefix of ``dotted`` and look up the rest."""
    parts = dotted.split(".")
    for split in range(len(parts), 0, -1):
        try:
            target: object = importlib.import_module(".".join(parts[:split]))
        except ImportError:
            continue
        try:
            for attribute in parts[split:]:
                target = getattr(target, attribute)
        except AttributeError:
            return None
        return target
    return None
