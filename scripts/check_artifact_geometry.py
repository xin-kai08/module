"""Independent GLB reload plus quantitative mesh topology/coordinate checks."""

import argparse, json, struct
from pathlib import Path
import numpy as np
import trimesh
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def main():
    p = argparse.ArgumentParser()
    p.add_argument("run", type=Path)
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    root = a.run
    data = (root / "scene.glb").read_bytes()
    magic, version, length = struct.unpack_from("<4sII", data)
    assert (magic, version, length) == (b"glTF", 2, len(data))
    size, kind = struct.unpack_from("<I4s", data, 12)
    assert kind == b"JSON"
    doc = json.loads(data[20 : 20 + size])
    assert (
        doc["images"][0]["mimeType"] == "image/jpeg"
        and "bufferView" in doc["images"][0]
    )
    scene = trimesh.load(root / "scene.glb", force="scene")
    parts = list(scene.geometry.values())
    assert parts
    mesh = trimesh.util.concatenate(parts)
    with np.load(root / "mesh.npz") as src:
        distance = cKDTree(src["vertices"]).query(mesh.vertices)[0]
        assert distance.max() < 1e-5, "GLB shifted/scaled mesh vertices"
        original = trimesh.Trimesh(src["vertices"], src["faces"], process=False)
        pairs = np.concatenate(
            [src["faces"][:, [0, 1]], src["faces"][:, [1, 2]], src["faces"][:, [2, 0]]]
        )
        adjacency = coo_matrix(
            (np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])),
            shape=(len(src["vertices"]),) * 2,
        )
        components = connected_components(
            adjacency, directed=False, return_labels=False
        )
    edges = np.sort(original.edges, axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    colors = [getattr(m.visual, "material", None) for m in parts]
    assert all(
        getattr(m, "baseColorTexture", None) is not None for m in colors
    ), "Embedded texture did not reload"
    report = dict(
        glb_bytes=len(data),
        third_party="trimesh " + trimesh.__version__,
        vertices=len(mesh.vertices),
        faces=len(mesh.faces),
        components=int(components),
        boundary_edges=int((counts == 1).sum()),
        watertight=bool(original.is_watertight),
        bounds=mesh.bounds.tolist(),
        glb_to_mesh_max_distance=float(distance.max()),
        units="SfM relative; not calibrated metres",
        texture_loaded=True,
        coordinate_transform="identity",
        quality_pass=None,
        limitation="Topology stats and file loading do not establish room completeness or metric accuracy",
    )
    a.report.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
