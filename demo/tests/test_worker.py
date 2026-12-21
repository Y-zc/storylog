"""The worker's side of the story: one document, from the queue to its outcome."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from helpers import submit
from storylog.testing import CapturedEvents

from docflow.infrastructure.ocr import FakeOcr
from docflow.infrastructure.store import Document, Status, Store
from docflow.services.processing import process
from docflow.telemetry.events import ExtractionAttemptFailed, ExtractionExhausted
from docflow.telemetry.flows import document, request
from docflow.worker import drain

STORIES = {
    "": [
        "document.queued",
        "document.processing_started",
        "text_extraction.succeeded",
        "document.processed",
    ],
    "flaky=2": [
        "document.queued",
        "document.processing_started",
        "text_extraction.attempt_failed",
        "text_extraction.attempt_failed",
        "text_extraction.succeeded",
        "document.processed",
    ],
    "flaky=5": [
        "document.queued",
        "document.processing_started",
        "text_extraction.attempt_failed",
        "text_extraction.attempt_failed",
        "text_extraction.exhausted",
    ],
    "unreadable": [
        "document.queued",
        "document.processing_started",
        "document.failed",
    ],
    "lost_ack": [
        "document.queued",
        "document.processing_started",
        "text_extraction.succeeded",
        "document.processed",
        "document.duplicate_skipped",
    ],
}


@pytest.mark.parametrize("scenario", STORIES)
def test_every_scenario_tells_a_conforming_story(
    api: TestClient, store: Store, ocr: FakeOcr, events: CapturedEvents, scenario: str
) -> None:
    document_id = submit(api, scenario).json()["document_id"]

    drain(store, ocr)

    assert events.trace(document, document_id) == STORIES[scenario]
    events.assert_conforms(document)
    events.assert_conforms(request)
    assert store.pending() == 0


def test_the_retry_hook_fills_in_the_attempt(
    api: TestClient, store: Store, ocr: FakeOcr, events: CapturedEvents
) -> None:
    reply = submit(api, "slow=1 flaky=1", headers={"X-Correlation-Id": "req-retry"})
    document_id = reply.json()["document_id"]

    drain(store, ocr)

    failed = events.of(ExtractionAttemptFailed)
    assert [(event.attempt, event.error_type) for event in failed] == [
        (1, "TimeoutError"),
        (2, "docflow.infrastructure.ocr.TransientOcrError"),
    ]
    # The hook only knows about the attempt; the document and the request come
    # from the bound contexts.
    contexts = [
        (c.context["document_id"], c.context["correlation_id"])
        for c in events.captured
        if isinstance(c.event, ExtractionAttemptFailed)
    ]
    assert contexts == [(document_id, "req-retry")] * 2


def test_an_exhausted_extraction_fails_the_document(
    api: TestClient, store: Store, ocr: FakeOcr, events: CapturedEvents
) -> None:
    document_id = submit(api, "flaky=5").json()["document_id"]

    drain(store, ocr)

    exhausted = events.captured[-1]
    assert isinstance(exhausted.event, ExtractionExhausted)
    assert exhausted.level == exhausted.event.level
    stored = store.get(document_id)
    assert stored is not None
    assert stored.status is Status.FAILED


def test_a_job_without_context_starts_a_story_of_its_own(
    store: Store, ocr: FakeOcr, events: CapturedEvents
) -> None:
    # A producer that knows nothing about storylog: no baggage on the message.
    store.add(Document(id="doc-plain", tenant_id="acme", content_type="text/plain", body=b"hi"))
    store.enqueue("doc-plain", {}, now=0.0)

    message = store.receive(now=1.0)
    assert message is not None
    process(message, store, ocr)

    correlation_ids = {c.context["correlation_id"] for c in events.captured}
    assert correlation_ids == {f"job-{message.job_id}"}
    assert events.names()[-1] == "document.processed"
