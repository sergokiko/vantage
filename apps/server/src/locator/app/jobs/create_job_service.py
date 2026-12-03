"""Creates a job, for uploaded media or a link, and queues it."""

from __future__ import annotations

from collections.abc import Sequence

from locator.app.jobs.errors import UnsupportedMediaError
from locator.app.jobs.port.job_events import JobEvents
from locator.app.jobs.port.job_runner import JobRunner
from locator.app.jobs.port.job_store import JobStore
from locator.app.jobs.port.media_store import StoredMedia
from locator.core.clock import Clock
from locator.core.ids import new_id
from locator.domain.job.job import Job, JobOptions, MediaRef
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
