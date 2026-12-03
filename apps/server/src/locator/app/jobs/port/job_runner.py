from typing import Protocol


class JobRunner(Protocol):
    def submit(self, job_id: str) -> None: ...

    def cancel(self, job_id: str) -> bool:
        """Signal a running job to stop; False if it is not running here."""
        ...
