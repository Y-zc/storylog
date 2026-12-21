"""Contexts bound by the shop: one per request, one per order being paid."""

from shop.telemetry.dimensions import CorrelationId, OrderId, TraceId
from storylog import LogContext


class RequestContext(LogContext):
    correlation_id: CorrelationId
    trace_id: TraceId | None = None


class OrderContext(LogContext):
    order_id: OrderId
