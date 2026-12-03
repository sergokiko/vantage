"""ASGI entry point: ``uvicorn locator.root.main:app``."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from locator.i12e.config.settings import Settings
from locator.i12e.logger.setup import configure_logging
from locator.root.container import build_container

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
configure_logging(os.environ.get("LOCATOR_LOG_LEVEL", "INFO"))

_dist = os.environ.get("LOCATOR_CLIENT_DIST")
container = build_container(Settings(), client_dist=Path(_dist) if _dist else None)
app = container.app
logging.getLogger(__name__).info("drone-locator API ready")
