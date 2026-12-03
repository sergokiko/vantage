"""Where to put virtual cameras when searching for the photo's viewpoint.

Drone photos of a landmark are usually taken from a few hundred metres away,
looking down at it. Around the anchor we place cameras on rings (azimuth x
distance x downward pitch), all looking at the anchor, ordered so that the most
typical drone viewpoints are tried first. With a prior pose (GPS, tracking), only
small perturbations around it are tried.

When the vision model said which way the camera faced (and roughly how high and how far
from its subject), a few dozen cameras are first placed where that puts it. The rings alone
miss photos whose subject is large: the geocoded point of a 500 m bridge may sit outside the
picture, and a camera aimed at it shows something else.

Zoomed-in skyline shots from kilometres away need another placement. The model's compass
direction is often 15-25 degrees off (London: it said 250 for 227, and 240 for 221), and at 1.8 km
that puts a camera 760 m to the side; turning it in place only swings a narrow view off the
subject. So far or narrow shots get cameras on an arc around the point the model's view is aimed
at, every 8 degrees up to 32 either way, at its distance and 25% nearer or 35% farther, all aimed
at that point, with the model's field of view.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from locator.domain.camera.conventions import HeadingPitchRoll, hpr_to_enu_rotation
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame
from locator.domain.localization.view_hints import ViewHints


@dataclass(frozen=True, slots=True)
class SearchGrid:
    azimuths: int = 12
    distances_m: tuple[float, ...] = (250.0, 450.0, 150.0, 750.0)
    pitches_deg: tuple[float, ...] = (-30.0, -45.0, -18.0, -65.0)
    min_clearance_m: float = 25.0


@dataclass(frozen=True, slots=True)
class HintGrid:
    distance_m: float = 250.0  # to the subject, when the model gave none
    pitch_deg: float = -25.0  # when the model gave no altitude
    shift_m: float = 100.0  # the placement is rough: also try this far to each side, nearer and farther
    heading_offsets_deg: tuple[float, ...] = (0.0, -15.0, 15.0)
    narrow_fov_deg: float = 45.0  # views at most this wide, or cameras this far, go on an arc:
    far_reach_m: float = 600.0
    arc_offsets_deg: tuple[float, ...] = (0.0, -8.0, 8.0, -16.0, 16.0, -24.0, 24.0, -32.0, 32.0)
    arc_distance_factors: tuple[float, ...] = (1.0, 0.75, 1.35)
    arc_pitch_offsets_deg: tuple[float, ...] = (0.0, 4.0)  # skyline shots are framed high
    pitch_offsets_deg: tuple[float, ...] = (0.0, 8.0, -10.0)
    landmark_reach_m: float = 2500.0  # landmarks farther from the subject belong to another guess
    min_clearance_m: float = 25.0


@dataclass(frozen=True, slots=True)
class SweepGrid:
    """The wide second search, run only when the first found nothing convincing."""

    azimuth_step_deg: float = 15.0  # all the way round the subject
    distance_factors: tuple[float, ...] = (1.0, 0.5, 2.0, 0.75, 1.5)  # of the model's distance...
    default_distances_m: tuple[float, ...] = (300.0, 600.0, 1200.0, 2400.0)  # ...or these without one
    zoomed_lenses_deg: tuple[float, ...] = (45.0, 28.0)  # besides the photo's own lens (and the model's)
    max_candidates: int = 240  # about a minute on a laptop CPU
    min_clearance_m: float = 25.0


@dataclass(frozen=True, slots=True)
class CandidateView:
    pose: CameraPose
    label: str
    hfov_deg: float | None = None  # render this wide; None: the photo's own lens prior


def _forward(heading_deg: float, pitch_deg: float) -> NDArray[np.float64]:
    h, p = math.radians(heading_deg), math.radians(pitch_deg)
    return np.array([math.sin(h) * math.cos(p), math.cos(h) * math.cos(p), math.sin(p)])


def ring_candidates(
    frame: EnuFrame,
    target_local: NDArray[np.float64],
    ground_z: float,
    grid: SearchGrid,
    preferred_heading: float | None = None,
) -> Iterator[CandidateView]:
    """Cameras looking at ``target_local``; typical distance/pitch combinations first."""
    step = 360.0 / grid.azimuths
    start = preferred_heading if preferred_heading is not None else 0.0
    headings = [(start + i * step) % 360.0 for i in range(grid.azimuths)]
    if preferred_heading is not None:  # alternate around the preferred direction
        order = sorted(range(grid.azimuths), key=lambda i: min(i, grid.azimuths - i))
        headings = [headings[i] for i in order]
    for d, p in itertools.product(grid.distances_m, grid.pitches_deg):
        for heading in headings:
            eye = np.asarray(target_local, dtype=np.float64) - d * _forward(heading, p)
            if eye[2] < ground_z + grid.min_clearance_m:
                continue
            rot = hpr_to_enu_rotation(HeadingPitchRoll(heading, p))
            yield CandidateView(CameraPose.from_local(frame, eye, rot), f"h{heading:.0f} p{p:.0f} d{d:.0f}")


def hinted_candidates(
    frame: EnuFrame,
    hints: ViewHints,
    subject_local: NDArray[np.float64],
    ground_z: float,
    grid: HintGrid | None = None,
) -> list[CandidateView]:
    """Cameras where the model's hints put the viewpoint, nearest variations first.

    The camera faces the model's heading, stands its distance short of the subject (along that
    heading) and is shifted sideways until the landmarks the model saw spread evenly to the left
    and right of the view. Nothing without a heading: the rings cover that case.
    """
    g = grid or HintGrid()
    if hints.heading_deg is None:
        return []
    h = math.radians(hints.heading_deg)
    fwd = np.array([math.sin(h), math.cos(h)])
    right = np.array([math.cos(h), -math.sin(h)])
    subject = np.asarray(subject_local[:2], dtype=np.float64)
    dist = hints.distance_m if hints.distance_m and hints.distance_m > 0 else g.distance_m
    alt = hints.altitude_m if hints.altitude_m and hints.altitude_m > 0 else dist * math.tan(math.radians(-g.pitch_deg))
    alt = max(alt, g.min_clearance_m)
    reach = math.sqrt(max(dist**2 - alt**2, (0.2 * dist) ** 2))  # the model may mean slant or ground distance
    along = float(subject @ fwd) - reach
    seen = [
        p
        for p in (frame.geodetic_to_local(lm)[:2] for lm in hints.landmarks)
        if float(np.linalg.norm(p - subject)) <= g.landmark_reach_m
    ]
    side = _centred_side(np.array(seen) if seen else subject[None, :], along, fwd, right)
    pitch = -math.degrees(math.atan2(alt, reach))
    fov = hints.hfov_deg
    if reach >= g.far_reach_m or (fov is not None and fov <= g.narrow_fov_deg):
        look_at = (along + reach) * fwd + side * right
        return _on_arc(frame, look_at, hints.heading_deg, reach, alt, ground_z, fov, g)

    shifts = ((0.0, 0.0), (-g.shift_m, 0.0), (g.shift_m, 0.0), (0.0, -g.shift_m), (0.0, g.shift_m))
    combos = sorted(
        itertools.product(range(len(shifts)), g.heading_offsets_deg, g.pitch_offsets_deg),
        key=lambda c: (c[0] > 0) + abs(c[1]) / 15.0 + abs(c[2]) / 8.0,
    )
    out = []
    for i, dh, dp in combos:
        ds, da = shifts[i]
        xy = (along + da) * fwd + (side + ds) * right
        eye = np.array([xy[0], xy[1], ground_z + alt])
        hpr = HeadingPitchRoll((hints.heading_deg + dh) % 360.0, float(np.clip(pitch + dp, -85.0, -3.0)))
        rot = hpr_to_enu_rotation(hpr)
        label = f"hint h{hpr.heading:.0f} p{hpr.pitch:.0f} shift {ds:+.0f}/{da:+.0f}"
        if fov is not None:
            label += f" fov {fov:.0f}"
        out.append(CandidateView(CameraPose.from_local(frame, eye, rot), label, fov))
    return out


def _on_arc(
    frame: EnuFrame,
    look_at: NDArray[np.float64],
    heading_deg: float,
    reach: float,
    alt: float,
    ground_z: float,
    fov: float | None,
    g: HintGrid,
) -> list[CandidateView]:
    """Cameras around ``look_at`` (ground plane), each aimed at it: the model's direction first."""
    combos = sorted(
        itertools.product(g.arc_offsets_deg, g.arc_distance_factors, g.arc_pitch_offsets_deg),
        key=lambda c: abs(c[0]) / 8.0 + abs(math.log(c[1])) / 0.3 + c[2] / 8.0,
    )
    out = []
    for da, factor, dp in combos:
        heading = heading_deg + da
        h = math.radians(heading)
        distance = reach * factor
        xy = np.asarray(look_at, dtype=np.float64) - distance * np.array([math.sin(h), math.cos(h)])
        eye = np.array([xy[0], xy[1], ground_z + alt])
        pitch = float(np.clip(-math.degrees(math.atan2(alt, distance)) + dp, -60.0, 3.0))
        hpr = HeadingPitchRoll(heading % 360.0, pitch)
        label = f"hint arc {da:+.0f} d{distance:.0f} p{pitch:.0f}" + (f" fov {fov:.0f}" if fov is not None else "")
        out.append(CandidateView(CameraPose.from_local(frame, eye, hpr_to_enu_rotation(hpr)), label, fov))
    return out


def _centred_side(
    points: NDArray[np.float64], along: float, fwd: NDArray[np.float64], right: NDArray[np.float64]
) -> float:
    """Sideways camera position at which the points ahead of it have a median bearing of zero."""
    ahead = points @ fwd - along
    lateral = points @ right
    front = ahead > 30.0
    if not front.any():
        return float(np.median(lateral))
    ahead, lateral = ahead[front], lateral[front]
    lo, hi = float(lateral.min()) - 1.0, float(lateral.max()) + 1.0
    for _ in range(40):  # each bearing falls as the camera moves right, so the median does too
        mid = (lo + hi) / 2.0
        if float(np.median(np.arctan2(lateral - mid, ahead))) > 0.0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def perturbations(prior: CameraPose, frame: EnuFrame) -> Iterator[CandidateView]:
    """Small yaw/pitch offsets around a prior pose (GPS heading errors are a few degrees)."""
    yield CandidateView(prior, "prior")
    hpr = prior.hpr()
    position, _ = prior.in_frame(frame)
    for dh, dp in ((10, 0), (-10, 0), (0, 8), (0, -8), (20, 0), (-20, 0)):
        rot = hpr_to_enu_rotation(HeadingPitchRoll(hpr.heading + dh, hpr.pitch + dp, hpr.roll))
        r_ecef = frame.local_rotation_to_ecef(rot)
        # keep the camera where it is; only the viewing direction changes (frame ≈ camera ENU nearby)
        yield CandidateView(CameraPose(frame.local_to_ecef(position), r_ecef), f"prior Δh{dh} Δp{dp}")


def sweep_candidates(
    frame: EnuFrame,
    target_local: NDArray[np.float64],
    ground_z: float,
    hints: ViewHints | None,
    grid: SweepGrid | None = None,
) -> list[CandidateView]:
    """Cameras all around the subject, nearer and farther than the model said, with other lenses.

    For when the first search found nothing: the model's direction can be more than 32 degrees off,
    its distance more than a third, its lens wrong, or it gave none of them. Each camera is aimed at
    the subject. The likeliest come first (near the model's direction, distance and lens), capped.
    """
    g = grid or SweepGrid()
    hint_dist = hints.distance_m if hints is not None and hints.distance_m else None
    distances = [hint_dist * f for f in g.distance_factors] if hint_dist else list(g.default_distances_m)
    hint_heading = hints.heading_deg if hints is not None else None
    lenses: list[float | None] = [None, *g.zoomed_lenses_deg]
    if hints is not None and hints.hfov_deg is not None:
        lenses = [hints.hfov_deg, *lenses]
    lenses = list(dict.fromkeys(lenses))
    headings = [i * g.azimuth_step_deg for i in range(round(360.0 / g.azimuth_step_deg))]
    target = np.asarray(target_local, dtype=np.float64)

    def priority(heading: float, distance: float, lens_rank: int) -> float:
        off = 0.0 if hint_heading is None else abs((heading - hint_heading + 180.0) % 360.0 - 180.0) / 30.0
        far = abs(math.log(distance / hint_dist)) / 0.4 if hint_dist else distances.index(distance) * 0.5
        return off + far + lens_rank * 0.75

    combos = sorted(
        itertools.product(headings, distances, range(len(lenses))), key=lambda c: priority(c[0], c[1], c[2])
    )
    out: list[CandidateView] = []
    for heading, distance, lens_rank in combos:
        if len(out) >= g.max_candidates:
            break
        altitude = hints.altitude_m if hints is not None and hints.altitude_m else min(400.0, max(60.0, 0.3 * distance))
        h = math.radians(heading)
        eye = np.array([target[0] - distance * math.sin(h), target[1] - distance * math.cos(h), ground_z + altitude])
        if eye[2] < ground_z + g.min_clearance_m:
            continue
        pitch = -math.degrees(math.atan2(eye[2] - target[2], distance))
        lens = lenses[lens_rank]
        hpr = HeadingPitchRoll(heading, float(np.clip(pitch, -85.0, 3.0)))
        label = f"wide h{heading:.0f} d{distance:.0f} p{hpr.pitch:.0f}" + (f" fov {lens:.0f}" if lens else "")
        out.append(CandidateView(CameraPose.from_local(frame, eye, hpr_to_enu_rotation(hpr)), label, lens))
    return out
