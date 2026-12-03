from datetime import UTC, datetime

import pytest

from locator.core.errors import InvalidInputError
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import (
    ChooseClipRequest,
    ChooseRegionRequest,
    ClipAnswer,
    PairPointsRequest,
    PointPair,
    PointPairsAnswer,
    RegionAnswer,
)
from locator.domain.job.job import (
    AnswerMismatchError,
    EventKind,
    InvalidTransitionError,
    Job,
    JobOptions,
    JobStatus,
    MediaRef,
    Stage,
)
from locator.domain.localization.region import Region, RegionSource
from locator.domain.media.capture import MediaKind
from locator.domain.media.clip import Clip

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
PRAGUE = Region(Geodetic(50.09, 14.40), 400.0, "Prague Castle", RegionSource.LANDMARK, 0.8)


def setup(**options: object) -> Job:
    media = MediaRef("m1", MediaKind.PHOTO, "DJI_0001.JPG")
    return Job.create("j1", media, JobOptions(**options), NOW)  # type: ignore[arg-type]


def test_new_upload_job_starts_at_metadata() -> None:
    job = setup()
    assert job.status is JobStatus.QUEUED
    assert job.stage is Stage.METADATA


def test_youtube_job_starts_at_ingest() -> None:
    job = Job.create("j2", None, JobOptions(source_url="https://youtu.be/x"), NOW)
    assert job.stage is Stage.INGEST


def test_job_without_media_or_url_is_rejected() -> None:
    with pytest.raises(InvalidInputError):
        Job.create("j3", None, JobOptions(), NOW)


def test_ask_then_answer_requeues_at_the_same_stage() -> None:
    job = setup()
    job.start(NOW)
    job.enter(Stage.COARSE, NOW)
    job.ask(ChooseRegionRequest("Where is this?", (PRAGUE,)), NOW)
    assert job.status is JobStatus.AWAITING_INPUT

    job.answer(RegionAnswer(PRAGUE), NOW)

    assert job.status is JobStatus.QUEUED
    assert job.stage is Stage.COARSE
    assert job.context.region == PRAGUE
    assert job.pending_input is None
    assert [e.kind for e in job.events] == [EventKind.STARTED, EventKind.ASKED, EventKind.ANSWERED]


def test_answer_must_match_the_question() -> None:
    job = setup()
    job.start(NOW)
    job.enter(Stage.FINE, NOW)
    job.ask(PairPointsRequest("Pair points", "m1", (4000, 3000), PRAGUE), NOW)
    with pytest.raises(AnswerMismatchError):
        job.answer(RegionAnswer(PRAGUE), NOW)
    pairs = tuple(PointPair((float(i), float(i)), Geodetic(50.09, 14.40, 200)) for i in range(4))
    job.answer(PointPairsAnswer(pairs), NOW)
    assert job.context.pairs_answer is not None


def test_cannot_answer_when_not_asked() -> None:
    job = setup()
    with pytest.raises(InvalidTransitionError):
        job.answer(RegionAnswer(PRAGUE), NOW)


def test_cancel_is_terminal() -> None:
    job = setup()
    job.cancel(NOW)
    assert job.status is JobStatus.CANCELLED
    with pytest.raises(InvalidTransitionError):
        job.cancel(NOW)
    with pytest.raises(InvalidTransitionError):
        job.start(NOW)


def test_fail_records_error_and_clears_question() -> None:
    job = setup()
    job.start(NOW)
    job.enter(Stage.COARSE, NOW)
    job.ask(ChooseRegionRequest("Where?"), NOW)
    job.fail("timeout", "nobody answered", NOW)
    assert job.status is JobStatus.FAILED
    assert job.error is not None
    assert job.error.code == "timeout"
    assert job.pending_input is None


def test_event_sequence_numbers_are_monotonic() -> None:
    job = setup()
    job.start(NOW)
    for stage in (Stage.METADATA, Stage.COARSE, Stage.FINE):
        job.enter(stage, NOW)
    assert [e.seq for e in job.events] == [1, 2, 3]


def test_region_validation() -> None:
    with pytest.raises(ValueError, match="radius"):
        Region(Geodetic(0, 0), 0.0, "x", RegionSource.USER_PIN)
    assert PRAGUE.is_precise
    assert not Region(Geodetic(0, 0), 5000.0, "city", RegionSource.TEXT_CLUE).is_precise


def test_a_chosen_part_must_fit_the_video_when_it_is_answered() -> None:
    """A 1.5 s take at the end of a 30 s video was accepted and then failed the resumed job."""
    job = Job.create("j2", MediaRef("m2", MediaKind.VIDEO, "flight.mp4"), JobOptions(), NOW)
    job.start(NOW)
    job.ask(ChooseClipRequest("Which flight?", "media:m2", 30.0, ((0.0, 28.5), (28.5, 30.0))), NOW)
    with pytest.raises(InvalidInputError, match="inside the video"):
        job.answer(ClipAnswer(Clip(28.5)), NOW)  # "to the end": only 1.5 s
    with pytest.raises(InvalidInputError):
        job.answer(ClipAnswer(Clip(40.0, 45.0)), NOW)  # past the end
    assert job.status is JobStatus.AWAITING_INPUT  # still waiting for a usable answer
    job.answer(ClipAnswer(Clip(26.0)), NOW)
    assert job.options.clip == Clip(26.0)
    assert job.status is JobStatus.QUEUED
