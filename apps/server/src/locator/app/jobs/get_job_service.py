"""Reads a job by its id."""

from __future__ import annotations

from locator.app.jobs.errors import JobNotFoundError
from locator.app.jobs.port.job_store import JobStore
from locator.domain.job.job import Job


class GetJobService:
    def __init__(self, jobs: JobStore) -> None:
        self._jobs = jobs

    def execute(self, job_id: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise JobNotFoundError(f"no job {job_id}")
        return job
