"""Branches of video tracking, with fakes for frames, matching, place recognition and the scene."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from locator.app.coarse.estimate_region_service import RegionEstimate
from locator.app.fine.localize_image_service import FineOutcome
from locator.app.video.localize_video_service import AnchorNeedsPairs, LocalizeVideoService, VideoOutcome
from locator.app.video.port.frame_extractor import Extraction, Thumbnail, VideoFrame, VideoInfo
from locator.core.cancellation import CancelToken
from locator.core.errors import AppError
from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic
from locator.domain.job.job import Job, JobOptions, MediaRef
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import FlightTrack, PoseEstimate, PoseQuality, Provenance
from locator.domain.media.capture import MediaKind
from locator.domain.media.clip import Clip
from tests.fakes import FakeMediaStore

POLICY = ConfidencePolicy()
GOOD = PoseQuality(120, 1.0, 0.5)
THUMBS_PER_FRAME = 8  # cuts end up further apart than the detector's neighbourhood
_RNG = np.random.default_rng(0)
SCENES = {k: _RNG.integers(0, 255, (54, 96, 3), dtype=np.uint8) for k in range(6)}


def _estimate(scene: int = 0) -> PoseEstimate:
    """A pose whose latitude encodes the take it was found in."""
    pose = CameraPose.from_geodetic_hpr(Geodetic(48.2 + scene * 1e-3, 16.37, 400.0), HeadingPitchRoll(0, -30))
    return PoseEstimate(
        pose,
        Intrinsics.from_horizontal_fov(96, 54, 70),
        Provenance.AUTO_MATCHED,
        POLICY.assess(Provenance.AUTO_MATCHED, GOOD),
        quality=GOOD,
    )


def _scene_of_pose(pose: CameraPose) -> int:
    return round((pose.geodetic.lat - 48.2) / 1e-3)


def _scene_of_image(image: Any) -> int:
    return next(k for k, img in SCENES.items() if img is image)


@dataclass
class FakeFrames:
    root: Path
    scene_of: list[int]

    def probe(self, path: Path) -> VideoInfo:
        return VideoInfo(len(self.scene_of) * 0.5, 96, 54, 30.0)

    def extract(
        self,
        path: Path,
        out_dir: Path,
        *,
        every_s: float,
        max_frames: int,
        max_width: int,
        thumb_every_s: float = 0.25,
        start_s: float = 0.0,
        end_s: float | None = None,
    ) -> Extraction:
        def inside(t: float) -> bool:
            return t >= start_s - 1e-6 and (end_s is None or t <= end_s + 1e-6)

        frames = tuple(
            VideoFrame(i * 0.5, self.root / f"f{i}.jpg") for i in range(len(self.scene_of)) if inside(i * 0.5)
        )
        thumbs = tuple(
            Thumbnail(i * 0.5 + q * 0.5 / THUMBS_PER_FRAME, SCENES[s])
            for i, s in enumerate(self.scene_of)
            for q in range(THUMBS_PER_FRAME)
            if inside(i * 0.5 + q * 0.5 / THUMBS_PER_FRAME)
        )
        return Extraction(frames[:max_frames], thumbs)

    def frame_at(self, path: Path, t: float, out_path: Path, *, max_width: int) -> VideoFrame:
        return VideoFrame(t, out_path)


class SceneMedia(FakeMediaStore):
    """Frame fi shows the scene of its take."""

    def __init__(self, root: Path, scene_of: list[int]) -> None:
        super().__init__(root)
        self.scene_of = scene_of

    def load_image(self, path: Path, max_side: int | None = None) -> Any:
        return SCENES[self.scene_of[int(path.stem.removeprefix("f"))]]


@dataclass
class ScriptedFine:
    """Returns outcomes in order; accepted unless listed in `fail_calls`. Records (entry point, kwargs)."""

    fail_calls: set[int] = field(default_factory=set)
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    flat: bool = False

    def anchor(self, image: Any, region: Region, k: Intrinsics, **kw: Any) -> FineOutcome:
        return self._next("anchor", kw)

    def refine(self, image: Any, prior: CameraPose, region: Region, k: Intrinsics, **kw: Any) -> FineOutcome:
        return self._next("refine", kw)

    def _next(self, method: str, kw: dict[str, Any]) -> FineOutcome:
        n = len(self.calls)
        self.calls.append((method, kw))
        if n in self.fail_calls:
            return FineOutcome(_estimate(), False, PoseQuality(9, 7.0, 0.05), 7, None, flat_reference=self.flat)
        return FineOutcome(_estimate(), True, GOOD, 1, None)

    @property
    def methods(self) -> list[str]:
        return [m for m, _ in self.calls]


@dataclass
class SceneFine:
    """Matching like the real thing: a frame only matches renders of its own take, and a search
    only succeeds in takes listed as findable (the place is in the loaded 3D area)."""

    findable: set[int]
    searches: list[int] = field(default_factory=list)  # scene of every search (no pose to start from)

    def anchor(self, image: Any, region: Region, k: Intrinsics, **kw: Any) -> FineOutcome:
        scene = _scene_of_image(image)
        self.searches.append(scene)
        ok = scene in self.findable
        return FineOutcome(_estimate(scene), ok, GOOD if ok else PoseQuality(9, 7.0, 0.05), 1, None)

    def refine(self, image: Any, prior: CameraPose, region: Region, k: Intrinsics, **kw: Any) -> FineOutcome:
        scene = _scene_of_image(image)
        ok = _scene_of_pose(prior) == scene
        return FineOutcome(_estimate(scene), ok, GOOD if ok else PoseQuality(9, 7.0, 0.05), 1, None)


@dataclass
class StubRegions:
    """Recognises takes in order; None = not sure where this is."""

    answers: list[Region | None]
    calls: int = 0

    def execute(self, images: Any, **kw: Any) -> RegionEstimate:
        answer = self.answers[self.calls] if self.calls < len(self.answers) else None
        self.calls += 1
        return RegionEstimate(answer, ())


class FakeScene:
    def __init__(self) -> None:
        self.opened: list[Geodetic] = []

    def open(self, center: Geodetic, radius_m: float, progress: Any = None) -> Any:
        self.opened.append(center)

        class View:
            def close(self) -> None:
                pass

        return View()


def _region(lat: float = 48.2, lon: float = 16.37, label: str = "pin") -> Region:
    return Region(Geodetic(lat, lon), 300, label, RegionSource.USER_PIN)


def setup(
    tmp_path: Path,
    fine: Any,
    n: int = 6,
    scenes: list[int] | None = None,
    regions: Any = None,
    clock: Callable[[], float] | None = None,
    allow_ai: bool = True,
) -> tuple[LocalizeVideoService, Job]:
    scene_of = scenes or [0] * n
    extra: dict[str, Any] = {"regions": regions}
    if clock is not None:
        extra["clock"] = clock
    service = LocalizeVideoService(
        FakeFrames(tmp_path, scene_of),
        fine,
        FakeScene(),  # type: ignore[arg-type]
        SceneMedia(tmp_path, scene_of),
        POLICY,
        **extra,
    )
    job = Job.create(
        "job_0000000000000009",
        MediaRef("med_1", MediaKind.VIDEO, "v.mp4"),
        JobOptions(allow_ai=allow_ai),
        datetime.now(UTC),
    )
    job.context.region = _region()
    return service, job


def _outcome(service: LocalizeVideoService, job: Job, anchor: PoseEstimate | None = None) -> VideoOutcome:
    return service.execute(job, Path("v.mp4"), lambda *a, **k: None, CancelToken(), anchor=anchor)


def _run(service: LocalizeVideoService, job: Job) -> Any:
    return _outcome(service, job).result


def test_anchor_then_track_both_ways(tmp_path: Path) -> None:
    fine = ScriptedFine()
    service, job = setup(tmp_path, fine)
    track = _run(service, job)
    assert [s.t for s in track.samples] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]
    assert track.breaks == ()
    assert track.samples[0].provenance is Provenance.TRACKED
    method, kw = fine.calls[0]
    assert method == "anchor"
    assert kw["focal_known"] is False
    assert all(m == "refine" and kw["focal_known"] is True for m, kw in fine.calls[1:])


def test_lost_frames_are_skipped_not_invented(tmp_path: Path) -> None:
    service, job = setup(tmp_path, ScriptedFine(fail_calls={2}))
    track = _run(service, job)
    assert len(track.samples) == 5


def test_tracker_searches_around_the_last_position_after_repeated_losses(tmp_path: Path) -> None:
    fine = ScriptedFine(fail_calls={1, 2, 3})
    service, job = setup(tmp_path, fine, n=8)
    _run(service, job)
    method, kw = fine.calls[4]
    assert method == "anchor"  # a search instead of a local refinement...
    assert kw["wide"] is False  # ...around the last good position, without the wide sweep


def test_a_lost_track_searches_once_per_loss_and_then_gives_up(tmp_path: Path) -> None:
    """A video that lost lock used to run the full ~400-view search on every remaining frame."""
    fine = ScriptedFine(fail_calls=set(range(2, 100)))  # the anchor (frame 10) and frame 11 match, then nothing
    service, job = setup(tmp_path, fine, n=30)
    track = _run(service, job)
    assert [s.t for s in track.samples] == [5.0, 5.5]
    # The anchor's own search; then each direction: 3 refinements, 1 search, refinements up to 8 losses.
    assert fine.methods.count("anchor") == 3
    assert len(fine.calls) == 1 + (1 + 8) + 8  # frames 20-29 and 0-1 are never tried
    assert all(kw.get("wide") is False for m, kw in fine.calls[1:] if m == "anchor")


def test_failed_anchor_says_which_frame_needs_point_pairs(tmp_path: Path) -> None:
    service, job = setup(tmp_path, ScriptedFine(fail_calls={0}, flat=True))
    outcome = _outcome(service, job)
    assert isinstance(outcome.result, AnchorNeedsPairs)
    assert outcome.result.flat_reference  # the cascade asks for street-level spots on a flat map
    assert job.context.artifacts == {}  # the service no longer edits the job; the cascade asks


def test_a_pose_from_point_pairs_anchors_the_video(tmp_path: Path) -> None:
    fine = ScriptedFine()
    service, job = setup(tmp_path, fine)
    track = _outcome(service, job, anchor=_estimate()).result
    assert isinstance(track, FlightTrack)
    assert len(track.samples) == 6
    assert "anchor" not in fine.methods  # the given pose is the anchor; only tracking matches frames
    assert track.samples[2].t == 1.0  # the anchor frame (a third into the take) got its time


def test_cuts_come_from_the_dense_thumbnails(tmp_path: Path) -> None:
    service, job = setup(tmp_path, ScriptedFine(), n=9, scenes=[0, 1, 2, 3, 3, 3, 3, 3, 3])
    _, shots, _ = service._sample(job, Path("v.mp4"))
    assert shots == [0, 1, 2, 3, 3, 3, 3, 3, 3]
    assert service._sample(job, Path("v.mp4"))[1] == shots  # cached per job


def test_anchor_is_taken_from_the_longest_take(tmp_path: Path) -> None:
    service, job = setup(tmp_path, ScriptedFine(), n=9, scenes=[0, 1, 2, 3, 3, 3, 3, 3, 3])  # intro montage, long take
    assert service.keyframe(job, Path("v.mp4")).name == "f5.jpg"  # a third into frames 3..8


def test_tracking_stops_at_a_cut_it_cannot_cross(tmp_path: Path) -> None:
    fine = ScriptedFine(fail_calls={4})  # the first frame after the cut does not match
    service, job = setup(tmp_path, fine, n=9, scenes=[0, 0, 0, 0, 0, 0, 1, 1, 1])
    outcome = _outcome(service, job)
    times = [s.t for s in outcome.result.samples]
    assert times == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]  # the take that was followed, nothing after the cut
    # anchor + 3 forward + the failed frame after the cut + 2 backward; frames 7-8 are never tried
    assert len(fine.calls) == 7
    assert any("2 takes" in w and "1 was located" in w for w in outcome.warnings)


def test_a_cut_that_still_matches_is_crossed(tmp_path: Path) -> None:
    service, job = setup(tmp_path, ScriptedFine(), n=6, scenes=[0, 0, 0, 1, 1, 1])
    assert len(_run(service, job).samples) == 6


# ---------------------------------------------------------------- edited videos: other takes
MONTAGE = [0, 0, 0, 1, 1, 1, 1, 1, 1, 2, 2, 2, 3]  # the long take 1 is the main one; take 3 is too short


def test_only_the_chosen_flight_is_located(tmp_path: Path) -> None:
    """The user picked take 1 out of the montage: no frame, cut or take outside it is looked at."""
    regions = StubRegions([_region(48.21, label="take two"), _region(48.19, label="take zero")])
    fine = SceneFine(findable={0, 1, 2})
    service, job = setup(tmp_path, fine, scenes=MONTAGE, regions=regions)
    job.options = JobOptions(clip=Clip(1.5, 4.0))
    track = _run(service, job)
    assert isinstance(track, FlightTrack)
    assert [s.t for s in track.samples] == [1.5, 2.0, 2.5, 3.0, 3.5, 4.0]
    assert track.breaks == ()
    assert {_scene_of_pose(s.pose) for s in track.samples} == {1}
    assert fine.searches == [1]
    assert regions.calls == 0  # nothing else to recognise


def test_other_takes_are_recognised_and_located_on_their_own(tmp_path: Path) -> None:
    regions = StubRegions([_region(48.21, label="take two"), _region(48.19, label="take zero")])
    fine = SceneFine(findable={0, 1, 2})
    service, job = setup(tmp_path, fine, scenes=MONTAGE, regions=regions)
    outcome = _outcome(service, job)
    track = outcome.result
    assert isinstance(track, FlightTrack)
    assert [round(s.t, 1) for s in track.samples] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5]
    assert track.breaks == (3, 9)  # three takes, never joined
    assert [_scene_of_pose(seg[0].pose) for seg in track.segments()] == [0, 1, 2]
    assert regions.calls == 2  # the one-frame take is not worth a search
    assert fine.searches == [1, 0, 2]  # longest takes first; each found by its own wide search
    assert service._scene.opened[1:] == [Geodetic(48.21, 16.37), Geodetic(48.19, 16.37)]  # type: ignore[attr-defined]
    assert any("4 takes; 3 were located" in w for w in outcome.warnings)
    assert track.length_m() == 0.0  # no distance is counted between takes


def test_a_take_that_is_not_recognised_or_not_matched_is_left_out(tmp_path: Path) -> None:
    regions = StubRegions([None, _region(48.19)])
    service, job = setup(tmp_path, SceneFine(findable={1}), scenes=MONTAGE, regions=regions)
    track = _run(service, job)
    assert track.breaks == ()
    assert {_scene_of_pose(s.pose) for s in track.samples} == {1}


def test_a_take_recognised_far_away_is_ignored(tmp_path: Path) -> None:
    regions = StubRegions([_region(40.4, -3.7, "Madrid"), None])
    fine = SceneFine(findable={0, 1, 2})
    service, job = setup(tmp_path, fine, scenes=MONTAGE, regions=regions)
    track = _run(service, job)
    assert fine.searches == [1]  # no search in Madrid
    assert track.breaks == ()


def test_other_takes_need_the_vision_model(tmp_path: Path) -> None:
    regions = StubRegions([_region(48.21)])
    service, job = setup(tmp_path, SceneFine(findable={0, 1, 2}), scenes=MONTAGE, regions=regions, allow_ai=False)
    outcome = _outcome(service, job)
    assert regions.calls == 0
    assert outcome.result.breaks == ()
    assert any("vision model" in w for w in outcome.warnings)


def test_other_takes_stop_when_their_time_budget_is_spent(tmp_path: Path) -> None:
    ticks = iter([0.0, 10.0, 10_000.0])
    regions = StubRegions([_region(48.21), _region(48.19)])
    service, job = setup(
        tmp_path, SceneFine(findable={0, 1, 2}), scenes=MONTAGE, regions=regions, clock=lambda: next(ticks)
    )
    outcome = _outcome(service, job)
    assert regions.calls == 1
    assert len(outcome.result.segments()) == 2
    assert any("time budget" in w for w in outcome.warnings)


def test_when_the_main_take_cannot_be_matched_the_other_takes_are_tried_before_asking(tmp_path: Path) -> None:
    regions = StubRegions([None, _region(48.21)])  # take 0 not recognised, take 2 found
    service, job = setup(tmp_path, SceneFine(findable={2}), scenes=MONTAGE, regions=regions)
    outcome = _outcome(service, job)
    assert isinstance(outcome.result, FlightTrack)
    assert {_scene_of_pose(s.pose) for s in outcome.result.samples} == {2}
    assert any("longest take could not be matched" in w for w in outcome.warnings)


def test_asks_for_point_pairs_when_no_take_can_be_matched(tmp_path: Path) -> None:
    service, job = setup(tmp_path, SceneFine(findable=set()), scenes=MONTAGE, regions=StubRegions([_region(48.21)]))
    assert isinstance(_run(service, job), AnchorNeedsPairs)


def test_needs_a_region(tmp_path: Path) -> None:
    service, job = setup(tmp_path, ScriptedFine())
    job.context.region = None
    with pytest.raises(AppError):
        _run(service, job)
