# Fallbacks

A fallback answers when the primary source cannot: a cached exchange rate when the rates API is down, a flat shipping rate when the carrier times out. The service stays up, and the logs should still say which answers were degraded and why.

The pattern ships with storylog, in `storylog.patterns.fallback`. This recipe converts currencies with a cached rate as the fallback. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_fallbacks.py:imports"
```

## Events and rules

```python
--8<-- "tests/usage/test_recipe_fallbacks.py:events"
```

- **`FallbackUsed` is a WARNING step.** It records why the primary failed (`error_type`, shared with the retry pattern) and which `fallback` was used. Fallbacks have short fixed names: `cache`, `flat_rate`, `default`.
- **The outcome says where the answer came from.** `RateFound.answered_by` is `primary` (the `PRIMARY` constant) or the fallback's name, which makes "how many answers came from the cache today" a count over one event, without pairing events.
- **Giving up is its own event:** `Unavailable`, at ERROR.
- **`fallback_rules`** says a conversion ends one way, tries at most `max_fallbacks` fallbacks (one by default), and only gives up after trying one.

## Code

```python
--8<-- "tests/usage/test_recipe_fallbacks.py:code"
```

## Tests

```python
--8<-- "tests/usage/test_recipe_fallbacks.py:tests"
```

## Pitfalls

- **A silent fallback.** If the outcome looks the same either way, a dead primary goes unnoticed for weeks. Log the fallback and mark the outcome.
- **An ERROR for a handled failure.** The user got an answer; nothing needs fixing right now. WARNING says "look if it keeps happening".
- **Chains of fallbacks in one event.** If there are several fallbacks, log `FallbackUsed` once per fallback tried, and pass `max_fallbacks` to match.
