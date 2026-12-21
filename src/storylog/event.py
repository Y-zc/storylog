"""The Event base class."""

import logging
from typing import Any, ClassVar, Self

from storylog.granularity import Granularity
from storylog.structured import Structured, fields_of

__all__ = ["Event", "is_abstract"]


class Event(Structured):
    """Base class for log events.

    A subclass names its event with a class keyword, optionally declares its level
    and granularity, and declares its fields with dimension types. It becomes a
    frozen, keyword-only dataclass automatically::

        class PaymentDeclined(
            Event,
            name="payment.declined",
            level=logging.WARNING,
            granularity=Granularity.MILESTONE,
        ):
            order_id: OrderId
            decline_reason: DeclineReason

    Log an instance with the logger method that matches its level::

        logger.warning(PaymentDeclined(order_id="o-123", decline_reason="limit_exceeded"))

    The static checks (EL205) and the ``events`` fixture verify that every call site
    uses the declared level.

    An abstract event (``abstract=True``) has no name. It shares fields, a level and
    a granularity with its subclasses, which is how patterns such as retries are
    built. It cannot be logged itself. Subclasses inherit level and granularity
    unless they declare their own.
    """

    __slots__ = ()
    __storylog_reserved__ = frozenset({"name", "level", "granularity"})
    __storylog_abstract__: ClassVar[bool] = True

    name: ClassVar[str]
    """The event name. It becomes the log message once an EventFilter unpacks the event."""

    level: ClassVar[int] = logging.INFO
    """The level this event is always logged at."""

    granularity: ClassVar[Granularity] = Granularity.STEP
    """The tier of detail this event belongs to, used by sampling and flow checks."""

    def __init_subclass__(
        cls,
        *,
        name: str | None = None,
        abstract: bool = False,
        level: int | None = None,
        granularity: Granularity | None = None,
        **kwargs: Any,
    ) -> None:
        if abstract:
            if name is not None:
                msg = f"{cls.__qualname__}: an abstract event has no name"
                raise TypeError(msg)
        elif not isinstance(name, str) or not name:
            msg = f"{cls.__qualname__}: give the event a name, or declare it abstract=True"
            raise TypeError(msg)
        if level is not None:
            if isinstance(level, bool) or not isinstance(level, int) or level <= 0:  # pyright: ignore[reportUnnecessaryIsInstance]
                msg = f"{cls.__qualname__}: level must be a positive int such as logging.WARNING"
                raise TypeError(msg)
            cls.level = level
        if granularity is not None:
            if not isinstance(granularity, Granularity):  # pyright: ignore[reportUnnecessaryIsInstance]
                msg = f"{cls.__qualname__}: granularity must be a Granularity member"
                raise TypeError(msg)
            cls.granularity = granularity
        if name is not None:
            cls.name = name
        cls.__storylog_abstract__ = abstract
        super().__init_subclass__(**kwargs)

    def __new__(cls, *args: Any, **kwargs: Any) -> Self:
        if cls.__storylog_abstract__:
            msg = f"{cls.__qualname__} is abstract; log one of its named subclasses"
            raise TypeError(msg)
        return super().__new__(cls)

    def __str__(self) -> str:
        details = " ".join(f"{key}={value!r}" for key, value in fields_of(self).items())
        return f"{self.name} {details}" if details else self.name


def is_abstract(event_type: type[Event]) -> bool:
    """True for abstract events, which share fields but are never logged themselves."""
    return event_type.__storylog_abstract__
