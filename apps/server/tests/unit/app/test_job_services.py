from pathlib import Path

import pytest

from locator.app.jobs.cancel_job_service import CancelJobService
from locator.app.jobs.create_job_service import CreateJobService
from locator.app.jobs.errors import JobNotFoundError, UnsupportedMediaError
from locator.app.jobs.get_job_service import GetJobService
from locator.app.jobs.submit_input_service import SubmitInputService
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import ChooseRegionRequest, RegionAnswer
from locator.domain.job.job import JobOptions, JobStatus, Stage
from locator.domain.localization.region import Region, RegionSource
from locator.domain.media.capture import MediaKind
from tests.fakes import FakeClock, FakeEvents, FakeJobStore, FakeMediaStore, FakeRunner

PIN = Region(Geodetic(48.2, 16.37), 400, "pin", RegionSource.USER_PIN)


def setup(tmp_path: Path):  # type: ignore[no-untyped-def]
    store, runner, events, clock = FakeJobStore(), FakeRunner(), FakeEvents(), FakeClock()
    media = FakeMediaStore(tmp_path)
    return store, runner, events, clock, media, CreateJobService(store, runner, events, clock)


def test_create_detects_the_media_kind_and_queues_the_job(tmp_path: Path) -> None:
    store, runner, events, _, media, create = setup(tmp_path)
    video = media.add("med_0000000000000001", "DJI_0002.MP4", "video/mp4")
    srt = media.add("med_0000000000000002", "DJI_0002.SRT", "application/x-subrip")
    job = create.execute(video, [srt], JobOptions())
    assert job.media is not None
    assert job.media.kind is MediaKind.VIDEO
    assert job.media.sidecar_ids == ("med_0000000000000002",)
    assert runner.submitted == [job.id]
    assert events.published == [(job.id, "queued")]
    assert store.get(job.id) is job


def test_create_rejects_unsupported_files(tmp_path: Path) -> None:
    _, runner, _, _, media, create = setup(tmp_path)
    with pytest.raises(UnsupportedMediaError):
        create.execute(media.add("med_0000000000000001", "notes.txt", "text/plain"), [], JobOptions())
    photo = media.add("med_0000000000000002", "a.jpg")
    with pytest.raises(UnsupportedMediaError, match="sidecar"):
        create.execute(photo, [media.add("med_0000000000000003", "b.gpx", "text/xml")], JobOptions())
    assert runner.submitted == []


def test_link_jobs_start_at_ingest(tmp_path: Path) -> None:
    *_, create = setup(tmp_path)
    job = create.execute(None, [], JobOptions(source_url="https://youtu.be/abc"))
    assert job.stage is Stage.INGEST


def test_get_unknown_job(tmp_path: Path) -> None:
    store, *_ = setup(tmp_path)
    with pytest.raises(JobNotFoundError):
        GetJobService(store).execute("job_missing")


def test_submit_input_requeues(tmp_path: Path) -> None:
    store, runner, events, clock, media, create = setup(tmp_path)
    job = create.execute(media.add("med_0000000000000001", "a.jpg"), [], JobOptions())
    job.start(clock.now())
    job.enter(Stage.COARSE, clock.now())
    job.ask(ChooseRegionRequest("where?"), clock.now())
    store.save(job)
    after = SubmitInputService(store, runner, events, clock).execute(job.id, RegionAnswer(PIN))
    assert after.status is JobStatus.QUEUED
    assert runner.submitted == [job.id, job.id]


def test_cancel_waiting_job_immediately(tmp_path: Path) -> None:
    store, runner, events, clock, media, create = setup(tmp_path)
    job = create.execute(media.add("med_0000000000000001", "a.jpg"), [], JobOptions())
    assert CancelJobService(store, runner, events, clock).execute(job.id).status is JobStatus.CANCELLED


def test_cancel_running_job_signals_the_worker(tmp_path: Path) -> None:
    store, runner, events, clock, media, create = setup(tmp_path)
    job = create.execute(media.add("med_0000000000000001", "a.jpg"), [], JobOptions())
    job.start(clock.now())
    store.save(job)
    runner.running.add(job.id)
    after = CancelJobService(store, runner, events, clock).execute(job.id)
    assert runner.cancelled == [job.id]
    assert after.status is JobStatus.RUNNING  # the worker marks it cancelled at its next checkpoint
