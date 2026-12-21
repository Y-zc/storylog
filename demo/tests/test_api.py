"""The API's side of the story: received, then queued or rejected."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from helpers import submit
from storylog import Granularity
from storylog.propagation import extract
from storylog.testing import CapturedEvents

from docflow.infrastructure.store import Store
from docflow.telemetry.context import RequestContext
from docflow.telemetry.events import DocumentQueued, DocumentRejected, StatusChecked
from docflow.telemetry.flows import request

TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def test_a_document_is_queued_in_the_requests_context(
    api: TestClient, store: Store, events: CapturedEvents
) -> None:
    reply = submit(api, headers={"X-Correlation-Id": "req-1", "traceparent": TRACEPARENT})

    assert reply.status_code == 202
    assert events.names() == ["document.received", "document.queued"]
    context = {"correlation_id": "req-1", "tenant_id": "acme", "trace_id": TRACEPARENT[3:35]}
    assert all(captured.context == context for captured in events.captured)
    queued = events.captured[-1].event
    assert isinstance(queued, DocumentQueued)
    assert queued.document_id == reply.json()["document_id"]


def test_the_job_carries_the_requests_context(api: TestClient, store: Store) -> None:
    submit(api, tenant="globex", headers={"X-Correlation-Id": "req-2"})

    message = store.receive(now=float("inf"))
    assert message is not None
    assert "baggage" in message.headers
    carried = extract(message.headers, RequestContext)
    assert carried is not None
    assert (carried.correlation_id, carried.tenant_id) == ("req-2", "globex")


@pytest.mark.parametrize(
    ("content_type", "text", "status_code", "reason"),
    [
        ("application/zip", "PK", 415, "unsupported_type"),
        ("text/plain", "", 422, "empty"),
        ("text/plain", "x" * 64_001, 413, "too_large"),
    ],
)
def test_rejections_are_the_clients_fault(
    api: TestClient,
    store: Store,
    events: CapturedEvents,
    content_type: str,
    text: str,
    status_code: int,
    reason: str,
) -> None:
    reply = submit(api, content_type=content_type, text=text)

    assert reply.status_code == status_code
    assert events.names() == ["document.received", "document.rejected"]
    rejected = events.captured[-1].event
    assert isinstance(rejected, DocumentRejected)
    assert rejected.reject_reason == reason
    assert store.pending() == 0
    events.assert_conforms(request)


def test_status_checks_are_details(api: TestClient, events: CapturedEvents) -> None:
    document_id = submit(api).json()["document_id"]

    assert api.get(f"/documents/{document_id}").json()["status"] == "queued"
    assert api.get("/documents/doc-unknown").status_code == 404  # nothing to tell

    checked = events.captured[-1].event
    assert isinstance(checked, StatusChecked)
    assert checked.granularity is Granularity.DETAIL
    assert events.names().count("document.status_checked") == 1
