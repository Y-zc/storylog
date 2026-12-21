from shop.telemetry.dimensions import CustomerId, ItemCount, OrderId
from storylog import Event, Granularity


class CartSubmitted(Event, name="cart.submitted", granularity=Granularity.MILESTONE):
    customer_id: CustomerId
    item_count: ItemCount


class OrderPlaced(Event, name="order.placed", granularity=Granularity.MILESTONE):
    order_id: OrderId
    customer_id: CustomerId
    item_count: ItemCount
