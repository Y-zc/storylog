"""Recipe: keep every story's outline and some stories' details."""

from __future__ import annotations

from logsetup import configure_logging

# isort: split
# --8<-- [start:imports]
import io
from typing import Annotated

from storylog import CaseSampler, Dimension, Event, EventRegistry, Granularity, get_logger
from storylog.flows import Flow, at_least, exactly_one, init, precedence
from storylog.parse import EventParser

# --8<-- [end:imports]

# --8<-- [start:events]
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
# --8<-- [end:events]

# --8<-- [start:tests]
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


# --8<-- [end:tests]
