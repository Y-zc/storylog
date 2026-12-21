from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from shop.telemetry.events import OrderPlaced

from storylog import ContextFilter, EventFilter, bind_context, get_logger
from storylog.patterns.retry import AttemptFailed


class ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture
def handlers() -> Iterator[tuple[ListHandler, ListHandler]]:
    """A handler with the EventFilter, then a plain one, on a private logger."""
    logger = logging.getLogger("test_filter")
    filtered, plain = ListHandler(), ListHandler()
    filtered.addFilter(EventFilter())
    logger.addHandler(filtered)
    logger.addHandler(plain)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    yield filtered, plain
    logger.removeHandler(filtered)
    logger.removeHandler(plain)


EVENT = OrderPlaced(order_id="o-1", customer_id="c-1", item_count=2)


def test_unpacks_event_into_message_and_attributes(
    handlers: tuple[ListHandler, ListHandler],
) -> None:
    filtered, _ = handlers
    get_logger("test_filter").info(EVENT)

    [record] = filtered.records
    assert record.getMessage() == "order.placed"
    assert record.__dict__["order_id"] == "o-1"
    assert record.__dict__["item_count"] == 2


def test_other_handlers_see_the_original_event(
    handlers: tuple[ListHandler, ListHandler],
) -> None:
    _, plain = handlers
    get_logger("test_filter").info(EVENT)

    [record] = plain.records
    assert record.msg is EVENT
    assert "order_id" not in record.__dict__


def test_passes_other_records_through(handlers: tuple[ListHandler, ListHandler]) -> None:
    filtered, _ = handlers
    logging.getLogger("test_filter").info("plain %s", "text")

    [record] = filtered.records
    assert record.getMessage() == "plain text"


def test_keeps_extra_and_exc_info(handlers: tuple[ListHandler, ListHandler]) -> None:
    filtered, _ = handlers
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        get_logger("test_filter").exception(EVENT, extra={"request_id": "r-1"})

    [record] = filtered.records
    assert record.__dict__["request_id"] == "r-1"
    assert record.exc_info is not None
    assert record.levelno == logging.ERROR


class FetchFailed(AttemptFailed, name="test.fetch.attempt_failed"):
    pass


FAILED = FetchFailed(attempt=1, error_type="TimeoutError", retry_delay_ms=5)


def test_aliases_are_used_by_default(handlers: tuple[ListHandler, ListHandler]) -> None:
    filtered, _ = handlers
    get_logger("test_filter").info(FAILED)
    [record] = filtered.records
    assert record.__dict__["error.type"] == "TimeoutError"
    assert "error_type" not in record.__dict__


def test_aliases_can_be_turned_off() -> None:
    record = logging.LogRecord("x", logging.INFO, "", 0, FAILED, None, None)
    unpacked = EventFilter(use_aliases=False).filter(record)
    assert isinstance(unpacked, logging.LogRecord)
    assert unpacked.__dict__["error_type"] == "TimeoutError"


def test_context_filter_adds_context_to_any_record() -> None:
    from shop.telemetry.context import RequestContext

    record = logging.LogRecord("x", logging.INFO, "", 0, "plain %s", ("text",), None)
    with bind_context(RequestContext(correlation_id="req-1", trace_id="t-1")):
        enriched = ContextFilter().filter(record)
    assert isinstance(enriched, logging.LogRecord)
    assert enriched.__dict__["correlation_id"] == "req-1"
    assert enriched.__dict__["trace.id"] == "t-1"
    assert "correlation_id" not in record.__dict__


def test_the_filter_builds_its_sampler_from_plain_values() -> None:
    sampling = EventFilter(sample_by="order_id", rates={"detail": 0.0})
    assert sampling.sampler is not None
    assert sampling.sampler.case.name == "order_id"
    with pytest.raises(ValueError, match="both sample_by and rates"):
        EventFilter(sample_by="order_id")
    with pytest.raises(ValueError, match="either sampler"):
        EventFilter(sampler=sampling.sampler, sample_by="order_id", rates={"detail": 0.0})
