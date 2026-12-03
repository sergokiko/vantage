"""Choosing one flight out of a video: clips, takes, a flight log cut to the clip, and the answer."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from locator.core.errors import InvalidInputError
from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import ChooseClipRequest, ClipAnswer, RegionAnswer
from locator.domain.job.job import AnswerMismatchError, Job, JobOptions, JobStatus, MediaRef, Stage
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import FlightTrack, PoseEstimate, Provenance
from locator.domain.media.capture import MediaKind
from locator.domain.media.clip import MIN_CLIP_S, Clip, takes_between

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def test_a_clip_runs_to_the_end_unless_told_otherwise() -> None:
    whole = Clip()
    assert whole.is_whole
    assert whole.end_within(42.0) == 42.0
    assert Clip(5.0, 30.0).end_within(20.0) == 20.0  # a video shorter than the clip
    assert not Clip(5.0).is_whole


@pytest.mark.parametrize(
    ("start", "end"),
    [(-1.0, None), (float("nan"), None), (5.0, 5.0 + MIN_CLIP_S - 0.5), (10.0, 4.0), (0.0, float("inf"))],
)
def test_a_clip_must_be_a_real_part_of_a_video(start: float, end: float | None) -> None:
    with pytest.raises(InvalidInputError):
        Clip(start, end)


def test_a_clip_must_lie_inside_the_video() -> None:
    assert Clip(5.0, 15.0).fits(20.0)
    assert not Clip(19.0).fits(20.0)  # only 1 s of it is inside
    assert not Clip(30.0, 40.0).fits(20.0)
    assert Clip(30.0).fits(0.0)  # unknown length: nothing to hold against it


def test_takes_lie_between_the_cuts() -> None:
    assert takes_between([], 20.0) == ((0.0, 20.0),)
    assert takes_between([12.0, 6.0, 25.0, 0.0], 20.0) == ((0.0, 6.0), (6.0, 12.0), (12.0, 20.0))


def test_a_flicker_is_not_a_take() -> None:
    """A YouTube video's 0.27 s fade-in was offered as "Take 1 · 0:00–0:00"."""
    assert takes_between([0.27, 22.69], 30.0) == ((0.0, 22.69), (22.69, 30.0))
    assert takes_between([10.0, 10.4, 20.0], 30.0) == ((0.0, 10.0), (10.0, 20.0), (20.0, 30.0))
    assert takes_between([10.0, 29.6], 30.0) == ((0.0, 10.0), (10.0, 30.0))  # a last sliver joins the one before


def test_every_take_is_long_enough_to_be_located() -> None:
    # A fast-cut montage: a 1.5 s shot and a 1.5 s last shot are not offered on their own.
    takes = takes_between([10.0, 11.5, 28.5], 30.0)
    assert takes == ((0.0, 10.0), (10.0, 30.0))
    assert all(end - start >= MIN_CLIP_S for start, end in takes)
    assert all(Clip(start, end).fits(30.0) for start, end in takes)


def _sample(t: float) -> PoseEstimate:
    pose = CameraPose.from_geodetic_hpr(Geodetic(48.2 + t * 1e-5, 16.37, 400.0), HeadingPitchRoll(0, -30))
    return PoseEstimate(
        pose,
        Intrinsics.from_horizontal_fov(1920, 1080, 70.0),
        Provenance.TELEMETRY,
        ConfidencePolicy().assess(Provenance.TELEMETRY),
        t=t,
    )


def test_a_flight_log_is_cut_to_the_clip_keeping_its_takes_apart() -> None:
    track = FlightTrack(tuple(_sample(t * 1.0) for t in range(10)), breaks=(3, 7))
    cut = track.within(2.0, 8.0)
    assert cut is not None
    assert [s.t for s in cut.samples] == [2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    assert cut.breaks == (1, 5)  # still at t = 3 and t = 7
    tail = track.within(7.5, None)
    assert tail is not None
    assert [s.t for s in tail.samples] == [8.0, 9.0]
    assert tail.breaks == ()
    assert track.within(8.5, None) is None  # under two samples


def _video_job() -> Job:
    job = Job.create("j1", MediaRef("m1", MediaKind.VIDEO, "flight.mp4"), JobOptions(), NOW)
    job.start(NOW)
    job.ask(ChooseClipRequest("Which flight?", "media:m1", 20.0, ((0.0, 6.0), (6.0, 20.0)), Clip(6.0, 20.0)), NOW)
    return job


def test_answering_with_a_clip_sets_the_part_to_locate_and_resumes_the_same_stage() -> None:
    job = _video_job()
    job.answer(ClipAnswer(Clip(6.0, 18.0)), NOW)
    assert job.options.clip == Clip(6.0, 18.0)
    assert job.status is JobStatus.QUEUED
    assert job.stage is Stage.METADATA
    assert job.pending_input is None


def test_a_clip_question_takes_no_other_answer() -> None:
    job = _video_job()
    pin = Region(Geodetic(48.2, 16.37), 400.0, "pin", RegionSource.USER_PIN)
    with pytest.raises(AnswerMismatchError):
        job.answer(RegionAnswer(pin), NOW)
