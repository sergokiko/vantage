"""Writes demo media (photo with DJI metadata, stripped photo, video + SRT) into a folder.

uv run python scripts/make_demo_media.py ../../demo-media
"""

import sys
from pathlib import Path

from locator.i12e.geoid.pyproj.pyproj_geoid import PyprojGeoid
from locator.i12e.tiles.synthetic.demo_media import write_demo_media

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "demo-media").resolve()
    truth = write_demo_media(out, PyprojGeoid(Path(__file__).resolve().parents[1] / "data" / "proj"))
    print(f"wrote demo media to {out}: {truth}")
