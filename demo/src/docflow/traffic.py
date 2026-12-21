"""Traffic for the demo: a seeded mix of documents, some of them made to fail."""

from __future__ import annotations

import base64
import random
import time
from dataclasses import dataclass

import httpx2

from docflow.domain.rules import MAX_SIZE_BYTES
from docflow.infrastructure.scenario import Scenario

TENANTS = ("acme", "globex", "initech")

# What happens to each document, and how often.
MIX: dict[str, float] = {
    "ok": 0.48,
    "flaky=1": 0.12,
    "flaky=2": 0.08,
    "slow=1": 0.06,
    "flaky=5": 0.05,  # more failures than attempts: retries run out
    "unreadable": 0.05,
    "lost_ack": 0.06,  # processed twice by the queue
    "unsupported_type": 0.04,
    "too_large": 0.03,
    "empty": 0.03,
}
REJECTED = {"unsupported_type": 415, "too_large": 413, "empty": 422}


@dataclass(frozen=True, slots=True)
class Sent:
    scenario: str
    tenant_id: str
    status_code: int
    document_id: str | None


def document(scenario: str, rng: random.Random) -> tuple[str, bytes]:
    """A content type and a body that make ``scenario`` happen."""
    if scenario == "unsupported_type":
        return "application/zip", b"PK\x03\x04"
    if scenario == "too_large":
        return "text/plain", b"x" * (MAX_SIZE_BYTES + 1)
    if scenario == "empty":
        return "text/plain", b""
    pages = "\f".join(
        f"page {n} of a {rng.choice(['memo', 'invoice', 'contract'])}"
        for n in range(1, rng.randint(1, 4) + 1)
    )
    marker = b"" if scenario == "ok" else Scenario.of(b"#scenario: " + scenario.encode()).marker()
    return rng.choice(["application/pdf", "image/png", "text/plain"]), marker + pages.encode()


def send(client: httpx2.Client, rng: random.Random, number: int) -> Sent:
    scenario = rng.choices(list(MIX), weights=list(MIX.values()))[0]
    tenant_id = rng.choice(TENANTS)
    headers = {"X-Tenant-Id": tenant_id}
    if rng.random() < 0.5:  # half of the clients take part in a trace
        headers["traceparent"] = f"00-{rng.getrandbits(128):032x}-{rng.getrandbits(64):016x}-01"
    if rng.random() < 0.3:  # some send their own correlation id
        headers["X-Correlation-Id"] = f"{tenant_id}-{number:04}"
    content_type, body = document(scenario, rng)
    payload = {
        "filename": f"document-{number}",
        "content_type": content_type,
        "content": base64.b64encode(body).decode(),
    }
    reply = client.post("/documents", json=payload, headers=headers)
    document_id = reply.json()["document_id"] if reply.status_code == 202 else None
    return Sent(scenario, tenant_id, reply.status_code, document_id)


def wait_for_outcomes(
    client: httpx2.Client, sent: list[Sent], *, timeout_s: float = 30.0, poll_s: float = 0.05
) -> dict[str, str]:
    """Poll every accepted document until it is processed or failed. Each poll is logged."""
    pending = {s.document_id: s.tenant_id for s in sent if s.document_id is not None}
    outcomes: dict[str, str] = {}
    deadline = time.monotonic() + timeout_s
    while pending:
        if time.monotonic() > deadline:
            msg = f"{len(pending)} documents had no outcome after {timeout_s} s"
            raise TimeoutError(msg)
        for document_id, tenant_id in list(pending.items()):
            reply = client.get(f"/documents/{document_id}", headers={"X-Tenant-Id": tenant_id})
            status = str(reply.json()["status"])
            if status in ("processed", "failed"):
                outcomes[document_id] = status
                del pending[document_id]
        time.sleep(poll_s)
    return outcomes


def run(base_url: str, *, count: int, seed: int) -> tuple[list[Sent], dict[str, str]]:
    rng = random.Random(seed)
    with httpx2.Client(base_url=base_url, timeout=10) as client:
        sent = [send(client, rng, number) for number in range(1, count + 1)]
        return sent, wait_for_outcomes(client, sent)
