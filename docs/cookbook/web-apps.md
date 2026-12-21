# Web apps

A web request is the most common case in a service: everything logged while it is handled belongs to one story. Bind a request context once, in middleware, and every event carries it: in the endpoint, in the code it calls, in background tasks after the response. When the request calls another of your services, the context goes along in the headers, and the story continues there.

This recipe uses FastAPI, but `ContextMiddleware` is plain ASGI and works with any ASGI framework, such as Starlette or Litestar. storylog itself depends on none of them.

The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_web_apps.py:imports"
```

## Events and rules

An orders service accepts an order and asks an inventory service to reserve stock. The flow is about one request, so its case is the correlation id, and its events come from both services.

```python
--8<-- "tests/usage/test_recipe_web_apps.py:events"
```

## The request context

`ContextMiddleware` calls a function of yours for every request and binds what it returns. This one continues the caller's story when another of your services called, and otherwise starts one: from an `X-Correlation-Id` header if the client sent one, else a new id, with the trace id from the W3C `traceparent` header.

```python
--8<-- "tests/usage/test_recipe_web_apps.py:context"
```

`extract()` returns None for a request without storylog's baggage, such as one from a browser, so the same function serves both.

## The apps

```python
--8<-- "tests/usage/test_recipe_web_apps.py:apps"
```

Three things carry the context without any code of yours:

- **Async and sync endpoints.** An async endpoint runs in the middleware's task. A sync one, like `reserve`, runs in a worker thread that FastAPI starts with a copy of the context.
- **Background tasks.** They run after the response is sent, still inside the middleware, so `order.confirmation_sent` belongs to the same request.
- **Calls to your other services.** `inject()` writes the bound context into the W3C `baggage` header, and the other service's middleware reads it back with `extract()`.

## Tests

```python
--8<-- "tests/usage/test_recipe_web_apps.py:tests"
```

In the test, the inventory service runs in a fresh context (`separate_process`, a helper in `test_recipe_web_apps.py`), as it would in its own process, so the only way the correlation id can reach `stock.reserved` is through the headers. The first test then checks the request's flow across both services.

## Pitfalls

- **Binding in the endpoint instead of middleware.** Events logged before the endpoint runs, in dependencies or other middleware, then miss the context. Bind it in the outermost middleware you can.
- **Baggage to third parties.** `inject()` adds the bound values to whatever headers you pass it. Use it for calls to your own services; an external API has no use for your order ids.
- **A correlation id from the client.** Accepting `X-Correlation-Id` lets a client tie its own logs to yours, but it is input like any other. Keep the field a plain string, and do not use it for anything but correlation.
- **Logging the request itself.** An access log line per request is the web server's job. Log the events that tell what the request did, not that it arrived.
