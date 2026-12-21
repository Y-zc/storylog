"""The events, grouped by the side of the story that logs them."""

import logging

from storylog import Event, Granularity
from storylog.patterns.retry import AttemptFailed, RetriesExhausted

from docflow.telemetry.dimensions import (
    ContentType,
    DeliveryCount,
    DocumentId,
    DocumentStatus,
    DurationMs,
    FailureReason,
    OcrProvider,
    PageCount,
    QueueName,
    QueueWaitMs,
    RejectReason,
    SizeBytes,
)

# The API.


class DocumentReceived(Event, name="document.received"):
    """A client sent a document. It is not checked yet."""

    content_type: ContentType
    size_bytes: SizeBytes


class DocumentRejected(Event, name="document.rejected", granularity=Granularity.MILESTONE):
    """The document was refused before anything was stored. A client error: INFO, not WARNING."""

    reject_reason: RejectReason
    content_type: ContentType
    size_bytes: SizeBytes


class DocumentQueued(Event, name="document.queued"):
    """The document was stored and its job queued for the worker."""

    document_id: DocumentId
    queue_name: QueueName


class StatusChecked(Event, name="document.status_checked", granularity=Granularity.DETAIL):
    """A client polled a document's status. Frequent and dull: sampled in production."""

    document_id: DocumentId
    document_status: DocumentStatus


# The worker. Its own events all name the document; the abstract base says so once.


class ProcessingEvent(Event, abstract=True):
    """Events of the worker about one document."""

    document_id: DocumentId


class ProcessingStarted(ProcessingEvent, name="document.processing_started"):
    """The worker took the document's job off the queue."""

    queue_wait_ms: QueueWaitMs
    delivery_count: DeliveryCount


class ExtractionAttemptFailed(AttemptFailed, name="text_extraction.attempt_failed"):
    """Logged by the stamina hook; the document id comes from the bound DocumentContext."""


class ExtractionExhausted(RetriesExhausted, name="text_extraction.exhausted"):
    """The OCR service failed on every attempt."""

    document_id: DocumentId
    ocr_provider: OcrProvider


class TextExtracted(ProcessingEvent, name="text_extraction.succeeded"):
    """The OCR service returned the text. ``duration_ms`` covers every attempt."""

    page_count: PageCount
    duration_ms: DurationMs
    ocr_provider: OcrProvider


class DocumentProcessed(
    ProcessingEvent, name="document.processed", granularity=Granularity.MILESTONE
):
    """The document's text is stored and ready."""

    page_count: PageCount
    duration_ms: DurationMs


class DocumentFailed(
    ProcessingEvent,
    name="document.failed",
    level=logging.ERROR,
    granularity=Granularity.MILESTONE,
):
    """The document cannot be read. Retrying would not help."""

    failure_reason: FailureReason


class DuplicateSkipped(ProcessingEvent, name="document.duplicate_skipped", level=logging.WARNING):
    """The queue delivered a job again after it was done; the worker ignored it."""

    delivery_count: DeliveryCount
