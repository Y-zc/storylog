# docflow

A small document-processing service that uses storylog the way a real project would: an HTTP API, a queue, a worker, and a third-party service that fails now and then. It is also storylog's end-to-end test. In the storylog repository, `just demo::check` runs its checks and a real run with two processes, and CI does the same on every push.

```text
client ── POST /documents ──▶ API ── job + baggage ──▶ queue ──▶ worker ──▶ OCR service
       ── GET /documents/id ─▶ API                    (SQLite)     │        (fake, flaky)
                                                                   └─ retries with stamina
```

- The **API** (FastAPI) accepts a document, checks it, stores it and queues a job. A client polls the document's status.
- The **queue** is a table in SQLite with a visibility timeout, so a job whose acknowledgement gets lost is delivered again.
- The **worker** takes jobs off the queue and asks the OCR service for the text, retrying with [stamina](https://stamina.hynek.me) when the connection drops or the answer is late.
- The **OCR service** is a fake that misbehaves on demand. A document whose first line is `#scenario: flaky=2 lost_ack` makes it reset the connection twice, then makes the queue deliver the job once more after it is done. The traffic generator picks a scenario per document from a seeded mix, so every run meets the same failures in the same places.

## Run it

```text
cd demo
uv run docflow demo        # or: just run
```

This starts the API and the worker as two processes, each with the production logging configuration and its own log file, sends 60 documents, waits for every outcome, then runs `storylog report` on both logs and exports them:

```text
60 documents sent: 55 accepted (47 processed, 8 failed), 5 rejected

logs in runs/20261220-212242

312 events read, checked at step granularity

flow document: 55 cases, 55 conforming (100%)
  3 rules skipped below this granularity
  variants:
      44  document.queued > document.processing_started > text_extraction.succeeded > document.processed
       6  document.queued > document.processing_started > document.failed
       3  document.queued > document.processing_started > text_extraction.succeeded > document.processed > document.duplicate_skipped
       2  document.queued > document.processing_started > text_extraction.exhausted

flow request: 60 cases, 60 conforming (100%)
  variants:
      47  document.received > document.queued > document.processing_started > document.processed
       6  document.received > document.queued > document.processing_started > document.failed
       5  document.received > document.rejected
       2  document.received > document.queued > document.processing_started > text_extraction.exhausted

exports in runs/20261220-212242: docflow.jsonocel (OCEL 2.0), documents.xes (XES), events.csv (one row per event)
```

What to notice:

- **One story across two processes.** A `request` case starts in the API (`document.received`) and ends in the worker (`document.processed`). The worker continues the request's story because the API puts the bound context in the job's headers as W3C baggage and the worker binds it again. Neither log alone conforms: on `worker.log` alone, every document case starts in the wrong place, and on `api.log` alone, only the rejected requests end.
- **Sampled details.** In production, a quarter of the documents keep their `detail` events (status checks and failed attempts), chosen by document id, so the API and the worker keep the same documents. Steps and milestones are always kept. The report checks at step granularity (set in `pyproject.toml`) and skips the three retry rules, which mention `text_extraction.attempt_failed`, a detail. At `--granularity detail`, the exhausted documents whose details were not sampled break `precedence(attempt_failed, exhausted)`: the rule is right, the log is incomplete on purpose.
- **Other loggers' lines.** uvicorn writes its own lines to the same file. They are JSON but not events, and the report skips them without counting them as mismatches.

Open `runs/<time>/docflow.jsonocel` in an OCEL 2.0 tool to see documents, requests and tenants as objects, `documents.xes` in a process mining tool such as ProM or PM4Py, or `events.csv` in a spreadsheet or pandas.

To run the pieces by hand, in three terminals: `uv run docflow api`, `uv run docflow worker`, then `uv run docflow traffic --count 10`. They share `docflow.sqlite3` in the current folder and log every event, unsampled, as readable text on standard error (`logging/dev.toml`). `storylog report` reads text too: redirect each process's standard error to a file (`uv run docflow api 2> api.log`) and report on both files.

## Check it

```text
just check                    # ruff, mypy, pyright, storylog check and catalog, pytest
just test -m "not end_to_end" # the tests without starting processes
```

| Test | What it shows |
| --- | --- |
| `tests/test_api.py` | the API's events, the request context from headers and `traceparent`, the context in the job's headers, rejections, status checks as details |
| `tests/test_worker.py` | one test per scenario, each checking the document's trace and both flows; the retry hook; a job that carries no context |
| `tests/test_taxonomy.py` | `storylog check`, `storylog audit` and `storylog catalog --check`, as tests |
| `tests/test_end_to_end.py` | a real run: two processes, production logging, then the report, the parser and the exports on the logs |

## Layout

```text
src/docflow/
  telemetry/        the taxonomy: dimensions, events, contexts, flows
  domain/rules.py   what makes a document acceptable
  infrastructure/   SQLite store and queue, the fake OCR service, fault injection
  services/         submission (API side) and processing (worker side): where events are logged
  api.py            FastAPI app, with storylog's ASGI middleware
  worker.py         the worker loop
  traffic.py        a seeded mix of documents, some made to fail
  demo.py, cli.py   the `docflow` command
  logging_setup.py  dictConfig from TOML, and the queue listeners
logging/            dev.toml and prod.toml
docs/events.md      the event catalog, generated by `storylog catalog`
```

## What it uses, feature by feature

| storylog feature | Where |
| --- | --- |
| Dimensions: objects (`request`, `document`, `tenant`), high cardinality, an alias (`trace.id`), descriptions | `telemetry/dimensions.py` |
| Events: declared levels, the three granularities, an abstract base (`ProcessingEvent`) | `telemetry/events.py` |
| Contexts, with an optional field; `bind_context` | `telemetry/context.py`, `services/processing.py` |
| Flows: `init`, `end`, `succession`, `response`, `precedence`, `exactly_one`, `not_coexistence` | `telemetry/flows.py` |
| The retry pattern: `AttemptFailed`, `RetriesExhausted`, `StaminaRetryHook`, `retry_rules`, `error_type_of` | `telemetry/events.py`, `services/processing.py` |
| `get_logger`, with every event built in the logger call | `services/`, `api.py` |
| `ContextMiddleware` and `IncomingRequest` | `api.py` |
| Propagation: `inject` into job headers, `extract` from them and from HTTP headers, `traceparent` | `services/submission.py`, `services/processing.py`, `api.py` |
| `EventFilter` and `ContextFilter` from a TOML `dictConfig`; sampling by `document_id`; a `QueueHandler` | `logging/prod.toml`, `logging_setup.py` |
| `JsonFormatter` in production, `TextFormatter` in development, both leaving out uvicorn's `color_message` | `logging/prod.toml`, `logging/dev.toml` |
| The pytest plugin: `events`, `.names()`, `.of()`, `.trace()`, `.assert_conforms()` | `tests/test_api.py`, `tests/test_worker.py` |
| `storylog check` (strict), with an `unlogged` entry; `storylog audit` | `pyproject.toml`, `tests/test_taxonomy.py`, `justfile` |
| `storylog catalog`, committed and checked | `docs/events.md`, `tests/test_taxonomy.py` |
| Settings in `[tool.storylog]` | `pyproject.toml` |
| `storylog report` on several files, at step granularity, strict | `cli.py`, `tests/test_end_to_end.py` |
| `storylog export` to OCEL 2.0, XES and CSV | `cli.py`, `tests/test_end_to_end.py` |
| `EventParser.read()`, `LoggedEvent`, `Mismatch`; checking a flow on parsed logs | `tests/test_end_to_end.py` |

## What it leaves out, and why

A real service did not need these. Most are building blocks the features above use for you, or belong to the developer's tooling rather than to the service.

- **`basic_config()`**: docflow loads its logging from a file per environment, with a queue in production. `basic_config` is for the many applications that need one handler.
- **`at_least`**: no step in docflow has to happen a number of times. The retry rules use `at_most`.
- **`capture_events()`**: the context manager behind the pytest fixture, for other test runners and scripts.
- **`current_context()` and `bound_contexts()`**: for carrying contexts by hand where Python does not, such as a thread pool you manage. Here the thread pool that runs the sync endpoints gets a copy of the context, and the worker binds from the job's headers.
- **`CaseSampler` and `case_score`**: `EventFilter` builds the sampler from `sample_by` and `rates`. Use them directly to make another tool sample the same cases.
- **`to_ocel`, `to_xes`, `to_rows`, `render_catalog`, `format_mismatches`**: the Python side of the commands docflow runs.
- **`fields_of`, `dimension_of`, `TaxonomyError`**: for tools built on storylog.
- **`use_aliases=False`**: for a backend that wants `trace_id` rather than `trace.id` in the records.
- **`storylog skills`** and the skills hook: for coding agents working in the repository, nothing to show at run time. A standalone docflow would commit `.agents/skills/`.
- **The GitHub Action and `--format github`**: docflow's checks run in storylog's own CI through just recipes. Standalone, `storylog check --format github` would annotate pull requests.
- **`storylog config`**: a diagnostic. Try `uv run storylog config` here.

The pre-commit hooks are used, from the storylog repository's own hook configuration (`demo-taxonomy`, and `demo` before a push). A standalone docflow would use the shipped hooks:

```yaml
repos:
  - repo: https://github.com/OWNER/storylog
    rev: v0.1.0
    hooks:
      - id: storylog-check
        entry: uv run storylog check
      - id: storylog-catalog
        entry: uv run storylog catalog --check --fix
```

## What building it changed in storylog

The demo is a test of the library's design as much as of its code. Building it led to these changes:

- `storylog report` and `storylog export` take several files and merge them in time order. One log per process is the norm, and each alone tells half a story.
- `storylog check` follows an event built into a local name, as in `event = OrderPlaced(...)` then `logger.info(event)`. It used to ask for the event to be built in the call (EL203).
- `storylog report ... | head` no longer ends with a `BrokenPipeError`.
- storylog ships two formatters, `JsonFormatter` and `TextFormatter`, and `basic_config()` to set one up. docflow had a formatter of its own, as would every project that reads its logs back with `storylog report`. The report reads both formats.

And one question is open:

- A `QueueHandler` is easy to get wrong. The filters have to sit on it, in the thread that logs, where the contexts are bound. So does the formatter: the queue handler folds a traceback into the message before queueing, so a JSON formatter behind it writes a message that no longer reads back as an event. `logging/prod.toml` gets both right, and the async recipe in storylog's docs tests both pitfalls.

## Moving it out

The demo depends on the storylog next to it (`[tool.uv.sources]` in `pyproject.toml`). To make it a repository of its own, replace that with a version requirement and split the folder out with its history: `git subtree split --prefix=demo -b docflow`.
