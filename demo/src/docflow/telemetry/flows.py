"""The flows: what may happen, in which order, for a request and for a document."""

from storylog.flows import (
    Flow,
    end,
    exactly_one,
    init,
    not_coexistence,
    precedence,
    response,
    succession,
)
from storylog.patterns.retry import retry_rules

from docflow.telemetry.dimensions import CorrelationId, DocumentId
from docflow.telemetry.events import (
    DocumentFailed,
    DocumentProcessed,
    DocumentQueued,
    DocumentReceived,
    DocumentRejected,
    DuplicateSkipped,
    ExtractionAttemptFailed,
    ExtractionExhausted,
    ProcessingStarted,
    TextExtracted,
)

EXTRACTION_ATTEMPTS = 3  # part of the story, so the worker reads it from here
OUTCOMES = (DocumentProcessed, DocumentFailed, ExtractionExhausted)

# One case per HTTP request, across both processes: the worker continues the
# request's story because the context travels in the message headers.
request = Flow(
    "request",
    case=CorrelationId,
    rules=(
        init(DocumentReceived),
        exactly_one(DocumentQueued, DocumentRejected),
        response(DocumentQueued, OUTCOMES),
        not_coexistence(DocumentRejected, ProcessingStarted),
    ),
)

# One case per document, from the queue to its outcome.
document = Flow(
    "document",
    case=DocumentId,
    rules=(
        init(DocumentQueued),
        succession(DocumentQueued, ProcessingStarted),
        retry_rules(
            ExtractionAttemptFailed,
            succeeded=(TextExtracted, DocumentFailed),
            exhausted=ExtractionExhausted,
            max_attempts=EXTRACTION_ATTEMPTS,
        ),
        exactly_one(*OUTCOMES),
        succession(TextExtracted, DocumentProcessed),
        precedence(OUTCOMES, DuplicateSkipped),
        end(*OUTCOMES, DuplicateSkipped),
    ),
)
