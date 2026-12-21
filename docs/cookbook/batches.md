# Batches

A batch job tells two stories at once: the batch's (started, finished, how many failed) and each item's (imported or rejected). Give events both object dimensions and declare a flow per story; the same events serve both.

The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_batches.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_batches.py:events"
```

- The batch's events are milestones; `import.finished` carries the counts, so the outline alone says how the batch went.
- An imported row is a detail: there are many, and they are routine. A rejected row is a WARNING step, with a fixed `reject_reason` code, so it survives sampling at the step tier.
- `import_batch` has one case per batch, `import_row` one per row. A row event belongs to both.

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
