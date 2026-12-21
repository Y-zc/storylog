import argparse
import logging
import warnings

from brokenshop import events as ev
from brokenshop.events import OrderCreated, OrderFlagged, OrderId
from storylog import Event, get_logger

from .events import OrderCancelled as Cancelled

logger = logging.getLogger(__name__)


class LocalEvent(Event, name="app.local"):
    order_id: OrderId


def run(order_id: str) -> None:
    logger.info(OrderCreated(order_id=order_id))
    logger.info(ev.OrderShipped(order_id=order_id))
    logger.info(Cancelled(order_id=order_id))
    logger.info(OrderCreated(order_id=order_id), "dropped")  # expect: EL204
    logger.info("order created")  # expect: EL201
    logger.warning(f"order {order_id} created")  # expect: EL201
    logger.error("order %s failed", order_id)  # expect: EL201
    logging.info("module level %s" % order_id)  # expect: EL201
    logger.log(logging.INFO, "order {}".format(order_id))  # expect: EL201
    get_logger(__name__).info("from a factory")  # expect: EL201
    logger.info(LocalEvent(order_id=order_id))  # expect: EL202
    event = OrderCreated(order_id=order_id)
    logger.info(event)  # built in this function: verified like a constructor call
    either = OrderCreated(order_id=order_id) if order_id else OrderFlagged(order_id=order_id)
    logger.info(either)  # expect: EL203
    flagged = OrderFlagged(order_id=order_id)
    logger.info(flagged)  # expect: EL205
    logger.warning(OrderFlagged(order_id=order_id))
    logger.info(OrderFlagged(order_id=order_id))  # expect: EL205
    logger.log(logging.ERROR, OrderFlagged(order_id=order_id))  # expect: EL205
    logger.log(OrderFlagged.level, OrderFlagged(order_id=order_id))
    logger.info(ev.OrderNote(order_id=order_id))  # expect: EL206

    # Not loggers: these must not be reported.
    argparse.ArgumentParser().error("bad arguments")
    warnings.warn("deprecated", stacklevel=1)
    catalog = {"info": print}
    catalog["info"]("not a call on a logger")
