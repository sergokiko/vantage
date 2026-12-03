from datetime import UTC, datetime

import numpy as np

from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import ChooseRegionRequest, PairPointsRequest, PointPairSuggestion
from locator.domain.job.job import EventKind, Job, JobOptions, MediaRef, Stage
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import (
    AltitudeReport,
    LocalizationResult,
    PoseEstimate,
    PoseQuality,
    Provenance,
)
from locator.domain.media.capture import MediaKind
from locator.i12e.persistence.codec import decode, encode

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
REGION = Region(Geodetic(50.09, 14.40), 300.0, "Prague Castle", RegionSource.LANDMARK, 0.8)


def _job() -> Job:
    job = Job.create(
        "job_0123456789abcdef", MediaRef("med_1", MediaKind.PHOTO, "a.jpg", ("med_2",)), JobOptions(hint="Prague"), NOW
    )
    job.start(NOW)
    job.enter(Stage.FINE, NOW)
    job.log(EventKind.EVIDENCE, "matched", NOW, {"inliers": 120, "nested": {"a": [1, 2]}})
    pose = CameraPose.from_geodetic_hpr(Geodetic(50.09, 14.40, 400.0), HeadingPitchRoll(30, -35, 1))
    quality = PoseQuality(120, 1.5, 0.4, 3.0)
    estimate = PoseEstimate(
        pose,
        Intrinsics.from_horizontal_fov(4000, 3000, 73.0),
        Provenance.AUTO_MATCHED,
        ConfidencePolicy().assess(Provenance.AUTO_MATCHED, quality),
        AltitudeReport(400.0, 355.0, 210.0),
        quality,
        Geodetic(50.091, 14.401, 230.0),
    )
    job.context.estimate = estimate
    job.context.region = REGION
    request = PairPointsRequest(
        "pair",
        "media:med_1",
        (4000, 3000),
        REGION,
        (PointPairSuggestion((10.0, 20.0), Geodetic(50, 14, 200), 0.9),),
    )
    job.context.pairs_request = request  # kept so that pairs which do not agree can be asked for again
    job.ask(request, NOW)
    return job


def test_job_round_trips_through_json() -> None:
    job = _job()
    back = decode(Job, encode(job))
    assert back.context.estimate is not None
    assert isinstance(back.context.estimate.pose.rotation_ecef, np.ndarray)
    assert back.context.estimate.pose.distance_to(job.context.estimate.pose) < 1e-9
    assert back.context.estimate.pose.angle_to(job.context.estimate.pose) < 1e-9
    assert isinstance(back.pending_input, PairPointsRequest)
    assert back.pending_input.suggestions[0].world == Geodetic(50, 14, 200)
    assert back.context.pairs_request == job.context.pairs_request
    assert back.events == job.events
    assert back.media == job.media
    assert back.status is job.status


def test_union_discriminated_by_kind() -> None:
    req = ChooseRegionRequest("where?", (REGION,))
    from locator.domain.job.input_request import InputRequest

    assert decode(InputRequest, encode(req)) == req


def test_done_job_with_result() -> None:
    job = _job()
    job.answer(__import__("locator.domain.job.input_request", fromlist=["PointPairsAnswer"]).PointPairsAnswer(()), NOW)
    job.start(NOW)
    assert job.context.estimate is not None
    job.succeed(LocalizationResult(photo=job.context.estimate, warnings=("w",), attributions=("Google",)), NOW)
    back = decode(Job, encode(job))
    assert back.result is not None
    assert back.result.photo is not None
    assert back.result.attributions == ("Google",)
