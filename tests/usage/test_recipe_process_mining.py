"""Recipe: from a log file to an event log that process mining tools read."""

from __future__ import annotations

from logsetup import JsonLog
from paymentsdk import Gateway
from shop.checkout import CheckoutError, checkout
from shop.resilience import install_retry_hooks
from shop.telemetry.context import RequestContext
from test_tutorial import NOW, ResetId, complete_reset, registry, request_reset

# isort: split
# --8<-- [start:imports]
import io
import json
import xml.etree.ElementTree as ET
from contextlib import suppress
from datetime import timedelta
from pathlib import Path

import pytest
import stamina

from storylog import bind_context
from storylog.cli import main
from storylog.export import to_ocel, to_rows, to_xes
from storylog.parse import EventParser

# --8<-- [end:imports]


# --8<-- [start:python]
def test_three_formats_from_one_log(json_log: JsonLog) -> None:
    done, token = request_reset("u-1", channel="email", now=NOW)
    complete_reset(done, token, now=NOW + timedelta(minutes=4))
    late, token = request_reset("u-2", channel="sms", now=NOW)
    complete_reset(late, token, now=NOW + timedelta(hours=3))

    logged = list(EventParser(registry).iter_logged(json_log.lines()))

    # Flat rows with the column names PM4Py and most tools expect.
    rows = to_rows(logged, case=ResetId)
    assert [(row["case:concept:name"], row["concept:name"]) for row in rows] == [
        (done, "password_reset.requested"),
        (done, "password_reset.link_sent"),
        (done, "password_reset.completed"),
        (late, "password_reset.requested"),
        (late, "password_reset.link_sent"),
        (late, "password_reset.expired"),
    ]

    # XES: one trace per reset.
    xes = ET.fromstring(to_xes(logged, case=ResetId))
    assert len(xes.findall("{http://www.xes-standard.org/}trace")) == 2

    # OCEL 2.0: no single case; every object dimension becomes an object.
    ocel = to_ocel(logged, registry)
    assert {t["name"] for t in ocel["objectTypes"]} == {"password_reset", "user"}
    assert len(ocel["objects"]) == 4  # two resets, two users


# --8<-- [end:python]


# --8<-- [start:cli]
@pytest.fixture
def shop_log(tmp_path: Path, json_log: JsonLog) -> Path:
    """Four checkouts of the shop example: a smooth one, two retried, one given up."""
    install_retry_hooks()
    with stamina.set_testing(True, attempts=3):
        for n, outages in enumerate([0, 1, 2, 5]):
            with bind_context(RequestContext(correlation_id=f"req-{n}")), suppress(CheckoutError):
                checkout(f"c-{n}", ["book"], Gateway("adyen", limit_cents=10_000, outages=outages))
    stamina.instrumentation.set_on_retry_hooks(None)
    path = tmp_path / "shop.log"
    path.write_text("\n".join(json_log.lines()) + "\n", encoding="utf-8")
    return path


def test_report_and_export_from_the_command_line(shop_log: Path, tmp_path: Path) -> None:
    out = io.StringIO()
    code = main(
        ["report", str(shop_log), "--taxonomy", "shop.telemetry", "--flow", "payment"],
        stdout=out,
    )
    assert code == 0
    assert out.getvalue().splitlines()[2] == "flow payment: 4 cases, 4 conforming (100%)"

    ocel_path = tmp_path / "shop.jsonocel"
    args = ["export", str(shop_log), "--taxonomy", "shop.telemetry", "--format", "ocel"]
    assert main([*args, "-o", str(ocel_path)]) == 0
    ocel = json.loads(ocel_path.read_text(encoding="utf-8"))
    assert {t["name"] for t in ocel["objectTypes"]} == {"customer", "order", "request"}


# --8<-- [end:cli]
