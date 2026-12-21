# storylog

**Logs that tell a story.**

storylog turns log lines into typed events. Each event is a small class with a fixed name, a level, a granularity and fields drawn from a shared set of dimensions. You log it with the standard library `logging` module; two filters turn it into a structured record. Because the events are declared in one place, they can be tested, checked statically, read back from log files and exported for process mining.

The idea behind it is that logs tell a story. Read in order for one request, one order or one job, they should read like the pseudocode of what happened. storylog makes that story explicit, so it can be checked and analysed.

## Where to start

- [Quick start](quickstart.md): an event, a logger call and one line of setup. All you need to begin.
- [Tutorial](tutorial.md): a password reset, told by its logs. Dimensions, events, logging setup, contexts, tests, flows, and reading the log back.
- [Designing events](design.md): how to name events, choose levels and granularity, and pick dimensions.
- [Cookbook](cookbook/index.md): how to log retries, timeouts, fallbacks, duplicates, queue hand-offs, web apps, async code, batches, timed steps and rejections; plus sampling, testing and process mining.
- [The demo](demo.md): a document-processing service with an API, a queue and a worker, logged with storylog from end to end.
- [Event catalog](catalog.md): the taxonomy as a generated page, with a diagram per flow.
- [Check codes](check-codes.md): what the static checks report.
- [Pre-commit and CI](ci.md): the git hooks and the GitHub Action that run the checks.
- [Coding agents](agents.md): skills that teach a coding agent to use storylog in your code.

## Every example runs

Every code block in these docs is a section of a test in `tests/usage`, included when the site is built. The test suite runs every example, so an example that stops working fails a test.

A section is marked in the test file:

```python
# --8<-- [start:events]
class OrderPlaced(Event, name="order.placed"): ...
# --8<-- [end:events]
```

and a page includes it inside a code fence with `--8<-- "tests/usage/test_tutorial.py:events"`, the syntax of [pymdownx.snippets](https://facelessuser.github.io/pymdown-extensions/extensions/snippets/). `tests/test_docs.py` fails when an include does not resolve, when a section is not used by any page, or when the agent skills' copies of these pages are out of date; `python scripts/snippets.py sync` regenerates them.
