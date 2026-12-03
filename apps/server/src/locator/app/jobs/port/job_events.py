from typing import Protocol

from locator.domain.job.job import Job


class JobEvents(Protocol):
    def publish(self, job: Job) -> None:
        """Announce the job's latest state to anyone watching it."""
        ...
