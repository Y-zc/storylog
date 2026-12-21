"""What docflow accepts."""

from enum import StrEnum

ACCEPTED_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg", "text/plain"})
MAX_SIZE_BYTES = 64_000


class RejectReason(StrEnum):
    UNSUPPORTED_TYPE = "unsupported_type"
    TOO_LARGE = "too_large"
    EMPTY = "empty"


def rejection(content_type: str, size_bytes: int) -> RejectReason | None:
    """Why a document cannot be accepted, or None when it can."""
    if content_type not in ACCEPTED_TYPES:
        return RejectReason.UNSUPPORTED_TYPE
    if size_bytes == 0:
        return RejectReason.EMPTY
    if size_bytes > MAX_SIZE_BYTES:
        return RejectReason.TOO_LARGE
    return None
