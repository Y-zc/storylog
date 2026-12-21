"""Configuration: the settings file, the settings that are code, and logging from a file.

docs/configuration.md includes the files in ``configuration/`` and the sections below.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from storylog import CaseSampler
from storylog.cli import main
from storylog.config import Config, SkillSettings, read_config

# isort: split
# --8<-- [start:imports]
import logging
import logging.config
import tomllib
from typing import Annotated

from storylog import Dimension, Event, Granularity

# --8<-- [end:imports]

HERE = Path(__file__).parent
SETTINGS = HERE / "configuration"
EXAMPLE = HERE / "ci_example"


def command(*args: str) -> str:
    out = io.StringIO()
    assert main(list(args), stdout=out) == 0
    return out.getvalue()


def test_the_reference_file_holds_every_default(tmp_path: Path) -> None:
    reference = SETTINGS / "storylog.toml"
    # The reference file is what `storylog config --defaults` prints...
    assert command("config", "--defaults") == reference.read_text(encoding="utf-8")
    # ...and reading it gives exactly the defaults.
    assert read_config(reference) == Config(
        skills=SkillSettings(dest=SETTINGS.resolve() / ".agents" / "skills"),
        source=reference.resolve(),
    )


def test_storylog_config_shows_the_settings_in_effect(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(EXAMPLE)
    assert command("config") == (SETTINGS / "effective.toml").read_text(encoding="utf-8")


def test_logs_from_another_formatter(json_log_lines: list[str], tmp_path: Path) -> None:
    # The same records as structlog's JSONRenderer would write them.
    records = [json.loads(line) for line in json_log_lines]
    renamed = [{"event": r.pop("message"), "timestamp": r.pop("time"), **r} for r in records]
    log = tmp_path / "app.log"
    log.write_text("".join(json.dumps(r) + "\n" for r in renamed), encoding="utf-8")

    text = command("--config", str(SETTINGS / "structlog.toml"), "report", str(log))
    # Four records: three events and the payment SDK's own plain-string line.
    assert len(renamed) == 4
    assert text.splitlines()[0] == "3 events read, checked at detail granularity"
    assert "flow checkout: 1 cases" in text


@pytest.fixture
def json_log_lines() -> list[str]:
    """One checkout of the shop example, as JSON lines."""
    from logsetup import configure_logging
    from paymentsdk import Gateway
    from shop.checkout import checkout
    from shop.telemetry.context import RequestContext

    from storylog import bind_context

    stream = io.StringIO()
    configure_logging(stream)
    with bind_context(RequestContext(correlation_id="req-1")):
        checkout("c-1", ["book", "mug"], Gateway("adyen", limit_cents=10_000))
    return stream.getvalue().splitlines()


# --8<-- [start:taxonomy-defaults]
ImportId = Annotated[str, Dimension("import_id", object_type="import", high_cardinality=True)]
RowNumber = Annotated[int, Dimension("row_number")]
RowCount = Annotated[int, Dimension("row_count")]


class ImportEvent(Event, abstract=True, level=logging.DEBUG, granularity=Granularity.DETAIL):
    """The import job logs mostly details: they are its defaults."""

    import_id: ImportId


class RowParsed(ImportEvent, name="import.row_parsed"):
    row_number: RowNumber


class ImportFinished(
    ImportEvent, name="import.finished", level=logging.INFO, granularity=Granularity.MILESTONE
):
    row_count: RowCount


# --8<-- [end:taxonomy-defaults]


def test_events_take_their_defaults_from_an_abstract_base() -> None:
    assert (RowParsed.level, RowParsed.granularity) == (logging.DEBUG, Granularity.DETAIL)
    assert (ImportFinished.level, ImportFinished.granularity) == (
        logging.INFO,
        Granularity.MILESTONE,
    )
    assert RowParsed(import_id="i-1", row_number=3).import_id == "i-1"


# --8<-- [start:logging-file]
def configure_logging_from(path: Path) -> None:
    """Configure logging from a TOML file, such as logging.toml for this environment."""
    with path.open("rb") as file:
        logging.config.dictConfig(tomllib.load(file))


# --8<-- [end:logging-file]


def test_sampling_from_a_logging_file(capsys: pytest.CaptureFixture[str]) -> None:
    from test_recipe_sampling import run_sync

    configure_logging_from(SETTINGS / "logging.toml")
    ids = [f"sync-{n:03}" for n in range(200)]
    for sync_id in ids:
        run_sync(sync_id, pages=2)

    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    with_details = {r["sync_id"] for r in records if r["message"] == "sync.page_fetched"}
    finished = {r["sync_id"] for r in records if r["message"] == "sync.finished"}
    assert finished == set(ids)  # milestones are always kept
    # The file builds the same sampler as the code in the sampling recipe would.
    sampler = CaseSampler("sync_id", rates={"step": 0.5, "detail": 0.1})
    assert with_details == {i for i in ids if sampler.keeps(i, Granularity.DETAIL)}
    assert 0 < len(with_details) < 50
