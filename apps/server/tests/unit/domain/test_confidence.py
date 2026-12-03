import numpy as np
import pytest

from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.domain.localization.confidence import ConfidencePolicy, at_least
from locator.domain.localization.result import (
    Confidence,
    ConfidenceLevel,
    FlightTrack,
    LocalizationResult,
    PoseEstimate,
    PoseQuality,
    Provenance,
)

policy = ConfidencePolicy()


@pytest.mark.parametrize(
    ("quality", "level"),
    [
        (PoseQuality(200, 1.2, 0.5), ConfidenceLevel.HIGH),
        (PoseQuality(40, 3.0, 0.3), ConfidenceLevel.MEDIUM),
        (PoseQuality(200, 1.2, 0.05), ConfidenceLevel.LOW),  # all matches on one building
        (PoseQuality(12, 1.0, 0.5), ConfidenceLevel.LOW),
    ],
)
def test_auto_match_levels(quality: PoseQuality, level: ConfidenceLevel) -> None:
    assert policy.assess(Provenance.AUTO_MATCHED, quality).level is level


def test_label_carries_the_evidence() -> None:
    c = policy.assess(Provenance.AUTO_MATCHED, PoseQuality(214, 1.34, 0.4, uncertainty_m=3.2))
    assert c.label == "auto-matched (214 inliers, 1.3 px), ±3 m"


def test_low_confidence_explains_itself() -> None:
    c = policy.assess(Provenance.AUTO_MATCHED, PoseQuality(10, 9.0, 0.01))
    assert len(c.reasons) == 3


def test_manual_thresholds_are_looser_on_count() -> None:
    q = PoseQuality(6, 2.5, 0.3)
    assert policy.assess(Provenance.USER_ASSISTED, q).level is ConfidenceLevel.HIGH
    assert policy.assess(Provenance.AUTO_MATCHED, q).level is ConfidenceLevel.LOW


def test_metadata_without_gimbal_is_position_only() -> None:
    c = policy.assess(Provenance.GPS_METADATA, has_orientation=False)
    assert c.level is ConfidenceLevel.MEDIUM
    assert "position only" in c.label


def test_acceptability_gate() -> None:
    assert policy.is_acceptable(Provenance.AUTO_MATCHED, PoseQuality(30, 3.5, 0.2))
    assert not policy.is_acceptable(Provenance.AUTO_MATCHED, PoseQuality(30, 6.0, 0.2))
    assert at_least(ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)


def _estimate(t: float | None, north: float = 0.0) -> PoseEstimate:
    frame = EnuFrame(Geodetic(47.0, 8.0, 500.0))
    pose = CameraPose.look_at(frame, np.array([0.0, north, 100.0]), np.array([0.0, north + 100.0, 0.0]))
    return PoseEstimate(
        pose,
        Intrinsics.from_horizontal_fov(1920, 1080, 80),
        Provenance.TELEMETRY,
        Confidence(ConfidenceLevel.HIGH, "telemetry"),
        t=t,
    )


def test_flight_track_requires_ordered_times() -> None:
    track = FlightTrack((_estimate(0.0), _estimate(1.0, 10.0), _estimate(2.0, 30.0)))
    assert track.duration_s == 2.0
    assert track.length_m() == pytest.approx(30.0, abs=1e-6)
    with pytest.raises(ValueError, match="time-ordered"):
        FlightTrack((_estimate(1.0), _estimate(0.0)))
    with pytest.raises(ValueError, match="timestamps"):
        FlightTrack((_estimate(None),))


def test_takes_of_an_edited_video_are_kept_apart() -> None:
    late = [_estimate(10.0, 5_000.0), _estimate(11.0, 5_020.0)]  # filmed 5 km away
    early = [_estimate(0.0), _estimate(1.0, 10.0), _estimate(2.0, 30.0)]
    track = FlightTrack.from_segments([late, early, []])
    assert [s.t for s in track.samples] == [0.0, 1.0, 2.0, 10.0, 11.0]
    assert track.breaks == (3,)
    assert [len(s) for s in track.segments()] == [3, 2]
    assert track.length_m() == pytest.approx(50.0, abs=1e-6)  # 30 m + 20 m, not the 5 km jump
    assert track.duration_s == pytest.approx(3.0)  # 2 s + 1 s of located flight


@pytest.mark.parametrize("breaks", [(0,), (3,), (2, 1), (1, 1)])
def test_track_breaks_must_be_inside_the_track(breaks: tuple[int, ...]) -> None:
    with pytest.raises(ValueError, match="breaks"):
        FlightTrack((_estimate(0.0), _estimate(1.0), _estimate(2.0)), breaks)


def test_result_is_photo_xor_track() -> None:
    with pytest.raises(ValueError, match="either"):
        LocalizationResult()
    LocalizationResult(photo=_estimate(None))
