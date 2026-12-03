"""Ids for jobs and media: a prefix and 16 random hex digits, such as ``job_0123456789abcdef``."""

from __future__ import annotations

import uuid


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"
