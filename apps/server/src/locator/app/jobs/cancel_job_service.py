"""Cancels a job, whether it is queued, waiting for an answer or running."""

from __future__ import annotations

from locator.app.jobs.get_job_service import GetJobService
from locator.app.jobs.port.job_events import JobEvents
from locator.app.jobs.port.job_runner import JobRunner
from locator.app.jobs.port.job_store import JobStore
from locator.core.clock import Clock
from locator.domain.job.job import Job, JobStatus


class CancelJobService:
    """Queued or waiting jobs are cancelled at once; a running job is asked to stop
    and marks itself cancelled at its next checkpoint (so its state is never overwritten)."""

    def __init__(self, jobs: JobStore, runner: JobRunner, events: JobEvents, clock: Clock) -> None:
        self._jobs = jobs
        self._runner = runner
        self._events = events
        self._clock = clock

    def execute(self, job_id: str) -> Job:
        job = GetJobService(self._jobs).execute(job_id)
        if job.status is JobStatus.RUNNING and self._runner.cancel(job_id):
            return job
        job.cancel(self._clock.now())
        self._jobs.save(job)
        self._events.publish(job)
        return job
