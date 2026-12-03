"""Answers the question a job asked, and queues the job again."""

from __future__ import annotations

from locator.app.jobs.get_job_service import GetJobService
from locator.app.jobs.port.job_events import JobEvents
from locator.app.jobs.port.job_runner import JobRunner
from locator.app.jobs.port.job_store import JobStore
from locator.core.clock import Clock
from locator.domain.job.input_request import InputAnswer
from locator.domain.job.job import Job


class SubmitInputService:
    def __init__(self, jobs: JobStore, runner: JobRunner, events: JobEvents, clock: Clock) -> None:
        self._jobs = jobs
        self._runner = runner
        self._events = events
        self._clock = clock

    def execute(self, job_id: str, answer: InputAnswer) -> Job:
        job = GetJobService(self._jobs).execute(job_id)
        job.answer(answer, self._clock.now())
        self._jobs.save(job)
        self._events.publish(job)
        self._runner.submit(job.id)
        return job
