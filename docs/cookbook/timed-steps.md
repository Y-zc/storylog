# Timed steps

For a step that takes long enough to matter (an export, a report, a migration), log when it starts and how it ends, and put the duration on the outcome.

The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_timed_steps.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_timed_steps.py:events"
```

`export.started` makes running exports visible: a start without an outcome is an export still running, or one that died without a word. Both outcomes carry `duration_ms`, including the failure, because how long a step ran before it failed is often the clue.

## A stopwatch

```python
--8<-- "tests/usage/test_recipe_timed_steps.py:stopwatch"
```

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
