"""The dimensions: every field an event or a context can have, defined once."""

from typing import Annotated

from storylog import Dimension

# Objects: what the stories are about. Each becomes an object type in OCEL exports.
CorrelationId = Annotated[
    str,
    Dimension(
        "correlation_id",
        object_type="request",
        high_cardinality=True,
        description="One HTTP request, in every service it reaches",
    ),
]
DocumentId = Annotated[
    str,
    Dimension(
        "document_id",
        object_type="document",
        high_cardinality=True,
        description="One submitted document, from the API to its outcome",
    ),
]
TenantId = Annotated[
    str,
    Dimension("tenant_id", object_type="tenant", description="The customer account that sent it"),
]

# Attributes.
TraceId = Annotated[
    str, Dimension("trace_id", alias="trace.id", high_cardinality=True, description="W3C trace id")
]
ContentType = Annotated[str, Dimension("content_type", description="The MIME type as sent")]
SizeBytes = Annotated[int, Dimension("size_bytes", description="The decoded content's size")]
RejectReason = Annotated[
    str,
    Dimension("reject_reason", description="unsupported_type, too_large or empty"),
]
QueueName = Annotated[str, Dimension("queue_name", description="Where the job waits")]
QueueWaitMs = Annotated[int, Dimension("queue_wait_ms", description="Enqueued to picked up")]
DeliveryCount = Annotated[int, Dimension("delivery_count", description="1 on first delivery")]
OcrProvider = Annotated[str, Dimension("ocr_provider", description="The text extraction service")]
PageCount = Annotated[int, Dimension("page_count", description="Pages the OCR service found")]
DurationMs = Annotated[
    int, Dimension("duration_ms", description="Milliseconds since processing started")
]
DocumentStatus = Annotated[
    str, Dimension("document_status", description="queued, processing, processed or failed")
]
FailureReason = Annotated[
    str, Dimension("failure_reason", description="Why the document cannot be processed")
]
