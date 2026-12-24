"""Frozen two-station ROI evaluation: sampled NN precision + exact triangle recall.

This is not a full-room or perfectly registered ground truth claim. The same
laser holdout queries, ROI and transforms are used for every custom variant.
"""

import argparse, json, hashlib
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from quality_reference import transform

ROOT = Path(__file__).resolve().parents[1]


def save(p, d):
    p.write_text(json.dumps(d, indent=2, allow_nan=False) + "\n")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def freeze(*, accept_overlay=False):
    if not accept_overlay:
        raise ValueError("Inspect the alignment overlay before --accept-overlay")
    folder = ROOT / "outputs/quality/D"
    target = folder / "evaluation-protocol.json"
    if target.exists():
        raise FileExistsError(target)
    registration = json.loads((folder / "arkit_to_laser.json").read_text())
    camera = json.loads((folder / "sfm_to_arkit.json").read_text())
    if (
        not registration["accepted_numeric_gates"]
        or not camera["metric_calibration_accepted"]
    ):
        raise ValueError("alignment gates failed")
    with np.load(folder / "laser_sample.npz") as d:
        all_points = d["points"]
        lo, hi = np.percentile(all_points, [1, 99], axis=0)
        lo -= 0.05
        hi += 0.05
        queries = all_points[1::2]
        mask = ((queries >= lo) & (queries <= hi)).all(1)
        queries = queries[mask]
    np.save(folder / "laser-evaluation-queries.npy", queries)
    arkit = np.asarray(registration["matrix_arkit_to_laser"])
    sfm = arkit @ np.asarray(camera["matrix_source_to_arkit"])
    protocol = dict(
        schema_version=1,
        roi_min=lo.tolist(),
        roi_max=hi.tolist(),
        roi_rule="1st/99th percentile of combined two-scan reference plus 5cm; frozen before mesh error evaluation",
        reference_queries=len(queries),
        reference_query_sha256=digest(folder / "laser-evaluation-queries.npy"),
        reference_subset="odd indices held out from laser registration",
        mesh_sample_count=200000,
        seed=0,
        thresholds_m=[0.02, 0.05, 0.10],
        matrix_arkit_to_laser=arkit.tolist(),
        matrix_sfm_to_laser=sfm.tolist(),
        registration_visual_overlay_accepted=True,
        partial_reference=True,
        limitations=[
            "only two of three scanning stations",
            "bounding ROI does not certify mutual visibility; occlusion affects completeness",
            "custom SfM-to-metric camera check median about6cm/p95 about13cm; thresholds are not a calibration guarantee",
            "mesh-to-laser uses finite reference point density; reverse uses exact triangle distances",
            "ARKit geometry was used to register to laser; custom variants were not used to optimize registration",
        ],
    )
    save(target, protocol)
    print(json.dumps(protocol, indent=2))


def stats(d):
    return dict(
        mean_m=float(np.mean(d)),
        median_m=float(np.median(d)),
        p95_m=float(np.percentile(d, 95)),
    )


def evaluate(path, kind="sfm", label=None, alignment=None):
    import open3d as o3d

    folder = ROOT / "outputs/quality/D"
    protocol = json.loads((folder / "evaluation-protocol.json").read_text())
    if (
        digest(folder / "laser-evaluation-queries.npy")
        != protocol["reference_query_sha256"]
    ):
        raise ValueError("reference queries changed")
    queries = np.load(folder / "laser-evaluation-queries.npy")
    lo = np.asarray(protocol["roi_min"])
    hi = np.asarray(protocol["roi_max"])
    o3d.utility.random.seed(protocol["seed"])
    mesh = o3d.io.read_triangle_mesh(str(path))
    if not len(mesh.triangles):
        raise ValueError("empty mesh")
    matrix = np.asarray(
        protocol["matrix_sfm_to_laser"]
        if kind == "sfm"
        else protocol["matrix_arkit_to_laser"]
    )
    if alignment is not None:
        calibration = json.loads(Path(alignment).read_text())
        if not calibration["metric_calibration_accepted"]:
            raise ValueError("custom model calibration failed")
        matrix = np.asarray(protocol["matrix_arkit_to_laser"]) @ np.asarray(
            calibration["matrix_source_to_arkit"]
        )
    mesh.transform(matrix)
    sampled = np.asarray(
        mesh.sample_points_uniformly(protocol["mesh_sample_count"]).points
    )
    inside = ((sampled >= lo) & (sampled <= hi)).all(1)
    sampled = sampled[inside]
    if len(sampled) < 1000:
        raise ValueError("too little mesh inside pre-frozen ROI")
    nearest = cKDTree(queries).query(sampled, workers=2)[0]
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    distances = []
    for chunk in np.array_split(queries, max(1, len(queries) // 50000)):
        distances.append(
            scene.compute_distance(o3d.core.Tensor(chunk.astype("f4"))).numpy()
        )
    distances = np.concatenate(distances).astype(float)
    label = label or path.parent.name
    out = folder / label
    out.mkdir(exist_ok=False)
    scores = {}
    for threshold in protocol["thresholds_m"]:
        precision = float(np.mean(nearest <= threshold))
        recall = float(np.mean(distances <= threshold))
        f = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        scores[str(threshold)] = dict(
            sampled_nn_precision=precision, triangle_recall=recall, approximate_fscore=f
        )
    report = dict(
        label=label,
        source_alignment_sha256=digest(Path(alignment)) if alignment else None,
        applied_matrix=matrix.tolist(),
        source=str(path),
        mesh_sha256=digest(path),
        protocol_sha256=digest(folder / "evaluation-protocol.json"),
        units="metres after one shared frozen similarity/rigid chain",
        faces=len(mesh.triangles),
        vertices=len(mesh.vertices),
        reference_points=len(queries),
        mesh_samples_in_roi=len(sampled),
        mesh_samples_outside_roi_ratio=float((~inside).mean()),
        mesh_to_laser_sampled_nn=stats(nearest),
        laser_to_mesh_triangles=stats(distances),
        scores=scores,
        partial_reference=True,
        alignment_limitations=protocol["limitations"],
    )
    save(out / "metrics.json", report)
    np.savez_compressed(
        out / "distance-queries.npz",
        laser_points=queries,
        laser_to_mesh=distances,
        mesh_samples=sampled,
        mesh_to_laser=nearest,
    )
    print(json.dumps(report, indent=2))
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["freeze", "evaluate"])
    p.add_argument("--mesh", type=Path)
    p.add_argument("--kind", choices=["sfm", "arkit"], default="sfm")
    p.add_argument("--label")
    p.add_argument("--alignment", type=Path)
    p.add_argument(
        "--accept-overlay",
        action="store_true",
        help="acknowledge visual alignment inspection before freeze",
    )
    a = p.parse_args()
    if a.command == "freeze":
        freeze(accept_overlay=a.accept_overlay)
    else:
        evaluate(a.mesh, a.kind, a.label, a.alignment)


if __name__ == "__main__":
    main()
