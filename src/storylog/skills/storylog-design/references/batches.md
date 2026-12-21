<!-- Generated from docs/cookbook/batches.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Batches

A batch job tells two stories at once: the batch's (started, finished, how many failed) and each item's (imported or rejected). Give events both object dimensions and declare a flow per story; the same events serve both.

The code uses these imports:

```python
import logging
from collections.abc import Sequence
from typing import Annotated

from storylog import Dimension, Event, EventRegistry, Granularity, get_logger
from storylog.export import to_ocel
from storylog.flows import Flow, end, exactly_one, init
from storylog.parse import EventParser
from storylog.testing import CapturedEvents
```

## Events and rules

```python
BatchId = Annotated[str, Dimension("batch_id", object_type="import_batch", high_cardinality=True)]
RowId = Annotated[str, Dimension("row_id", object_type="import_row", high_cardinality=True)]
RowCount = Annotated[int, Dimension("row_count")]
FailedCount = Annotated[int, Dimension("failed_count")]
RejectReason = Annotated[str, Dimension("reject_reason", description="A short fixed code")]


class ImportStarted(Event, name="import.started", granularity=Granularity.MILESTONE):
    batch_id: BatchId
    row_count: RowCount


class RowImported(Event, name="import.row.imported", granularity=Granularity.DETAIL):
    batch_id: BatchId
    row_id: RowId


class RowRejected(Event, name="import.row.rejected", level=logging.WARNING):
    batch_id: BatchId
    row_id: RowId
    reject_reason: RejectReason


class ImportFinished(Event, name="import.finished", granularity=Granularity.MILESTONE):
    batch_id: BatchId
    row_count: RowCount
    failed_count: FailedCount  # the outline alone tells how the batch went


import_batch = Flow(
    "import_batch",
    case=BatchId,
    rules=(init(ImportStarted), end(ImportFinished), exactly_one(ImportFinished)),
)
import_row = Flow("import_row", case=RowId, rules=(exactly_one(RowImported, RowRejected),))
```

- The batch's events are milestones; `import.finished` carries the counts, so the outline alone says how the batch went.
- An imported row is a detail: there are many, and they are routine. A rejected row is a WARNING step, with a fixed `reject_reason` code, so it survives sampling at the step tier.
- `import_batch` has one case per batch, `import_row` one per row. A row event belongs to both.

## Code

```python
Row = dict[str, str]


logger = get_logger(__name__)


def problem_with(row: Row) -> str | None:
    if "@" not in row.get("email", ""):
        return "invalid_email"
    return None


def import_rows(batch_id: str, rows: Sequence[Row]) -> int:
    """Import what is valid, reject the rest. Returns the number rejected."""
    logger.info(ImportStarted(batch_id=batch_id, row_count=len(rows)))
    failed = 0
    for row in rows:
        if (reason := problem_with(row)) is not None:
            failed += 1
            logger.warning(RowRejected(batch_id=batch_id, row_id=row["id"], reject_reason=reason))
            continue
        # ... save the row ...
        logger.info(RowImported(batch_id=batch_id, row_id=row["id"]))
    logger.info(ImportFinished(batch_id=batch_id, row_count=len(rows), failed_count=failed))
    return failed
```

## Tests

```python
ROWS = [
    {"id": "r-1", "email": "ada@example.org"},
    {"id": "r-2", "email": "not an address"},
    {"id": "r-3", "email": "grace@example.org"},
]


def test_one_batch_three_rows(events: CapturedEvents) -> None:
    assert import_rows("b-1", ROWS) == 1

    events.assert_conforms(import_batch)  # one case: b-1
    report = events.assert_conforms(import_row)  # three cases: r-1, r-2, r-3
    assert report.cases == 3
    assert events.of(ImportFinished) == [
        ImportFinished(batch_id="b-1", row_count=3, failed_count=1)
    ]


def test_each_row_event_belongs_to_its_row_and_its_batch(json_log: JsonLog) -> None:
    import_rows("b-1", ROWS)

    registry = EventRegistry(
        [ImportStarted, RowImported, RowRejected, ImportFinished],
        flows=[import_batch, import_row],
    )
    logged = EventParser(registry).iter_logged(json_log.lines())
    ocel = to_ocel(logged, registry)

    rejected = next(e for e in ocel["events"] if e["type"] == "import.row.rejected")
    assert rejected["relationships"] == [
        {"objectId": "import_batch:b-1", "qualifier": "batch_id"},
        {"objectId": "import_row:r-2", "qualifier": "row_id"},
    ]
    assert rejected["attributes"] == [{"name": "reject_reason", "value": "invalid_email"}]
```

The second test shows why both ids are object dimensions: in an OCEL 2.0 export, a rejected row's event is related to its row and to its batch, and process mining tools can follow either story without choosing one up front.

## Pitfalls

- **One line per batch with a list of failures.** Lists in fields cannot be filtered, counted or joined. One event per rejected item, with the batch id, can.
- **Logging every item at INFO in a large batch.** Make successes details and sample them (see Sampling); keep failures at the step tier.
