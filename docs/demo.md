# The demo

The repository's `demo/` folder holds docflow, a small document-processing service that uses storylog the way a real project would. It is also storylog's end-to-end test: CI runs its checks and a real run with two processes on every push.

```mermaid
flowchart LR
  client([client]) -- "POST /documents" --> api[API]
  client -- "GET /documents/id" --> api
  api -- "job + baggage" --> queue[(queue in SQLite)]
  queue --> worker[worker]
  worker -- "retried with stamina" --> ocr[OCR service, fake and flaky]
```

The API checks a document, stores it and queues a job; the worker extracts its text with a fake OCR service that fails on demand. A document's first line, such as `#scenario: flaky=2 lost_ack`, decides what goes wrong for it: connection resets, late answers, an unreadable document, or a lost acknowledgement that makes the queue deliver the job twice. The traffic generator picks scenarios from a seeded mix, so every run meets the same failures.

## Run it

```text
cd demo
uv run docflow demo
```

The API and the worker run as two processes with the production logging configuration, each writing its own log. Once every document has an outcome, `storylog report` reads both logs:

```text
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
```

A `request` case starts in the API and ends in the worker. The API puts the bound context in the job's headers with `inject`, and the worker binds it again with `extract`, so the request's story continues in the other process. Given both files, the report merges them in time order; either file alone breaks the flows.

## The flows

```python
--8<-- "demo/src/docflow/telemetry/flows.py"
```

The catalog generated from docflow's taxonomy, with a diagram of each flow, is `demo/docs/events.md`.

## Production logging

```toml
--8<-- "demo/logging/prod.toml"
```

Three things in this file are easy to get wrong. The filters sit on the queue handler, in the thread that logs, where the contexts are bound. So does the JSON formatter, because the queue handler folds a traceback into the message before queueing: a formatter behind it would write a message that no longer reads back as an event (see the pitfalls of [Async code](cookbook/async.md)). And the sampling key is the document id, which both processes see, so the API and the worker keep the details of the same documents.

Because the details are sampled, the report checks at step granularity (`[tool.storylog.report]` in docflow's `pyproject.toml`) and skips the three retry rules, which mention a detail event. At detail granularity, an exhausted document whose details were not kept breaks `precedence(text_extraction.attempt_failed, text_extraction.exhausted)`: the rule is right, and the log is incomplete on purpose.

## What it leaves out

The demo uses the taxonomy, contexts, flows, the retry pattern, the ASGI middleware, propagation, the filters with sampling, the pytest plugin, `check`, `audit`, `catalog`, `report` and the three exports. `demo/README.md` maps each to the file that uses it.

A real service did not need the rest, which says something about how niche each piece is:

- `basic_config()`: docflow loads its logging from a file per environment, with a queue in production.
- `at_least`: no step in docflow has to happen a number of times.
- `capture_events()`: the pytest fixture covers every test.
- `current_context()` and `bound_contexts()`: only for carrying contexts by hand where Python does not.
- `CaseSampler` and `case_score`: `EventFilter` builds the sampler from its settings.
- `to_ocel`, `to_xes`, `to_rows` and `render_catalog`: the commands call them.
- `fields_of`, `dimension_of` and `use_aliases=False`: for tools built on storylog, and backends with other key conventions.
- `storylog skills` and the GitHub Action: developer tooling for a repository of its own.

Building the demo also changed storylog: `report` and `export` now merge several files, `check` follows an event built into a local name before it is logged, a closed pipe no longer ends a command with a traceback, and storylog ships the JSON and text formatters that docflow, like any project reading its logs back, would otherwise write itself. docflow logs JSON in production and text in development (`demo/logging/dev.toml`), and `storylog report` reads both.
