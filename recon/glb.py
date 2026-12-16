"""Self-contained glTF 2.0 mesh export, preserving the SfM world frame."""

import json
import struct
from pathlib import Path
import numpy as np


def export_glb(folder):
    folder = Path(folder)
    with np.load(folder / "mesh.npz") as m:
        v = m["vertices"].astype("<f4")
        t = m["faces"].astype("<u4")
        rgb = m["colors"].astype(np.float32) / 255
    if (
        not len(v)
        or not len(t)
        or v.shape != (len(v), 3)
        or t.shape != (len(t), 3)
        or t.max() >= len(v)
        or rgb.shape != v.shape
        or not np.isfinite(v).all()
    ):
        raise ValueError("Invalid triangle mesh")
    # glTF vertex colors are linear. The RGB frames supply sRGB values.
    colors = np.where(
        rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4
    ).astype("<f4")
    arrays = [v, colors, t]
    binary = b"".join(a.tobytes() for a in arrays)
    doc = {
        "asset": {
            "version": "2.0",
            "generator": "RGB TSDF",
            "extras": {"scale": "unscaled SfM"},
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "RGB room"}],
        "extensionsUsed": ["KHR_materials_unlit"],
        "materials": [
            {
                "doubleSided": True,
                "pbrMetallicRoughness": {"metallicFactor": 0.0},
                "extensions": {"KHR_materials_unlit": {}},
            }
        ],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "COLOR_0": 1},
                        "indices": 2,
                        "material": 0,
                    }
                ]
            }
        ],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [
            {
                "buffer": 0,
                "byteOffset": sum(x.nbytes for x in arrays[:i]),
                "byteLength": a.nbytes,
                "target": 34962 if i < 2 else 34963,
            }
            for i, a in enumerate(arrays)
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "type": "VEC3",
                "count": len(v),
                "min": v.min(0).tolist(),
                "max": v.max(0).tolist(),
            },
            {"bufferView": 1, "componentType": 5126, "type": "VEC3", "count": len(v)},
            {"bufferView": 2, "componentType": 5125, "type": "SCALAR", "count": t.size},
        ],
    }
    header = json.dumps(doc, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    target = folder / "scene.glb"
    tmp = target.with_suffix(".glb.tmp")
    with tmp.open("wb") as f:
        f.write(
            struct.pack(
                "<4sIII4s",
                b"glTF",
                2,
                28 + len(header) + len(binary),
                len(header),
                b"JSON",
            )
        )
        f.write(header)
        f.write(struct.pack("<I4s", len(binary), b"BIN\0"))
        f.write(binary)
    tmp.replace(target)
    return target


if __name__ == "__main__":
    import sys

    for folder in sys.argv[1:]:
        print(export_glb(folder))
        manifest = Path(folder) / "manifest.json"
        if manifest.exists():
            info = json.loads(manifest.read_text())
            if "scene.glb" not in info["files"]:
                info["files"].append("scene.glb")
                tmp = manifest.with_suffix(".tmp")
                tmp.write_text(json.dumps(info, indent=2))
                tmp.replace(manifest)
