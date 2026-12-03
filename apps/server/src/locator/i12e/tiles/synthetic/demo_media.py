"""Demo/test media rendered inside the synthetic city, with ground truth.

* a DJI-style photo with EXIF GPS + ``drone-dji`` XMP matching its true pose,
* the same view without metadata (and photometrically degraded),
* a short flight video plus a DJI-format ``.SRT`` flight log, and the same video without it.

Metadata is written with ExifTool exactly as DJI firmware writes it (signed strings),
so the real metadata reader is exercised.
"""

from __future__ import annotations

import io
import json
import math
import shutil
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from locator.app.metadata.port.geoid import GeoidModel
from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.i12e.tiles.local_tileset_source import LocalTilesetSource
from locator.i12e.tiles.synthetic.synthetic_city import SyntheticCityConfig, write_synthetic_tileset
from locator.i12e.tiles.tiles_reference_scene import TilesReferenceScene, TilesSceneView
from locator.i12e.tiles.tileset_traverser import LodPolicy

PHOTO_SIZE = (1600, 1200)
VIDEO_SIZE = (960, 540)
FOCAL_35MM = 24.0


@dataclass(frozen=True, slots=True)
class DemoShot:
    position: Geodetic  # ellipsoidal height
    hpr: HeadingPitchRoll


def degrade(img: NDArray[np.uint8], seed: int = 0) -> NDArray[np.uint8]:
    """Colour shift, blur, noise and JPEG - so a 'photo' is never pixel-identical to a render."""
    rng = np.random.default_rng(seed)
    x = img.astype(np.float32)
    x = (x - 128) * 0.85 + 128 + np.array([12, -6, -14], dtype=np.float32)
    x = (255 * (np.clip(x, 0, 255) / 255) ** 0.9).astype(np.float32)
    pil = Image.fromarray(np.clip(x, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    noisy = np.asarray(pil, dtype=np.float64) + rng.normal(0, 4, img.shape)
    buf = io.BytesIO()
    Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8)).save(buf, "JPEG", quality=72)
    return np.asarray(Image.open(buf).convert("RGB"), dtype=np.uint8)


def _render(view: TilesSceneView, shot: DemoShot, size: tuple[int, int]) -> NDArray[np.uint8]:
    k = Intrinsics.from_35mm_equivalent(4000, 3000, FOCAL_35MM)
    k = Intrinsics.from_horizontal_fov(size[0], size[1], k.hfov_deg)
    return view.render(CameraPose.from_geodetic_hpr(shot.position, shot.hpr), k).image


def _exif(path: Path, shot: DemoShot, msl: float, rel: float) -> None:
    exe = shutil.which("exiftool")
    if exe is None:
        raise RuntimeError("exiftool is required to write demo metadata")
    g = shot.position
    args = [
        exe, "-q", "-overwrite_original",
        "-Make=DJI", "-Model=FC3582", f"-FocalLengthIn35mmFormat={FOCAL_35MM:.0f}", "-FocalLength=6.7",
        "-DateTimeOriginal=2026:11:20 10:30:00",
        f"-GPSLatitude={abs(g.lat)}", f"-GPSLatitudeRef={'N' if g.lat >= 0 else 'S'}",
        f"-GPSLongitude={abs(g.lon)}", f"-GPSLongitudeRef={'E' if g.lon >= 0 else 'W'}",
        f"-GPSAltitude={msl:.3f}", "-GPSAltitudeRef=0",
        f"-XMP-drone-dji:AbsoluteAltitude={msl:+.3f}", f"-XMP-drone-dji:RelativeAltitude={rel:+.3f}",
        f"-XMP-drone-dji:GimbalYawDegree={_signed_yaw(shot.hpr.heading):+.1f}",
        f"-XMP-drone-dji:GimbalPitchDegree={shot.hpr.pitch:+.1f}", f"-XMP-drone-dji:GimbalRollDegree={shot.hpr.roll:+.1f}",
        f"-XMP-drone-dji:FlightYawDegree={_signed_yaw(shot.hpr.heading):+.1f}",
        str(path),
    ]  # fmt: skip
    subprocess.run(args, check=True, capture_output=True)


def _signed_yaw(heading: float) -> float:
    return (heading + 180.0) % 360.0 - 180.0  # DJI reports yaw in -180..180


def _srt_time(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_demo_media(
    out_dir: Path,
    geoid: GeoidModel,
    cfg: SyntheticCityConfig | None = None,
    *,
    video_seconds: float = 12.0,
    fps: int = 10,
) -> dict[str, object]:
    cfg = cfg or SyntheticCityConfig()
    out_dir.mkdir(parents=True, exist_ok=True)
    tileset = out_dir / "tileset" / "tileset.json"
    if not tileset.is_file():
        write_synthetic_tileset(cfg, tileset.parent)
    frame = EnuFrame(cfg.origin)
    ground = cfg.origin.height
    n = geoid.undulation(cfg.origin.lat, cfg.origin.lon)
    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    truth: dict[str, object] = {}
    with scene.open(cfg.origin, 1500.0) as view:
        # --- photo -----------------------------------------------------------------
        eye = frame.local_to_geodetic(np.array([-210.0, -280.0, 165.0]))
        shot = DemoShot(eye, HeadingPitchRoll(36.0, -28.0, 0.0))
        image = _render(view, shot, PHOTO_SIZE)
        photo = out_dir / "DJI_0001.JPG"
        Image.fromarray(degrade(image, seed=1)).save(photo, quality=90)
        _exif(photo, shot, msl=eye.height - n, rel=eye.height - ground)
        Image.fromarray(degrade(image, seed=2)).save(out_dir / "no_metadata.jpg", quality=90)
        truth["photo"] = {"lat": eye.lat, "lon": eye.lon, "height": eye.height, "heading": 36.0, "pitch": -28.0}

        # --- flight video along an arc --------------------------------------------
        frames: list[NDArray[np.uint8]] = []
        srt: list[str] = []
        samples = int(video_seconds * fps)
        for i in range(samples):
            t = i / fps
            a = math.radians(200 + 70 * i / max(1, samples - 1))  # sweep around the centre
            r = 330.0
            local = np.array([r * math.sin(a), r * math.cos(a), 140.0 + 25 * i / samples])
            g = frame.local_to_geodetic(local)
            heading = (math.degrees(a) + 180.0) % 360.0  # look back towards the centre
            s = DemoShot(g, HeadingPitchRoll(heading, -24.0, 0.0))
            frames.append(_render(view, s, VIDEO_SIZE))
            rel = g.height - ground
            srt.append(
                f"{i + 1}\n{_srt_time(t)} --> {_srt_time(t + 1 / fps)}\n"
                f'<font size="28">FrameCnt: {i + 1}, DiffTime: {round(1000 / fps)}ms\n'
                f"2026-11-20 10:31:{int(t):02d}.{int((t % 1) * 1000):03d}\n"
                f"[iso: 100] [shutter: 1/1000.0] [fnum: 1.7] [ev: 0] [focal_len: {FOCAL_35MM:.2f}] "
                f"[latitude: {g.lat:.7f}] [longitude: {g.lon:.7f}] [rel_alt: {rel:.3f} abs_alt: {g.height - n:.3f}] "
                f"[gb_yaw: {_signed_yaw(heading):.1f} gb_pitch: -24.0 gb_roll: 0.0] </font>\n"
            )
    video = out_dir / "DJI_0002.MP4"
    _encode(frames, video, fps)
    (out_dir / "DJI_0002.SRT").write_text("\n".join(srt))
    shutil.copy(video, out_dir / "flight_no_telemetry.mp4")
    truth["video"] = {"seconds": video_seconds, "fps": fps, "samples": len(frames)}
    (out_dir / "truth.json").write_text(json.dumps(truth, indent=2))
    return truth


def _encode(frames: list[NDArray[np.uint8]], path: Path, fps: int) -> None:
    with av.open(str(path), mode="w") as container:
        stream = container.add_stream("libx264", rate=Fraction(fps, 1))
        stream.width, stream.height = frames[0].shape[1], frames[0].shape[0]
        stream.pix_fmt = "yuv420p"
        stream.options = {"crf": "23", "preset": "veryfast"}
        for img in frames:
            for packet in stream.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def write_eval_photos(out_dir: Path, geoid: GeoidModel, n: int = 20, seed: int = 11) -> Path:
    """Random drone-like shots over the synthetic city, each with DJI-style EXIF/XMP ground truth."""
    cfg = SyntheticCityConfig()
    out_dir.mkdir(parents=True, exist_ok=True)
    tileset = out_dir / "tileset" / "tileset.json"
    if not tileset.is_file():
        write_synthetic_tileset(cfg, tileset.parent)
    rng = np.random.default_rng(seed)
    frame = EnuFrame(cfg.origin.with_height(0.0))  # on the ellipsoid: local z is the camera's height
    ground = cfg.origin.height
    undulation = geoid.undulation(cfg.origin.lat, cfg.origin.lon)
    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    with scene.open(cfg.origin, 1500.0) as view:
        for i in range(n):
            # a camera 120-320 m from a target inside the city, 60-220 m up, looking at it
            target = np.array([rng.uniform(-200, 200), rng.uniform(-200, 200), 0.0])
            heading = float(rng.uniform(0, 360))
            dist = float(rng.uniform(120, 320))
            agl = float(rng.uniform(60, 220))
            eye = target - dist * np.array([math.sin(math.radians(heading)), math.cos(math.radians(heading)), 0.0])
            eye[2] = agl
            pitch = -math.degrees(math.atan2(agl, dist))
            g = frame.local_to_geodetic(np.array([eye[0], eye[1], ground + agl]))
            shot = DemoShot(g, HeadingPitchRoll(heading, pitch, 0.0))
            image = _render(view, shot, PHOTO_SIZE)
            path = out_dir / f"SYN_{i:04d}.JPG"
            Image.fromarray(degrade(image, seed=seed + i)).save(path, quality=90)
            _exif(path, shot, msl=g.height - undulation, rel=agl)
    return tileset
