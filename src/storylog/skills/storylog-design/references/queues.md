<!-- Generated from docs/cookbook/queues.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Queue hand-offs

When work moves to a queue, it usually moves to another thread, process or machine, and the context bound by the producer does not follow by itself. Carry it in the message headers with `inject()`, bind it again in the consumer with `extract()`, and the consumer's events continue the producer's story.

The code uses these imports:

```python
import queue
import threading
import time
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass, field
from typing import Annotated

from storylog import (
    Dimension,
    Event,
    Granularity,
    LogContext,
    bind_context,
    get_logger,
)
from storylog.flows import Flow, precedence, succession
from storylog.propagation import extract, inject
from storylog.testing import CapturedEvents
```

## Events and rules

```python
CorrelationId = Annotated[
    str, Dimension("correlation_id", object_type="request", high_cardinality=True)
]
JobId = Annotated[str, Dimension("job_id", object_type="job", high_cardinality=True)]
QueueName = Annotated[str, Dimension("queue_name")]
QueueWaitMs = Annotated[int, Dimension("queue_wait_ms", description="Enqueued to picked up")]
DeliveryCount = Annotated[int, Dimension("delivery_count", description="1 on first delivery")]


class RequestContext(LogContext):
    correlation_id: CorrelationId


class JobEnqueued(Event, name="job.enqueued"):
    job_id: JobId
    queue_name: QueueName


class JobProcessed(Event, name="job.processed", granularity=Granularity.MILESTONE):
    job_id: JobId
    queue_name: QueueName
    queue_wait_ms: QueueWaitMs
    delivery_count: DeliveryCount


job = Flow("job", case=JobId, rules=(succession(JobEnqueued, JobProcessed),))
request = Flow("request", case=CorrelationId, rules=(precedence(JobEnqueued, JobProcessed),))
```

Two flows look at the same events from two sides. `job` has one case per job: every enqueued job is processed, and nothing is processed that was not enqueued. `request` has one case per request, across both sides of the queue; it only works because the consumer binds the producer's correlation id.

`queue_wait_ms` is the time a message spent waiting, and `delivery_count` shows redeliveries, which pairs with the duplicates recipe.

## Code

```python
logger = get_logger(__name__)

EMAILS = "emails"


@dataclass(frozen=True)
class Message:
    job_id: str
    body: dict[str, str]
    headers: MutableMapping[str, str] = field(default_factory=dict[str, str])
    delivery_count: int = 1


def enqueue(
    jobs: queue.Queue[Message],
    job_id: str,
    body: dict[str, str],
    *,
    clock: Callable[[], float] = time.time,
) -> None:
    """Producer side: the bound contexts travel in the headers."""
    headers = inject({"enqueued_at": str(clock())})
    # Log before the hand-off: once the message is in the queue, the consumer may
    # log its side first, and the story would read backwards.
    logger.info(JobEnqueued(job_id=job_id, queue_name=EMAILS))
    jobs.put(Message(job_id, body, headers))


def consume_one(
    jobs: queue.Queue[Message],
    handle: Callable[[dict[str, str]], None],
    *,
    clock: Callable[[], float] = time.time,
) -> None:
    """Consumer side, often another process: bind the producer's context again."""
    message = jobs.get()
    wait_ms = round((clock() - float(message.headers["enqueued_at"])) * 1000)
    # A message from a producer that bound nothing starts a story of its own.
    context = extract(message.headers, RequestContext) or RequestContext(
        correlation_id=f"job-{message.job_id}"
    )
    with bind_context(context):
        handle(message.body)
        processed = JobProcessed(
            job_id=message.job_id,
            queue_name=EMAILS,
            queue_wait_ms=wait_ms,
            delivery_count=message.delivery_count,
        )
        logger.info(processed)
```

`inject()` writes every context bound at the producer into the W3C `baggage` header of the message, so new context fields travel without changing this code. `extract()` rebuilds the typed context on the other side, and returns None when the message carries none, for example from an older producer; the consumer then starts a story of its own instead of failing. With OpenTelemetry, its propagator adds `traceparent` to the same headers, and the trace continues as well. The web apps recipe does the same over HTTP.

## Tests

```python
def test_the_consumer_continues_the_producers_story(events: CapturedEvents) -> None:
    jobs: queue.Queue[Message] = queue.Queue()
    sent: list[dict[str, str]] = []

    with bind_context(RequestContext(correlation_id="req-9")):
        enqueue(jobs, "job-1", {"to": "ada@example.org"}, clock=lambda: 100.0)

    # A plain thread does not inherit the producer's context: only the headers do.
    worker = threading.Thread(
        target=consume_one, args=(jobs, sent.append), kwargs={"clock": lambda: 100.25}
    )
    worker.start()
    worker.join()

    events.assert_conforms(job)
    events.assert_conforms(request)
    processed = events.captured[-1]
    assert processed.event == JobProcessed(
        job_id="job-1", queue_name=EMAILS, queue_wait_ms=250, delivery_count=1
    )
    assert processed.context == {"correlation_id": "req-9"}
    assert jobs.empty()


def test_a_message_without_context_starts_its_own_story(events: CapturedEvents) -> None:
    jobs: queue.Queue[Message] = queue.Queue()
    jobs.put(Message("job-2", {"to": "grace@example.org"}, {"enqueued_at": "100.0"}))

    consume_one(jobs, lambda body: None, clock=lambda: 100.0)

    assert events.captured[-1].context == {"correlation_id": "job-job-2"}
```

The consumer runs in a plain thread, which does not inherit the producer's context: the correlation id it logs came through the headers. A separate process or machine works the same way, since only the headers cross.

## Pitfalls

- **Logging the hand-off after it.** Once the message is in the queue, a fast consumer may log `job.processed` before the producer logs `job.enqueued`, and the story reads backwards. Log first, then hand off.
- **Trusting the consumer's clock for the wait.** Producer and consumer clocks may disagree by more than the wait. Treat `queue_wait_ms` across machines as an estimate.
