"""Every dimension the shop logs. Reuse these instead of inventing field names.

Object dimensions say which stories an event belongs to: a request, an order, a
customer. Flows group events by them, and the OCEL export turns them into objects.
"""

from typing import Annotated

from storylog import Dimension

# Objects
CorrelationId = Annotated[
    str, Dimension("correlation_id", object_type="request", high_cardinality=True)
]
CustomerId = Annotated[str, Dimension("customer_id", object_type="customer", high_cardinality=True)]
OrderId = Annotated[str, Dimension("order_id", object_type="order", high_cardinality=True)]

# Attributes
ItemCount = Annotated[int, Dimension("item_count")]
AmountCents = Annotated[
    int, Dimension("amount_cents", description="Amount in the smallest currency unit")
]
Currency = Annotated[str, Dimension("currency", description="ISO 4217 code")]
PaymentProvider = Annotated[str, Dimension("payment_provider")]
DeclineReason = Annotated[str, Dimension("decline_reason")]
TraceId = Annotated[
    str, Dimension("trace_id", alias="trace.id", description="W3C trace id", high_cardinality=True)
]
