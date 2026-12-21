"""Typed log events, flows and process-mining-ready logs on top of stdlib logging.

The runtime API is this module: declare dimensions, events and contexts, set up
logging with ``basic_config`` (or the filters and formatters on your own handlers),
and log events with ``get_logger``. Tooling lives in submodules:

- ``storylog.flows``: declared rules about the order of events within a case.
- ``storylog.patterns``: reusable patterns such as retries.
- ``storylog.checks``: static checks to run from one test.
- ``storylog.testing``: capture events in tests (the pytest ``events`` fixture uses it).
- ``storylog.asgi``: bind contexts per request in ASGI apps such as FastAPI.
- ``storylog.propagation``: carry contexts to other services and queue consumers.
- ``storylog.parse``: parse structured logs back into events (needs pydantic).
- ``storylog.export``: write OCEL 2.0, XES or flat rows for process mining tools.
- ``storylog.catalog``: a markdown catalog of the taxonomy, with flow diagrams.
- ``storylog`` (the command): checks, reports, exports, the catalog and the agent skills.
"""

from storylog.context import LogContext, bind_context, current_context
from storylog.dimension import Dimension, dimension_of
from storylog.event import Event
from storylog.filters import ContextFilter, EventFilter
from storylog.formatters import JsonFormatter, TextFormatter, basic_config
from storylog.granularity import Granularity
from storylog.logger import EventLogger, get_logger
from storylog.registry import EventRegistry, TaxonomyError
from storylog.sampling import CaseSampler
from storylog.structured import fields_of

__all__ = [
    "CaseSampler",
    "ContextFilter",
    "Dimension",
    "Event",
    "EventFilter",
    "EventLogger",
    "EventRegistry",
    "Granularity",
    "JsonFormatter",
    "LogContext",
    "TaxonomyError",
    "TextFormatter",
    "basic_config",
    "bind_context",
    "current_context",
    "dimension_of",
    "fields_of",
    "get_logger",
]
