"""Parser for the subtitle-style flight logs DJI drones write next to each video.

Two layouts exist in the wild:

* bracketed key/values (Mini 2/3/4, Air 2S, Mavic 3, ...)::

    [iso: 100] [focal_len: 24.00] [latitude: 47.073123] [longitude: 15.437541] [rel_alt: 50.300 abs_alt: 412.513]

  (some firmware spells it ``longtitude``; newer firmware may add ``gb_yaw``/``gb_pitch``/``gb_roll``).
  Some firmware (Air 2S, Mavic Air 2) writes the lens values as integers scaled up: ``[fnum : 280]`` is
  f/2.8 and ``[focal_len : 220]`` is 22 mm.

* legacy free text (Phantom 4, Mavic Pro / Mavic 2)::

    GPS(149.0251,-20.2533,16) BAROMETER:1.9          <- lon, lat, satellites
    GPS (8.6223, 49.3721, 19), D 10.12m, H 4.50m     <- lon, lat, satellites; H = height above take-off
"""

from __future__ import annotations

import re
from pathlib import Path

from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.media.capture import AltitudeReference, ReportedAltitude, TelemetrySample

_TIME = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->")
_TAG = re.compile(r"<[^>]+>")
_NUM = r"[-+]?\d+(?:\.\d+)?"
_KV = re.compile(rf"([a-z_]+)\s*:\s*({_NUM})", re.IGNORECASE)
_LEGACY_GPS = re.compile(rf"GPS\s*\(\s*({_NUM})\s*,\s*({_NUM})\s*(?:,\s*({_NUM}))?\s*\)", re.IGNORECASE)
_LEGACY_BARO = re.compile(rf"BAROMETER\s*:?\s*({_NUM})", re.IGNORECASE)
_LEGACY_H = re.compile(rf"(?:^|[\s,])H\s+({_NUM})\s*m", re.IGNORECASE)
SCALED_FNUM = 100.0  # no drone lens is f/100: an f-number this large is f/2.8 written as 280


class DjiSrtReader:
    def read(self, path: Path) -> tuple[TelemetrySample, ...]:
        text = path.read_text(encoding="utf-8", errors="replace")
        return parse_dji_srt(text)


def parse_dji_srt(text: str) -> tuple[TelemetrySample, ...]:
    samples: list[TelemetrySample] = []
    for block in re.split(r"\r?\n\s*\r?\n", text.strip()):
        sample = _parse_block(block)
        if sample is not None:
            samples.append(sample)
    samples.sort(key=lambda s: s.t)
    return _drop_duplicate_times(samples)


def _parse_block(block: str) -> TelemetrySample | None:
    m = _TIME.search(block)
    if m is None:
        return None
    h, mi, s, ms = m.groups()
    t = int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / (10 ** len(ms))
    body = _TAG.sub(" ", block[m.end() :])

    values = {k.lower(): float(v) for k, v in _KV.findall(body)}
    lat = values.get("latitude")
    lon = values.get("longitude", values.get("longtitude"))
    altitudes: list[ReportedAltitude] = []
    if lat is not None and lon is not None:
        if "abs_alt" in values:
            altitudes.append(ReportedAltitude(values["abs_alt"], AltitudeReference.MEAN_SEA_LEVEL, "SRT abs_alt"))
        if "rel_alt" in values:
            altitudes.append(ReportedAltitude(values["rel_alt"], AltitudeReference.TAKEOFF, "SRT rel_alt"))
        gimbal = None
        if "gb_yaw" in values and "gb_pitch" in values:
            gimbal = HeadingPitchRoll(values["gb_yaw"] % 360.0, values["gb_pitch"], values.get("gb_roll", 0.0))
        focal = values.get("focal_len")
        if focal is not None and values.get("fnum", 0.0) >= SCALED_FNUM:
            focal /= 10.0  # the scaled layout: focal length x10 beside f-number x100
        return _valid(TelemetrySample(t, lat, lon, tuple(altitudes), gimbal, focal if focal and focal > 0 else None))

    legacy = _LEGACY_GPS.search(body)
    if legacy is None:
        return None
    lon, lat = float(legacy.group(1)), float(legacy.group(2))
    rel = _LEGACY_H.search(body) or _LEGACY_BARO.search(body)
    if rel is not None:
        altitudes.append(ReportedAltitude(float(rel.group(1)), AltitudeReference.TAKEOFF, "SRT barometer"))
    return _valid(TelemetrySample(t, lat, lon, tuple(altitudes)))


def _valid(sample: TelemetrySample) -> TelemetrySample | None:
    if not (-90 <= sample.lat <= 90 and -180 <= sample.lon <= 180):
        return None
    if sample.lat == 0.0 and sample.lon == 0.0:  # no GNSS fix yet
        return None
    return sample


def _drop_duplicate_times(samples: list[TelemetrySample]) -> tuple[TelemetrySample, ...]:
    out: list[TelemetrySample] = []
    for s in samples:
        if out and abs(out[-1].t - s.t) < 1e-6:
            continue
        out.append(s)
    return tuple(out)
