"""A procedural, texture-rich city written as a real OGC 3D Tiles tileset.

Used by the golden pipeline test (known ground truth, no network) and by demo mode,
where the browser's Cesium loads the same tileset the backend renders. Two levels of
detail exist: a coarse root (textures downsampled) and full-resolution children, so
tests can render the query and the reference views at different LODs.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFilter

from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.i12e.tiles.synthetic.glb_writer import GlbPrimitive, write_glb

CELL = 128  # atlas cell size in pixels, one per building face


@dataclass(frozen=True, slots=True)
class SyntheticCityConfig:
    origin: Geodetic = field(
        default_factory=lambda: Geodetic(48.20849, 16.37208, 171.0)
    )  # Vienna's Stephansplatz, on the ellipsoid
    size_m: float = 640.0
    block_m: float = 80.0
    street_m: float = 16.0
    seed: int = 7
    ground_px: int = 2048
    tiles_per_side: int = 2


@dataclass(frozen=True, slots=True)
class Building:
    x0: float
    y0: float
    x1: float
    y1: float
    height: float
    hue: int


def generate_buildings(cfg: SyntheticCityConfig) -> list[Building]:
    rng = np.random.default_rng(cfg.seed)
    half = cfg.size_m / 2
    out: list[Building] = []
    pitch = cfg.block_m + cfg.street_m
    n = int(cfg.size_m // pitch)
    for bx in range(n):
        for by in range(n):
            bx0 = -half + cfg.street_m / 2 + bx * pitch
            by0 = -half + cfg.street_m / 2 + by * pitch
            # split each block into 1-4 lots
            splits_x = int(rng.integers(1, 3))
            splits_y = int(rng.integers(1, 3))
            lw, lh = cfg.block_m / splits_x, cfg.block_m / splits_y
            for i in range(splits_x):
                for j in range(splits_y):
                    if rng.random() < 0.12:
                        continue  # an empty lot / plaza
                    inset = rng.uniform(1.5, 5.0)
                    tall = rng.random() < 0.15
                    height = float(rng.uniform(45, 95) if tall else rng.uniform(10, 38))
                    out.append(
                        Building(
                            bx0 + i * lw + inset,
                            by0 + j * lh + inset,
                            bx0 + (i + 1) * lw - inset,
                            by0 + (j + 1) * lh - inset,
                            height,
                            int(rng.integers(0, 360)),
                        )
                    )
    return out


# ---------------------------------------------------------------- textures
def _hsv(h: int, s: float, v: float) -> tuple[int, int, int]:
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
    r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h // 60) % 6]
    return int((r + m) * 255), int((g + m) * 255), int((b + m) * 255)


def _noise(rng: np.random.Generator, shape: tuple[int, int], scale: int, amp: float) -> NDArray[np.float32]:
    coarse = rng.normal(0, 1, (max(2, shape[0] // scale), max(2, shape[1] // scale))).astype(np.float32)
    img = Image.fromarray(coarse).resize((shape[1], shape[0]), Image.Resampling.BICUBIC)
    return np.asarray(img, dtype=np.float32) * amp


def _facade(rng: np.random.Generator, b: Building, face: int) -> NDArray[np.uint8]:
    base = _hsv((b.hue + face * 7) % 360, float(rng.uniform(0.15, 0.45)), float(rng.uniform(0.55, 0.85)))
    img = Image.new("RGB", (CELL, CELL), base)
    d = ImageDraw.Draw(img)
    cols, rows = int(rng.integers(3, 8)), int(rng.integers(4, 10))
    win = _hsv(int(rng.integers(180, 240)), 0.3, float(rng.uniform(0.2, 0.45)))
    for c in range(cols):
        for r in range(rows):
            if rng.random() < 0.07:
                continue
            x0 = int((c + 0.2) * CELL / cols)
            y0 = int((r + 0.25) * CELL / rows)
            x1 = int((c + 0.8) * CELL / cols)
            y1 = int((r + 0.75) * CELL / rows)
            lit = rng.random() < 0.15
            d.rectangle([x0, y0, x1, y1], fill=(230, 210, 140) if lit else win)
    if rng.random() < 0.5:  # a sign or awning near street level
        d.rectangle([4, CELL - 18, CELL - 4, CELL - 8], fill=_hsv(int(rng.integers(0, 360)), 0.8, 0.8))
    arr = np.asarray(img, dtype=np.float32) + _noise(rng, (CELL, CELL), 8, 10.0)[..., None]
    return np.asarray(np.clip(arr, 0, 255), dtype=np.uint8)


def _roof(rng: np.random.Generator) -> NDArray[np.uint8]:
    tone = int(rng.integers(70, 150))
    img = Image.new("RGB", (CELL, CELL), (tone, tone, tone + 5))
    d = ImageDraw.Draw(img)
    for _ in range(int(rng.integers(2, 7))):  # HVAC boxes, skylights
        x, y = int(rng.integers(5, CELL - 30)), int(rng.integers(5, CELL - 30))
        w, h = int(rng.integers(8, 26)), int(rng.integers(8, 26))
        shade = int(rng.integers(40, 230))
        d.rectangle([x, y, x + w, y + h], fill=(shade, shade, shade))
    arr = np.asarray(img, dtype=np.float32) + _noise(rng, (CELL, CELL), 6, 12.0)[..., None]
    return np.asarray(np.clip(arr, 0, 255), dtype=np.uint8)


def _ground_texture(cfg: SyntheticCityConfig, rng: np.random.Generator) -> NDArray[np.uint8]:
    px = cfg.ground_px
    m2px = px / cfg.size_m
    img = Image.new("RGB", (px, px), (88, 92, 86))  # asphalt
    d = ImageDraw.Draw(img)
    half = cfg.size_m / 2
    pitch = cfg.block_m + cfg.street_m
    n = int(cfg.size_m // pitch)

    def to_px(x: float, y: float) -> tuple[int, int]:
        return int((x + half) * m2px), int((half - y) * m2px)  # image row 0 = north

    for bx in range(n):
        for by in range(n):
            x0 = -half + cfg.street_m / 2 + bx * pitch
            y0 = -half + cfg.street_m / 2 + by * pitch
            p0 = to_px(x0 - 2, y0 + cfg.block_m + 2)
            p1 = to_px(x0 + cfg.block_m + 2, y0 - 2)
            d.rectangle([p0, p1], fill=(150, 146, 138))  # sidewalk
            p0 = to_px(x0, y0 + cfg.block_m)
            p1 = to_px(x0 + cfg.block_m, y0)
            green = rng.random() < 0.3
            d.rectangle([p0, p1], fill=(70, 120, 60) if green else (120, 118, 112))
    # lane markings and parked cars
    for k in range(n + 1):
        c = -half + k * pitch
        for t in np.arange(-half, half, 6.0):
            a, b = to_px(c - 0.15, t), to_px(c + 0.15, t + 3.0)
            d.rectangle([min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])], fill=(235, 235, 220))
            a, b = to_px(t, c - 0.15), to_px(t + 3.0, c + 0.15)
            d.rectangle([min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])], fill=(235, 235, 220))
    for _ in range(900):
        k = int(rng.integers(0, n + 1))
        along = float(rng.uniform(-half, half))
        side = float(rng.choice([-5.0, 5.0]))
        colour = _hsv(int(rng.integers(0, 360)), float(rng.uniform(0.2, 0.9)), float(rng.uniform(0.3, 0.95)))
        c = -half + k * pitch + side
        if rng.random() < 0.5:
            a, b = to_px(c - 0.9, along), to_px(c + 0.9, along + 4.2)
        else:
            a, b = to_px(along, c - 0.9), to_px(along + 4.2, c + 0.9)
        d.rectangle([min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])], fill=colour)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    arr = np.asarray(img, dtype=np.float32) + _noise(rng, (px, px), 16, 9.0)[..., None]
    return np.asarray(np.clip(arr, 0, 255), dtype=np.uint8)


# ---------------------------------------------------------------- geometry
def _ground_primitive(
    cfg: SyntheticCityConfig, tex: NDArray[np.uint8], bounds: tuple[float, float, float, float]
) -> GlbPrimitive:
    x0, y0, x1, y1 = bounds
    half = cfg.size_m / 2
    pos = np.array([[x0, y0, 0], [x1, y0, 0], [x1, y1, 0], [x0, y1, 0]], dtype=np.float64)
    uv = np.array([[(x + half) / cfg.size_m, (half - y) / cfg.size_m] for x, y, _ in pos], dtype=np.float64)
    return GlbPrimitive(pos, uv, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32), tex)


def _buildings_primitive(buildings: list[Building], rng: np.random.Generator) -> GlbPrimitive | None:
    if not buildings:
        return None
    faces_needed = len(buildings) * 5
    per_row = max(1, math.ceil(math.sqrt(faces_needed)))
    atlas = np.zeros((per_row * CELL, per_row * CELL, 3), dtype=np.uint8)
    positions: list[list[float]] = []
    uvs: list[list[float]] = []
    indices: list[list[int]] = []
    slot = 0

    def place(img: NDArray[np.uint8]) -> tuple[float, float, float, float]:
        nonlocal slot
        r, c = divmod(slot, per_row)
        atlas[r * CELL : (r + 1) * CELL, c * CELL : (c + 1) * CELL] = img
        slot += 1
        size = per_row * CELL
        pad = 0.5  # keep bilinear sampling inside the cell
        return (
            (c * CELL + pad) / size,
            (r * CELL + pad) / size,
            ((c + 1) * CELL - pad) / size,
            ((r + 1) * CELL - pad) / size,
        )

    def quad(corners: list[tuple[float, float, float]], cell: tuple[float, float, float, float]) -> None:
        u0, v0, u1, v1 = cell
        base = len(positions)
        positions.extend([list(p) for p in corners])
        uvs.extend([[u0, v1], [u1, v1], [u1, v0], [u0, v0]])  # bottom-left, bottom-right, top-right, top-left
        indices.extend([[base, base + 1, base + 2], [base, base + 2, base + 3]])

    for b in buildings:
        h = b.height
        walls = [
            [(b.x0, b.y0, 0), (b.x1, b.y0, 0), (b.x1, b.y0, h), (b.x0, b.y0, h)],  # south
            [(b.x1, b.y0, 0), (b.x1, b.y1, 0), (b.x1, b.y1, h), (b.x1, b.y0, h)],  # east
            [(b.x1, b.y1, 0), (b.x0, b.y1, 0), (b.x0, b.y1, h), (b.x1, b.y1, h)],  # north
            [(b.x0, b.y1, 0), (b.x0, b.y0, 0), (b.x0, b.y0, h), (b.x0, b.y1, h)],  # west
        ]
        for i, wall in enumerate(walls):
            quad(wall, place(_facade(rng, b, i)))
        quad([(b.x0, b.y0, h), (b.x1, b.y0, h), (b.x1, b.y1, h), (b.x0, b.y1, h)], place(_roof(rng)))
    return GlbPrimitive(
        np.asarray(positions, dtype=np.float64),
        np.asarray(uvs, dtype=np.float64),
        np.asarray(indices, dtype=np.uint32),
        atlas,
    )


def _downsample(img: NDArray[np.uint8], factor: int) -> NDArray[np.uint8]:
    h, w = img.shape[:2]
    small = Image.fromarray(img).resize((max(1, w // factor), max(1, h // factor)), Image.Resampling.BOX)
    return np.asarray(small, dtype=np.uint8)


def _column_major(m: NDArray[np.float64]) -> list[float]:
    return [float(v) for v in m.T.reshape(-1)]


def write_synthetic_tileset(cfg: SyntheticCityConfig, out_dir: Path) -> Path:
    """Writes ``tileset.json`` plus GLBs. Geometry is in the ENU frame at ``cfg.origin``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(cfg.seed)
    buildings = generate_buildings(cfg)
    ground = _ground_texture(cfg, rng)
    half = cfg.size_m / 2
    max_h = max((b.height for b in buildings), default=10.0)

    # Leaves: full-resolution quadrants.
    n = cfg.tiles_per_side
    step = cfg.size_m / n
    children = []
    tex_rng = np.random.default_rng(cfg.seed + 1)
    all_building_prims = []
    for i in range(n):
        for j in range(n):
            x0, y0 = -half + i * step, -half + j * step
            x1, y1 = x0 + step, y0 + step
            mine = [b for b in buildings if x0 <= (b.x0 + b.x1) / 2 < x1 and y0 <= (b.y0 + b.y1) / 2 < y1]
            prims = [_ground_primitive(cfg, ground, (x0, y0, x1, y1))]
            bprim = _buildings_primitive(mine, tex_rng)
            if bprim is not None:
                prims.append(bprim)
                all_building_prims.append(bprim)
            name = f"tile_{i}_{j}.glb"
            (out_dir / name).write_bytes(write_glb(prims))
            children.append(
                {
                    "boundingVolume": {
                        "box": [
                            (x0 + x1) / 2,
                            (y0 + y1) / 2,
                            max_h / 2,
                            step / 2,
                            0,
                            0,
                            0,
                            step / 2,
                            0,
                            0,
                            0,
                            max_h / 2 + 1,
                        ]
                    },
                    "geometricError": 0.0,
                    "content": {"uri": name},
                }
            )

    # Root: the whole city with 4x-downsampled textures - a genuinely coarser LOD.
    root_prims = [_ground_primitive(cfg, _downsample(ground, 4), (-half, -half, half, half))]
    for p in all_building_prims:
        root_prims.append(GlbPrimitive(p.positions, p.uvs, p.indices, _downsample(p.texture, 4)))
    (out_dir / "root.glb").write_bytes(write_glb(root_prims))

    transform = np.eye(4)
    frame = EnuFrame(cfg.origin)
    transform[:3, :3] = frame.rotation
    transform[:3, 3] = frame.origin_ecef
    tileset = {
        "asset": {"version": "1.1", "generator": "drone-locator synthetic city"},
        "geometricError": 64.0,
        "root": {
            "transform": _column_major(transform),
            "boundingVolume": {"box": [0, 0, max_h / 2, half, 0, 0, 0, half, 0, 0, 0, max_h / 2 + 1]},
            "geometricError": 6.0,
            "refine": "REPLACE",
            "content": {"uri": "root.glb"},
            "children": children,
        },
    }
    path = out_dir / "tileset.json"
    path.write_text(json.dumps(tileset, indent=1))
    return path
