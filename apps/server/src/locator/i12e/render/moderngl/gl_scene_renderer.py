"""Offscreen OpenGL renderer for textured meshes in a local ENU frame.

One draw produces two images: the colour view and, per pixel, the ENU coordinates
of the surface that pixel sees (plus a validity flag in alpha). Lifting a matched
2D keypoint to 3D is then a lookup, with no depth-buffer unprojection.

GL contexts belong to the thread that created them, so all GL work runs on one
dedicated worker thread owned by this class.
"""

from __future__ import annotations

import concurrent.futures
import os
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

import moderngl
import numpy as np
from numpy.typing import NDArray

from locator.domain.camera.conventions import opencv_to_opengl
from locator.domain.camera.intrinsics import Intrinsics

T = TypeVar("T")

# Headless Linux (EGL) loads the GLVND runtime libraries by soname: glcontext's defaults, libGL.so and
# libEGL.so, are development symlinks that slim images and servers do not have.
EGL_LIBRARIES = {"libgl": "libOpenGL.so.0", "libegl": "libEGL.so.1"}

_VERTEX = """
#version 410
uniform mat4 u_mvp;
in vec3 in_pos;
in vec2 in_uv;
out vec3 v_pos;
out vec2 v_uv;
void main() {
    v_pos = in_pos;
    v_uv = in_uv;
    gl_Position = u_mvp * vec4(in_pos, 1.0);
}
"""

_FRAGMENT = """
#version 410
uniform sampler2D u_tex;
uniform bool u_has_tex;
uniform vec3 u_color;
in vec3 v_pos;
in vec2 v_uv;
layout(location = 0) out vec4 out_color;
layout(location = 1) out vec4 out_xyz;
void main() {
    vec3 c = u_has_tex ? texture(u_tex, v_uv).rgb : u_color;
    out_color = vec4(c, 1.0);
    out_xyz = vec4(v_pos, 1.0);
}
"""


@dataclass(frozen=True, slots=True)
class SceneMesh:
    positions: NDArray[np.float32]  # (N, 3) ENU metres
    uvs: NDArray[np.float32] | None
    indices: NDArray[np.uint32]  # (M, 3)
    texture: NDArray[np.uint8] | None  # (H, W, 3)
    color: tuple[float, float, float] = (0.6, 0.6, 0.6)


@dataclass(frozen=True, slots=True)
class GlFrame:
    color: NDArray[np.uint8]  # (H, W, 3), row 0 = top
    xyz: NDArray[np.float32]  # (H, W, 3) ENU metres
    valid: NDArray[np.bool_]  # (H, W) True where geometry was hit


def projection_from_intrinsics(k: Intrinsics, near: float, far: float) -> NDArray[np.float64]:
    """OpenGL clip matrix reproducing an OpenCV pinhole camera, with image row 0 at NDC y=+1."""
    w, h = float(k.width), float(k.height)
    return np.array(
        [
            [2 * k.focal_px / w, 0.0, 1.0 - 2 * k.cx / w, 0.0],
            [0.0, 2 * k.focal_px / h, 2 * k.cy / h - 1.0, 0.0],
            [0.0, 0.0, -(far + near) / (far - near), -2 * far * near / (far - near)],
            [0.0, 0.0, -1.0, 0.0],
        ],
        dtype=np.float64,
    )


def view_from_pose(position: NDArray[np.float64], r_cam_to_world_cv: NDArray[np.float64]) -> NDArray[np.float64]:
    r_gl = opencv_to_opengl(r_cam_to_world_cv)
    view = np.eye(4)
    view[:3, :3] = r_gl.T
    view[:3, 3] = -r_gl.T @ position
    return view


class GlSceneRenderer:
    def __init__(self, *, backend: str | None = None, max_texture_size: int = 4096) -> None:
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="gl")
        self._lock = threading.Lock()
        self._max_texture = max_texture_size
        self._ctx: Any = self._call(lambda: self._create_context(backend))
        self._program: Any = self._call(lambda: self._ctx.program(vertex_shader=_VERTEX, fragment_shader=_FRAGMENT))
        self._objects: list[tuple[Any, Any, Any | None, tuple[float, float, float]]] = []

    # ------------------------------------------------------------ lifecycle
    def _call(self, fn: Callable[[], T]) -> T:
        return self._executor.submit(fn).result()

    @staticmethod
    def _create_context(backend: str | None) -> Any:
        backend = backend or os.environ.get("LOCATOR_GL_BACKEND") or None  # "egl" on headless Linux
        if backend:
            options: dict[str, Any] = {"backend": backend}
            if backend == "egl":
                options |= EGL_LIBRARIES
            return moderngl.create_context(standalone=True, **options)
        return moderngl.create_context(standalone=True)

    def close(self) -> None:
        def release() -> None:
            self._clear_objects()
            self._ctx.release()

        self._call(release)
        self._executor.shutdown(wait=True)

    def __enter__(self) -> GlSceneRenderer:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------ scene
    def set_meshes(self, meshes: Sequence[SceneMesh]) -> None:
        with self._lock:
            self._call(lambda: self._upload(meshes))

    def _clear_objects(self) -> None:
        for vao, vbo_ibo, tex, _ in self._objects:
            vao.release()
            for buf in vbo_ibo:
                buf.release()
            if tex is not None:
                tex.release()
        self._objects = []

    def _upload(self, meshes: Sequence[SceneMesh]) -> None:
        self._clear_objects()
        for mesh in meshes:
            if len(mesh.indices) == 0:
                continue
            uvs = mesh.uvs if mesh.uvs is not None else np.zeros((len(mesh.positions), 2), dtype=np.float32)
            interleaved = np.hstack([mesh.positions.astype(np.float32), uvs.astype(np.float32)])
            vbo = self._ctx.buffer(np.ascontiguousarray(interleaved).tobytes())
            ibo = self._ctx.buffer(np.ascontiguousarray(mesh.indices, dtype=np.uint32).tobytes())
            vao = self._ctx.vertex_array(self._program, [(vbo, "3f 2f", "in_pos", "in_uv")], ibo, index_element_size=4)
            tex = None
            if mesh.texture is not None and mesh.uvs is not None:
                img = _fit_texture(mesh.texture, self._max_texture)
                tex = self._ctx.texture((img.shape[1], img.shape[0]), 3, np.ascontiguousarray(img).tobytes())
                tex.build_mipmaps()
                tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                tex.anisotropy = 8.0
            self._objects.append((vao, (vbo, ibo), tex, mesh.color))

    # ------------------------------------------------------------ render
    def render(
        self,
        position: NDArray[np.float64],
        r_cam_to_world: NDArray[np.float64],
        intrinsics: Intrinsics,
        *,
        near: float = 1.0,
        far: float = 20_000.0,
        background: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> GlFrame:
        mvp = projection_from_intrinsics(intrinsics, near, far) @ view_from_pose(position, r_cam_to_world)
        with self._lock:
            return self._call(lambda: self._draw(mvp, intrinsics.width, intrinsics.height, background))

    def _draw(
        self, mvp: NDArray[np.float64], width: int, height: int, background: tuple[float, float, float]
    ) -> GlFrame:
        ctx = self._ctx
        color_rb = ctx.renderbuffer((width, height), 4)
        xyz_rb = ctx.renderbuffer((width, height), 4, dtype="f4")
        depth_rb = ctx.depth_renderbuffer((width, height))
        fbo = ctx.framebuffer(color_attachments=[color_rb, xyz_rb], depth_attachment=depth_rb)
        try:
            fbo.use()
            ctx.viewport = (0, 0, width, height)
            ctx.enable(moderngl.DEPTH_TEST)
            ctx.disable(moderngl.CULL_FACE)
            # Clears every attachment; alpha 0 in the XYZ target marks "no geometry hit".
            fbo.clear(*background, 0.0, depth=1.0)
            self._program["u_mvp"].write(mvp.T.astype("f4").tobytes())  # column-major
            for vao, _, tex, color in self._objects:
                self._program["u_has_tex"].value = tex is not None
                self._program["u_color"].value = color
                if tex is not None:
                    tex.use(location=0)
                    self._program["u_tex"].value = 0
                vao.render(moderngl.TRIANGLES)
            raw_color = fbo.read(components=3, attachment=0, alignment=1)
            raw_xyz = fbo.read(components=4, attachment=1, dtype="f4", alignment=1)
        finally:
            fbo.release()
            color_rb.release()
            xyz_rb.release()
            depth_rb.release()
        image = np.frombuffer(raw_color, dtype=np.uint8).reshape(height, width, 3)[::-1].copy()
        xyzw = np.frombuffer(raw_xyz, dtype=np.float32).reshape(height, width, 4)[::-1]
        valid = xyzw[..., 3] > 0.5
        xyz = np.where(valid[..., None], xyzw[..., :3], np.nan).astype(np.float32)
        return GlFrame(image, xyz, valid)


def _fit_texture(img: NDArray[np.uint8], max_size: int) -> NDArray[np.uint8]:
    h, w = img.shape[:2]
    if max(h, w) <= max_size:
        return img
    step = int(np.ceil(max(h, w) / max_size))
    return img[::step, ::step]
