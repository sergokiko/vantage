"""Downloads the real-photo evaluation set: openly licensed DJI photos from Wikimedia Commons.

    uv run python scripts/fetch_eval_photos.py eval/commons_photos.txt ../../ops/eval/data/real

For each Commons file listed (one title per line):
  * pixels: a 1920 px rendition, one of the standard thumbnail sizes Wikimedia asks automated
    clients to use (originals are 5-20 MB and rate-limited);
  * ground truth: the camera's GPS position, focal length and model as Commons extracted them
    from the original's EXIF at upload (its metadata API);
  * gimbal angles (DJI XMP, not exposed by the API): from the original's first 128 KB when a
    copy is in --headers (fetched there once with a single Range request; Wikimedia often
    refuses those, so photos without one are evaluated on position only).
The tags are written onto the rendition with exiftool, so the evaluation reads them exactly
like an uploaded photo. Requests are spaced out; authors and licences go to ATTRIBUTION.md.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "drone-locator-eval/0.1 (open-source research prototype)"}
WIDTH = 1920
HEADER_BYTES = 128 * 1024
PAUSE_S = 2.0


def _get(client: httpx.Client, url: str, **kw: Any) -> httpx.Response:
    """GET that waits out Wikimedia's rate limiting instead of failing."""
    for attempt in range(5):
        r = client.get(url, **kw)
        if r.status_code != 429:
            return r
        time.sleep(30.0 * (attempt + 1))
    return r


def _plain(value: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", value)).strip()


def _safe_name(title: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", title.removeprefix("File:"))
    return stem if stem.lower().endswith((".jpg", ".jpeg")) else f"{stem}.jpg"


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _gps_args(exif: dict[str, Any], ext: dict[str, Any]) -> list[str]:
    lat = _number(exif.get("GPSLatitude")) or _number(ext.get("GPSLatitude", {}).get("value"))
    lon = _number(exif.get("GPSLongitude")) or _number(ext.get("GPSLongitude", {}).get("value"))
    if lat is None or lon is None:
        return []
    args = [
        f"-GPSLatitude={abs(lat)}",
        f"-GPSLatitudeRef={'N' if lat >= 0 else 'S'}",
        f"-GPSLongitude={abs(lon)}",
        f"-GPSLongitudeRef={'E' if lon >= 0 else 'W'}",
    ]
    alt = _number(exif.get("GPSAltitude"))
    if alt is not None:
        args += [f"-GPSAltitude={abs(alt)}", f"-GPSAltitudeRef={0 if alt >= 0 else 1}"]
    for tag, key in (("FocalLengthIn35mmFormat", "FocalLengthIn35mmFilm"), ("Make", "Make"), ("Model", "Model")):
        if exif.get(key) not in (None, ""):
            args.append(f"-{tag}={exif[key]}")
    return args


def _header(client: httpx.Client, url: str, cache: Path | None, name: str) -> Path | None:
    if cache is None:
        return None
    path = cache / name
    if not path.is_file():
        r = client.get(url, headers={**HEADERS, "Range": f"bytes=0-{HEADER_BYTES - 1}"})
        time.sleep(PAUSE_S)
        if r.status_code not in (200, 206) or not r.content.startswith(b"\xff\xd8"):
            return None  # refused (429) or not a JPEG: position-only ground truth
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content[:HEADER_BYTES])
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("listing", type=Path, help="text file, one Commons file title per line")
    ap.add_argument("out", type=Path)
    ap.add_argument("--headers", type=Path, default=None, help="cache folder for original-file headers (gimbal tags)")
    args = ap.parse_args()

    titles = [t.strip() for t in args.listing.read_text().splitlines() if t.strip() and not t.startswith("#")]
    args.out.mkdir(parents=True, exist_ok=True)
    credits: list[str] = []
    with httpx.Client(headers=HEADERS, timeout=60, follow_redirects=True) as client:
        for title in titles:
            name = _safe_name(title)
            target = args.out / name
            r = _get(
                client,
                API,
                params={
                    "action": "query",
                    "format": "json",
                    "titles": title,
                    "prop": "imageinfo",
                    "iiprop": "url|metadata|extmetadata",
                    "iiurlwidth": WIDTH,
                    "iiextmetadatafilter": "Artist|LicenseShortName|GPSLatitude|GPSLongitude",
                },
            )
            r.raise_for_status()
            page = next(iter(r.json()["query"]["pages"].values()))
            if "imageinfo" not in page:
                print(f"skip (not found): {title}")
                continue
            ii = page["imageinfo"][0]
            ext = ii.get("extmetadata", {})
            exif = {m["name"]: m["value"] for m in ii.get("metadata") or [] if isinstance(m, dict) and "name" in m}
            credits.append(
                f"| {name} | {_plain(ext.get('Artist', {}).get('value', 'unknown'))} | "
                f"{ext.get('LicenseShortName', {}).get('value', '?')} | {ii['descriptionurl']} |"
            )
            time.sleep(PAUSE_S)
            if target.is_file():
                continue
            gps = _gps_args(exif, ext)
            if not gps:
                print(f"skip (no GPS): {title}")
                continue
            header = _header(client, ii["url"], args.headers, name)
            pixels = _get(client, ii.get("thumburl") or ii["url"])
            pixels.raise_for_status()
            time.sleep(PAUSE_S)
            with tempfile.TemporaryDirectory() as tmp:
                raw = Path(tmp) / "pixels.jpg"
                raw.write_bytes(pixels.content)
                cmd = ["exiftool", "-q", "-m", "-overwrite_original"]
                if header is not None:
                    cmd += ["-tagsFromFile", str(header), "-XMP-drone-dji:all"]
                subprocess.run([*cmd, *gps, str(raw)], check=True)
                raw.replace(target)
            print(f"{name}{' (+ gimbal)' if header is not None else ''}")
    (args.out / "ATTRIBUTION.md").write_text(
        "# Evaluation photos\n\nFrom Wikimedia Commons, used under their licences; "
        f"{WIDTH} px renditions with the original's camera metadata.\n\n"
        "| file | author | licence | source |\n|---|---|---|---|\n" + "\n".join(credits) + "\n"
    )


if __name__ == "__main__":
    main()
