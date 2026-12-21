"""Recipe: retries, with stamina or with a loop of your own.

Both implementations below tell the same story, and one parametrized test proves it.
"""

from __future__ import annotations

# --8<-- [start:imports]
import functools
import time
from collections.abc import Callable, Iterator
from typing import Annotated, Protocol

import pytest
import stamina

from storylog import Dimension, Event, Granularity, LogContext, bind_context, get_logger
from storylog.flows import Flow, exactly_one
from storylog.patterns.retry import (
    AttemptFailed,
    RetriesExhausted,
    StaminaRetryHook,
    error_type_of,
    retry_rules,
)
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
ReportId = Annotated[str, Dimension("report_id", object_type="report", high_cardinality=True)]


class UploadContext(LogContext):
    """Gives events logged by the retry hook their case."""

    report_id: ReportId


class ReportUploaded(Event, name="report.uploaded", granularity=Granularity.MILESTONE):
    report_id: ReportId


class UploadAttemptFailed(AttemptFailed, name="report.upload.attempt_failed"):
    """INFO and DETAIL, inherited. Fields: attempt, error_type, retry_delay_ms."""


class UploadExhausted(RetriesExhausted, name="report.upload.exhausted"):
    """ERROR and MILESTONE, inherited. Fields: attempt, error_type, and the case."""

    report_id: ReportId


# --8<-- [end:events]


# --8<-- [start:flow]
UPLOAD_ATTEMPTS = 3

report_upload = Flow(
    "report_upload",
    case=ReportId,
    rules=(
        retry_rules(
            UploadAttemptFailed,
            succeeded=ReportUploaded,
            exhausted=UploadExhausted,
            max_attempts=UPLOAD_ATTEMPTS,
        ),
        exactly_one(ReportUploaded, UploadExhausted),
    ),
)
# --8<-- [end:flow]


# --8<-- [start:stamina]
class ObjectStore(Protocol):
    def put(self, key: str, body: bytes) -> None: ...


logger = get_logger(__name__)


@stamina.retry(on=ConnectionError, attempts=UPLOAD_ATTEMPTS)
def put_report(store: ObjectStore, report_id: str, body: bytes) -> None:
    store.put(f"reports/{report_id}", body)


def upload_report(store: ObjectStore, report_id: str, body: bytes) -> None:
    with bind_context(UploadContext(report_id=report_id)):
        try:
            put_report(store, report_id, body)
        except ConnectionError as error:
            # stamina gave up: the final failure is ours to log, as exhaustion.
            exhausted = UploadExhausted(
                report_id=report_id, attempt=UPLOAD_ATTEMPTS, error_type=error_type_of(error)
            )
            logger.error(exhausted)
            raise
        logger.info(ReportUploaded(report_id=report_id))


# Every scheduled retry of put_report logs an UploadAttemptFailed.
RETRY_HOOK = StaminaRetryHook({put_report: UploadAttemptFailed})


def install_retry_hooks() -> None:
    """Call once at startup."""
    stamina.instrumentation.set_on_retry_hooks([RETRY_HOOK])


# --8<-- [end:stamina]


# --8<-- [start:by-hand]
BACKOFF_SECONDS = (0.2, 1.0)  # before the second and the third attempt


def upload_report_by_hand(
    store: ObjectStore,
    report_id: str,
    body: bytes,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    with bind_context(UploadContext(report_id=report_id)):
        for attempt in range(1, UPLOAD_ATTEMPTS + 1):
            try:
                store.put(f"reports/{report_id}", body)
            except ConnectionError as error:
                if attempt == UPLOAD_ATTEMPTS:
                    exhausted = UploadExhausted(
                        report_id=report_id, attempt=attempt, error_type=error_type_of(error)
                    )
                    logger.error(exhausted)
                    raise
                delay = BACKOFF_SECONDS[attempt - 1]
                failed = UploadAttemptFailed(
                    attempt=attempt,
                    error_type=error_type_of(error),
                    retry_delay_ms=round(delay * 1000),
                )
                logger.info(failed)
                sleep(delay)
            else:
                logger.info(ReportUploaded(report_id=report_id))
                return


# --8<-- [end:by-hand]


# --8<-- [start:instant-retries]
@pytest.fixture(autouse=True)
def instant_retries() -> Iterator[None]:
    """Install the hook as the app does, and make stamina's waits zero in tests."""
    install_retry_hooks()
    with stamina.set_testing(True, attempts=UPLOAD_ATTEMPTS):
        yield
    stamina.instrumentation.set_on_retry_hooks(None)


# --8<-- [end:instant-retries]

# --8<-- [start:tests]
Upload = Callable[[ObjectStore, str, bytes], None]


class FlakyStore:
    """Fails the first ``outages`` puts with ConnectionError."""

    def __init__(self, outages: int) -> None:
        self.outages = outages
        self.stored: dict[str, bytes] = {}

    def put(self, key: str, body: bytes) -> None:
        if self.outages > 0:
            self.outages -= 1
            raise ConnectionError("store unreachable")
        self.stored[key] = body


both_ways = pytest.mark.parametrize(
    "upload",
    [upload_report, functools.partial(upload_report_by_hand, sleep=lambda _: None)],
    ids=["stamina", "by-hand"],
)


@both_ways
def test_a_recovered_outage(events: CapturedEvents, upload: Upload) -> None:
    upload(FlakyStore(outages=2), "rep-1", b"...")

    events.assert_conforms(report_upload)
    assert events.trace(report_upload, "rep-1") == [
        "report.upload.attempt_failed",
        "report.upload.attempt_failed",
        "report.uploaded",
    ]
    assert [failed.attempt for failed in events.of(UploadAttemptFailed)] == [1, 2]


@both_ways
def test_giving_up(events: CapturedEvents, upload: Upload) -> None:
    with pytest.raises(ConnectionError):
        upload(FlakyStore(outages=5), "rep-2", b"...")

    events.assert_conforms(report_upload)
    assert events.of(UploadExhausted) == [
        UploadExhausted(report_id="rep-2", attempt=3, error_type="ConnectionError")
    ]


# --8<-- [end:tests]


def test_the_hand_written_loop_reports_its_backoff(events: CapturedEvents) -> None:
    waits: list[float] = []
    upload_report_by_hand(FlakyStore(outages=2), "rep-3", b"...", sleep=waits.append)
    assert waits == [0.2, 1.0]
    assert [f.retry_delay_ms for f in events.of(UploadAttemptFailed)] == [200, 1000]
