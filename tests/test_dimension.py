from typing import Annotated

import pytest

from storylog import Dimension, dimension_of


def test_valid_dimension() -> None:
    dimension = Dimension("order_id", description="Order", high_cardinality=True)
    assert dimension.name == "order_id"
    assert dimension == Dimension("order_id", description="Order", high_cardinality=True)


@pytest.mark.parametrize("name", ["OrderId", "order-id", "order.id", "_order", "class", ""])
def test_rejects_names_that_are_not_snake_case(name: str) -> None:
    with pytest.raises(ValueError, match="snake_case"):
        Dimension(name)


@pytest.mark.parametrize("name", ["process", "name", "message", "thread", "module", "msg"])
def test_rejects_log_record_attributes(name: str) -> None:
    with pytest.raises(ValueError, match=f"{name}_id"):
        Dimension(name)


def test_object_type_and_alias() -> None:
    dimension = Dimension("error_type", alias="error.type")
    assert dimension.key == "error.type"
    assert Dimension("order_id", object_type="order").key == "order_id"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"object_type": "Order"},
        {"alias": "Error.Type"},
        {"alias": "error_type"},
        {"alias": "message"},
    ],
)
def test_rejects_bad_object_types_and_aliases(kwargs: dict[str, str]) -> None:
    with pytest.raises(ValueError, match=r"object_type|alias"):
        Dimension("error_type", **kwargs)  # ty: ignore[invalid-argument-type]


def test_dimension_of() -> None:
    order_id = Annotated[str, Dimension("order_id")]
    assert dimension_of(order_id) == Dimension("order_id")
    assert dimension_of(Dimension("order_id")) == Dimension("order_id")
    with pytest.raises(TypeError, match="not a dimension type"):
        dimension_of(Annotated[str, "nothing"])
