"""Checked by ty, not run. Each ``ty: ignore`` marks a required error: with
unused-ignore-comment, a mistake that stops being caught fails the type check."""

from shop.telemetry.events import OrderPlaced

from storylog import Event, Granularity, get_logger

logger = get_logger(__name__)
event = OrderPlaced(order_id="o-1", customer_id="c-1", item_count=1)

logger.info(event)
logger.exception(event, extra={"request_id": "r-1"})
logger.log(20, event, stacklevel=2)

logger.info("free text")  # ty: ignore[invalid-argument-type]
logger.info(event, "extra positional")  # ty: ignore[too-many-positional-arguments]
OrderPlaced(order_id="o-1", customer_id="c-1", item_count="1")  # ty: ignore[invalid-argument-type]
OrderPlaced("o-1", "c-1", 1)  # ty: ignore[missing-argument, too-many-positional-arguments]
OrderPlaced(order_id="o-1", customer_id="c-1")  # ty: ignore[missing-argument]


class Abstract(Event, abstract=True):
    pass


class StringLevel(Event, name="x.y", level="WARNING"):  # ty: ignore[invalid-argument-type]
    pass


class BadGranularity(Event, name="x.z", granularity="detail"):  # ty: ignore[invalid-argument-type]
    pass


class Fine(Event, name="x.fine", granularity=Granularity.DETAIL, level=30):
    pass
