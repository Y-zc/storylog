<!-- Generated from docs/cookbook/sampling.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Sampling

Logging every detail of every case is expensive; dropping random lines breaks stories in the middle. `CaseSampler` samples by story: it keeps the milestones of every case, and the finer tiers of a fraction of cases, chosen by their case id.

The code uses these imports:

```python
import io
from typing import Annotated

from storylog import CaseSampler, Dimension, Event, EventRegistry, Granularity, get_logger
from storylog.flows import Flow, at_least, exactly_one, init, precedence
from storylog.parse import EventParser
```

## A story with three tiers

```python
SyncId = Annotated[str, Dimension("sync_id", object_type="sync", high_cardinality=True)]
PageNumber = Annotated[int, Dimension("page_number")]
ItemCount = Annotated[int, Dimension("item_count")]


class SyncStarted(Event, name="sync.started", granularity=Granularity.MILESTONE):
    sync_id: SyncId


class PageFetched(Event, name="sync.page_fetched", granularity=Granularity.DETAIL):
    sync_id: SyncId
    page_number: PageNumber


class ItemsSaved(Event, name="sync.items_saved"):  # STEP by default
    sync_id: SyncId
    item_count: ItemCount


class SyncFinished(Event, name="sync.finished", granularity=Granularity.MILESTONE):
    sync_id: SyncId


sync = Flow(
    "sync",
    case=SyncId,
    rules=(
        init(SyncStarted),
        exactly_one(SyncFinished),
        at_least(PageFetched),  # a detail rule: skipped when checking at STEP
        precedence(PageFetched, ItemsSaved),  # also a detail rule
    ),
)
registry = EventRegistry([SyncStarted, PageFetched, ItemsSaved, SyncFinished], flows=[sync])
```

## Sampling, and what survives it

`configure_logging` is the own-handler setup from the tutorial, step 4, with the sampler passed to its `EventFilter`. With `basic_config`, `sample_by="sync_id"` and `rates={"step": 0.5, "detail": 0.1}` build the same sampler.

```python
logger = get_logger(__name__)


def run_sync(sync_id: str, pages: int) -> None:
    logger.info(SyncStarted(sync_id=sync_id))
    for page in range(1, pages + 1):
        logger.info(PageFetched(sync_id=sync_id, page_number=page))
    logger.info(ItemsSaved(sync_id=sync_id, item_count=pages * 50))
    logger.info(SyncFinished(sync_id=sync_id))


def test_sampling_keeps_whole_stories() -> None:
    stream = io.StringIO()
    sampler = CaseSampler(SyncId, rates={Granularity.STEP: 0.5, Granularity.DETAIL: 0.1})
    configure_logging(stream, sampler=sampler)

    ids = [f"sync-{n:03}" for n in range(200)]
    for sync_id in ids:
        run_sync(sync_id, pages=3)

    logged = list(EventParser(registry).iter_logged(stream.getvalue().splitlines()))
    cases_with = {
        tier: {sync.case_of(item) for item in logged if item.event.granularity == tier}
        for tier in Granularity
    }
    # Every sync keeps its outline; finer tiers are kept for nested subsets of syncs.
    assert len(cases_with[Granularity.MILESTONE]) == 200
    assert cases_with[Granularity.DETAIL] <= cases_with[Granularity.STEP]
    assert 0 < len(cases_with[Granularity.DETAIL]) < len(cases_with[Granularity.STEP]) < 200
    # The decision is a pure function of the case id, the same in every process.
    assert cases_with[Granularity.DETAIL] == {
        sync_id for sync_id in ids if sampler.keeps(sync_id, Granularity.DETAIL)
    }

    # Rules about details only hold where details were kept: check at STEP instead.
    assert not sync.check(logged).ok
    at_step = sync.check(logged, granularity=Granularity.STEP)
    assert at_step.ok
    assert len(at_step.skipped) == 2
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
