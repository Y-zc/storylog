"""The real thing: two processes, a queue between them, sampled logs, then the report.

This is the test that says storylog works end to end: the API and the worker each
write their own log through a queue, as in production, and ``storylog report``
merges the two logs into stories that conform to the flows.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import pytest
from storylog import EventRegistry, Granularity
from storylog.cli import main as storylog
from storylog.parse import EventParser, LoggedEvent, Mismatch

from docflow import traffic
from docflow.demo import Run, run_demo
from docflow.telemetry.events import StatusChecked
from docflow.telemetry.flows import document, request

ROOT = Path(__file__).parents[1]

pytestmark = pytest.mark.end_to_end


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Run:
    return run_demo(tmp_path_factory.mktemp("demo"))


@pytest.fixture(scope="module")
def logged(run: Run) -> list[LoggedEvent]:
    parser = EventParser(EventRegistry.from_package("docflow.telemetry"))
    read = [item for path in run.logs for item in parser.read(path.read_text().splitlines())]
    assert [item for item in read if isinstance(item, Mismatch)] == []
    events = [item for item in read if isinstance(item, LoggedEvent)]
    return sorted(events, key=lambda item: item.time.timestamp() if item.time else 0.0)


def test_the_traffic_meets_every_scenario(run: Run) -> None:
    assert {sent.scenario for sent in run.sent} == set(traffic.MIX)


def test_every_accepted_document_reaches_an_outcome(run: Run) -> None:
    accepted = [sent for sent in run.sent if sent.document_id is not None]
    assert len(run.outcomes) == len(accepted)
    assert set(run.outcomes.values()) == {"processed", "failed"}
    rejected = {sent.scenario for sent in run.sent if sent.document_id is None}
    assert rejected == set(traffic.REJECTED)


def test_the_stories_conform_once_merged(
    run: Run, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(ROOT)  # [tool.storylog.report] granularity = "step"

    code = storylog(["report", *map(str, run.logs)])

    out = capsys.readouterr().out
    assert code == 0, out
    assert "did not match" not in out
    assert out.count("(100%)") == 2  # both flows
    variants = [line.split(maxsplit=1)[1] for line in out.splitlines() if " > " in line]
    assert any(variant.endswith("text_extraction.exhausted") for variant in variants)
    assert any(variant.endswith("document.duplicate_skipped") for variant in variants)


def test_each_process_alone_tells_half_a_story(run: Run, logged: list[LoggedEvent]) -> None:
    api_log, worker_log = run.logs
    assert "document.processed" not in api_log.read_text()
    assert "document.received" not in worker_log.read_text()
    for flow in (request, document):
        report = flow.check(logged, granularity=Granularity.STEP)
        assert report.ok, report.violations
        assert report.unassigned == 0


def test_details_are_sampled_by_document(run: Run, logged: list[LoggedEvent]) -> None:
    checked = {item.event.document_id for item in logged if isinstance(item.event, StatusChecked)}
    assert 0 < len(checked) < len(run.outcomes)
    # Steps and milestones are never sampled.
    queued = Counter(item.event.name for item in logged)["document.queued"]
    assert queued == len(run.outcomes)


def test_the_context_crosses_the_queue(logged: list[LoggedEvent]) -> None:
    # Queued in the API, processed in the worker: one request all along. (A status
    # check is a request of its own, so its events are left out.)
    requests: dict[str | None, set[object]] = {}
    for item in logged:
        if isinstance(item.event, document.event_types):
            requests.setdefault(document.case_of(item), set()).add(item.context["correlation_id"])
    assert None not in requests
    assert requests
    assert all(len(ids) == 1 for ids in requests.values())


def test_exports_hold_documents_requests_and_tenants(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(ROOT)
    ocel, xes, rows = tmp_path / "docflow.jsonocel", tmp_path / "documents.xes", tmp_path / "e.csv"
    logs = list(map(str, run.logs))

    assert storylog(["export", *logs, "--format", "ocel", "-o", str(ocel)]) == 0
    assert storylog(["export", *logs, "--format", "xes", "-o", str(xes)]) == 0
    assert storylog(["export", *logs, "--format", "csv", "-o", str(rows)]) == 0

    types = {item["name"] for item in json.loads(ocel.read_text())["objectTypes"]}
    assert types == {"document", "request", "tenant"}
    assert xes.read_text().count("<trace>") == len(run.outcomes)  # one case per document
    with rows.open(newline="") as file:
        header = next(csv.reader(file))
    # PM4Py's column names, then one column per field and context dimension.
    assert header[:3] == ["case:concept:name", "concept:name", "time:timestamp"]
    assert {"document_id", "correlation_id", "tenant_id", "trace_id"} <= set(header)
