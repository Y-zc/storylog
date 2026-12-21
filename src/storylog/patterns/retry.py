"""Retries: what to log when an operation may take several attempts.

The pattern has two abstract events and three dimensions:

- ``AttemptFailed`` (INFO, detail tier): an attempt failed and another is
  scheduled. Early failures are expected and recover, so they do not alert anyone.
- ``RetriesExhausted`` (ERROR, milestone): the last attempt failed. This is the
  one that matters to operators.
- ``Attempt`` (1-based, the first try is attempt 1), ``ErrorType`` (a
  low-cardinality class of error, exported as OpenTelemetry's ``error.type``) and
  ``RetryDelayMs`` (the wait before the next attempt).

Subclass the events per operation, give them names, add the object dimensions of
the case they belong to, and declare their rules with ``retry_rules``::

    class AuthorizationAttemptFailed(AttemptFailed, name="payment.authorization.attempt_failed"):
        pass

    class AuthorizationExhausted(RetriesExhausted, name="payment.authorization.exhausted"):
        order_id: OrderId

With stamina, ``StaminaRetryHook`` logs the ``AttemptFailed`` events for you.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Mapping
from typing import Annotated, Protocol

from storylog.dimension import Dimension
from storylog.event import Event
from storylog.flows import EventTypes, Rule, at_most, not_coexistence, precedence, response
from storylog.granularity import Granularity
from storylog.logger import get_logger

__all__ = [
    "Attempt",
    "AttemptFailed",
    "ErrorType",
    "RetriesExhausted",
    "RetryDelayMs",
    "RetryDetails",
    "StaminaRetryHook",
    "error_type_of",
    "retry_rules",
]

Attempt = Annotated[
    int, Dimension("attempt", description="1-based number of the attempt; the first try is 1")
]
ErrorType = Annotated[
    str,
    Dimension(
        "error_type",
        alias="error.type",
        description="Low-cardinality class of the error, such as an exception's qualified name",
    ),
]
RetryDelayMs = Annotated[
    int, Dimension("retry_delay_ms", description="Milliseconds before the next attempt")
]


class AttemptFailed(Event, abstract=True, level=logging.INFO, granularity=Granularity.DETAIL):
    """An attempt failed and another one is scheduled.

    The final failure is not an ``AttemptFailed``: log ``RetriesExhausted`` instead.
    """

    attempt: Attempt
    error_type: ErrorType
    retry_delay_ms: RetryDelayMs


class RetriesExhausted(
    Event, abstract=True, level=logging.ERROR, granularity=Granularity.MILESTONE
):
    """The last attempt failed and no retry is left. ``attempt`` is the final attempt."""

    attempt: Attempt
    error_type: ErrorType


def error_type_of(error: BaseException) -> str:
    """The qualified class name of an exception, such as ``httpx.ConnectError``.

    Built-in exceptions keep their bare name (``TimeoutError``).
    """
    cls = type(error)
    return (
        cls.__qualname__ if cls.__module__ == "builtins" else f"{cls.__module__}.{cls.__qualname__}"
    )


def retry_rules(
    failed: type[AttemptFailed],
    *,
    succeeded: EventTypes,
    exhausted: type[RetriesExhausted],
    max_attempts: int,
) -> tuple[Rule, ...]:
    """The flow rules of one retried operation within a case.

    - Every failed attempt is followed by another failure, a success or exhaustion.
    - At most ``max_attempts - 1`` failed attempts, because the last failure is
      logged as exhaustion, not as a failed attempt.
    - Exhaustion only comes after failed attempts, and happens at most once.
    - A case cannot both succeed and exhaust its retries.

    ``succeeded`` lists every event that ends the operation without a retry,
    including business outcomes such as a declined payment: the call itself worked.
    The case should identify one retried operation, such as one payment.
    """
    if max_attempts < 1:
        msg = "max_attempts must be at least 1"
        raise ValueError(msg)
    outcomes = succeeded if isinstance(succeeded, tuple) else (succeeded,)
    rules: list[Rule] = [
        response(failed, (failed, *outcomes, exhausted)),
        at_most(failed, max_attempts - 1),
        at_most(exhausted, 1),
        not_coexistence(outcomes, exhausted),
    ]
    if max_attempts > 1:
        rules.append(precedence(failed, exhausted))
    return tuple(rules)


class RetryDetails(Protocol):
    """The parts of ``stamina.instrumentation.RetryDetails`` the hook reads."""

    @property
    def name(self) -> str: ...

    @property
    def retry_num(self) -> int: ...

    @property
    def wait_for(self) -> float: ...

    @property
    def caused_by(self) -> BaseException: ...


_STANDARD_FIELDS = frozenset({"attempt", "error_type", "retry_delay_ms"})


class StaminaRetryHook:
    """A stamina on-retry hook that logs an ``AttemptFailed`` event per scheduled retry.

    Map each retried callable to its event. Keys are the callables themselves or
    stamina's names for them (``module.qualname``)::

        hook = StaminaRetryHook({authorize: AuthorizationAttemptFailed})
        stamina.instrumentation.set_on_retry_hooks([hook])

    stamina calls hooks when a retry is scheduled, before the backoff wait, so the
    final failure never reaches the hook: log ``RetriesExhausted`` where the
    exception surfaces. The event can only have the three standard fields; put the
    case's object ids in a bound LogContext. The event is logged at its declared
    level on a logger named after the retried callable.
    """

    def __init__(self, events: Mapping[str | Callable[..., object], type[AttemptFailed]]) -> None:
        self._events: dict[str, type[AttemptFailed]] = {}
        for key, event in events.items():
            required = {
                f.name
                for f in dataclasses.fields(event)
                if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
            }
            extra = sorted(required - _STANDARD_FIELDS)
            if extra:
                msg = (
                    f"{event.__qualname__} has required fields the hook cannot fill: "
                    f"{', '.join(extra)}; give them defaults or bind them in a LogContext"
                )
                raise ValueError(msg)
            self._events[key if isinstance(key, str) else _stamina_name(key)] = event

    def __call__(self, details: RetryDetails) -> None:
        event_type = self._events.get(details.name)
        if event_type is None:
            return
        event = event_type(
            attempt=details.retry_num,
            error_type=error_type_of(details.caused_by),
            retry_delay_ms=round(details.wait_for * 1000),
        )
        get_logger(details.name).log(event_type.level, event)


def _stamina_name(func: Callable[..., object]) -> str:
    module = getattr(func, "__module__", None)
    qualname = getattr(func, "__qualname__", None)
    if not isinstance(module, str) or not isinstance(qualname, str):
        msg = f"cannot name {func!r}; pass stamina's name for it as a string"
        raise TypeError(msg)
    return f"{module}.{qualname}"
