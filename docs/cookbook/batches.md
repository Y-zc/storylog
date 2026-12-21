# Batches

A batch job tells two stories at once: the batch's (started, finished, how many failed) and each item's (imported or rejected). Give events both object dimensions and declare a flow per story; the same events serve both.

The pattern ships with storylog, in `storylog.patterns.batch`. This recipe imports rows from a file. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_batches.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_batches.py:events"
```

- **`BatchStarted` and `BatchFinished`** are milestones. The finish carries `item_count` and `failed_count`, so the outline alone says how the batch went.
- **`ItemSucceeded`** is a detail: there are many, and they are routine. **`ItemFailed`** is a WARNING step, so it survives sampling at the step tier. Give it a fixed reason code, here `reject_reason`.
- **`batch_rules` and `item_rules`** declare the two stories. `import_batch` has one case per batch: it opens with the start, closes with the finish, and finishes once. `import_row` has one case per row, which is imported or rejected exactly once. A row event belongs to both.

## Code

```python
--8<-- "tests/usage/test_recipe_batches.py:code"
```

## Tests

```python
--8<-- "tests/usage/test_recipe_batches.py:tests"
```

The second test shows why both ids are object dimensions: in an OCEL 2.0 export, a rejected row's event is related to its row and to its batch, and process mining tools can follow either story without choosing one up front.

## Pitfalls

- **One line per batch with a list of failures.** Lists in fields cannot be filtered, counted or joined. One event per rejected item, with the batch id, can.
- **Logging every item at INFO in a large batch.** Make successes details and sample them (see [Sampling](sampling.md)); keep failures at the step tier.
