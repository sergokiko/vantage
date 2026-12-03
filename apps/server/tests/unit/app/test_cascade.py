"""Every branch of the detection cascade, with fakes behind each port."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from locator.app.cascade.run_cascade_service import CascadeServices, RunCascadeService
from locator.app.coarse.estimate_region_service import EstimateRegionService, RegionEstimate
from locator.app.coarse.port.geocoder import Place
from locator.app.fine.localize_image_service import Correspondences, FineOutcome
from locator.app.manual.solve_from_pairs_service import PairsInconsistentError
from locator.app.metadata.extract_metadata_service import ExtractMetadataService
from locator.app.verify.verify_altitude_service import VerifyAltitudeService
from locator.app.video.localize_video_service import AnchorNeedsPairs, VideoOutcome
from locator.app.video.port.frame_extractor import Extraction, Thumbnail, VideoFrame, VideoInfo
from locator.core.cancellation import CancelToken
from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import (
    ChooseClipRequest,
    ClipAnswer,
    PairPointsRequest,
    PointPair,
    PointPairsAnswer,
    RegionAnswer,
)
from locator.domain.job.job import Job, JobOptions, JobStatus, MediaRef, Stage
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import FlightTrack, PoseEstimate, PoseQuality, Provenance
from locator.domain.media.capture import (
    AltitudeReference,
    CaptureMetadata,
    MediaKind,
    ReportedAltitude,
    TelemetrySample,
)
from locator.domain.media.clip import Clip
from locator.i12e.telemetry.srt.dji_srt_reader import parse_dji_srt
from tests.fakes import (
    FakeClock,
    FakeEvents,
    FakeGeocoder,
    FakeGeoid,
    FakeJobStore,
    FakeMediaStore,
    FakeMetadataReader,
    FakeTelemetryReader,
    StubFine,
    StubService,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
MEDIA_ID = "med_0000000000000001"
PLAIN = CaptureMetadata(make="Apple", model="iPhone", width=4000, height=3000)
GPS = CaptureMetadata(
    make="DJI",
    model="FC3582",
    width=4000,
    height=3000,
    lat=48.2,
    lon=16.37,
    altitudes=(ReportedAltitude(300.0, AltitudeReference.MEAN_SEA_LEVEL, "test"),),
    gimbal=HeadingPitchRoll(30.0, -40.0),
    focal_35mm=24.0,
)
POLICY = ConfidencePolicy()


def _estimate(provenance: Provenance = Provenance.AUTO_MATCHED) -> PoseEstimate:
    quality = PoseQuality(150, 1.2, 0.4)
    return PoseEstimate(
        CameraPose.from_geodetic_hpr(Geodetic(48.2, 16.37, 400.0), HeadingPitchRoll(10, -30)),
        Intrinsics.from_horizontal_fov(4000, 3000, 70.0),
        provenance,
        POLICY.assess(provenance, quality),
        quality=quality,
    )


def _partial() -> Correspondences:
    world = np.array([Geodetic(48.2 + i * 1e-4, 16.37, 200.0).to_ecef() for i in range(6)])
    return Correspondences(np.array([[100.0 * i, 50.0 * i] for i in range(6)]), world, np.linspace(1, 0.5, 6))


def setup(
    tmp_path: Path,
    *,
    metadata: CaptureMetadata = PLAIN,
    kind: MediaKind = MediaKind.PHOTO,
    options: JobOptions | None = None,
    fine: StubFine | None = None,
    manual: StubService | None = None,
    places: dict[str, list[Place]] | None = None,
    telemetry: tuple[TelemetrySample, ...] = (),
    sidecar: bool = False,
    video: StubService | None = None,
    scene: object | None = None,
    coarse: StubService | None = None,
    frames: object | None = None,
) -> tuple[RunCascadeService, FakeJobStore, Job]:
    store, clock = FakeJobStore(), FakeClock()
    media = FakeMediaStore(tmp_path)
    media.add(MEDIA_ID, "clip.mp4" if kind is MediaKind.VIDEO else "photo.jpg")
    sidecars: tuple[str, ...] = ()
    if sidecar:
        media.add("med_0000000000000002", "clip.srt", "application/x-subrip")
        sidecars = ("med_0000000000000002",)
    services = CascadeServices(
        metadata=ExtractMetadataService(
            FakeMetadataReader(metadata), FakeTelemetryReader(telemetry), FakeGeoid(), POLICY
        ),
        coarse=coarse or EstimateRegionService(FakeGeocoder(places or {}), None),  # type: ignore[arg-type]
        manual=manual or StubService(),  # type: ignore[arg-type]
        altitude=VerifyAltitudeService(scene, FakeGeoid()),  # type: ignore[arg-type]
        fine=fine,  # type: ignore[arg-type]
        video=video,  # type: ignore[arg-type]
        frames=frames,  # type: ignore[arg-type]
    )
    cascade = RunCascadeService(store, FakeEvents(), media, clock, services)
    job = Job.create(
        "job_0000000000000001", MediaRef(MEDIA_ID, kind, "x", sidecars), options or JobOptions(), clock.now()
    )
    store.save(job)
    return cascade, store, job


def run(cascade: RunCascadeService, store: FakeJobStore, job: Job, token: CancelToken | None = None) -> Job:
    cascade.execute(job.id, token or CancelToken())
    result = store.get(job.id)
    assert result is not None
    return result


def test_photo_with_gps_is_done_from_metadata(tmp_path: Path) -> None:
    cascade, store, job = setup(tmp_path, metadata=GPS)
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.photo is not None
    assert job.result.photo.provenance is Provenance.GPS_METADATA
    assert job.result.photo.pose.geodetic.height == pytest.approx(345.0, abs=0.01)  # MSL 300 + N 45
    assert job.result.photo.pose.hpr().heading == pytest.approx(30.0)
    assert {e.stage for e in job.events} == {Stage.METADATA, Stage.VERIFY}


def test_a_gps_photo_gets_its_altitude_re_decided_against_the_3d_ground(tmp_path: Path) -> None:
    tagged = replace(
        GPS,
        altitudes=(
            ReportedAltitude(300.0, AltitudeReference.MEAN_SEA_LEVEL, "abs"),  # 345 m ellipsoid: 145 m AGL
            ReportedAltitude(98.0, AltitudeReference.TAKEOFF, "rel"),
        ),
    )
    cascade, store, job = setup(tmp_path, metadata=tagged, scene=GroundScene())
    job = run(cascade, store, job)
    assert job.result is not None
    assert job.result.photo is not None
    assert job.result.photo.pose.geodetic.height == pytest.approx(298.0)  # 3D ground 200 m + 98 m
    assert job.result.photo.altitude is not None
    assert job.result.photo.altitude.agl_m == pytest.approx(98.0)
    assert any("using the relative one" in w for w in job.result.warnings)


def test_photo_without_gps_asks_where_it_is(tmp_path: Path) -> None:
    cascade, store, job = setup(tmp_path, options=JobOptions(allow_ai=False))
    job = run(cascade, store, job)
    assert job.status is JobStatus.AWAITING_INPUT
    assert job.stage is Stage.COARSE
    assert job.pending_input is not None
    assert job.pending_input.kind == "choose_region"


def test_answering_the_region_resumes_into_an_automatic_match(tmp_path: Path) -> None:
    fine = StubFine(result=FineOutcome(_estimate(), True, PoseQuality(150, 1.2, 0.4), 4, _partial()))
    cascade, store, job = setup(tmp_path, fine=fine)
    job = run(cascade, store, job)
    job.answer(RegionAnswer(Region(Geodetic(48.2, 16.37), 400, "pin", RegionSource.USER_PIN)), FakeClock().now())
    store.save(job)

    job = run(cascade, store, job)

    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.photo is not None
    assert job.result.photo.provenance is Provenance.AUTO_MATCHED
    region_passed = fine.calls[0][0][1]
    assert region_passed.source is RegionSource.USER_PIN


UNSURE = RegionEstimate(
    None,
    (
        Region(Geodetic(41.18, -8.60), 350, "Faculdade de Desporto, Porto", RegionSource.LANDMARK, 0.5),
        Region(Geodetic(41.55, -8.40), 350, "Campus de Gualtar, Braga", RegionSource.LANDMARK, 0.15),
        Region(Geodetic(41.15, -8.61), 5_000, "Porto", RegionSource.MODEL_GUESS, 0.4),
    ),
)


def test_an_unsure_guess_is_tried_before_asking_and_a_match_settles_it(tmp_path: Path) -> None:
    fine = StubFine(result=FineOutcome(_estimate(), True, PoseQuality(150, 1.2, 0.4), 4, None))
    cascade, store, job = setup(tmp_path, fine=fine, coarse=StubService(result=UNSURE))
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE  # nobody was asked
    assert fine.calls[0][0][1].label == "Faculdade de Desporto, Porto"
    assert job.context.tentative_candidates == ()


def test_an_unsure_guess_that_does_not_match_becomes_a_question(tmp_path: Path) -> None:
    fine = StubFine(result=FineOutcome(_estimate(), False, PoseQuality(12, 6.0, 0.05), 160, _partial()))
    cascade, store, job = setup(tmp_path, fine=fine, coarse=StubService(result=UNSURE))
    job = run(cascade, store, job)
    assert job.status is JobStatus.AWAITING_INPUT
    assert job.pending_input is not None
    assert job.pending_input.kind == "choose_region"  # not point pairing: the place itself was wrong
    assert "doesn't match Faculdade de Desporto" in job.pending_input.question
    assert [c.label for c in job.pending_input.candidates] == ["Campus de Gualtar, Braga", "Porto"]
    assert job.context.region is None

    job.answer(RegionAnswer(Region(Geodetic(41.18, -8.60), 300, "pin", RegionSource.USER_PIN)), FakeClock().now())
    assert job.context.tentative_candidates == ()


def test_a_weak_city_level_guess_is_not_tried(tmp_path: Path) -> None:
    weak = RegionEstimate(None, (Region(Geodetic(41.15, -8.61), 5_000, "Porto", RegionSource.MODEL_GUESS, 0.4),))
    fine = StubFine(result=FineOutcome(_estimate(), True, PoseQuality(150, 1.2, 0.4), 4, None))
    cascade, store, job = setup(tmp_path, fine=fine, coarse=StubService(result=weak))
    job = run(cascade, store, job)
    assert job.status is JobStatus.AWAITING_INPUT
    assert fine.calls == []


def test_a_precise_hint_skips_the_question(tmp_path: Path) -> None:
    landmark = Place("Stephansdom", Geodetic(48.2085, 16.3731), 80.0, is_landmark=True)
    fine = StubFine(result=FineOutcome(_estimate(), True, PoseQuality(150, 1.2, 0.4), 4, None))
    cascade, store, job = setup(
        tmp_path, fine=fine, options=JobOptions(hint="Stephansdom"), places={"stephansdom": [landmark]}
    )
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.context.region is not None
    assert job.context.region.label == "Stephansdom"


def test_weak_match_asks_for_point_pairs_with_suggestions(tmp_path: Path) -> None:
    fine = StubFine(result=FineOutcome(_estimate(), False, PoseQuality(12, 6.0, 0.05), 160, _partial()))
    cascade, store, job = setup(tmp_path, fine=fine, options=JobOptions(hint="here"))
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    assert job.status is JobStatus.AWAITING_INPUT
    request = job.pending_input
    assert request is not None
    assert request.kind == "pair_points"
    assert len(request.suggestions) >= 3
    assert request.image_ref == f"media:{MEDIA_ID}"
    assert "tower tops" in request.question


def test_on_a_flat_3d_map_the_pairs_are_asked_at_street_level(tmp_path: Path) -> None:
    """Where Google shows buildings only in an aerial photo (Lviv), a tower top on the map is a
    picture lying on the street: pairing it with the real tower would tilt the pose."""
    outcome = FineOutcome(_estimate(), False, PoseQuality(12, 6.0, 0.05), 160, _partial(), flat_reference=True)
    cascade, store, job = setup(tmp_path, fine=StubFine(result=outcome), options=JobOptions(hint="here"))
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    request = job.pending_input
    assert request is not None
    assert request.kind == "pair_points"
    assert "flat" in request.question
    assert "street level" in request.question
    assert "Avoid roofs and tower tops" in request.question
    assert request.suggestions == ()  # the failed match's features are roofs and towers


def test_point_pairs_produce_a_user_assisted_pose(tmp_path: Path) -> None:
    manual = StubService(result=_estimate(Provenance.USER_ASSISTED))
    fine = StubFine(result=FineOutcome(None, False, None, 160, None))
    cascade, store, job = setup(tmp_path, fine=fine, manual=manual)
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    pairs = tuple(PointPair((float(i), float(i)), Geodetic(48.2, 16.37, 200)) for i in range(5))
    job.answer(PointPairsAnswer(pairs), FakeClock().now())
    store.save(job)

    job = run(cascade, store, job)

    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.photo is not None
    assert job.result.photo.provenance is Provenance.USER_ASSISTED
    assert manual.calls[0][0][0] == pairs
    assert job.context.pairs_answer is None  # consumed


def test_no_reference_scene_falls_back_to_point_pairing(tmp_path: Path) -> None:
    cascade, store, job = setup(tmp_path, fine=None)
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    assert job.pending_input is not None
    assert job.pending_input.kind == "pair_points"
    assert job.pending_input.suggestions == ()


def test_cancellation_during_a_stage_marks_the_job_cancelled(tmp_path: Path) -> None:
    token = CancelToken()
    # the user cancels while matching runs; the job notices at its next checkpoint
    fine = StubFine(result=FineOutcome(_estimate(), True, PoseQuality(150, 1.2, 0.4), 4, None), then=token.cancel)
    cascade, store, job = setup(tmp_path, fine=fine)
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job, token)
    assert job.status is JobStatus.CANCELLED
    assert job.result is None


def test_unexpected_errors_fail_the_job_cleanly(tmp_path: Path) -> None:
    fine = StubFine(raises=RuntimeError("boom"))
    cascade, store, job = setup(tmp_path, fine=fine)
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    assert job.status is JobStatus.FAILED
    assert job.error is not None
    assert job.error.code == "internal_error"
    assert "boom" not in job.error.message  # no internals leak to the user


def test_video_with_telemetry_becomes_a_track(tmp_path: Path) -> None:
    samples = tuple(
        TelemetrySample(
            t / 2,
            48.2 + t * 1e-5,
            16.37,
            (ReportedAltitude(300.0, AltitudeReference.MEAN_SEA_LEVEL, "srt"),),
            HeadingPitchRoll(0, -30),
        )
        for t in range(10)
    )
    video_meta = CaptureMetadata(make="DJI", width=1920, height=1080)
    cascade, store, job = setup(tmp_path, metadata=video_meta, kind=MediaKind.VIDEO, telemetry=samples, sidecar=True)
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.track is not None
    assert len(job.result.track.samples) == 10
    assert job.result.track.duration_s == pytest.approx(4.5)


class GroundScene:
    """3D ground at 200 m everywhere; remembers each area it was asked to load."""

    def __init__(self) -> None:
        self.opened: list[tuple[Geodetic, float]] = []

    def open(self, center: Geodetic, radius_m: float, progress: object = None) -> object:
        self.opened.append((center, radius_m))

        class View:
            attributions = ("Google",)

            def ground_height(self, lat: float, lon: float) -> float:
                return 200.0

            def close(self) -> None:
                pass

        return View()


def test_takes_of_an_edited_video_stay_apart_through_verification(tmp_path: Path) -> None:
    def take(t0: float, lat: float) -> list[PoseEstimate]:
        return [
            PoseEstimate(
                CameraPose.from_geodetic_hpr(Geodetic(lat + i * 1e-5, 16.37, 300.0), HeadingPitchRoll(0, -30)),
                Intrinsics.from_horizontal_fov(1920, 1080, 70.0),
                Provenance.TRACKED,
                POLICY.assess(Provenance.TRACKED, PoseQuality(100, 1.0, 0.4)),
                t=t0 + i,
            )
            for i in range(3)
        ]

    track = FlightTrack.from_segments([take(0.0, 48.20), take(30.0, 48.25)])  # 5.5 km apart
    scene = GroundScene()
    cascade, store, job = setup(
        tmp_path,
        metadata=CaptureMetadata(width=1920, height=1080),
        kind=MediaKind.VIDEO,
        video=StubService(result=VideoOutcome(track)),
        scene=scene,
    )
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.track is not None
    assert job.result.track.breaks == (3,)
    assert len(scene.opened) == 2  # one small 3D area per take, not one spanning both
    assert all(radius < 1_000 for _, radius in scene.opened)
    assert all(s.altitude is not None and s.altitude.agl_m == pytest.approx(100.0) for s in job.result.track.samples)


def test_video_without_telemetry_reports_it_is_unsupported_for_now(tmp_path: Path) -> None:
    cascade, store, job = setup(tmp_path, metadata=CaptureMetadata(width=1920, height=1080), kind=MediaKind.VIDEO)
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    assert job.status is JobStatus.FAILED
    assert job.error is not None
    assert job.error.code == "video_unsupported"


def test_only_queued_jobs_run(tmp_path: Path) -> None:
    cascade, store, job = setup(tmp_path, metadata=GPS)
    job.cancel(FakeClock().now())
    store.save(job)
    assert run(cascade, store, job).status is JobStatus.CANCELLED


# ---------------------------------------------------------------- choosing one flight
_TAKE_A = np.random.default_rng(1).integers(0, 255, (27, 48, 3), dtype=np.uint8)
_TAKE_B = np.random.default_rng(2).integers(0, 120, (27, 48, 3), dtype=np.uint8)


class TwoTakes:
    """A 20 s montage: a 6 s take, then a 14 s one."""

    def __init__(self, duration: float = 20.0, cut: float = 6.0) -> None:
        self.duration, self.cut = duration, cut

    def probe(self, path: Path) -> VideoInfo:
        return VideoInfo(self.duration, 96, 54, 30.0)

    def extract(self, path: Path, out_dir: Path, **kw: object) -> Extraction:
        times = np.arange(0.0, self.duration, 0.25)
        return Extraction((), tuple(Thumbnail(float(t), _TAKE_A if t < self.cut else _TAKE_B) for t in times))

    def frame_at(self, path: Path, t: float, out_path: Path, *, max_width: int) -> VideoFrame:
        return VideoFrame(t, out_path)


def _log(seconds: int) -> tuple[TelemetrySample, ...]:
    return tuple(
        TelemetrySample(
            t / 2,
            48.2 + t * 1e-5,
            16.37,
            (ReportedAltitude(300.0, AltitudeReference.MEAN_SEA_LEVEL, "srt"),),
            HeadingPitchRoll(0, -30),
        )
        for t in range(seconds * 2)
    )


VIDEO_META = CaptureMetadata(make="DJI", width=1920, height=1080)


def test_a_video_asks_which_flight_to_locate_with_the_whole_video_selected(tmp_path: Path) -> None:
    cascade, store, job = setup(
        tmp_path, metadata=VIDEO_META, kind=MediaKind.VIDEO, telemetry=_log(20), sidecar=True, frames=TwoTakes()
    )
    job = run(cascade, store, job)
    assert job.status is JobStatus.AWAITING_INPUT
    request = job.pending_input
    assert isinstance(request, ChooseClipRequest)
    assert request.video_ref == f"media:{MEDIA_ID}"
    assert request.duration_s == 20.0
    assert request.takes == ((0.0, 6.0), (6.0, 20.0))
    assert request.suggested is None  # the whole video, until the user narrows it or picks a take
    assert "2 takes" in request.question
    assert "pick a take" in request.question

    # The answer resumes the job; the flight log is cut to the chosen part.
    job.answer(ClipAnswer(Clip(8.0, 12.0)), job.updated_at)
    store.save(job)
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.track is not None
    assert [s.t for s in job.result.track.samples] == [8.0 + i / 2 for i in range(9)]
    assert any(e.message == "kept the 9 flight-log samples inside the chosen part" for e in job.events)


def test_a_chosen_part_is_not_asked_again(tmp_path: Path) -> None:
    cascade, store, job = setup(
        tmp_path,
        metadata=VIDEO_META,
        kind=MediaKind.VIDEO,
        telemetry=_log(20),
        sidecar=True,
        frames=TwoTakes(),
        options=JobOptions(clip=Clip()),
    )
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.track is not None
    assert len(job.result.track.samples) == 40  # the whole video


def test_a_part_outside_the_video_fails_clearly(tmp_path: Path) -> None:
    cascade, store, job = setup(
        tmp_path, metadata=VIDEO_META, kind=MediaKind.VIDEO, frames=TwoTakes(), options=JobOptions(clip=Clip(30.0))
    )
    job = run(cascade, store, job)
    assert job.status is JobStatus.FAILED
    assert job.error is not None
    assert job.error.code == "invalid_clip"
    assert "20 s" in job.error.message


def test_a_flight_log_that_misses_the_chosen_part_falls_back_to_locating_it_visually(tmp_path: Path) -> None:
    cascade, store, job = setup(
        tmp_path,
        metadata=VIDEO_META,
        kind=MediaKind.VIDEO,
        telemetry=_log(5),  # 0..4.5 s
        sidecar=True,
        frames=TwoTakes(),
        options=JobOptions(clip=Clip(10.0, 15.0)),
    )
    job = run(cascade, store, job)
    assert any("does not cover the chosen part" in w for w in job.context.warnings)
    assert job.context.track is None
    assert job.stage is Stage.COARSE  # went on to recognise the place from the frames


def test_refining_a_gps_pose_starts_from_it(tmp_path: Path) -> None:
    fine = StubFine(
        result=FineOutcome(_estimate(Provenance.GPS_VISUAL_REFINED), True, PoseQuality(150, 1.2, 0.4), 9, None)
    )
    cascade, store, job = setup(tmp_path, metadata=GPS, fine=fine, options=JobOptions(refine_gps=True))
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert fine.methods == ["refine"]  # perturbations around the GPS pose, not a search from scratch
    prior = fine.calls[0][0][1]
    assert prior.geodetic.lat == pytest.approx(48.2)


# ---------------------------------------------------------------- point pairs that do not agree
def test_pairs_that_do_not_agree_are_asked_for_again_with_the_user_s_own_pairs(tmp_path: Path) -> None:
    """One mis-click used to fail the job: the upload, the vision model and the search had to be repeated."""
    manual = StubService(raises=PairsInconsistentError("point 3 doesn't agree with the others; check it"))
    fine = StubFine(result=FineOutcome(_estimate(), False, PoseQuality(12, 6.0, 0.05), 160, _partial()))
    cascade, store, job = setup(tmp_path, fine=fine, manual=manual)
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    job = run(cascade, store, job)
    first = job.pending_input
    assert isinstance(first, PairPointsRequest)

    pairs = tuple(PointPair((100.0 * i, 50.0 * i), Geodetic(48.2, 16.37, 200)) for i in range(5))
    job.answer(PointPairsAnswer(pairs), FakeClock().now())
    store.save(job)
    job = run(cascade, store, job)

    assert job.status is JobStatus.AWAITING_INPUT  # not failed: one pair can be fixed
    again = job.pending_input
    assert isinstance(again, PairPointsRequest)
    assert "point 3 doesn't agree" in again.question
    assert [s.pixel for s in again.suggestions] == [p.pixel for p in pairs]  # their own pairs, to fix one
    assert (again.image_ref, again.image_size, again.region) == (first.image_ref, first.image_size, first.region)
    assert len(fine.calls) == 1  # the search is not run again

    # The corrected pairs are solved.
    manual.raises, manual.result = None, _estimate(Provenance.USER_ASSISTED)
    job.answer(PointPairsAnswer(pairs[:4]), FakeClock().now())
    store.save(job)
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.context.pairs_request is None


# ---------------------------------------------------------------- videos: the cascade asks, the service tracks
@dataclass
class StubVideo:
    """Stands in for LocalizeVideoService: answers with ``outcome``, remembers the anchors it was given."""

    outcome: VideoOutcome
    anchors: list[PoseEstimate | None] = field(default_factory=list)

    def keyframe(self, job: Job, video: Path) -> Path:
        return video  # the fake media store loads the same image from any path

    def execute(
        self, job: Job, video: Path, progress: object, cancel: CancelToken, *, anchor: PoseEstimate | None = None
    ) -> VideoOutcome:
        self.anchors.append(anchor)
        return self.outcome


def _tracked(t0: float = 0.0, n: int = 3) -> FlightTrack:
    return FlightTrack(
        tuple(
            PoseEstimate(
                CameraPose.from_geodetic_hpr(Geodetic(48.2 + i * 1e-5, 16.37, 300.0), HeadingPitchRoll(0, -30)),
                Intrinsics.from_horizontal_fov(1920, 1080, 70.0),
                Provenance.TRACKED,
                POLICY.assess(Provenance.TRACKED, PoseQuality(100, 1.0, 0.4)),
                t=t0 + i,
            )
            for i in range(n)
        )
    )


def _video_job(tmp_path: Path, video: StubVideo, **kw: Any) -> tuple[RunCascadeService, FakeJobStore, Job]:
    cascade, store, job = setup(tmp_path, metadata=VIDEO_META, kind=MediaKind.VIDEO, video=video, **kw)
    job.context.region = Region(Geodetic(48.2, 16.37), 300, "pin", RegionSource.USER_PIN)
    store.save(job)
    return cascade, store, job


def test_a_video_that_cannot_be_anchored_is_asked_for_pairs_on_its_keyframe(tmp_path: Path) -> None:
    cascade, store, job = _video_job(tmp_path, StubVideo(VideoOutcome(AnchorNeedsPairs(_partial(), False))))
    job = run(cascade, store, job)
    request = job.pending_input
    assert isinstance(request, PairPointsRequest)
    assert request.image_ref == "artifact:keyframe.jpg"  # the frame the video is anchored on
    assert "We couldn't anchor the video" in request.question
    assert "in the frame" in request.question
    assert len(request.suggestions) >= 3


def test_on_a_flat_map_a_video_is_asked_for_street_level_pairs(tmp_path: Path) -> None:
    """The video's own copy of the question ignored ADR 9 and offered roof and tower suggestions."""
    cascade, store, job = _video_job(tmp_path, StubVideo(VideoOutcome(AnchorNeedsPairs(_partial(), True))))
    job = run(cascade, store, job)
    request = job.pending_input
    assert isinstance(request, PairPointsRequest)
    assert "street level" in request.question
    assert "Avoid roofs and tower tops" in request.question
    assert request.suggestions == ()


def test_pairs_on_a_video_s_keyframe_anchor_its_track(tmp_path: Path) -> None:
    video = StubVideo(VideoOutcome(AnchorNeedsPairs(_partial(), False)))
    manual = StubService(result=_estimate(Provenance.USER_ASSISTED))
    cascade, store, job = _video_job(tmp_path, video, manual=manual)
    job = run(cascade, store, job)
    pairs = tuple(PointPair((float(i), float(i)), Geodetic(48.2, 16.37, 200)) for i in range(4))
    job.answer(PointPairsAnswer(pairs), FakeClock().now())
    store.save(job)
    video.outcome = VideoOutcome(_tracked(), ("a warning from tracking",))

    job = run(cascade, store, job)

    assert job.status is JobStatus.DONE
    assert manual.calls[0][0][0] == pairs  # solved once, by the cascade, as for a photo
    assert video.anchors == [None, manual.result]
    assert job.result is not None
    assert job.result.track is not None
    assert "a warning from tracking" in job.result.warnings


def test_pairs_on_a_video_that_do_not_agree_are_asked_for_again(tmp_path: Path) -> None:
    video = StubVideo(VideoOutcome(AnchorNeedsPairs(_partial(), False)))
    manual = StubService(raises=PairsInconsistentError("these points don't agree on a single camera position"))
    cascade, store, job = _video_job(tmp_path, video, manual=manual)
    job = run(cascade, store, job)
    pairs = tuple(PointPair((float(i), float(i)), Geodetic(48.2, 16.37, 200)) for i in range(4))
    job.answer(PointPairsAnswer(pairs), FakeClock().now())
    store.save(job)
    job = run(cascade, store, job)
    assert job.status is JobStatus.AWAITING_INPUT
    assert job.pending_input is not None
    assert job.pending_input.kind == "pair_points"
    assert len(video.anchors) == 1  # the video is not tracked from pairs that failed


def test_a_video_s_own_gps_tag_narrows_the_search_instead_of_becoming_a_still_pose(tmp_path: Path) -> None:
    """An MP4 with a GPS tag and no flight log ended as one photo pose facing north, clip ignored."""
    tagged = replace(
        VIDEO_META,
        lat=47.07312,
        lon=15.43754,
        altitudes=(ReportedAltitude(412.5, AltitudeReference.MEAN_SEA_LEVEL, "UserData:GPSCoordinates"),),
    )
    video = StubVideo(VideoOutcome(_tracked(1.0)))
    cascade, store, job = setup(
        tmp_path, metadata=tagged, kind=MediaKind.VIDEO, video=video, options=JobOptions(clip=Clip(1.0, 3.0))
    )
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.photo is None
    assert job.result.track is not None
    assert job.context.region is not None
    assert job.context.region.source is RegionSource.METADATA
    assert job.context.region.center.lat == pytest.approx(47.07312)
    assert video.anchors == [None]  # the chosen part was located from its frames


# ---------------------------------------------------------------- flight-log altitudes
def test_an_older_dji_flight_log_with_only_take_off_heights_is_placed_on_the_3d_ground(tmp_path: Path) -> None:
    """Phantom 4 / Mavic 2 logs give only H (height above take-off): the track came out empty but done."""
    samples = parse_dji_srt((FIXTURES / "srt" / "mavic2_legacy.srt").read_text())
    cascade, store, job = setup(
        tmp_path, metadata=VIDEO_META, kind=MediaKind.VIDEO, telemetry=samples, sidecar=True, scene=GroundScene()
    )
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert job.result is not None
    assert job.result.track is not None
    heights = [s.pose.geodetic.height for s in job.result.track.samples]
    assert heights == pytest.approx([200.0 + 4.5, 200.0 + 4.7])  # 3D ground at take-off + H
    assert any("starts in the air" in w for w in job.result.warnings)


def _biased_log(seconds: int = 20) -> tuple[TelemetrySample, ...]:
    """Ground 200 m (ellipsoid), take-off at t=0 climbing 5 m/s; the absolute altitude is 70 m too high."""

    def alts(t: float) -> tuple[ReportedAltitude, ...]:
        rel = 0.5 + 5.0 * t
        msl = 200.0 + rel - 45.0  # FakeGeoid: N = 45 m
        return (
            ReportedAltitude(msl + 70.0, AltitudeReference.MEAN_SEA_LEVEL, "abs_alt"),
            ReportedAltitude(rel, AltitudeReference.TAKEOFF, "rel_alt"),
        )

    return tuple(
        TelemetrySample(i / 2, 48.2 + i * 1e-5, 16.37, alts(i / 2), HeadingPitchRoll(0, -30))
        for i in range(seconds * 2)
    )


def test_trimming_off_the_take_off_keeps_the_heights_the_whole_video_gets(tmp_path: Path) -> None:
    def height_at_10s(clip: Clip) -> tuple[float, tuple[str, ...]]:
        cascade, store, job = setup(
            tmp_path,
            metadata=VIDEO_META,
            kind=MediaKind.VIDEO,
            telemetry=_biased_log(),
            sidecar=True,
            frames=TwoTakes(),
            scene=GroundScene(),
            options=JobOptions(clip=clip),
        )
        job = run(cascade, store, job)
        assert job.result is not None
        assert job.result.track is not None
        sample = next(s for s in job.result.track.samples if s.t == 10.0)
        assert sample.altitude is not None
        assert sample.altitude.agl_m is not None
        return sample.altitude.agl_m, job.result.warnings

    whole, _ = height_at_10s(Clip())
    trimmed, warnings = height_at_10s(Clip(8.0))
    assert whole == pytest.approx(50.5)
    assert trimmed == pytest.approx(50.5)  # was 120.5: the absolute altitude's bias came back
    assert any("about 70 m off" in w for w in warnings)


def test_a_photo_with_only_a_take_off_height_is_placed_on_the_3d_ground(tmp_path: Path) -> None:
    relative_only = replace(GPS, altitudes=(ReportedAltitude(98.0, AltitudeReference.TAKEOFF, "rel"),))
    cascade, store, job = setup(tmp_path, metadata=relative_only, scene=GroundScene())
    job = run(cascade, store, job)
    assert job.result is not None
    assert job.result.photo is not None
    assert job.result.photo.pose.geodetic.height == pytest.approx(298.0)  # 3D ground 200 m + 98 m
    assert any("assumed the drone took off from the ground below it" in w for w in job.result.warnings)


def test_a_photo_whose_gps_has_no_altitude_is_searched_for_around_it(tmp_path: Path) -> None:
    fine = StubFine(result=FineOutcome(_estimate(), True, PoseQuality(150, 1.2, 0.4), 4, None))
    cascade, store, job = setup(tmp_path, metadata=replace(GPS, altitudes=()), fine=fine)
    job = run(cascade, store, job)
    assert job.status is JobStatus.DONE
    assert fine.methods == ["anchor"]
    region = fine.calls[0][0][1]
    assert region.source is RegionSource.METADATA
    assert (region.center.lat, region.center.lon) == (48.2, 16.37)
