"""Use cases around a job's lifecycle: create, read, answer a question, cancel."""

from __future__ import annotations

from collections.abc import Sequence

from locator.app.jobs.errors import JobNotFoundError, UnsupportedMediaError
from locator.app.jobs.port.job_events import JobEvents
from locator.app.jobs.port.job_runner import JobRunner
from locator.app.jobs.port.job_store import JobStore
from locator.app.jobs.port.media_store import StoredMedia
from locator.core.runtime import Clock, new_id
from locator.domain.job.input_request import InputAnswer
from locator.domain.job.job import Job, JobOptions, JobStatus, MediaRef
from locator.domain.media.capture import is_telemetry_sidecar, media_kind_for


class CreateJobService:
    def __init__(self, jobs: JobStore, runner: JobRunner, events: JobEvents, clock: Clock) -> None:
        self._jobs = jobs
        self._runner = runner
        self._events = events
        self._clock = clock

    def execute(self, media: StoredMedia | None, sidecars: Sequence[StoredMedia], options: JobOptions) -> Job:
        ref = None
        if media is not None:
            kind = media_kind_for(media.filename, media.content_type)
            if kind is None:
                raise UnsupportedMediaError(f"{media.filename} is not a photo or a video")
            bad = [s.filename for s in sidecars if not is_telemetry_sidecar(s.filename)]
            if bad:
                raise UnsupportedMediaError(f"unsupported sidecar file(s): {', '.join(bad)}")
            ref = MediaRef(media.media_id, kind, media.filename, tuple(s.media_id for s in sidecars))
        job = Job.create(new_id("job"), ref, options, self._clock.now())
        self._jobs.save(job)
        self._events.publish(job)
        self._runner.submit(job.id)
        return job


class GetJobService:
    def __init__(self, jobs: JobStore) -> None:
        self._jobs = jobs

    def execute(self, job_id: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise JobNotFoundError(f"no job {job_id}")
        return job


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
