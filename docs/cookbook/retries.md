# Retries

An operation may take several attempts: an upload to a flaky store, a call to a payment provider, a write after a deadlock. Afterwards you want to know how many attempts it took, why they failed, how long the retries waited, and how it ended.

The pattern ships with storylog, in `storylog.patterns.retry`. This recipe applies it to uploading a report, once with stamina and once with a loop of your own. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_retries.py:imports"
```

## Events

```python
--8<-- "tests/usage/test_recipe_retries.py:events"
```

- **`AttemptFailed`** is INFO and a detail. Early failures are expected and usually recover, so they alert nobody, and they are the first thing sampling drops.
- **`RetriesExhausted`** is ERROR and a milestone. The last failure is the one that matters, so it is a separate event, never a final `AttemptFailed`.
- **`attempt` counts from 1:** the first try is attempt 1. Counters that count retries, such as stamina's `retry_num` or OpenTelemetry's `http.request.resend_count`, are one lower for the same request.
- **`error_type` is a class of error,** such as `ConnectionError` or `httpx.ConnectTimeout`, exported under OpenTelemetry's `error.type`. `error_type_of(error)` produces it. The exception message is not a dimension.
- **`retry_delay_ms`** is the wait before the next attempt, which makes the backoff visible.

## Rules

```python
--8<-- "tests/usage/test_recipe_retries.py:flow"
```

`retry_rules` returns five rules: every failed attempt is followed by another attempt or an outcome; at most `max_attempts - 1` failed attempts, because the last failure is logged as exhaustion; exhaustion happens at most once, and only after failures; and a case cannot both succeed and give up. Count business refusals, such as a declined payment, as successes: the call worked, the answer was no.

## With stamina

```python
--8<-- "tests/usage/test_recipe_retries.py:stamina"
```

stamina calls its hooks each time it schedules a retry, before waiting, so `StaminaRetryHook` logs one `AttemptFailed` per retry on a logger named after the retried function. The hook only knows the attempt, the error and the wait, which is why the case id comes from `UploadContext`. The final failure never reaches the hook: it surfaces as the exception, where the code logs exhaustion. Because the hook logs `UploadAttemptFailed` without a call site in your code, list it in the static checks' `unlogged` (see [Testing](testing.md)).

## With a loop of your own

```python
--8<-- "tests/usage/test_recipe_retries.py:by-hand"
```

Without a retry library, log the same events at the same places: a failed attempt only when another one follows, exhaustion instead of the last failure.

## Tests

In tests, install the hook as the application does at startup, and let stamina skip its waits:

```python
--8<-- "tests/usage/test_recipe_retries.py:instant-retries"
```

One parametrized test then checks that both implementations tell the same story:

```python
--8<-- "tests/usage/test_recipe_retries.py:tests"
```

## Pitfalls

- **Logging the final failure as a failed attempt.** It hides the error among routine INFO lines; `retry_rules` reports it as one attempt too many.
- **Putting the exception message in a field.** It is free text, possibly with personal data, and it makes every line unique. Log the class; keep the traceback for the exhaustion event if you need it (`logger.exception`).
- **A case that covers several operations.** If one request retries two different calls, give each call its own case (here, the report id), or the rules mix their attempts.
- **Checking sampled logs at detail granularity.** Failed attempts are details. When they are sampled away, the rule "exhaustion only after failures" sees an exhaustion with nothing before it. Check at `Granularity.STEP`, see [Sampling](sampling.md).
