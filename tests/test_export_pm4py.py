"""Round-trips the exports through PM4Py. Skipped unless pm4py is installed.

PM4Py is AGPL-licensed and heavy, so it is not a dev dependency. Run these with an
environment that has it, for example ``uv run --with pm4py pytest tests/test_export_pm4py.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shop.telemetry.dimensions import OrderId
from test_export import logged

from storylog import EventRegistry
from storylog.export import to_ocel, to_rows, to_xes

pm4py = pytest.importorskip("pm4py")


def test_pm4py_reads_the_xes_export(tmp_path: Path) -> None:
    path = tmp_path / "log.xes"
    path.write_text(to_xes(logged(), case=OrderId), encoding="utf-8")
    log = pm4py.read_xes(str(path))
    assert list(log["concept:name"]) == [
        "payment.authorization.attempt_failed",
        "payment.authorized",
        "order.placed",
    ]


def test_pm4py_reads_the_ocel_export(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonocel"
    registry = EventRegistry.from_package("shop.telemetry")
    path.write_text(json.dumps(to_ocel(logged(), registry)), encoding="utf-8")
    ocel = pm4py.read_ocel2_json(str(path))
    assert set(ocel.objects["ocel:type"]) == {"request", "customer", "order"}
    assert len(ocel.events) == 4
    assert len(ocel.relations) == 9


def test_pm4py_finds_variants_in_the_rows() -> None:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(to_rows(logged(), case=OrderId))
    variants = pm4py.get_variants(frame)
    assert len(variants) == 1
