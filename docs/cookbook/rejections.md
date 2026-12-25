# Rejections and failures

A request can end three ways: it worked, the client got something wrong (4xx), or we did (5xx). Only the last should wake anyone up. Since a level belongs to an event, that is three events.

The pattern ships with storylog, in `storylog.patterns.rejection`. This recipe applies it to HTTP requests. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_rejections.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_rejections.py:events"
```

- **`Rejected`** is INFO and **`Failed`** is ERROR, both milestones with `error_type`. The success event is the application's own.
- **`outcome_rules`** says a request ends exactly one way.
- **`HttpRoute` and `StatusCode`** ship with the pattern. `is_client_error(status)` tells a 4xx from the rest, for code that only has the status.

The dimensions use OpenTelemetry's attribute names as aliases (`http.route`, `http.response.status_code`, `error.type`), so the logs line up with traces and metrics from OpenTelemetry instrumentation. `http_route` is the route template, not the path, to keep it low-cardinality.

## Code

```python
--8<-- "tests/usage/test_recipe_rejections.py:code"
```

Most frameworks let you do this once, in an exception handler or middleware.

## Tests

```python
--8<-- "tests/usage/test_recipe_rejections.py:tests"
```

## Pitfalls

- **Choosing the level from the status code at the call site.** `logger.log(level_for(status), RequestFinished(...))` makes one event mean three things, and the checks reject it (EL205). Split the event.
- **Logging a 404 as an error.** Clients ask for things that do not exist all the time. Alerting on it trains people to ignore alerts.
- **The raw path as a dimension.** `/orders/o-123` makes every line unique. Log the route template and put the id in its own dimension if you need it.
