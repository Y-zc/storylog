"""Checked by mypy and pyright, not run. Each ``type: ignore`` marks a required error:
with warn_unused_ignores, a mistake that stops being caught fails the type check."""

from shop.telemetry.events import OrderPlaced

from storylog import Event, Granularity, get_logger

logger = get_logger(__name__)
event = OrderPlaced(order_id="o-1", customer_id="c-1", item_count=1)

logger.info(event)
logger.exception(event, extra={"request_id": "r-1"})
logger.log(20, event, stacklevel=2)

logger.info("free text")  # type: ignore[arg-type]
logger.info(event, "extra positional")  # type: ignore[call-arg, arg-type]
OrderPlaced(order_id="o-1", customer_id="c-1", item_count="1")  # type: ignore[arg-type]
OrderPlaced("o-1", "c-1", 1)  # type: ignore[call-arg]
OrderPlaced(order_id="o-1", customer_id="c-1")  # type: ignore[call-arg]


class Abstract(Event, abstract=True):
    pass


class StringLevel(Event, name="x.y", level="WARNING"):  # type: ignore[arg-type]
    pass


class BadGranularity(Event, name="x.z", granularity="detail"):  # type: ignore[arg-type]
    pass


class Fine(Event, name="x.fine", granularity=Granularity.DETAIL, level=30):
    pass
