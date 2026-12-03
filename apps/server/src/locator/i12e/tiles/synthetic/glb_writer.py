"""Writes Draco-compressed, textured, unlit GLBs - the same shape as Google's tiles."""

from __future__ import annotations

import io
import json
import struct
from dataclasses import dataclass

import DracoPy
import numpy as np
from numpy.typing import NDArray
from PIL import Image

# Inverse of the 3D Tiles y-up → z-up rotation: (x, y, z)_zup → (x, z, -y)_yup
_Z_UP_TO_Y_UP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)


@dataclass(frozen=True, slots=True)
class GlbPrimitive:
    positions: NDArray[np.float64]  # (N, 3) tile frame, z-up
    uvs: NDArray[np.float64]  # (N, 2), origin top-left as in glTF
    indices: NDArray[np.uint32]  # (M, 3)
    texture: NDArray[np.uint8]  # (H, W, 3)


def _pad4(data: bytes, fill: bytes = b"\x00") -> bytes:
    return data + fill * (-len(data) % 4)


def _jpeg(img: NDArray[np.uint8], quality: int = 88) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def write_glb(primitives: list[GlbPrimitive], copyright_: str = "Synthetic city (procedural)") -> bytes:
    blob = bytearray()
    views: list[dict[str, object]] = []
    accessors: list[dict[str, object]] = []
    gl_primitives: list[dict[str, object]] = []
    images: list[dict[str, object]] = []

    def add_view(data: bytes) -> int:
        offset = len(blob)
        blob.extend(_pad4(data))
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(data)})
        return len(views) - 1

    for i, prim in enumerate(primitives):
        pos_yup = np.asarray(prim.positions, dtype=np.float64) @ _Z_UP_TO_Y_UP.T
        encoded = DracoPy.encode(
            pos_yup.astype(np.float32),
            np.asarray(prim.indices, dtype=np.uint32),
            quantization_bits=16,
            tex_coord=np.asarray(prim.uvs, dtype=np.float64),
            tex_coord_quantization_bits=14,
            preserve_order=True,
        )
        decoded = DracoPy.decode(encoded)
        ids = {a["attribute_type"]: a["unique_id"] for a in decoded.attributes}  # 0 = POSITION, 3 = TEX_COORD
        draco_view = add_view(encoded)
        n_points = len(decoded.points)
        base = len(accessors)
        accessors += [
            {
                "componentType": 5126,
                "count": n_points,
                "type": "VEC3",
                "min": pos_yup.min(axis=0).tolist(),
                "max": pos_yup.max(axis=0).tolist(),
            },
            {"componentType": 5126, "count": n_points, "type": "VEC2"},
            {"componentType": 5125, "count": int(np.asarray(prim.indices).size), "type": "SCALAR"},
        ]
        images.append({"bufferView": add_view(_jpeg(prim.texture)), "mimeType": "image/jpeg"})
        gl_primitives.append(
            {
                "attributes": {"POSITION": base, "TEXCOORD_0": base + 1},
                "indices": base + 2,
                "material": i,
                "mode": 4,
                "extensions": {
                    "KHR_draco_mesh_compression": {
                        "bufferView": draco_view,
                        "attributes": {"POSITION": ids[0], "TEXCOORD_0": ids[3]},
                    }
                },
            }
        )

    n = len(primitives)
    gltf = {
        "asset": {"version": "2.0", "generator": "drone-locator synthetic city", "copyright": copyright_},
        "extensionsUsed": ["KHR_draco_mesh_compression", "KHR_materials_unlit"],
        "extensionsRequired": ["KHR_draco_mesh_compression"],
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": gl_primitives}],
        "materials": [
            {
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": i},
                    "metallicFactor": 0.0,
                    "roughnessFactor": 1.0,
                },
                "extensions": {"KHR_materials_unlit": {}},
            }
            for i in range(n)
        ],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        "textures": [{"source": i, "sampler": 0} for i in range(n)],
        "images": images,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    json_chunk = _pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), b" ")
    bin_chunk = bytes(blob)
    total = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    return b"".join(
        [
            struct.pack("<4sII", b"glTF", 2, total),
            struct.pack("<II", len(json_chunk), 0x4E4F534A),
            json_chunk,
            struct.pack("<II", len(bin_chunk), 0x004E4942),
            bin_chunk,
        ]
    )
