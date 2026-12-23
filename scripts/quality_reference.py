"""Bounded FARO sampling, camera-based metric calibration and alignment evidence."""

import argparse, json, hashlib, time
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]


def save(p, d):
    p.write_text(json.dumps(d, indent=2, allow_nan=False) + "\n")


def similarity(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if x.shape != y.shape or x.ndim != 2 or x.shape[1] != 3 or len(x) < 3:
        raise ValueError("matched Nx3 camera centres required")
    xc = x - x.mean(0)
    yc = y - y.mean(0)
    var = np.mean(np.sum(xc**2, 1))
    if var < 1e-12 or np.linalg.matrix_rank(xc) < 2:
        raise ValueError("degenerate calibration centres")
    u, d, vt = np.linalg.svd(xc.T @ yc / len(x))
    sign = np.ones(3)
    sign[-1] = np.sign(np.linalg.det(vt.T @ u.T))
    r = vt.T @ np.diag(sign) @ u.T
    s = float(np.sum(d * sign) / var)
    t = y.mean(0) - s * (r @ x.mean(0))
    m = np.eye(4)
    m[:3, :3] = s * r
    m[:3, 3] = t
    if s <= 0:
        raise ValueError("non-positive scale")
    return m, s


def transform(x, m):
    return np.asarray(x) @ m[:3, :3].T + m[:3, 3]


def sample_ply(path, count=300000):
    types = {
        "double": "<f8",
        "float": "<f4",
        "uchar": "u1",
        "char": "i1",
        "ushort": "<u2",
        "short": "<i2",
        "uint": "<u4",
        "int": "<i4",
    }
    fields = []
    n = None
    vertices = False
    fmt = None
    with path.open("rb") as f:
        while True:
            b = f.readline()
            if not b:
                raise ValueError("truncated PLY header")
            s = b.decode("ascii").strip().split()
            if s[:1] == ["format"]:
                fmt = s[1]
            if s[:2] == ["element", "vertex"]:
                n = int(s[2])
                vertices = True
            elif s[:1] == ["element"]:
                vertices = False
            if s[:1] == ["property"] and vertices:
                if s[1] == "list":
                    raise ValueError("vertex list properties unsupported")
                fields.append((s[2], types[s[1]]))
            if s[:1] == ["end_header"]:
                offset = f.tell()
                break
    if fmt != "binary_little_endian" or n is None:
        raise ValueError("requires explicit binary little-endian vertex PLY")
    dtype = np.dtype(fields)
    if path.stat().st_size < offset + n * dtype.itemsize:
        raise ValueError("truncated PLY vertices")
    arr = np.memmap(path, mode="r", dtype=dtype, offset=offset, shape=(n,))
    count = min(count, n)
    rng = np.random.default_rng(0)
    lo = np.arange(count, dtype=np.int64) * n // count
    hi = (np.arange(count, dtype=np.int64) + 1) * n // count
    ids = lo + (rng.random(count) * (hi - lo)).astype(np.int64)
    xyz = np.column_stack([arr[k][ids] for k in ["x", "y", "z"]]).astype(float)
    rgb = (
        np.column_stack([arr[k][ids] for k in ["red", "green", "blue"]]).astype(float)
        / 255
    )
    good = np.isfinite(xyz).all(1) & (np.linalg.norm(xyz, axis=1) < 1e4)
    return (
        xyz[good],
        rgb[good],
        dict(
            original_vertices=n,
            sampled=len(xyz),
            retained=int(good.sum()),
            sampling="fixed-seed stratified vertex indices, max300000 per scan",
            dtype=str(dtype),
            header_bytes=offset,
        ),
    )


def prepare():
    import open3d as o3d

    folder = ROOT / "data/reference"
    out = ROOT / "outputs/quality/D"
    out.mkdir(parents=True, exist_ok=False)
    points = []
    colors = []
    reports = []
    for name in ["190170", "190171"]:
        xyz, rgb, r = sample_ply(folder / (name + ".ply"))
        points.append(xyz)
        colors.append(rgb)
        reports.append(dict(scan=name, **r))
    # Raw coordinates overlap already. Pose files store scanner placement;
    # test common-frame overlap instead of applying those matrices a second time.
    a, b = points
    overlap = cKDTree(a).query(b, workers=2)[0]
    save(
        out / "sampling.json",
        dict(
            scans=reports,
            raw_scan_overlap_median_m=float(np.median(overlap)),
            raw_scan_overlap_within_5cm=float(np.mean(overlap < 0.05)),
            pose_policy="retain raw registered coordinates; no second pose application",
            partial_reference=True,
            missing_scan="190172: total three-scan bytes exceed download budget",
        ),
    )
    xyz = np.concatenate(points)
    rgb = np.concatenate(colors)
    np.savez_compressed(out / "laser_sample.npz", points=xyz, colors=rgb)
    pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(xyz))
    pc.colors = o3d.utility.Vector3dVector(rgb)
    o3d.io.write_point_cloud(str(out / "laser_sample.ply"), pc)
    print(json.dumps(reports), flush=True)


def camera_alignment(model=None, frames=None, label=None):
    import pycolmap as pc

    out = ROOT / "outputs/quality/D"
    rows = np.loadtxt(ROOT / "data/reference/lowres_wide.traj")
    ts = rows[:, 0]
    rec = pc.Reconstruction(str(model or ROOT / "handoff/rgb1805/sparse/0"))
    x = []
    y = []
    names = []
    gaps = []
    lookup = (
        {r["name"]: r["source"] for r in json.loads(Path(frames).read_text())}
        if frames
        else {}
    )
    for im in sorted(rec.images.values(), key=lambda im: im.name):
        t = float(Path(lookup.get(im.name, im.name)).stem.rsplit("_", 1)[-1])
        j = int(np.argmin(abs(ts - t)))
        if abs(ts[j] - t) > 0.06:
            continue
        T = im.cam_from_world.matrix()
        r = Rotation.from_rotvec(rows[j, 1:4]).as_matrix()
        x.append(-T[:, :3].T @ T[:, 3])
        y.append(-r.T @ rows[j, 4:7])
        names.append(im.name)
        gaps.append(abs(ts[j] - t))
    if len(x) < 20:
        raise ValueError(
            "Too few timestamp-matched camera centres for calibration/check split"
        )
    x = np.asarray(x)
    y = np.asarray(y)
    test = np.arange(len(x)) % 5 == 0
    train = ~test
    rng = np.random.default_rng(0)
    ids = np.flatnonzero(train)
    best = None
    for _ in range(256):
        pick = rng.choice(ids, 5, replace=False)
        try:
            m, s = similarity(x[pick], y[pick])
        except ValueError:
            continue
        error = np.linalg.norm(transform(x[train], m) - y[train], axis=1)
        mask = error < 0.10
        key = (int(mask.sum()), -float(np.median(error)))
        if best is None or key > best[0]:
            best = (key, m, s)
    m = best[1]
    inliers = np.linalg.norm(transform(x, m) - y, axis=1) < 0.10
    m, s = similarity(x[train & inliers], y[train & inliers])
    error = np.linalg.norm(transform(x, m) - y, axis=1)
    report = dict(
        source=str(model or ROOT / "handoff/rgb1805/sparse/0"),
        target="official trajectory centres; trajectory matrix world-to-camera inverted",
        matrix_source_to_arkit=m.tolist(),
        scale=s,
        matched=len(x),
        time_gap_max_s=float(max(gaps)),
        fit=int(train.sum()),
        check=int(test.sum()),
        fit_inliers=int((train & inliers).sum()),
        fit_median_m=float(np.median(error[train])),
        check_median_m=float(np.median(error[test])),
        check_p95_m=float(np.percentile(error[test], 95)),
        ransac_iterations=256,
        inlier_threshold_m=0.10,
        check_names=[names[i] for i in np.flatnonzero(test)],
        metric_calibration_accepted=bool(
            np.median(error[test]) < 0.10 and np.percentile(error[test], 95) < 0.20
        ),
    )
    np.savez(
        out / ((label + "_camera_centres.npz") if label else "camera_centres.npz"),
        sfm=x,
        arkit=y,
        check=test,
        error=error,
    )
    save(out / ((label + "_to_arkit.json") if label else "sfm_to_arkit.json"), report)
    print(json.dumps({k: v for k, v in report.items() if k != "check_names"}, indent=2))


def align_laser():
    import open3d as o3d

    out = ROOT / "outputs/quality/D"
    reg = o3d.pipelines.registration
    o3d.utility.random.seed(0)
    mesh = o3d.io.read_triangle_mesh(
        str(ROOT / "data/reference/47333462_3dod_mesh.ply")
    )
    source = mesh.sample_points_uniformly(100000)
    with np.load(out / "laser_sample.npz") as d:
        target = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(d["points"][::2]))
    voxel = 0.05

    def preprocess(p):
        p = p.voxel_down_sample(voxel)
        p.estimate_normals(
            o3d.geometry.KDTreeSearchParamHybrid(radius=voxel * 2, max_nn=30)
        )
        f = reg.compute_fpfh_feature(
            p, o3d.geometry.KDTreeSearchParamHybrid(radius=voxel * 5, max_nn=100)
        )
        return p, f

    src, sf = preprocess(source)
    dst, df = preprocess(target)
    started = time.time()
    global_fit = reg.registration_ransac_based_on_feature_matching(
        src,
        dst,
        sf,
        df,
        True,
        0.15,
        reg.TransformationEstimationPointToPoint(False),
        3,
        [
            reg.CorrespondenceCheckerBasedOnEdgeLength(0.9),
            reg.CorrespondenceCheckerBasedOnDistance(0.15),
        ],
        reg.RANSACConvergenceCriteria(100000, 0.999),
    )
    refined = reg.registration_icp(
        src,
        dst,
        0.10,
        global_fit.transformation,
        reg.TransformationEstimationPointToPlane(),
        reg.ICPConvergenceCriteria(max_iteration=80),
    )
    matrix = np.asarray(refined.transformation)
    # Check on held-back laser samples, not used by RANSAC/ICP.
    with np.load(out / "laser_sample.npz") as d:
        held = d["points"][1::2]
    moved = transform(np.asarray(source.points), matrix)
    dist = cKDTree(held).query(moved, workers=2)[0]
    accepted = bool(
        refined.fitness >= 0.40
        and refined.inlier_rmse <= 0.10
        and np.median(dist) < 0.10
    )
    report = dict(
        matrix_arkit_to_laser=matrix.tolist(),
        global_fitness=float(global_fit.fitness),
        global_rmse_m=float(global_fit.inlier_rmse),
        icp_fitness=float(refined.fitness),
        icp_rmse_m=float(refined.inlier_rmse),
        held_laser_check_median_m=float(np.median(dist)),
        held_laser_check_p95_m=float(np.percentile(dist, 95)),
        accepted_numeric_gates=accepted,
        needs_visual_overlay_check=True,
        voxel_m=voxel,
        max_ransac_iterations=100000,
        max_icp_iterations=80,
        calibration="ARKit geometry only; no custom mesh used to optimize registration",
        partial_two_station_reference=True,
        seconds=time.time() - started,
    )
    save(out / "arkit_to_laser.json", report)
    source.transform(matrix)
    o3d.io.write_point_cloud(str(out / "arkit_aligned.ply"), source)
    print(json.dumps(report, indent=2), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["prepare", "camera", "laser"])
    p.add_argument("--model", type=Path)
    p.add_argument("--frames", type=Path)
    p.add_argument("--label")
    a = p.parse_args()
    if a.command == "camera":
        camera_alignment(a.model, a.frames, a.label)
    else:
        {"prepare": prepare, "laser": align_laser}[a.command]()


if __name__ == "__main__":
    main()
