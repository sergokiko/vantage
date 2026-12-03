"""Decodes 3D Tiles glTF content (GLB) into textured triangle meshes.

Handles what Google Photorealistic 3D Tiles and our synthetic tiles use: Draco
compressed primitives (``KHR_draco_mesh_compression``), embedded JPEG/PNG/WebP
base-colour textures, node matrices or TRS, and the optional ``CESIUM_RTC`` centre.

Positions come out in the tile's coordinate system *after* the glTF y-up → 3D Tiles
z-up rotation, in float64; the caller applies the tile transform and moves them
into the job's ENU frame.
"""

from __future__ import annotations

import io
import json
import struct
from dataclasses import dataclass
from typing import Any

import DracoPy
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from locator.core.errors import AppError

# glTF is y-up; 3D Tiles is z-up. Applied after node transforms (3D Tiles spec §glTF up-axis).
Y_UP_TO_Z_UP = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.float64)

_COMPONENT_DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_TYPE_SIZES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_SUPPORTED_IMAGES = {"image/jpeg", "image/png", "image/webp"}
_DRACO = "KHR_draco_mesh_compression"


class GlbDecodeError(AppError):
    code = "tile_decode_failed"


@dataclass(frozen=True, slots=True)
class MeshPart:
    positions: NDArray[np.float64]  # (N, 3), tile frame (z-up)
    uvs: NDArray[np.float32] | None  # (N, 2)
    indices: NDArray[np.uint32]  # (M, 3)
    texture: NDArray[np.uint8] | None  # (H, W, 3) RGB
    color: tuple[float, float, float] = (0.6, 0.6, 0.6)


@dataclass(frozen=True, slots=True)
class DecodedGlb:
    parts: tuple[MeshPart, ...]
    copyright: str | None


def decode_glb(data: bytes) -> DecodedGlb:
    gltf, blob = _split_glb(data)
    views = gltf.get("bufferViews", [])
    accessors = gltf.get("accessors", [])

    def view_bytes(index: int) -> bytes:
        view = views[index]
        start = view.get("byteOffset", 0)
        return blob[start : start + view["byteLength"]]

    def accessor(index: int) -> NDArray[Any]:
        acc = accessors[index]
        dtype = np.dtype(_COMPONENT_DTYPES[acc["componentType"]])
        width = _TYPE_SIZES[acc["type"]]
        view = views[acc["bufferView"]]
        raw = view_bytes(acc["bufferView"])
        offset = acc.get("byteOffset", 0)
        stride = view.get("byteStride", 0) or dtype.itemsize * width
        count = acc["count"]
        if stride == dtype.itemsize * width:
            arr = np.frombuffer(raw, dtype=dtype, count=count * width, offset=offset).reshape(count, width)
        else:  # interleaved
            rows = [np.frombuffer(raw, dtype=dtype, count=width, offset=offset + i * stride) for i in range(count)]
            arr = np.stack(rows)
        if acc.get("normalized") and dtype.kind in "iu":
            arr = arr.astype(np.float32) / float(np.iinfo(dtype).max)  # type: ignore[type-var]
        return arr

    textures = _TextureCache(gltf, view_bytes)
    rtc = np.asarray(gltf.get("extensions", {}).get("CESIUM_RTC", {}).get("center", [0.0, 0.0, 0.0]), dtype=np.float64)

    parts: list[MeshPart] = []
    scenes = gltf.get("scenes") or [{"nodes": list(range(len(gltf.get("nodes", []))))}]
    roots = scenes[gltf.get("scene", 0)].get("nodes", [])
    stack: list[tuple[int, NDArray[np.float64]]] = [(n, np.eye(4)) for n in roots]
    while stack:
        node_index, parent = stack.pop()
        node = gltf["nodes"][node_index]
        world = parent @ _node_matrix(node)
        stack.extend((child, world) for child in node.get("children", []))
        if "mesh" not in node:
            continue
        full = Y_UP_TO_Z_UP @ world
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            if prim.get("mode", 4) != 4:
                continue  # only triangle lists
            positions, uvs, indices = _primitive_geometry(prim, accessor, view_bytes)
            pos_h = np.c_[positions.astype(np.float64), np.ones(len(positions))]
            positions = (pos_h @ full.T)[:, :3] + rtc
            texture, color = textures.for_material(prim.get("material"))
            parts.append(MeshPart(positions, uvs, indices, texture, color))

    copyright_ = gltf.get("asset", {}).get("copyright")
    return DecodedGlb(tuple(parts), str(copyright_) if copyright_ else None)


# ---------------------------------------------------------------- internals
def _split_glb(data: bytes) -> tuple[dict[str, Any], bytes]:
    if len(data) < 20 or data[:4] != b"glTF":
        raise GlbDecodeError("not a GLB file")
    _, version, length = struct.unpack_from("<4sII", data, 0)
    if version != 2:
        raise GlbDecodeError(f"unsupported glTF version {version}")
    offset = 12
    gltf: dict[str, Any] | None = None
    blob = b""
    while offset + 8 <= min(length, len(data)):
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        chunk = data[offset + 8 : offset + 8 + chunk_len]
        if chunk_type == 0x4E4F534A:  # JSON
            gltf = json.loads(chunk.decode("utf-8"))
        elif chunk_type == 0x004E4942:  # BIN
            blob = chunk
        offset += 8 + chunk_len
    if gltf is None:
        raise GlbDecodeError("GLB has no JSON chunk")
    return gltf, blob


def _node_matrix(node: dict[str, Any]) -> NDArray[np.float64]:
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=np.float64).reshape(4, 4).T  # glTF is column-major
    m = np.eye(4)
    if "scale" in node:
        m = np.diag([*node["scale"], 1.0]) @ m
    if "rotation" in node:
        x, y, z, w = node["rotation"]
        r = np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ]
        )
        rot = np.eye(4)
        rot[:3, :3] = r
        m = rot @ m
    if "translation" in node:
        t = np.eye(4)
        t[:3, 3] = node["translation"]
        m = t @ m
    return m


def _primitive_geometry(
    prim: dict[str, Any], accessor: Any, view_bytes: Any
) -> tuple[NDArray[np.float32], NDArray[np.float32] | None, NDArray[np.uint32]]:
    draco = prim.get("extensions", {}).get(_DRACO)
    if draco is not None:
        mesh = DracoPy.decode(view_bytes(draco["bufferView"]))
        ids = draco["attributes"]
        positions = np.asarray(mesh.get_attribute_by_unique_id(ids["POSITION"])["data"], dtype=np.float32)
        uvs = None
        if "TEXCOORD_0" in ids:
            uvs = np.asarray(mesh.get_attribute_by_unique_id(ids["TEXCOORD_0"])["data"], dtype=np.float32)
        indices = np.asarray(mesh.faces, dtype=np.uint32).reshape(-1, 3)
        return positions, uvs, indices
    attrs = prim["attributes"]
    positions = accessor(attrs["POSITION"]).astype(np.float32)
    uvs = accessor(attrs["TEXCOORD_0"]).astype(np.float32) if "TEXCOORD_0" in attrs else None
    if "indices" in prim:
        indices = accessor(prim["indices"]).astype(np.uint32).reshape(-1, 3)
    else:
        indices = np.arange(len(positions), dtype=np.uint32).reshape(-1, 3)
    return positions, uvs, indices


class _TextureCache:
    def __init__(self, gltf: dict[str, Any], view_bytes: Any) -> None:
        self._gltf = gltf
        self._view_bytes = view_bytes
        self._images: dict[int, NDArray[np.uint8]] = {}

    def for_material(self, index: int | None) -> tuple[NDArray[np.uint8] | None, tuple[float, float, float]]:
        if index is None:
            return None, (0.6, 0.6, 0.6)
        material = self._gltf["materials"][index]
        pbr = material.get("pbrMetallicRoughness", {})
        factor = pbr.get("baseColorFactor", [0.6, 0.6, 0.6, 1.0])
        color = (float(factor[0]), float(factor[1]), float(factor[2]))
        tex_info = pbr.get("baseColorTexture")
        if tex_info is None:
            return None, color
        texture = self._gltf["textures"][tex_info["index"]]
        source = texture.get("source")
        if source is None:  # e.g. only an extension source such as KTX2
            raise GlbDecodeError(f"unsupported texture source: {sorted(texture.get('extensions', {}))}")
        return self._image(source), color

    def _image(self, index: int) -> NDArray[np.uint8]:
        if index not in self._images:
            image = self._gltf["images"][index]
            mime = image.get("mimeType", "")
            if "bufferView" not in image:
                raise GlbDecodeError("external texture URIs are not supported")
            if mime and mime not in _SUPPORTED_IMAGES:
                raise GlbDecodeError(f"unsupported texture format {mime}")
            with Image.open(io.BytesIO(self._view_bytes(image["bufferView"]))) as img:
                self._images[index] = np.asarray(img.convert("RGB"), dtype=np.uint8)
        return self._images[index]
