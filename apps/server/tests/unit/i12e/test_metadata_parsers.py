import json
from pathlib import Path

import pytest

from locator.domain.media.capture import AltitudeReference
from locator.i12e.metadata.exiftool.exiftool_metadata_reader import _split_documents, map_exiftool_record
from locator.i12e.telemetry.srt.dji_srt_reader import DjiSrtReader, parse_dji_srt

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def _json(name: str) -> dict:  # type: ignore[type-arg]
    return json.loads((FIXTURES / "exiftool" / name).read_text())


def test_bracketed_srt_and_no_fix_samples() -> None:
    samples = DjiSrtReader().read(FIXTURES / "srt" / "mini3_bracketed.srt")
    assert len(samples) == 2  # the 0,0 sample (no GNSS fix) is dropped
    first = samples[0]
    assert first.t == 0.0
    assert (first.lat, first.lon) == (47.073123, 15.437541)
    assert first.focal_35mm == 24.0
    alts = {a.reference: a.value_m for a in first.altitudes}
    assert alts == {AltitudeReference.MEAN_SEA_LEVEL: 412.513, AltitudeReference.TAKEOFF: 50.3}
    assert samples[1].t == pytest.approx(0.033)


def test_longtitude_typo_spaces_and_gimbal() -> None:
    samples = DjiSrtReader().read(FIXTURES / "srt" / "air2s_longtitude_gimbal.srt")
    assert samples[0].lon == 14.420671
    assert samples[0].gimbal is not None
    assert samples[0].gimbal.heading == pytest.approx(347.7)
    assert samples[0].gimbal.pitch == -45.0
    assert samples[0].focal_35mm == 22.0  # written as [focal_len : 220] beside [fnum : 280]


@pytest.mark.parametrize(
    ("name", "lat", "lon", "rel"),
    [("phantom4_legacy.srt", -20.2533, 149.0251, 1.9), ("mavic2_legacy.srt", 49.3721, 8.6223, 4.5)],
)
def test_legacy_formats_put_longitude_first(name: str, lat: float, lon: float, rel: float) -> None:
    samples = DjiSrtReader().read(FIXTURES / "srt" / name)
    assert (samples[0].lat, samples[0].lon) == (lat, lon)
    assert samples[0].altitudes[0].reference is AltitudeReference.TAKEOFF
    assert samples[0].altitudes[0].value_m == rel


def test_garbage_is_ignored() -> None:
    assert parse_dji_srt("not a subtitle file at all") == ()
    assert parse_dji_srt("1\n00:00:00,000 --> 00:00:01,000\nhello\n") == ()


def test_dji_photo_metadata() -> None:
    meta = map_exiftool_record(_json("dji_photo.json"))
    assert meta.has_position
    assert (meta.lat, meta.lon) == (50.0901234, 14.4006789)
    assert meta.gimbal is not None
    assert meta.gimbal.heading == pytest.approx(207.6)  # -152.4 normalised
    assert meta.gimbal.pitch == pytest.approx(-31.2)
    assert meta.focal_35mm == 24.0
    assert meta.width == 4000
    assert meta.is_drone
    refs = {a.reference: a.value_m for a in meta.altitudes}
    assert refs == {AltitudeReference.MEAN_SEA_LEVEL: 342.1, AltitudeReference.TAKEOFF: 98.4}
    assert meta.captured_at is not None
    assert meta.captured_at.year == 2024


def test_all_zero_gimbal_angles_mean_unknown() -> None:
    record = _json("dji_photo.json")
    zeroed = {
        k: ("+0.00" if k.endswith(("GimbalYawDegree", "GimbalPitchDegree", "GimbalRollDegree")) else v)
        for k, v in record.items()
    }
    assert map_exiftool_record(zeroed).gimbal is None


def test_hemisphere_refs_without_composite_tags() -> None:
    meta = map_exiftool_record(_json("southern_hemisphere_no_composite.json"))
    assert meta.lat == pytest.approx(-33.8567844)
    assert meta.lon == pytest.approx(151.2152967)
    assert meta.gimbal is None


def test_video_with_embedded_telemetry() -> None:
    docs = _split_documents(_json("video_embedded.json"))
    meta = map_exiftool_record(_json("video_main.json"), docs)
    assert meta.duration_s == 12.4
    assert (meta.width, meta.height) == (1920, 1080)
    assert len(meta.telemetry) == 2  # the 0,0 document is dropped
    assert meta.telemetry[0].gimbal is not None
    assert meta.telemetry[1].t == 0.5
    assert meta.has_track
    assert meta.lat == pytest.approx(47.07312)  # from the QuickTime GPSCoordinates atom
