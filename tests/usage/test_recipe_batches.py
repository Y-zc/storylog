"""Recipe: a batch and its items, as two stories that share events."""

from __future__ import annotations

from logsetup import JsonLog

# isort: split
# --8<-- [start:imports]
from collections.abc import Sequence
from typing import Annotated

from storylog import Dimension, EventRegistry, get_logger
from storylog.export import to_ocel
from storylog.flows import Flow
from storylog.parse import EventParser
from storylog.patterns.batch import (
    BatchFinished,
    BatchStarted,
    ItemFailed,
    ItemSucceeded,
    batch_rules,
    item_rules,
)
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
BatchId = Annotated[str, Dimension("batch_id", object_type="import_batch", high_cardinality=True)]
RowId = Annotated[str, Dimension("row_id", object_type="import_row", high_cardinality=True)]
RejectReason = Annotated[str, Dimension("reject_reason", description="A short fixed code")]


class ImportStarted(BatchStarted, name="import.started"):
    """INFO and MILESTONE, inherited. Fields: item_count, and the batch."""

    batch_id: BatchId


class RowImported(ItemSucceeded, name="import.row.imported"):
    """INFO and DETAIL, inherited: there are many, and they are routine."""

    batch_id: BatchId
    row_id: RowId


class RowRejected(ItemFailed, name="import.row.rejected"):
    """WARNING and STEP, inherited: it survives sampling at the step tier."""

    batch_id: BatchId
    row_id: RowId
    reject_reason: RejectReason


class ImportFinished(BatchFinished, name="import.finished"):
    """INFO and MILESTONE, inherited. Fields: item_count, failed_count, and the batch."""

    batch_id: BatchId


import_batch = Flow("import_batch", case=BatchId, rules=batch_rules(ImportStarted, ImportFinished))
import_row = Flow("import_row", case=RowId, rules=item_rules(RowImported, RowRejected))
# --8<-- [end:events]

# --8<-- [start:code]
Row = dict[str, str]


logger = get_logger(__name__)


def problem_with(row: Row) -> str | None:
    if "@" not in row.get("email", ""):
        return "invalid_email"
    return None


def import_rows(batch_id: str, rows: Sequence[Row]) -> int:
    """Import what is valid, reject the rest. Returns the number rejected."""
    logger.info(ImportStarted(batch_id=batch_id, item_count=len(rows)))
    failed = 0
    for row in rows:
        if (reason := problem_with(row)) is not None:
            failed += 1
            logger.warning(RowRejected(batch_id=batch_id, row_id=row["id"], reject_reason=reason))
            continue
        # ... save the row ...
        logger.info(RowImported(batch_id=batch_id, row_id=row["id"]))
    logger.info(ImportFinished(batch_id=batch_id, item_count=len(rows), failed_count=failed))
    return failed


# --8<-- [end:code]

# --8<-- [start:tests]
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
        ImportFinished(batch_id="b-1", item_count=3, failed_count=1)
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


# --8<-- [end:tests]
