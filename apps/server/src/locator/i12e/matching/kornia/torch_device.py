"""The torch device the kornia matchers run on.

Device note: torch's MPS backend aborts the whole process on macOS 14 for some ops
LightGlue and ALIKED use, so the default device is CPU. Choose "mps" only on macOS 15+.
"""

from __future__ import annotations

import torch


def pick_device(name: str = "auto") -> torch.device:
    if name == "auto":
        return torch.device("cuda") if torch.cuda.is_available() else torch.device("cpu")
    return torch.device(name)
