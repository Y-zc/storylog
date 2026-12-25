from __future__ import annotations

import logging
from typing import Annotated

from storylog import Dimension, Event, Granularity
from storylog.flows import Flow
from storylog.patterns.timed_step import (
    StepCompleted,
    StepFailed,
    StepStarted,
    stopwatch,
    timed_step_rules,
)

JobId = Annotated[str, Dimension("job_id", object_type="job")]


class JobStarted(StepStarted, name="test.job.started"):
    job_id: JobId


class JobCompleted(StepCompleted, name="test.job.completed"):
    job_id: JobId


class JobFailed(StepFailed, name="test.job.failed"):
    job_id: JobId


FLOW = Flow(
    "job", case=JobId, rules=timed_step_rules(JobStarted, completed=JobCompleted, failed=JobFailed)
)

STARTED = JobStarted(job_id="j")
COMPLETED = JobCompleted(job_id="j", duration_ms=10)
FAILED = JobFailed(job_id="j", duration_ms=10, error_type="OSError")


def check(*events: Event) -> list[str]:
    class Seen:
        def __init__(self, event: Event) -> None:
            self.event = event
            self.context: dict[str, object] = {}

    return [v.rule for v in FLOW.check([Seen(e) for e in events]).violations]


def test_levels_and_granularity_follow_the_pattern() -> None:
    assert (JobStarted.level, JobStarted.granularity) == (logging.INFO, Granularity.STEP)
    assert (JobCompleted.level, JobCompleted.granularity) == (logging.INFO, Granularity.MILESTONE)
    assert (JobFailed.level, JobFailed.granularity) == (logging.ERROR, Granularity.MILESTONE)


def test_the_rules_accept_a_finished_step() -> None:
    assert check(STARTED, COMPLETED) == []
    assert check(STARTED, FAILED) == []


def test_the_rules_catch_a_step_without_one_outcome() -> None:
    one = "exactly_one(test.job.completed | test.job.failed)"
    assert check(STARTED) == [one]
    assert check(STARTED, COMPLETED, FAILED) == [one]
    assert check(COMPLETED) == ["init(test.job.started)"]


def test_the_stopwatch_measures_from_the_start_of_the_block() -> None:
    readings = iter([10.0, 10.25, 11.5])
    with stopwatch(lambda: next(readings)) as elapsed_ms:
        assert elapsed_ms() == 250
        assert elapsed_ms() == 1500
