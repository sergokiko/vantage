"""Accuracy of the visual pipeline on photos whose true pose is known from their metadata.

For every photo with GPS tags (and, where present, DJI gimbal angles):
  * the metadata path gives the ground-truth camera pose (position only without gimbal angles:
    rotation is then not scored, and the pin mode, which needs the view direction, skips it);
  * the visual path gets only the pixels and a rough "pin": a point near what the camera
    looks at, displaced by --pin-offset metres in a random direction (focal length unknown);
    with --auto it gets no pin at all: the place is recognised from the pixels by the
    vision model + geocoding, exactly as in the app;
  * errors between the two are recorded.

    uv run python eval/run_eval.py --photos ../../ops/eval/data/real --out ../../docs/accuracy-real.md
    uv run python eval/run_eval.py --photos ../../ops/eval/data/real --auto --out ../../docs/accuracy-real-auto.md
    uv run python eval/run_eval.py --synthetic 20 --out ../../docs/accuracy-synthetic.md

Real photos are matched against the configured tileset (Google 3D tiles by default, so
LOCATOR_GOOGLE_MAPS_API_KEY must be set). DJI GNSS is itself only good to a few metres
horizontally and its altitude can be off by tens of metres, so "error" on real photos
is a disagreement between two noisy estimates, not a pure error of this method.
"""

from __future__ import annotations

import argparse
import math
import statistics
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from locator.app.coarse.estimate_region_service import EstimateRegionService, likeliest_landmark
from locator.app.fine.localize_image_service import FineSettings, LocalizeImageService
from locator.app.fine.terrain import terrain_height
from locator.app.metadata.altitude import resolve_altitude
from locator.app.metadata.extract_metadata_service import ExtractMetadataService
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.geo.frames import EnuFrame, Geodetic, haversine_m
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.media.capture import MediaKind
from locator.i12e.config.settings import Settings
from locator.i12e.geoid.pyproj.pyproj_geoid import PyprojGeoid
from locator.i12e.matching.kornia.lightglue_matcher import LightGlueMatcher
from locator.i12e.metadata.exiftool.exiftool_metadata_reader import ExifToolMetadataReader
from locator.i12e.persistence.fs.fs_media_store import FsMediaStore
from locator.i12e.telemetry.srt.dji_srt_reader import DjiSrtReader
from locator.i12e.tiles.local_tileset_source import LocalTilesetSource
from locator.i12e.tiles.synthetic.demo_media import write_eval_photos
from locator.i12e.tiles.tiles_reference_scene import TilesReferenceScene
from locator.root.container import GEOID_DIR, build_reference_scene, geo_guesser_from, geocoder_from

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
TRUTH_CAVEAT = (
    "On real photos the ground truth is the photo's own tags, so an error here is the disagreement "
    "between two noisy estimates. Horizontal: consumer GNSS, a few metres, worse where the position was "
    "rounded (Pérouges: whole arc-seconds) or placed by hand (Rovinj). Vertical: DJI altitudes are "
    "unreliable; the truth uses 3D ground + take-off-relative altitude when the absolute altitude "
    "disagrees, which is wrong when the drone took off above the ground below it (the hilltop fortress of"
    " Srebrna Góra) or when the camera stores the relative altitude as GPS altitude (the DJI Spark "
    "photos). Rotation: compass heading, a few degrees."
)


@dataclass
class Row:
    name: str
    accepted: bool
    horizontal_m: float | None
    vertical_m: float | None
    rotation_deg: float | None
    hfov_err_deg: float | None
    inliers: int
    seconds: float
    note: str = ""
    skipped: bool = False  # no ground truth this mode can use: not counted
    asked: bool = False  # the model was unsure: its likeliest landmark was tried, as the app does


def _pin_near_target(
    truth_position: Geodetic, heading: float, pitch: float, agl_guess: float, offset_m: float, rng: np.random.Generator
) -> Geodetic:
    """Roughly where the camera looks, displaced like a human pin would be."""
    frame = EnuFrame(truth_position.with_height(0.0))
    reach = min(800.0, agl_guess / max(0.15, math.tan(math.radians(max(5.0, -pitch)))))
    look = np.array([reach * math.sin(math.radians(heading)), reach * math.cos(math.radians(heading)), 0.0])
    angle = rng.uniform(0, 2 * math.pi)
    look += np.array([offset_m * math.cos(angle), offset_m * math.sin(angle), 0.0])
    return frame.local_to_geodetic(look)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--photos", type=Path, help="folder of photos with GPS + gimbal metadata")
    src.add_argument("--synthetic", type=int, metavar="N", help="generate N synthetic photos with ground truth")
    ap.add_argument("--out", type=Path, required=True, help="markdown report to write")
    ap.add_argument("--pin-offset", type=float, default=150.0, help="metres between the pin and the true look-at point")
    ap.add_argument(
        "--auto", action="store_true", help="no pin: recognise the place with the vision model (real photos)"
    )
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--seed", type=int, default=3)
    args = ap.parse_args()

    geoid = PyprojGeoid(GEOID_DIR)
    policy = ConfidencePolicy()
    if args.synthetic:
        folder = Path("var/eval-synthetic")
        tileset = write_eval_photos(folder, geoid, n=args.synthetic)
        scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset))
        source_label = "synthetic city (procedural), degraded renders"
    else:
        folder = args.photos
        settings = Settings()
        scene_or_none, cfg, _ = build_reference_scene(settings, settings.data_dir.resolve())
        if scene_or_none is None:
            raise SystemExit("no tileset configured (set LOCATOR_TILESET__KIND and its key)")
        scene = scene_or_none  # type: ignore[assignment]
        source_label = f"tileset: {cfg.kind}"

    coarse = None
    if args.auto:
        settings = Settings()
        coarse = EstimateRegionService(geocoder_from(settings), geo_guesser_from(settings))
        source_label += ", place recognised automatically (vision model + geocoding)"
    metadata = ExtractMetadataService(ExifToolMetadataReader(), DjiSrtReader(), geoid, policy)
    media = FsMediaStore(Path("var/eval-tmp"), timedelta(hours=1))
    fine = LocalizeImageService(scene, LightGlueMatcher("aliked", device=Settings().device), policy)
    rng = np.random.default_rng(args.seed)

    photos = sorted(p for p in folder.iterdir() if p.suffix.lower() in PHOTO_EXT)
    if args.limit:
        photos = photos[: args.limit]
    rows: list[Row] = []
    for path in photos:
        outcome = metadata.execute(path, MediaKind.PHOTO)
        truth = outcome.photo
        has_gimbal = outcome.metadata.gimbal is not None
        if truth is None:
            rows.append(Row(path.name, False, None, None, None, None, 0, 0.0, "no GPS ground truth", skipped=True))
            continue
        if coarse is None and not has_gimbal:
            rows.append(
                Row(path.name, False, None, None, None, None, 0, 0.0, "no gimbal angles to place the pin", skipped=True)
            )
            continue
        hpr = truth.pose.hpr()
        rel = next((a.value_m for a in outcome.metadata.altitudes if a.reference.value == "takeoff"), 120.0)
        image = media.load_image(path, 2048)
        prior = Intrinsics.from_horizontal_fov(image.shape[1], image.shape[0], 80.0)  # deliberately wrong
        start = time.monotonic()
        hints = None
        asked = False
        if coarse is not None:
            guess = coarse.execute([image])
            # As the app does: a confident landmark is used; an unsure one is tried by matching first.
            tried = guess.region or likeliest_landmark(guess.candidates)
            if tried is None:
                note = "would ask: " + (", ".join(c.label for c in guess.candidates[:3]) or "no suggestion")
                rows.append(Row(path.name, False, None, None, None, None, 0, time.monotonic() - start, note))
                print(f"{path.name}: {note}", flush=True)
                continue
            asked = guess.region is None  # unsure: only a confident match below avoids a question
            region = tried
            hints = guess.view
        else:
            pin = _pin_near_target(truth.pose.geodetic, hpr.heading, hpr.pitch, rel, args.pin_offset, rng)
            region = Region(pin, 350.0, "eval pin", RegionSource.USER_PIN)
        t = truth.pose.geodetic
        try:
            view = scene.open(region.center, region.radius_m + FineSettings().scene_margin_m)
            try:
                # Truth altitude as the app decides it: DJI's absolute altitude is often tens of metres
                # off, so with the 3D ground known, ground + take-off-relative altitude can win.
                ground = terrain_height(view, t.lat, t.lon)
                resolved = resolve_altitude(outcome.metadata.altitudes, t.lat, t.lon, geoid, ground_ellipsoid_m=ground)
                if resolved is not None:
                    t = t.with_height(resolved.report.ellipsoid_m)
                res = fine.anchor(image, region, prior, focal_known=False, hints=hints, view=view)
            finally:
                view.close()
        except Exception as exc:  # report, keep going
            rows.append(Row(path.name, False, None, None, None, None, 0, time.monotonic() - start, type(exc).__name__))
            continue
        seconds = time.monotonic() - start
        est = res.estimate
        if est is None:
            rows.append(Row(path.name, False, None, None, None, None, 0, seconds, "; ".join(res.notes)))
            continue
        g = est.pose.geodetic
        k_true = truth.intrinsics.scaled_to(image.shape[1], image.shape[0])
        rows.append(
            Row(
                path.name,
                res.accepted,
                haversine_m(g, t),
                abs(g.height - t.height),
                est.pose.angle_to(truth.pose) if has_gimbal else None,
                abs(est.intrinsics.hfov_deg - k_true.hfov_deg),
                res.quality.inliers if res.quality else 0,
                seconds,
                ("" if res.accepted else "not confident enough (would ask for point pairs)")
                + (f" anchor: {region.label}" if coarse is not None else "")
                + (" (unsure; tried first)" if asked else ""),
                asked=asked,
            )
        )
        print(f"{path.name}: {rows[-1]}", flush=True)
    write_report(args.out, rows, source_label, args.pin_offset)
    print(f"wrote {args.out}")


def _fmt(v: float | None, digits: int = 1) -> str:
    return "—" if v is None else f"{v:.{digits}f}"


def write_report(out: Path, rows: list[Row], source: str, pin_offset: float) -> None:
    skipped = [r for r in rows if r.skipped]
    rows = [r for r in rows if not r.skipped]
    ok = [r for r in rows if r.accepted and r.horizontal_m is not None]
    unasked = [r for r in ok if not r.asked]
    h = [r.horizontal_m for r in ok if r.horizontal_m is not None]
    v = [r.vertical_m for r in ok if r.vertical_m is not None]
    rot = [r.rotation_deg for r in ok if r.rotation_deg is not None]
    secs = [r.seconds for r in rows if r.seconds]

    def q(xs: list[float], p: float) -> str:
        return "—" if not xs else f"{float(np.percentile(xs, p)):.2f}"

    lines = [
        "# Accuracy report",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `apps/server/eval/run_eval.py` · {source} · "
        + ("" if "automatically" in source else f"pin offset {pin_offset:.0f} m · ")
        + "focal length unknown (prior deliberately 80°).",
        "",
        "| | value |",
        "|---|---|",
        f"| photos evaluated | {len(rows)}"
        + (f" ({len(skipped)} more without the ground truth this mode needs)" if skipped else "")
        + " |",
        f"| located automatically (accepted) | {len(ok)} ({100 * len(ok) / max(1, len(rows)):.0f}%) |",
        *(
            [
                f"| … the model was sure of the place | {len(unasked)} |",
                f"| … the model was unsure; its likeliest landmark matched | {len(ok) - len(unasked)} |",
            ]
            if any(r.asked for r in rows)
            else []
        ),
        f"| horizontal error, median / p90 | {q(h, 50)} m / {q(h, 90)} m |",
        f"| vertical error, median / p90 | {q(v, 50)} m / {q(v, 90)} m |",
        f"| rotation error, median / p90 | {q(rot, 50)}° / {q(rot, 90)}° |",
        f"| time per photo, median | {statistics.median(secs):.1f} s |" if secs else "| time per photo | — |",
        "",
        *([TRUTH_CAVEAT, ""] if "synthetic" not in source else []),
        "| photo | accepted | horizontal m | vertical m | rotation ° | FOV error ° | inliers | s | note |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r.name} | {'yes' if r.accepted else 'no'} | {_fmt(r.horizontal_m, 2)} | {_fmt(r.vertical_m, 2)} | "
            f"{_fmt(r.rotation_deg, 2)} | {_fmt(r.hfov_err_deg, 2)} | {r.inliers} | {r.seconds:.1f} | {r.note} |"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
