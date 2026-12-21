"""Dimensions: the shared, named fields that events and contexts are built from."""

from __future__ import annotations

import keyword
import logging
import re
from dataclasses import dataclass
from typing import Annotated, get_args, get_origin

__all__ = ["RESERVED_NAMES", "Dimension", "dimension_of"]

_SNAKE_CASE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
_DOTTED = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*")


def _reserved_record_attributes() -> frozenset[str]:
    record = logging.LogRecord("", logging.INFO, "", 0, "", None, None)
    return frozenset(vars(record)) | {"message", "asctime"}


RESERVED_NAMES: frozenset[str] = _reserved_record_attributes()
"""Attribute names a LogRecord already uses. A dimension cannot take one of these."""


@dataclass(frozen=True, slots=True)
class Dimension:
    """Metadata that turns an ``Annotated`` type into a dimension.

    A dimension is a named, typed log field that every event reuses::

        OrderId = Annotated[str, Dimension("order_id", object_type="order", high_cardinality=True)]
        ErrorType = Annotated[str, Dimension("error_type", alias="error.type")]

    An event field annotated with ``OrderId`` must be called ``order_id``. The
    static checks enforce that, and that one name never gets two definitions.

    Attributes:
        name: The field name, lowercase snake_case.
        description: What the value means, for docs and schema exports.
        high_cardinality: True when the value is close to unique per event (ids,
            emails). Backends should not index it or use it as a metric label.
        object_type: Set when the value identifies an object, such as an order or a
            request. Object dimensions are what cases are made of: flows group events
            by them, and the OCEL export turns them into objects.
        alias: The name the value is written under in log records, when it differs
            from the Python name. Use it for OpenTelemetry attribute names such as
            ``error.type``.
    """

    name: str
    description: str = ""
    high_cardinality: bool = False
    object_type: str | None = None
    alias: str | None = None

    def __post_init__(self) -> None:
        if not _SNAKE_CASE.fullmatch(self.name) or keyword.iskeyword(self.name):
            msg = f"Dimension name {self.name!r} must be a lowercase snake_case identifier"
            raise ValueError(msg)
        if self.name in RESERVED_NAMES:
            msg = (
                f"Dimension name {self.name!r} collides with a logging.LogRecord attribute. "
                f"Pick a more specific name, for example {self.name + '_id'!r}."
            )
            raise ValueError(msg)
        if self.object_type is not None and not _SNAKE_CASE.fullmatch(self.object_type):
            msg = f"object_type {self.object_type!r} must be lowercase snake_case"
            raise ValueError(msg)
        if self.alias is not None and (
            not _DOTTED.fullmatch(self.alias)
            or self.alias == self.name
            or self.alias in RESERVED_NAMES
        ):
            msg = (
                f"alias {self.alias!r} of {self.name!r} must be a lowercase dotted name that "
                "differs from the dimension name and from LogRecord attributes"
            )
            raise ValueError(msg)

    @property
    def key(self) -> str:
        """The key the value is written under in log records: the alias, else the name."""
        return self.alias or self.name


def dimension_of(annotated: object) -> Dimension:
    """Return the Dimension of an ``Annotated`` dimension type such as ``OrderId``.

    A Dimension passed directly is returned as it is.
    """
    if isinstance(annotated, Dimension):
        return annotated
    if get_origin(annotated) is Annotated:
        for metadata in get_args(annotated)[1:]:
            if isinstance(metadata, Dimension):
                return metadata
    msg = f"{annotated!r} is not a dimension type: expected Annotated[..., Dimension(...)]"
    raise TypeError(msg)
