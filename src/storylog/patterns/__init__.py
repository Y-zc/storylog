"""Reusable logging patterns: abstract events, standard dimensions and flow rules.

Each pattern answers "how do I log this well?" for a situation that comes up in
most codebases:

- ``storylog.patterns.retry``: an operation that may take several attempts.
- ``storylog.patterns.timeout``: an operation with a deadline.
- ``storylog.patterns.fallback``: another source answers for a failed one.
- ``storylog.patterns.duplicate``: a message that may arrive more than once.
- ``storylog.patterns.queue``: work that moves through a queue.
- ``storylog.patterns.batch``: one job that processes many items.
- ``storylog.patterns.timed_step``: a step that takes long enough to matter.
- ``storylog.patterns.rejection``: a request that fails by the client's fault or ours.
"""
