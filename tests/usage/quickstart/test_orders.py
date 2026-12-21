from myapp.events import OrderPlaced
from myapp.orders import place_order
from storylog.testing import CapturedEvents


def test_placing_an_order_logs_it(events: CapturedEvents) -> None:
    place_order("o-1")
    assert events.of(OrderPlaced) == [OrderPlaced(order_id="o-1")]
