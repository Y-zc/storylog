import logging
from typing import Annotated

from storylog import Dimension, Event, LogContext
from storylog.flows import Flow, init, precedence

OrderId = Annotated[str, Dimension("order_id")]
OrderIdAsInt = Annotated[int, Dimension("order_id")]
OrderRef = Annotated[str, Dimension("order_ref", alias="order_id")]
ShipmentId = Annotated[str, Dimension("shipment_id")]
OtherId = Annotated[str, Dimension("other_id")]


class OrderCreated(Event, name="order.created"):
    order_id: OrderId


class OrderShipped(Event, name="OrderShipped"):  # expect: EL101
    order_id: OrderId


class OrderCancelled(Event, name="order.cancelled"):
    order_id: OrderId


class OrderCancelledAgain(Event, name="order.cancelled"):  # expect: EL102
    order_id: OrderId


class OrderNoted(Event, name="order.noted"):  # expect: EL103
    order_id: OrderId
    note: str


class OrderUpdated(Event, name="order.updated"):  # expect: EL104
    order: OrderId


class OrderArchived(Event, name="order.archived"):  # expect: EL105
    order_id: OrderIdAsInt


class OrderReferenced(Event, name="order.referenced"):  # expect: EL106
    order_ref: OrderRef


class OrderFlagged(Event, name="order.flagged", level=logging.WARNING):
    order_id: OrderId


class ShipmentBooked(Event, name="shipment.booked"):
    shipment_id: ShipmentId


class OrderNote(Event, abstract=True):
    order_id: OrderId


class JobContext(LogContext):  # expect: EL103
    job: str


class LegacyContext(LogContext):  # expect: EL105
    order_id: OrderIdAsInt


from brokenshop.elsewhere import Elsewhere  # noqa: E402

orders = Flow("orders", case=OrderId, rules=(init(OrderCreated),))
elsewhere = Flow("elsewhere", case=OrderId, rules=(init(Elsewhere),))  # expect: EL401
unknown_case = Flow("unknown_case", case=OtherId, rules=(init(OrderCreated),))  # expect: EL402
SHIPPING_RULES = (precedence(OrderCreated, ShipmentBooked),)
shipping = Flow("shipping", case=ShipmentId, rules=SHIPPING_RULES)  # expect: EL403
orders_again = Flow("orders", case=OrderId, rules=(init(OrderCreated),))  # expect: EL404
