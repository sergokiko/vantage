"""Composition root: the only place that knows concrete adapters.

Everything is constructor-injected; settings decide which adapter backs each port
(e.g. Google tiles vs. the synthetic city in demo mode).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI

from locator.app.cascade.run_cascade_service import CascadeServices, RunCascadeService
from locator.app.coarse.estimate_region_service import EstimateRegionService
from locator.app.coarse.port.geo_guesser import GeoGuesser
from locator.app.coarse.port.geocoder import Geocoder
from locator.app.coarse.search_places_service import SearchPlacesService
from locator.app.fine.localize_image_service import LocalizeImageService
from locator.app.fine.port.reference_scene import ReferenceScene
from locator.app.ingest.ingest_youtube_service import IngestYoutubeService
from locator.app.jobs.cancel_job_service import CancelJobService
from locator.app.jobs.create_job_service import CreateJobService
from locator.app.jobs.get_job_service import GetJobService
from locator.app.jobs.submit_input_service import SubmitInputService
from locator.app.manual.solve_from_pairs_service import SolveFromPairsService
from locator.app.metadata.extract_metadata_service import ExtractMetadataService
from locator.app.verify.verify_altitude_service import VerifyAltitudeService
from locator.app.video.localize_video_service import LocalizeVideoService
from locator.core.clock import SystemClock
from locator.domain.localization.confidence import ConfidencePolicy
from locator.i12e.config.settings import Settings
from locator.i12e.events.memory_broker import MemoryJobBroker
from locator.i12e.geocode.fallback_geocoder import FallbackGeocoder
from locator.i12e.geocode.google_geocoder import GoogleGeocoder
from locator.i12e.geocode.ion_geocoder import IonGeocoder
from locator.i12e.geocode.nominatim_geocoder import NominatimGeocoder
from locator.i12e.geoid.pyproj.pyproj_geoid import PyprojGeoid
from locator.i12e.matching.lazy import LazyMatcher
from locator.i12e.metadata.exiftool.exiftool_metadata_reader import ExifToolMetadataReader
from locator.i12e.persistence.fs.fs_media_store import FsMediaStore
from locator.i12e.persistence.sqlite.sqlite_job_store import SqliteJobStore
from locator.i12e.runner.thread_job_runner import ThreadJobRunner
from locator.i12e.telemetry.srt.dji_srt_reader import DjiSrtReader
from locator.i12e.tiles.http_tileset_source import HttpTilesetSource, google_source, ion_source
from locator.i12e.tiles.local_tileset_source import LocalTilesetSource
from locator.i12e.tiles.shared_session import SharedSession
from locator.i12e.tiles.synthetic.demo_media import write_demo_media
from locator.i12e.tiles.tiles_reference_scene import TilesReferenceScene
from locator.i12e.tiles.tileset_source import TilesetSource
from locator.i12e.transport.http import mappers
from locator.i12e.transport.http import schemas as s
from locator.i12e.transport.http.app import HttpDeps, create_http_app
from locator.i12e.video.pyav.pyav_frame_extractor import PyAvFrameExtractor

log = logging.getLogger(__name__)

SERVER_ROOT = Path(__file__).resolve().parents[3]  # apps/server
GEOID_DIR = SERVER_ROOT / "data" / "proj"


@dataclass(slots=True)
class Container:
    app: FastAPI
    runner: ThreadJobRunner
    store: SqliteJobStore


def build_reference_scene(
    settings: Settings, data_dir: Path
) -> tuple[ReferenceScene | None, s.TilesetConfigDto, Path | None]:
    tileset = settings.effective_tileset
    google_key = settings.secret(settings.google_maps_api_key)
    browser_key = settings.secret(settings.public_maps_api_key) or google_key
    ion_token = settings.secret(settings.cesium_ion_token)
    factory: Callable[[], TilesetSource]
    demo_dir: Path | None = None
    if tileset.kind == "none":
        return None, s.TilesetConfigDto(kind="none"), None
    if tileset.kind == "synthetic":
        demo_dir = data_dir / "demo"
        path = demo_dir / "tileset" / "tileset.json"
        if not (demo_dir / "truth.json").is_file():
            log.info("generating the synthetic demo city and sample media in %s", demo_dir)
            write_demo_media(demo_dir, PyprojGeoid(GEOID_DIR))
        factory = lambda: LocalTilesetSource(path)  # noqa: E731
        cfg = s.TilesetConfigDto(kind="url", url="/api/demo/tileset/tileset.json")
    elif tileset.kind == "google":
        key = google_key or ""
        factory = SharedSession(lambda: google_source(key))
        cfg = s.TilesetConfigDto(kind="google", google_api_key=browser_key)
    elif tileset.kind == "ion":
        token = ion_token or ""
        factory = SharedSession(lambda: ion_source(token))
        cfg = s.TilesetConfigDto(kind="ion", ion_token=ion_token)
    elif tileset.kind == "url":
        url = tileset.location or ""
        factory = SharedSession(lambda: HttpTilesetSource(url))
        cfg = s.TilesetConfigDto(kind="url", url=url)
    else:  # local
        local = Path(tileset.location or "")
        factory = lambda: LocalTilesetSource(local)  # noqa: E731
        cfg = s.TilesetConfigDto(kind="url", url=None)
    return TilesReferenceScene(factory), cfg, demo_dir


def geocoder_from(settings: Settings) -> Geocoder | None:
    """``auto``: Google with the server key, then Google through Cesium ion, then OpenStreetMap.

    A browser key restricted by referrer is refused by Google's geocoder, so ion is what usually
    answers during development; OpenStreetMap is the last resort, and the only one without keys.
    """
    key = settings.secret(settings.google_maps_api_key)
    ion = settings.secret(settings.cesium_ion_token)
    match settings.geocoder:
        case "none":
            return None
        case "nominatim":
            return NominatimGeocoder()
        case "google":
            return GoogleGeocoder(key or "")
        case "ion":
            return IonGeocoder(ion or "")
        case _:
            chain: list[Geocoder] = [
                *([GoogleGeocoder(key)] if key else []),
                *([IonGeocoder(ion)] if ion else []),
                NominatimGeocoder(),
            ]
            return chain[0] if len(chain) == 1 else FallbackGeocoder(*chain)


def geo_guesser_from(settings: Settings) -> GeoGuesser | None:
    key = settings.secret(settings.anthropic_api_key)
    if key is None or settings.demo:
        return None
    from locator.i12e.geoguess.anthropic.claude_geo_guesser import ClaudeGeoGuesser

    return ClaudeGeoGuesser(key, model=settings.anthropic_model)


def build_container(settings: Settings, *, client_dist: Path | None = None) -> Container:
    data_dir = settings.data_dir.resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    clock = SystemClock()
    confidence = ConfidencePolicy()

    store = SqliteJobStore(data_dir / "jobs.sqlite3")
    interrupted = store.fail_interrupted(clock.now())
    if interrupted:
        log.warning("marked %d interrupted job(s) as failed", interrupted)
    media = FsMediaStore(data_dir, timedelta(hours=settings.media_ttl_hours))
    broker = MemoryJobBroker(lambda job: mappers.job(job).model_dump(mode="json", by_alias=True))

    geoid = PyprojGeoid(GEOID_DIR)
    scene, tileset_cfg, demo_dir = build_reference_scene(settings, data_dir)

    def sparse() -> object:
        from locator.i12e.matching.kornia.lightglue_matcher import LightGlueMatcher

        return LightGlueMatcher("aliked", device=settings.device)

    def dense() -> object:
        from locator.i12e.matching.kornia.loftr_matcher import LoftrMatcher

        return LoftrMatcher(device=settings.device)

    fine = (
        LocalizeImageService(scene, LazyMatcher(sparse), confidence, dense_matcher=LazyMatcher(dense))  # type: ignore[arg-type]
        if scene is not None
        else None
    )
    guesser = geo_guesser_from(settings)
    ingest = None
    if settings.youtube_enabled:
        from locator.i12e.youtube.ytdlp.ytdlp_downloader import YtDlpDownloader

        ingest = IngestYoutubeService(YtDlpDownloader(max_seconds=settings.youtube_max_minutes * 60.0), media)

    frames = PyAvFrameExtractor()
    manual = SolveFromPairsService(confidence)
    geocoder = geocoder_from(settings)
    coarse = EstimateRegionService(geocoder, guesser)
    places = SearchPlacesService(geocoder)
    video = (
        LocalizeVideoService(frames, fine, scene, media, confidence, regions=coarse)
        if fine is not None and scene is not None
        else None
    )
    services = CascadeServices(
        metadata=ExtractMetadataService(ExifToolMetadataReader(), DjiSrtReader(), geoid, confidence),
        coarse=coarse,
        manual=manual,
        altitude=VerifyAltitudeService(scene, geoid),
        fine=fine,
        frames=frames,
        video=video,
        ingest=ingest,
    )
    cascade = RunCascadeService(store, broker, media, clock, services)
    runner = ThreadJobRunner(cascade.execute, workers=settings.workers)

    config = s.ConfigDto(
        samples=_demo_samples(demo_dir) if demo_dir is not None else [],
        tileset=tileset_cfg,
        ai_geolocation=guesser is not None,
        ai_provider="Anthropic Claude" if guesser is not None else None,
        youtube=ingest is not None,
        max_upload_mb=settings.max_upload_mb,
        demo=settings.demo,
        place_search=places.available,
    )
    deps = HttpDeps(
        create_job=CreateJobService(store, runner, broker, clock),
        get_job=GetJobService(store),
        submit_input=SubmitInputService(store, runner, broker, clock),
        cancel_job=CancelJobService(store, runner, broker, clock),
        search_places=places,
        media=media,
        broker=broker,
        config=config,
        max_upload_bytes=settings.max_upload_mb * (1 << 20),
        cors_origins=settings.cors_origins,
        demo_dir=demo_dir,
        client_dist=client_dist,
        on_shutdown=lambda: _shutdown(runner, store),
    )
    app = create_http_app(deps)
    _schedule_purge(media, clock, interval_s=3600)

    return Container(app, runner, store)


def _demo_samples(demo_dir: Path) -> list[s.SampleDto]:
    truth = json.loads((demo_dir / "truth.json").read_text())
    photo = truth["photo"]
    point = s.GeoPointDto(lat=photo["lat"], lon=photo["lon"], height=photo["height"])
    return [
        s.SampleDto(
            id="photo-gps",
            title="Drone photo with GPS",
            description="DJI-style EXIF/XMP: position, altitude and gimbal angles",
            files=["/api/demo/DJI_0001.JPG"],
            truth=point,
        ),
        s.SampleDto(
            id="photo-plain",
            title="Photo without metadata",
            description="Same view, metadata stripped and colours shifted: found by 3D matching",
            files=["/api/demo/no_metadata.jpg"],
            truth=point,
        ),
        s.SampleDto(
            id="video-plain",
            title="Flight video, no log",
            description="The same flight without telemetry: anchored on one frame, then tracked",
            files=["/api/demo/flight_no_telemetry.mp4"],
        ),
        s.SampleDto(
            id="video-srt",
            title="Flight video + log",
            description="12 s video with a DJI .SRT flight log",
            files=["/api/demo/DJI_0002.MP4", "/api/demo/DJI_0002.SRT"],
        ),
    ]


def _shutdown(runner: ThreadJobRunner, store: SqliteJobStore) -> None:
    runner.shutdown()
    store.close()


def _schedule_purge(media: FsMediaStore, clock: SystemClock, *, interval_s: float) -> None:
    def loop() -> None:
        while True:
            try:
                removed = media.purge_expired(clock.now())
                if removed:
                    log.info("purged %d expired upload(s)", removed)
            except OSError:
                log.exception("purge failed")
            threading.Event().wait(interval_s)

    threading.Thread(target=loop, name="purge", daemon=True).start()
