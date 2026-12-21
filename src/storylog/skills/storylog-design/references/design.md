<!-- Generated from docs/design.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Designing events

A taxonomy is a set of decisions about what the logs should say. These are the rules of thumb behind the tutorial and the cookbook. Most of them come from OpenTelemetry's semantic conventions, from process mining, and from experience with logs that nobody could query.

## Names

- **Dotted, lowercase, namespace first:** `payment.authorization.exhausted`, `import.row.rejected`. The default pattern is `[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+`, and the checks enforce it (EL101).
- **Past tense, one fact:** `order.placed`, not `place_order` or `placing order`. An event reports something that happened.
- **One outcome per name.** Success, a business refusal and a technical failure are three events, not one event with a `status` field. Each gets its own level, and each can be counted by its name alone.
- **Never data in the name.** The name is the log message and stays constant; the data goes in fields.
- **Stable once logs depend on it.** A renamed event is a new event. Keep the old class until no stored logs use it.

## Levels

The level says how much one occurrence matters to whoever watches the system. It belongs to the event, declared once; the checks reject a call site that logs it at another level (EL205).

| Level | Use it for | Examples |
| --- | --- | --- |
| DEBUG | What only a developer debugging this code needs | a cache lookup, a parsed header |
| INFO | The normal story, including expected failures that recover | an order placed, a retried attempt, a 404 |
| WARNING | Degraded but handled; worth a look when it happens often | a fallback used, a link used too late, a rejected row |
| ERROR | Something failed that someone should look at | retries exhausted, a 500, a failed export |
| CRITICAL | The process cannot go on | lost the database at startup |

If the right level depends on the data (a 4xx versus a 5xx), that is two events.

## Granularity

Granularity says how zoomed in an event is on the story. It is independent of the level, and it is what sampling keeps or drops per case.

- **Milestone:** the outline: where a case starts and how it ends. A case should read sensibly from its milestones alone. Outcome events are milestones, whatever their level.
- **Step:** each unit of work you would name in a design review. The default.
- **Detail:** what happens inside a step: attempts, pages, cache reads.

## Dimensions

- **Declare each one once,** in one module, and reuse it. Two names for the same thing (`user`, `user_id`, `uid`) are the most common reason logs cannot be joined.
- **snake_case names that say what the value is,** not where it came from: `order_id`, `item_count`, `duration_ms`. Put the unit in the name.
- **Low cardinality unless it is an id.** Fields such as `error_type`, `channel`, `http_route` take a few dozen values at most. Ids are fine, but mark them `high_cardinality=True` so nobody makes them metric labels.
- **Mark the things a story is about** with `object_type`: requests, orders, users, jobs. They become the cases of flows and the objects of OCEL exports.
- **Use an alias for a standard name:** `alias="error.type"`, `alias="http.route"`. The field stays a Python identifier; the log uses the OpenTelemetry attribute name.
- **No free text, no secrets, no personal data.** Exception messages, emails, tokens and request bodies do not go in dimensions. Use a class of error (`error_type_of(error)`) or a fixed code (`reject_reason="invalid_email"`), and log ids instead of people.

## Contexts

Values that hold for a whole unit of work (a request, a job, a tenant) are a `LogContext`, bound where the work starts. Events then carry only what is specific to them. A context is also how an event finds its case when the case id is not one of its fields, as with events logged by a retry hook.

## Flows

- **Pick the case first.** A flow checks one kind of story: one request, one order, one retried operation. If two operations could share a case id, the case is too coarse.
- **Start with outcomes.** `exactly_one(...)` over the outcome events catches most bugs: a case that ends twice, or never.
- **Add ordering where it matters:** `init` for how a case starts, `precedence` for "never B without an A before it", `response` for "every A is answered", `succession` for both.
- **Remember that a flow sees only its own events.** The trace of a case is the subsequence of events that its rules mention.
- **Keep detail rules apart in your head.** Rules that mention detail events only hold on logs that kept the details; check sampled logs at `Granularity.STEP`.

## Changing the taxonomy

Add rather than change. A new event, a new optional field and a new flow are safe. Renaming an event or a field, changing a field's type or meaning, and making an optional field required break the queries, dashboards and alerts that read those logs, so give the changed event a new name and retire the old one.

Logs are mostly read while they are recent, so storylog keeps no versions of a taxonomy. Lines written before a change are still read: `storylog report` and `storylog export` count the ones that no longer fit and carry on. To see every change in review, commit the event catalog: the pull request then shows the taxonomy's diff as a readable page.
