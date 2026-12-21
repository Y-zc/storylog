"""The shared base of events and log contexts: frozen, keyword-only dataclasses."""

import dataclasses
from typing import Any, ClassVar, dataclass_transform

__all__ = ["Structured", "fields_of"]


@dataclass_transform(frozen_default=True, kw_only_default=True)
class Structured:
    """Base of Event and LogContext.

    Every subclass becomes a frozen, keyword-only dataclass. Its fields are meant to
    be dimensions; the taxonomy checks enforce that.
    """

    __slots__ = ()

    # Lets type checkers treat subclasses as dataclasses (dataclasses.fields, etc.).
    __dataclass_fields__: ClassVar[dict[str, dataclasses.Field[Any]]]
    __storylog_fields__: ClassVar[tuple[str, ...]]
    __storylog_reserved__: ClassVar[frozenset[str]] = frozenset()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        dataclasses.dataclass(frozen=True, kw_only=True)(cls)
        names = tuple(field.name for field in dataclasses.fields(cls))
        clashes = sorted(cls.__storylog_reserved__.intersection(names))
        if clashes:
            msg = f"{cls.__qualname__}: {', '.join(map(repr, clashes))} cannot be a field"
            raise TypeError(msg)
        cls.__storylog_fields__ = names


def fields_of(obj: Structured) -> dict[str, object]:
    """Return the fields of an event or a context as a dict, in declaration order."""
    return {key: getattr(obj, key) for key in obj.__storylog_fields__}
