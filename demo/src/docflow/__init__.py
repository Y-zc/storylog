"""docflow: documents in, text out. A demo of storylog in a real-shaped service.

An HTTP API accepts documents and queues them; a worker, in another process, extracts
their text through a flaky third-party service, with retries. Both tell their side of
each document's story in typed events, and storylog checks, samples, reports and
exports it.
"""
