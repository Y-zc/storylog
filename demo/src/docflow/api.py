"""The HTTP API: submit a document, and check its status."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from pydantic import Base64Bytes, BaseModel
from storylog import get_logger
from storylog.asgi import ContextMiddleware, IncomingRequest
from storylog.propagation import extract, traceparent

from docflow.domain.rules import RejectReason
from docflow.infrastructure.store import Store
from docflow.services.submission import Refused, submit
from docflow.telemetry.context import RequestContext
from docflow.telemetry.events import StatusChecked

logger = get_logger(__name__)

STATUS_CODES = {
    RejectReason.UNSUPPORTED_TYPE: 415,
    RejectReason.TOO_LARGE: 413,
    RejectReason.EMPTY: 422,
}


def request_context(request: IncomingRequest) -> RequestContext:
    """Continue the caller's story when one of our services calls, else start one."""
    upstream = extract(request.headers, RequestContext)
    if upstream is not None:
        return upstream
    parent = traceparent(request.headers)
    return RequestContext(
        correlation_id=request.headers.get("x-correlation-id") or uuid.uuid4().hex,
        tenant_id=request.headers.get("x-tenant-id", "unknown"),
        trace_id=parent.trace_id if parent else None,
    )


class Submission(BaseModel):
    filename: str
    content_type: str
    content: Base64Bytes


class Accepted(BaseModel):
    document_id: str
    status_url: str


class DocumentStatus(BaseModel):
    document_id: str
    status: str
    page_count: int | None
    failure: str | None


def create_app(store: Store) -> FastAPI:
    app = FastAPI(title="docflow")
    app.add_middleware(ContextMiddleware, contexts=request_context)

    @app.post("/documents", status_code=202)
    def submit_document(submission: Submission, x_tenant_id: Annotated[str, Header()]) -> Accepted:
        result = submit(
            store,
            tenant_id=x_tenant_id,
            content_type=submission.content_type,
            body=submission.content,
        )
        if isinstance(result, Refused):
            raise HTTPException(STATUS_CODES[result.reason], detail=result.reason)
        return Accepted(
            document_id=result.document_id, status_url=f"/documents/{result.document_id}"
        )

    @app.get("/documents/{document_id}")
    def document_status(document_id: str) -> DocumentStatus:
        document = store.get(document_id)
        if document is None:
            raise HTTPException(404, detail="no such document")
        logger.info(StatusChecked(document_id=document.id, document_status=document.status))
        return DocumentStatus(
            document_id=document.id,
            status=document.status,
            page_count=document.page_count,
            failure=document.failure,
        )

    @app.get("/healthz", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
