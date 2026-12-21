"""Validate event, context and flow declarations against the taxonomy rules."""

from __future__ import annotations

import inspect
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from storylog.context import LogContext
from storylog.dimension import Dimension
from storylog.event import Event, is_abstract
from storylog.findings import Finding, Severity
from storylog.flows import Flow
from storylog.schema import FieldSpec, SchemaError, describe
from storylog.structured import Structured

__all__ = ["DEFAULT_NAME_PATTERN", "source_location", "validate_flows", "validate_taxonomy"]

DEFAULT_NAME_PATTERN = r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+"
"""Lowercase dotted snake_case with at least two segments, such as ``order.placed``."""


@dataclass(frozen=True, slots=True)
class _FirstUse:
    dimension: Dimension
    annotation: object
    owner: type[Structured]


def validate_taxonomy(
    events: Iterable[type[Event]],
    contexts: Iterable[type[LogContext]] = (),
    *,
    name_pattern: str = DEFAULT_NAME_PATTERN,
) -> list[Finding]:
    """Check event names and the fields of events and contexts.

    Codes:
        EL100: the class's type hints cannot be resolved.
        EL101: the event name does not match ``name_pattern``.
        EL102: two event classes share one name.
        EL103: a field is not annotated with a Dimension.
        EL104: a field name differs from its dimension name.
        EL105: one dimension name has two different definitions, across events and
            contexts alike.
        EL106: a dimension alias collides with another dimension's name or alias.
    """
    pattern = re.compile(name_pattern)
    findings: list[Finding] = []
    by_name: defaultdict[str, list[type[Event]]] = defaultdict(list)
    first_use: dict[str, _FirstUse] = {}
    classes: list[type[Structured]] = [*events, *contexts]

    for cls in classes:
        path, line = source_location(cls)
        label = _label(cls)

        if issubclass(cls, Event) and not is_abstract(cls):
            by_name[cls.name].append(cls)
            if not pattern.fullmatch(cls.name):
                findings.append(
                    Finding(
                        "EL101",
                        Severity.ERROR,
                        f"{label}: event name {cls.name!r} does not match {name_pattern!r}",
                        path,
                        line,
                    )
                )

        try:
            schema = describe(cls)
        except SchemaError as error:
            findings.append(Finding("EL100", Severity.ERROR, f"{label}: {error}", path, line))
            continue

        for field in schema.fields:
            if field.dimension is None:
                findings.append(
                    Finding(
                        "EL103",
                        Severity.ERROR,
                        f"{label}: field {field.name!r} is not a dimension; "
                        "annotate its type with Dimension(...)",
                        path,
                        line,
                    )
                )
                continue
            if field.name != field.dimension.name:
                findings.append(
                    Finding(
                        "EL104",
                        Severity.ERROR,
                        f"{label}: field {field.name!r} uses dimension "
                        f"{field.dimension.name!r}; rename the field to match",
                        path,
                        line,
                    )
                )
            seen = first_use.setdefault(
                field.dimension.name, _FirstUse(field.dimension, field.annotation, cls)
            )
            if seen.dimension != field.dimension or seen.annotation != field.annotation:
                findings.append(
                    Finding(
                        "EL105",
                        Severity.ERROR,
                        f"{label}: dimension {field.dimension.name!r} is defined differently "
                        f"than in {_label(seen.owner)}",
                        path,
                        line,
                    )
                )

    for name, duplicates in by_name.items():
        if len(duplicates) > 1:
            path, line = source_location(duplicates[-1])
            labels = ", ".join(_label(c) for c in duplicates)
            message = f"event name {name!r} is used by {labels}"
            findings.append(Finding("EL102", Severity.ERROR, message, path, line))

    findings.extend(_alias_collisions(first_use))
    return findings


def _alias_collisions(first_use: dict[str, _FirstUse]) -> list[Finding]:
    findings: list[Finding] = []
    keys: dict[str, str] = {name: name for name in first_use}
    for name, use in first_use.items():
        alias = use.dimension.alias
        if alias is None:
            continue
        other = keys.get(alias)
        if other is not None and other != name:
            path, line = source_location(use.owner)
            message = f"alias {alias!r} of dimension {name!r} collides with dimension {other!r}"
            findings.append(Finding("EL106", Severity.ERROR, message, path, line))
        keys[alias] = name
    return findings


def validate_flows(
    flows: Iterable[Flow],
    events: Iterable[type[Event]],
    contexts: Iterable[type[LogContext]] = (),
) -> list[Finding]:
    """Check flow declarations against the events and contexts of the taxonomy.

    Codes:
        EL401: a flow mentions an event that is not in the taxonomy.
        EL402: a flow's case dimension is not a field of any event or context.
        EL403: an event of a flow cannot carry the case id: it has no such field and
            no context has one either.
        EL404: two flows share one name.
    """
    registered = tuple(events)
    context_dimensions = {
        field.dimension
        for context in contexts
        for field in _fields(context)
        if field.dimension is not None
    }
    event_dimensions = {
        field.dimension
        for event in registered
        for field in _fields(event)
        if field.dimension is not None
    }
    findings: list[Finding] = []
    names: defaultdict[str, list[Flow]] = defaultdict(list)

    for flow in flows:
        path, line = flow.location
        names[flow.name].append(flow)
        for event_type in flow.event_types:
            known = (
                any(issubclass(e, event_type) for e in registered)
                if is_abstract(event_type)
                else event_type in registered
            )
            if not known:
                findings.append(
                    Finding(
                        "EL401",
                        Severity.ERROR,
                        f"flow {flow.name!r} mentions {_label(event_type)}, "
                        "which is not an event of the taxonomy",
                        path,
                        line,
                    )
                )
        if flow.case not in event_dimensions | context_dimensions:
            findings.append(
                Finding(
                    "EL402",
                    Severity.ERROR,
                    f"flow {flow.name!r} is grouped by {flow.case.name!r}, which no event "
                    "or context of the taxonomy declares",
                    path,
                    line,
                )
            )
        elif flow.case not in context_dimensions:
            for event_type in flow.event_types:
                carries = any(f.dimension == flow.case for f in _fields(event_type))
                if not carries:
                    findings.append(
                        Finding(
                            "EL403",
                            Severity.ERROR,
                            f"flow {flow.name!r}: {_label(event_type)} has no "
                            f"{flow.case.name!r} field and no context provides one",
                            path,
                            line,
                        )
                    )

    for name, duplicates in names.items():
        if len(duplicates) > 1:
            path, line = duplicates[-1].location
            message = f"flow name {name!r} is used {len(duplicates)} times"
            findings.append(Finding("EL404", Severity.ERROR, message, path, line))
    return findings


def _fields(cls: type[Structured]) -> tuple[FieldSpec, ...]:
    try:
        return describe(cls).fields
    except SchemaError:
        return ()


def source_location(obj: type) -> tuple[str | None, int | None]:
    """Return the source file and first line of a class, when available."""
    try:
        path = inspect.getsourcefile(obj)
        _, line = inspect.getsourcelines(obj)
    except (OSError, TypeError):
        return None, None
    return path, line


def _label(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"
