import dataclasses
import logging
from typing import Annotated

import pytest

from storylog import Dimension, Event, Granularity, fields_of
from storylog.event import is_abstract

OrderId = Annotated[str, Dimension("order_id")]
ItemCount = Annotated[int, Dimension("item_count")]


class OrderPlaced(Event, name="order.placed"):
    order_id: OrderId
    item_count: ItemCount


def test_subclass_is_a_frozen_keyword_only_dataclass() -> None:
    event = OrderPlaced(order_id="o-1", item_count=2)
    assert dataclasses.is_dataclass(event)
    assert event == OrderPlaced(order_id="o-1", item_count=2)
    assert hash(event) == hash(OrderPlaced(order_id="o-1", item_count=2))
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.item_count = 3  # type: ignore[misc]
    with pytest.raises(TypeError):
        OrderPlaced("o-1", 2)  # type: ignore[call-arg]


def test_name_is_a_class_attribute() -> None:
    assert OrderPlaced.name == "order.placed"
    assert OrderPlaced(order_id="o-1", item_count=2).name == "order.placed"


def test_fields_and_str() -> None:
    event = OrderPlaced(order_id="o-1", item_count=2)
    assert fields_of(event) == {"order_id": "o-1", "item_count": 2}
    assert str(event) == "order.placed order_id='o-1' item_count=2"


def test_name_is_required() -> None:
    with pytest.raises(TypeError, match="name"):

        class Nameless(Event):  # pyright: ignore[reportUnusedClass]
            order_id: OrderId


@pytest.mark.parametrize("field", ["name", "level", "granularity"])
def test_class_attributes_cannot_be_fields(field: str) -> None:
    with pytest.raises(TypeError, match=f"'{field}' cannot be a field"):
        type(f"Clashing{field}", (Event,), {"__annotations__": {field: str}}, name="order.clash")


def test_name_and_level_cannot_be_fields() -> None:
    with pytest.raises(TypeError, match="'name' cannot be a field"):

        class Clashing(Event, name="order.clashing"):  # pyright: ignore[reportUnusedClass]
            name: str  # type: ignore[misc]


def test_events_can_extend_events() -> None:
    class OrderPlacedV2(OrderPlaced, name="order.placed.v2"):
        order_id_v1: OrderId

    event = OrderPlacedV2(order_id="o-1", item_count=1, order_id_v1="legacy")
    assert event.name == "order.placed.v2"
    assert list(fields_of(event)) == ["order_id", "item_count", "order_id_v1"]
    assert OrderPlaced.name == "order.placed"


def test_level_defaults_to_info_and_is_declared_once() -> None:
    class Declined(Event, name="payment.declined", level=logging.WARNING):
        order_id: OrderId

    class DeclinedAgain(Declined, name="payment.declined.again"):
        pass

    assert OrderPlaced.level == logging.INFO
    assert Declined.level == logging.WARNING
    assert DeclinedAgain.level == logging.WARNING
    assert Event.level == logging.INFO


@pytest.mark.parametrize("level", [0, -10, True, "WARNING"])
def test_level_must_be_a_positive_int(level: object) -> None:
    with pytest.raises(TypeError, match="level"):

        class Bad(Event, name="test.bad", level=level):  # type: ignore[arg-type]
            pass


class Note(Event, abstract=True, level=logging.WARNING, granularity=Granularity.DETAIL):
    order_id: OrderId


class OrderNoted(Note, name="order.noted"):
    text_length: ItemCount


def test_abstract_events_share_fields_level_and_granularity() -> None:
    event = OrderNoted(order_id="o-1", text_length=3)
    assert list(fields_of(event)) == ["order_id", "text_length"]
    assert OrderNoted.level == logging.WARNING
    assert OrderNoted.granularity is Granularity.DETAIL
    assert is_abstract(Note)
    assert not is_abstract(OrderNoted)


def test_abstract_events_cannot_be_logged() -> None:
    with pytest.raises(TypeError, match="abstract"):
        Note(order_id="o-1")


def test_abstract_events_have_no_name() -> None:
    with pytest.raises(TypeError, match="no name"):

        class Named(Event, abstract=True, name="x.y"):  # pyright: ignore[reportUnusedClass]
            pass


def test_granularity_must_be_a_member() -> None:
    with pytest.raises(TypeError, match="granularity"):

        class Odd(Event, name="x.odd", granularity=2):  # type: ignore[arg-type]
            pass


def test_default_granularity_is_step() -> None:
    assert OrderPlaced.granularity is Granularity.STEP
