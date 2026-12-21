"""A fake text extraction service, as flaky as each document's scenario says."""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass

from docflow.infrastructure.scenario import PREFIX, Scenario


class TransientOcrError(ConnectionError):
    """The service dropped the connection. Worth retrying."""


class UnreadableDocumentError(Exception):
    """The service cannot read the document. Retrying would not help."""


@dataclass(frozen=True, slots=True)
class Extraction:
    text: str
    page_count: int


class FakeOcr:
    """Answers with the document's own text, one page per form feed."""

    provider = "inkwell"

    def __init__(self, *, deadline_s: float = 0.05) -> None:
        self.deadline_s = deadline_s
        self._calls: Counter[str] = Counter()

    def extract(self, document_id: str, body: bytes) -> Extraction:
        self._calls[document_id] += 1
        call = self._calls[document_id]
        scenario = Scenario.of(body)
        if call <= scenario.slow:
            time.sleep(self.deadline_s)
            msg = f"no answer within {self.deadline_s * 1000:.0f} ms"
            raise TimeoutError(msg)
        if call <= scenario.slow + scenario.flaky:
            msg = f"connection reset by {self.provider}"
            raise TransientOcrError(msg)
        if scenario.unreadable:
            msg = "no text layer and no legible image"
            raise UnreadableDocumentError(msg)
        text = body.split(b"\n", 1)[1] if body.startswith(PREFIX) and b"\n" in body else body
        decoded = text.decode(errors="replace")
        return Extraction(text=decoded, page_count=decoded.count("\f") + 1)
