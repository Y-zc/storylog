"""Read the dimensions of an event or context class from its type hints."""

from __future__ import annotations

import dataclasses
import types
from dataclasses import dataclass
from typing import Annotated, Union, get_args, get_origin, get_type_hints

from storylog.dimension import Dimension
from storylog.structured import Structured

__all__ = ["FieldSpec", "Schema", "SchemaError", "describe", "record_keys"]

_NONE_TYPE = type(None)


class SchemaError(Exception):
    """The type hints of an event or context class cannot be resolved."""


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """One field of an event or context.

    Attributes:
        name: The field name.
        dimension: The Dimension in the field's ``Annotated`` metadata, or None.
        annotation: The field type without ``Annotated`` metadata and without ``None``.
        optional: True when the field also accepts None.
    """

    name: str
    dimension: Dimension | None
    annotation: object
    optional: bool


@dataclass(frozen=True, slots=True)
class Schema:
    """The resolved fields of an event or context class."""

    cls: type[Structured]
    fields: tuple[FieldSpec, ...]

    def field(self, name: str) -> FieldSpec | None:
        return next((f for f in self.fields if f.name == name), None)


_SCHEMAS: dict[type[Structured], Schema] = {}
_KEYS: dict[type[Structured], dict[str, str]] = {}


def describe(cls: type[Structured]) -> Schema:
    """Resolve the fields and dimensions of an event or context class.

    Raises:
        SchemaError: when a type hint refers to a name that cannot be resolved,
            for example one imported only under ``TYPE_CHECKING``.
    """
    cached = _SCHEMAS.get(cls)
    if cached is not None:
        return cached
    try:
        hints = get_type_hints(cls, include_extras=True)
    except (NameError, TypeError) as error:
        msg = f"cannot resolve the type hints of {cls.__qualname__}: {error}"
        raise SchemaError(msg) from error
    fields = tuple(_field(f.name, hints[f.name]) for f in dataclasses.fields(cls))
    schema = _SCHEMAS[cls] = Schema(cls=cls, fields=fields)
    return schema


def record_keys(cls: type[Structured]) -> dict[str, str]:
    """Map each field name to the key it is written under in log records.

    That is the dimension's alias when it has one, else the field name. When the
    type hints cannot be resolved, field names are used, so logging never fails.
    """
    cached = _KEYS.get(cls)
    if cached is not None:
        return cached
    try:
        fields = describe(cls).fields
    except SchemaError:
        keys = {name: name for name in cls.__storylog_fields__}
    else:
        keys = {f.name: f.dimension.key if f.dimension else f.name for f in fields}
    _KEYS[cls] = keys
    return keys


def _field(name: str, hint: object) -> FieldSpec:
    hint, optional = _strip_none(hint)
    dimension: Dimension | None = None
    if get_origin(hint) is Annotated:
        hint, *metadata = get_args(hint)
        dimension = next((m for m in metadata if isinstance(m, Dimension)), None)
        hint, inner_optional = _strip_none(hint)
        optional = optional or inner_optional
    return FieldSpec(name=name, dimension=dimension, annotation=hint, optional=optional)


def _strip_none(hint: object) -> tuple[object, bool]:
    if get_origin(hint) not in (Union, types.UnionType):
        return hint, False
    args = get_args(hint)
    if _NONE_TYPE not in args:
        return hint, False
    rest = [arg for arg in args if arg is not _NONE_TYPE]
    # A union of several types plus None stays as it is; only X | None is unwrapped.
    return (rest[0] if len(rest) == 1 else hint), True
