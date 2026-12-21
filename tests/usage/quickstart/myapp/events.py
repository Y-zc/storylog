from typing import Annotated

from storylog import Dimension, Event

OrderId = Annotated[str, Dimension("order_id")]


class OrderPlaced(Event, name="order.placed"):
    order_id: OrderId
