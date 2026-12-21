# Sampling

Logging every detail of every case is expensive; dropping random lines breaks stories in the middle. `CaseSampler` samples by story: it keeps the milestones of every case, and the finer tiers of a fraction of cases, chosen by their case id.

The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_sampling.py:imports"
```

## A story with three tiers

```python
--8<-- "tests/usage/test_recipe_sampling.py:events"
```

## Sampling, and what survives it

`configure_logging` is the own-handler setup from the [tutorial](../tutorial.md), step 4, with the sampler passed to its `EventFilter`. With `basic_config`, `sample_by="sync_id"` and `rates={"step": 0.5, "detail": 0.1}` build the same sampler.

```python
--8<-- "tests/usage/test_recipe_sampling.py:tests"
```

What the test shows:

- **Every case keeps its milestones,** so outcome counts and the variants of the outline are exact.
- **The tiers nest:** a case that keeps its details also keeps its steps, because one number per case, a hash of its id, is compared to every rate.
- **The decision depends only on the case id.** Every process that sees the same id decides the same way, without coordinating, and `sampler.keeps(...)` tells you which cases were kept.
- **Rules about details break on sampled logs.** A sync whose pages were dropped still logs `sync.items_saved`, so "pages come before saving" fails. At `Granularity.STEP`, events and rules finer than steps are left out, and the report says how many rules it skipped. The command line has the same switch: `python -m storylog report app.log --taxonomy myapp.telemetry --granularity step`.

## Choosing rates

- Keep milestones at 1; the sampler refuses anything else.
- Start with steps at 1 and details low (1% to 10%). Lower the step rate only for very high volumes.
- Sample by the case your flows use, or by one that contains it. A request that pays for one order can be sampled by request and checked by order; a batch should be sampled by batch, not by row.
- Statistics over a finer tier are estimates from a uniform sample of cases. Averages per case are unbiased; totals need dividing by the rate.
