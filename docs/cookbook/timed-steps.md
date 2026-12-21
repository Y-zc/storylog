# Timed steps

For a step that takes long enough to matter (an export, a report, a migration), log when it starts and how it ends, and put the duration on the outcome.

The pattern ships with storylog, in `storylog.patterns.timed_step`. This recipe times an export. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_timed_steps.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_timed_steps.py:events"
```

- **`StepStarted`** is INFO and a step. It makes running exports visible: a start without an outcome is an export still running, or one that died without a word.
- **`StepCompleted`** (INFO) and **`StepFailed`** (ERROR) are milestones. Both carry `duration_ms`, including the failure, because how long a step ran before it failed is often the clue.
- **`timed_step_rules`** says the story opens with the start and ends exactly once, completed or failed.

## A stopwatch

`stopwatch()` is a context manager that yields a function returning the milliseconds since the block started. It reads `time.perf_counter`, a monotonic clock; tests pass a fake one.

## Code

```python
--8<-- "tests/usage/test_recipe_timed_steps.py:code"
```

`logger.exception` logs at ERROR, the level `ExportFailed` declares, and attaches the traceback.

## Tests

```python
--8<-- "tests/usage/test_recipe_timed_steps.py:tests"
```

## Why log a duration at all?

Process mining tools compute the time between events from their timestamps. An explicit `duration_ms` is still worth having: it is measured on one machine with a monotonic clock, it survives sampling of the start event, and it can be filtered on directly (`duration_ms > 60000`).
