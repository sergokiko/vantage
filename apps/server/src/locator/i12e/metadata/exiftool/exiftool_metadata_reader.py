"""Reads photo/video metadata through ExifTool, the most complete reader for drone files.

ExifTool decodes DJI's ``drone-dji`` XMP namespace and, with ``-ee3``, the timed
telemetry some drones embed in their MP4s (DJI protobuf, GoPro GPMF, CAMM...).
The JSON → domain mapping is a pure function so it can be tested on fixtures.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from locator.core.errors import AppError
from locator.domain.camera.conventions import from_dji_gimbal
from locator.domain.media.capture import AltitudeReference, CaptureMetadata, ReportedAltitude, TelemetrySample


class MetadataReadError(AppError):
    code = "metadata_unreadable"


class ExifToolMetadataReader:
    def __init__(self, executable: str = "exiftool", timeout_s: float = 120.0) -> None:
        resolved = shutil.which(executable)
        if resolved is None:
            raise MetadataReadError(f"ExifTool not found ({executable}); install it with `brew install exiftool`")
        self._exe = resolved
        self._timeout = timeout_s

    def read(self, path: Path) -> CaptureMetadata:
        main = self._run(["-j", "-n", "-G1", "-a", "-api", "LargeFileSupport=1", str(path)])
        record = main[0] if main else {}
        docs: list[dict[str, Any]] = []
        if _looks_like_video(record):
            embedded = self._run(["-j", "-n", "-G3", "-ee3", "-api", "LargeFileSupport=1", str(path)])
            docs = _split_documents(embedded[0] if embedded else {})
        return map_exiftool_record(record, docs)

    def _run(self, args: list[str]) -> list[dict[str, Any]]:
        try:
            out = subprocess.run([self._exe, *args], capture_output=True, timeout=self._timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise MetadataReadError("reading metadata timed out") from exc
        if not out.stdout.strip():
            return []
        try:
            data = json.loads(out.stdout)
        except json.JSONDecodeError as exc:
            raise MetadataReadError("ExifTool returned unreadable output") from exc
        return data if isinstance(data, list) else []


# ---------------------------------------------------------------------- mapping
def _tag(record: Mapping[str, Any], *names: str) -> Any:
    """First value whose tag name (ignoring the group prefix) matches, in name order."""
    by_name: dict[str, Any] = {}
    for key, value in record.items():
        name = key.split(":", 1)[-1].lower()
        by_name.setdefault(name, value)
    for n in names:
        if ":" in n:
            if n in record:
                return record[n]
            continue
        if n.lower() in by_name:
            return by_name[n.lower()]
    return None


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"[-+]?\d+(?:\.\d+)?", value)
        return float(m.group(0)) if m else None
    return None


def _int(value: Any) -> int | None:
    n = _num(value)
    return int(n) if n is not None and n > 0 else None


def _datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y:%m:%d %H:%M:%S%z", "%Y:%m:%d %H:%M:%S.%f"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    return None


def _signed(record: Mapping[str, Any], value_tag: str, ref_tag: str, negative_ref: str) -> float | None:
    value = _num(record.get(value_tag))
    if value is None:
        return None
    ref = record.get(ref_tag)
    if isinstance(ref, str) and ref.upper().startswith(negative_ref):
        value = -abs(value)
    return value


def _position(record: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """Signed lat/lon. Order matters: plain EXIF GPS values are unsigned and need their N/S/E/W refs."""
    lat = _num(record.get("Composite:GPSLatitude"))
    lon = _num(record.get("Composite:GPSLongitude"))
    if lat is None or lon is None:
        lat = _signed(record, "GPS:GPSLatitude", "GPS:GPSLatitudeRef", "S")
        lon = _signed(record, "GPS:GPSLongitude", "GPS:GPSLongitudeRef", "W")
    if lat is None or lon is None:  # DJI XMP stores signed values (and sometimes misspells longitude)
        lat = _num(record.get("XMP-drone-dji:GpsLatitude"))
        lon = _num(record.get("XMP-drone-dji:GpsLongitude", record.get("XMP-drone-dji:GpsLongtitude")))
    if (lat is None or lon is None) and isinstance(record.get("UserData:GPSCoordinates"), str):
        parts = [_num(p) for p in str(record["UserData:GPSCoordinates"]).replace(",", " ").split()]
        if len(parts) >= 2:
            lat, lon = parts[0], parts[1]
    return lat, lon


def _altitudes(record: Mapping[str, Any]) -> tuple[ReportedAltitude, ...]:
    out: list[ReportedAltitude] = []
    absolute = _num(_tag(record, "XMP-drone-dji:AbsoluteAltitude", "AbsoluteAltitude"))
    if absolute is not None:
        out.append(ReportedAltitude(absolute, AltitudeReference.MEAN_SEA_LEVEL, "XMP drone-dji:AbsoluteAltitude"))
    else:
        gps_alt = _num(record.get("GPS:GPSAltitude", record.get("Composite:GPSAltitude")))
        if gps_alt is not None:
            if _num(record.get("GPS:GPSAltitudeRef")) == 1:
                gps_alt = -gps_alt
            out.append(ReportedAltitude(gps_alt, AltitudeReference.MEAN_SEA_LEVEL, "EXIF GPSAltitude"))
    relative = _num(_tag(record, "XMP-drone-dji:RelativeAltitude", "RelativeAltitude"))
    if relative is not None:
        out.append(ReportedAltitude(relative, AltitudeReference.TAKEOFF, "XMP drone-dji:RelativeAltitude"))
    return tuple(out)


def map_exiftool_record(record: Mapping[str, Any], documents: Iterable[Mapping[str, Any]] = ()) -> CaptureMetadata:
    lat, lon = _position(record)
    yaw = _num(_tag(record, "GimbalYawDegree"))
    pitch = _num(_tag(record, "GimbalPitchDegree"))
    roll = _num(_tag(record, "GimbalRollDegree")) or 0.0
    # Exactly 0/0/0 is what some editors and firmware write when the gimbal state is unknown; a real
    # shot is never exactly level, due north and unrolled at once (seen on Wikimedia Commons uploads).
    placeholder = yaw == 0.0 and pitch == 0.0 and roll == 0.0
    gimbal = from_dji_gimbal(yaw, pitch, roll) if yaw is not None and pitch is not None and not placeholder else None

    width = _int(_tag(record, "File:ImageWidth", "ExifIFD:ExifImageWidth", "ImageWidth", "SourceImageWidth"))
    height = _int(_tag(record, "File:ImageHeight", "ExifIFD:ExifImageHeight", "ImageHeight", "SourceImageHeight"))
    rotation = _num(_tag(record, "Rotation"))
    if width and height and rotation in (90.0, 270.0):
        width, height = height, width

    telemetry = tuple(s for s in (_document_sample(d) for d in documents) if s is not None)
    return CaptureMetadata(
        make=_str(_tag(record, "Make")),
        model=_str(_tag(record, "Model", "CameraModelName")),
        width=width,
        height=height,
        duration_s=_num(_tag(record, "QuickTime:Duration", "Duration")),
        captured_at=_datetime(_tag(record, "DateTimeOriginal", "CreateDate")),
        lat=lat,
        lon=lon,
        altitudes=_altitudes(record) if lat is not None else (),
        gimbal=gimbal,
        flight_yaw=_num(_tag(record, "FlightYawDegree")),
        focal_35mm=_num(_tag(record, "FocalLengthIn35mmFormat", "FocalLengthIn35mmFilm")),
        focal_mm=_num(_tag(record, "FocalLength")),
        telemetry=_dedupe(telemetry),
    )


def _str(value: Any) -> str | None:
    return str(value).strip() if value not in (None, "") else None


def _looks_like_video(record: Mapping[str, Any]) -> bool:
    mime = str(record.get("File:MIMEType", "")).lower()
    return mime.startswith("video/") or any(k.startswith(("QuickTime:", "Track1:")) for k in record)


def _split_documents(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """``-G3`` prefixes embedded samples with ``DocN:``; regroup them per sample."""
    docs: dict[int, dict[str, Any]] = defaultdict(dict)
    for key, value in record.items():
        m = re.match(r"Doc(\d+)(?:-\d+)?:(.+)", key)
        if m:
            docs[int(m.group(1))][m.group(2)] = value
    return [docs[i] for i in sorted(docs)]


def _document_sample(doc: Mapping[str, Any]) -> TelemetrySample | None:
    lat = _num(_tag(doc, "GPSLatitude", "Latitude"))
    lon = _num(_tag(doc, "GPSLongitude", "Longitude"))
    t = _num(_tag(doc, "SampleTime"))
    if lat is None or lon is None or t is None or (lat == 0 and lon == 0):
        return None
    altitudes: list[ReportedAltitude] = []
    absolute = _num(_tag(doc, "AbsoluteAltitude", "GPSAltitude"))
    if absolute is not None:
        altitudes.append(ReportedAltitude(absolute, AltitudeReference.MEAN_SEA_LEVEL, "embedded telemetry"))
    relative = _num(_tag(doc, "RelativeAltitude"))
    if relative is not None:
        altitudes.append(ReportedAltitude(relative, AltitudeReference.TAKEOFF, "embedded telemetry"))
    yaw, pitch = _num(_tag(doc, "GimbalYaw", "GimbalYawDegree")), _num(_tag(doc, "GimbalPitch", "GimbalPitchDegree"))
    gimbal = (
        from_dji_gimbal(yaw, pitch, _num(_tag(doc, "GimbalRoll", "GimbalRollDegree")) or 0.0)
        if yaw is not None and pitch is not None
        else None
    )
    return TelemetrySample(t, lat, lon, tuple(altitudes), gimbal)


def _dedupe(samples: tuple[TelemetrySample, ...]) -> tuple[TelemetrySample, ...]:
    out: list[TelemetrySample] = []
    for s in sorted(samples, key=lambda s: s.t):
        if out and abs(out[-1].t - s.t) < 1e-6:
            continue
        out.append(s)
    return tuple(out)
