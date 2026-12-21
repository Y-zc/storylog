# Cookbook

Some situations come up in almost every codebase, and each has a way of being logged that makes the story clear and the logs queryable. Each recipe here gives the events, their levels and granularity, the dimensions, the flow rules, the code, and the tests that prove it.

| Recipe | The question it answers |
| --- | --- |
| [Retries](retries.md) | How many attempts did it take, why did they fail, and did it work in the end? |
| [Timeouts](timeouts.md) | Did the operation finish within its deadline, and how long did it take? |
| [Fallbacks](fallbacks.md) | Which answers came from a fallback, and why was it needed? |
| [Duplicates](duplicates.md) | Was anything processed twice? |
| [Queue hand-offs](queues.md) | What happened to a request after it left the process? |
| [Web apps](web-apps.md) | How does one request keep its story across middleware, background tasks and services? |
| [Async code](async.md) | How do contexts follow tasks and threads, and how do you log without blocking? |
| [Batches](batches.md) | How did the batch go, and what happened to each item? |
| [Timed steps](timed-steps.md) | How long did a step take, and did it finish? |
| [Rejections and failures](rejections.md) | Whose fault was a failed request, ours or the client's? |
| [Sampling](sampling.md) | How do you log less without losing whole stories? |
| [Testing](testing.md) | How do you test the story, and check the logging statically? |
| [Process mining](process-mining.md) | How do logs become an event log for process mining tools? |

Every recipe is a test module in `tests/usage`, named after it (`test_recipe_retries.py`, and so on). The tests use the `events` fixture from storylog's pytest plugin, and some use `json_log`, a fixture of the usage suite that configures logging as in the [tutorial](../tutorial.md) and returns what was written.
