"""Ways to drive docflow from tests."""

from __future__ import annotations

import base64

import httpx2
from fastapi.testclient import TestClient

from docflow.infrastructure.scenario import PREFIX


def payload(
    scenario: str = "", *, content_type: str = "text/plain", text: str = "page 1\fpage 2"
) -> dict[str, str]:
    """A submission whose document meets ``scenario``, such as ``"flaky=2 lost_ack"``."""
    marker = PREFIX + b" " + scenario.encode() + b"\n" if scenario else b""
    content = base64.b64encode(marker + text.encode()).decode()
    return {"filename": "document", "content_type": content_type, "content": content}


def submit(
    api: TestClient,
    scenario: str = "",
    *,
    tenant: str = "acme",
    headers: dict[str, str] | None = None,
    content_type: str = "text/plain",
    text: str = "page 1\fpage 2",
) -> httpx2.Response:
    return api.post(
        "/documents",
        json=payload(scenario, content_type=content_type, text=text),
        headers={"X-Tenant-Id": tenant, **(headers or {})},
    )
