"""Contexts: values bound for a request or a document, added to every record."""

from storylog import LogContext

from docflow.telemetry.dimensions import CorrelationId, DocumentId, TenantId, TraceId


class RequestContext(LogContext):
    """One HTTP request. The API binds it in middleware; the worker binds it again from
    the message headers, so the request's story continues in the other process."""

    correlation_id: CorrelationId
    tenant_id: TenantId
    trace_id: TraceId | None = None


class DocumentContext(LogContext):
    """The document being processed, for events that do not carry it, such as retries."""

    document_id: DocumentId
