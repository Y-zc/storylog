"""Processing a document: extract its text, with retries, and record the outcome."""

from __future__ import annotations

import time
from collections.abc import Callable

import stamina
from storylog import bind_context, get_logger
from storylog.patterns.retry import StaminaRetryHook, error_type_of
from storylog.propagation import extract

from docflow.infrastructure.ocr import (
    Extraction,
    FakeOcr,
    TransientOcrError,
    UnreadableDocumentError,
)
from docflow.infrastructure.store import Message, Status, Store
from docflow.telemetry.context import DocumentContext, RequestContext
from docflow.telemetry.events import (
    DocumentFailed,
    DocumentProcessed,
    DuplicateSkipped,
    ExtractionAttemptFailed,
    ExtractionExhausted,
    ProcessingStarted,
    TextExtracted,
)
from docflow.telemetry.flows import EXTRACTION_ATTEMPTS

logger = get_logger(__name__)


@stamina.retry(
    on=(TransientOcrError, TimeoutError),
    attempts=EXTRACTION_ATTEMPTS,
    wait_initial=0.01,
    wait_max=0.05,
    wait_jitter=0.0,
)
def extract_text(ocr: FakeOcr, document_id: str, body: bytes) -> Extraction:
    return ocr.extract(document_id, body)


# stamina calls the hook for every retry it schedules, and the hook logs the event.
RETRY_HOOK = StaminaRetryHook({extract_text: ExtractionAttemptFailed})


def install_retry_hooks() -> None:
    stamina.instrumentation.set_on_retry_hooks([RETRY_HOOK])


def process(
    message: Message,
    store: Store,
    ocr: FakeOcr,
    *,
    clock: Callable[[], float] = time.time,
) -> None:
    """Process one job, inside the context of the request that queued it."""
    # A job from a producer that bound nothing starts a story of its own.
    request = extract(message.headers, RequestContext) or RequestContext(
        correlation_id=f"job-{message.job_id}", tenant_id="unknown"
    )
    with bind_context(request), bind_context(DocumentContext(document_id=message.document_id)):
        _process(message, store, ocr, clock)
    store.ack(message, clock())


def _process(message: Message, store: Store, ocr: FakeOcr, clock: Callable[[], float]) -> None:
    document = store.get(message.document_id)
    if document is None:
        return
    if document.status.finished:
        logger.warning(
            DuplicateSkipped(document_id=document.id, delivery_count=message.delivery_count)
        )
        return
    started = clock()
    wait_ms = round((started - message.enqueued_at) * 1000)
    logger.info(
        ProcessingStarted(
            document_id=document.id,
            queue_wait_ms=max(wait_ms, 0),
            delivery_count=message.delivery_count,
        )
    )
    store.update(document.id, Status.PROCESSING)
    try:
        extraction = extract_text(ocr, document.id, document.body)
    except UnreadableDocumentError as error:
        logger.error(DocumentFailed(document_id=document.id, failure_reason=str(error)))
        store.update(document.id, Status.FAILED, failure=str(error))
        return
    except (TransientOcrError, TimeoutError) as error:
        logger.error(
            ExtractionExhausted(
                attempt=EXTRACTION_ATTEMPTS,
                error_type=error_type_of(error),
                document_id=document.id,
                ocr_provider=ocr.provider,
            )
        )
        store.update(document.id, Status.FAILED, failure=str(error))
        return
    duration_ms = _since(started, clock)
    logger.info(
        TextExtracted(
            document_id=document.id,
            page_count=extraction.page_count,
            duration_ms=duration_ms,
            ocr_provider=ocr.provider,
        )
    )
    store.update(document.id, Status.PROCESSED, page_count=extraction.page_count)
    logger.info(
        DocumentProcessed(
            document_id=document.id,
            page_count=extraction.page_count,
            duration_ms=_since(started, clock),
        )
    )


def _since(started: float, clock: Callable[[], float]) -> int:
    return round((clock() - started) * 1000)
