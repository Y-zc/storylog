"""Submitting a document: check it, store it, queue it."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from storylog import get_logger
from storylog.propagation import inject

from docflow.domain.rules import RejectReason, rejection
from docflow.infrastructure.store import Document, Store
from docflow.telemetry.events import DocumentQueued, DocumentReceived, DocumentRejected

logger = get_logger(__name__)

QUEUE = "text_extraction"


@dataclass(frozen=True, slots=True)
class Accepted:
    document_id: str


@dataclass(frozen=True, slots=True)
class Refused:
    reason: RejectReason


def submit(
    store: Store,
    *,
    tenant_id: str,
    content_type: str,
    body: bytes,
    clock: Callable[[], float] = time.time,
) -> Accepted | Refused:
    logger.info(DocumentReceived(content_type=content_type, size_bytes=len(body)))
    reason = rejection(content_type, len(body))
    if reason is not None:
        logger.info(
            DocumentRejected(reject_reason=reason, content_type=content_type, size_bytes=len(body))
        )
        return Refused(reason)
    document_id = f"doc-{uuid.uuid4().hex[:12]}"
    store.add(Document(id=document_id, tenant_id=tenant_id, content_type=content_type, body=body))
    # Log before the hand-off: once the job is queued, the worker may log first.
    logger.info(DocumentQueued(document_id=document_id, queue_name=QUEUE))
    # The request's context travels with the job, in the W3C baggage header.
    store.enqueue(document_id, inject(), clock())
    return Accepted(document_id)
