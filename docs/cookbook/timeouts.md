# Timeouts

A timeout is a failure with a clock. One attempt can time out and be retried; the whole operation can run out of time. Those are two different events: a timed-out attempt is a failed attempt like any other, and a passed deadline is an outcome.

The pattern ships with storylog, in `storylog.patterns.timeout`. This recipe fetches a shipping quote from a carrier, with a 2 second budget for the whole operation and at most 0.8 seconds per attempt. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_timeouts.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_timeouts.py:events"
```

- **`QuoteAttemptFailed`** reuses the retry pattern's `AttemptFailed`, with `error_type="TimeoutError"`, and carries its case as a field because no hook logs it.
- **`TimedOut`** is WARNING and a milestone, because the caller can fall back to a flat rate (see [Fallbacks](fallbacks.md)). Pass `level=logging.ERROR` in the subclass if nothing can take over.
- **`deadline_ms` and `elapsed_ms`** are the pattern's dimensions. Both outcomes carry `elapsed_ms`, and the timeout carries the `deadline_ms` it missed, so the log answers "how close was it" without a join.
- **`timeout_rules`** returns the operation's rules: every failed attempt is followed by another attempt or an outcome, and the operation ends exactly once, answered or timed out. They are not the retry rules, because running out of time is not the same as running out of attempts.

## Code

```python
--8<-- "tests/usage/test_recipe_timeouts.py:code"
```

`Deadline` measures the operation on a monotonic clock from the moment it is created. `remaining()` gives each attempt what is left of the budget, and `fields()` gives the `TimedOut` event its `deadline_ms` and `elapsed_ms`. The clock and the sleep are parameters, which keeps the tests instant and exact.

## Tests

```python
--8<-- "tests/usage/test_recipe_timeouts.py:tests"
```

The second test shows why the remaining budget matters: the last attempt gets the 200 ms that are left, not a full 800 ms.

## Pitfalls

- **One event for both kinds of timeout.** An attempt that times out is routine; a missed deadline is an outcome. Keep them apart, or nobody can tell retries from failures.
- **Durations from wall clock time.** Measure with a monotonic clock (`time.monotonic`, `time.perf_counter`); the time of day can jump.
- **Logging `timeout=True` on a generic failure.** Make the timeout its own outcome event, so it has its own level and its own count.
