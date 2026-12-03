"""Headless Linux names the OpenGL libraries by their runtime sonames.

glcontext's EGL backend loads ``libGL.so`` and ``libEGL.so`` by default: development symlinks that a
slim Docker image does not have, so on the live server every job failed with "libGL.so not loaded"
(CI passed only because its machines carry the development packages).
"""

from __future__ import annotations

from typing import Any

import pytest

from locator.i12e.render.moderngl import gl_scene_renderer
from locator.i12e.render.moderngl.gl_scene_renderer import GlSceneRenderer


def _options(monkeypatch: pytest.MonkeyPatch, backend: str | None) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    def create_context(**options: Any) -> object:
        seen.update(options)
        return object()

    monkeypatch.setattr(gl_scene_renderer.moderngl, "create_context", create_context)
    GlSceneRenderer._create_context(backend)
    return seen


def test_egl_loads_the_runtime_libraries(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _options(monkeypatch, "egl") == {
        "standalone": True,
        "backend": "egl",
        "libgl": "libOpenGL.so.0",
        "libegl": "libEGL.so.1",
    }


def test_the_backend_can_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCATOR_GL_BACKEND", "egl")
    assert _options(monkeypatch, None)["libgl"] == "libOpenGL.so.0"


def test_the_platform_default_needs_no_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOCATOR_GL_BACKEND", raising=False)
    assert _options(monkeypatch, None) == {"standalone": True}
