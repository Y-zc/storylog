<!-- Generated from docs/cookbook/retries.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Retries

An operation may take several attempts: an upload to a flaky store, a call to a payment provider, a write after a deadlock. Afterwards you want to know how many attempts it took, why they failed, how long the retries waited, and how it ended.

The pattern ships with storylog, in `storylog.patterns.retry`. This recipe applies it to uploading a report, once with stamina and once with a loop of your own. The code uses these imports:

```python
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
```

## Events

```python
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
```

- **`AttemptFailed`** is INFO and a detail. Early failures are expected and usually recover, so they alert nobody, and they are the first thing sampling drops.
- **`RetriesExhausted`** is ERROR and a milestone. The last failure is the one that matters, so it is a separate event, never a final `AttemptFailed`.
- **`attempt` counts from 1:** the first try is attempt 1. Counters that count retries, such as stamina's `retry_num` or OpenTelemetry's `http.request.resend_count`, are one lower for the same request.
- **`error_type` is a class of error,** such as `ConnectionError` or `httpx.ConnectTimeout`, exported under OpenTelemetry's `error.type`. `error_type_of(error)` produces it. The exception message is not a dimension.
- **`retry_delay_ms`** is the wait before the next attempt, which makes the backoff visible.

## Rules

```python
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
```

`retry_rules` returns five rules: every failed attempt is followed by another attempt or an outcome; at most `max_attempts - 1` failed attempts, because the last failure is logged as exhaustion; exhaustion happens at most once, and only after failures; and a case cannot both succeed and give up. Count business refusals, such as a declined payment, as successes: the call worked, the answer was no.

## With stamina

```python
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
```

stamina calls its hooks each time it schedules a retry, before waiting, so `StaminaRetryHook` logs one `AttemptFailed` per retry on a logger named after the retried function. The hook only knows the attempt, the error and the wait, which is why the case id comes from `UploadContext`. The final failure never reaches the hook: it surfaces as the exception, where the code logs exhaustion. Because the hook logs `UploadAttemptFailed` without a call site in your code, list it in the static checks' `unlogged` (see Testing).

## With a loop of your own

```python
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
```

Without a retry library, log the same events at the same places: a failed attempt only when another one follows, exhaustion instead of the last failure.

## Tests

In tests, install the hook as the application does at startup, and let stamina skip its waits:

```python
@pytest.fixture(autouse=True)
def instant_retries() -> Iterator[None]:
    """Install the hook as the app does, and make stamina's waits zero in tests."""
    install_retry_hooks()
    with stamina.set_testing(True, attempts=UPLOAD_ATTEMPTS):
        yield
    stamina.instrumentation.set_on_retry_hooks(None)
```

One parametrized test then checks that both implementations tell the same story:

```python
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
```

## Pitfalls

- **Logging the final failure as a failed attempt.** It hides the error among routine INFO lines; `retry_rules` reports it as one attempt too many.
- **Putting the exception message in a field.** It is free text, possibly with personal data, and it makes every line unique. Log the class; keep the traceback for the exhaustion event if you need it (`logger.exception`).
- **A case that covers several operations.** If one request retries two different calls, give each call its own case (here, the report id), or the rules mix their attempts.
- **Checking sampled logs at detail granularity.** Failed attempts are details. When they are sampled away, the rule "exhaustion only after failures" sees an exhaustion with nothing before it. Check at `Granularity.STEP`, see Sampling.
