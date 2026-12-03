from datetime import datetime
from typing import Protocol

from locator.domain.job.job import Job


class JobStore(Protocol):
    def save(self, job: Job) -> None: ...

    def get(self, job_id: str) -> Job | None: ...

    def recent(self, limit: int = 20) -> list[Job]: ...

    def fail_interrupted(self, now: datetime) -> int:
        """Mark jobs left running by a previous process as failed; returns how many."""
        ...
