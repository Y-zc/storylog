from myapp.events import OrderPlaced
from storylog import get_logger

logger = get_logger(__name__)


def place_order(order_id: str) -> None:
    # Place the order, then say so:
    logger.info(OrderPlaced(order_id=order_id))
