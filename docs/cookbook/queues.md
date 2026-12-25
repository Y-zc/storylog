# Queue hand-offs

When work moves to a queue, it usually moves to another thread, process or machine, and the context bound by the producer does not follow by itself. Carry it in the message headers with `inject()`, bind it again in the consumer with `extract()`, and the consumer's events continue the producer's story.

The pattern ships with storylog, in `storylog.patterns.queue`. This recipe sends emails through a queue. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_queues.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_queues.py:events"
```

- **`Enqueued`** is INFO and a step, logged by the producer. **`Processed`** is INFO and a milestone, logged by the consumer.
- **`handoff_rules`** gives the job's flow its rule: every enqueued job is processed, and nothing is processed that was not enqueued.

Two flows look at the same events from two sides. `job` has one case per job, with the pattern's rules. `request` has one case per request, across both sides of the queue; it only works because the consumer binds the producer's correlation id.

`queue_wait_ms` is the time a message spent waiting, computed by `wait_ms`, and `delivery_count` shows redeliveries, which pairs with the [duplicates](duplicates.md) recipe.

## Code

```python
--8<-- "tests/usage/test_recipe_queues.py:code"
```

`inject()` writes every context bound at the producer into the W3C `baggage` header of the message, so new context fields travel without changing this code. `extract()` rebuilds the typed context on the other side, and returns None when the message carries none, for example from an older producer; the consumer then starts a story of its own instead of failing. With OpenTelemetry, its propagator adds `traceparent` to the same headers, and the trace continues as well. The [web apps](web-apps.md) recipe does the same over HTTP.

## Tests

```python
--8<-- "tests/usage/test_recipe_queues.py:tests"
```

The consumer runs in a plain thread, which does not inherit the producer's context: the correlation id it logs came through the headers. A separate process or machine works the same way, since only the headers cross.

## Pitfalls

- **Logging the hand-off after it.** Once the message is in the queue, a fast consumer may log `job.processed` before the producer logs `job.enqueued`, and the story reads backwards. Log first, then hand off.
- **Trusting the consumer's clock for the wait.** Producer and consumer clocks may disagree by more than the wait. Treat `queue_wait_ms` across machines as an estimate. `wait_ms` clamps a negative difference to 0.
