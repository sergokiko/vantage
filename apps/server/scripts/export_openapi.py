"""Writes the API contract (OpenAPI) consumed by the client's generated types.

    uv run python scripts/export_openapi.py ../../packages/api-contract/openapi.json
CI regenerates it and fails if the committed file differs (contract drift).
"""

import json
import sys
import tempfile
from pathlib import Path

from locator.i12e.config.settings import Settings
from locator.root.container import build_container

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
    with tempfile.TemporaryDirectory() as tmp:
        app = build_container(Settings(demo=True, data_dir=Path(tmp), youtube_enabled=False, geocoder="none")).app
        spec = app.openapi()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n")
    print(f"wrote {out}")
