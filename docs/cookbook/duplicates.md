# Duplicates

Webhooks, queues and retrying clients deliver the same message more than once. A handler that is idempotent processes it once and ignores the rest; the logs should show both, and a flow can prove that nothing was processed twice.

The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_duplicates.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_duplicates.py:events"
```

The case is the idempotency key: the delivery id the sender repeats on every redelivery. All deliveries of one message then form one story, which may contain one `webhook.processed` and any number of `webhook.duplicate_ignored` after it.

## Code

```python
--8<-- "tests/usage/test_recipe_duplicates.py:code"
```

## Tests

```python
--8<-- "tests/usage/test_recipe_duplicates.py:tests"
```

The second test is the point of the recipe: a handler that forgets the check produces a story the flow rejects, with a message that says what went wrong. Run the same flow over production logs with `python -m storylog report` to find duplicates that slipped through.

## Pitfalls

- **Logging duplicates as errors.** Redelivery is how at-least-once delivery works. INFO is right; the count of `webhook.duplicate_ignored` tells you how often it happens.
- **Using your own id as the case.** An id you generate on arrival is different for every delivery, so duplicates never meet in one case. Use the sender's id.
