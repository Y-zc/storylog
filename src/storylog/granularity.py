"""Granularity: how much detail an event carries, independent of its level."""

from enum import IntEnum

__all__ = ["Granularity"]


class Granularity(IntEnum):
    """The tier of detail an event belongs to. Higher values are finer.

    A level answers "how bad is this". Granularity answers "how much of the story
    is this": a retry attempt can be a warning and still a detail, an order being
    placed can be routine and still a milestone.
    """

    MILESTONE = 1
    """The outline of the story: how a case starts, its outcomes, its state changes."""

    STEP = 2
    """The ordinary steps between milestones."""

    DETAIL = 3
    """Attempts, internals and anything a sampled case can do without."""
