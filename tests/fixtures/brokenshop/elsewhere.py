from brokenshop.events import OrderId
from storylog import Event


class Elsewhere(Event, name="elsewhere.happened"):
    order_id: OrderId
