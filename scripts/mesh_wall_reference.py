"""Fixed ROI sparse projected-reference diagnostic, never used as dense truth."""

import argparse, json
from pathlib import Path
import numpy as np
from quality_reference import transform

ROOT = Path(__file__).resolve().parents[1]


def stats(values):
    return dict(
        n=len(values),
        mean_m=float(np.mean(values)) if len(values) else None,
        median_m=float(np.median(values)) if len(values) else None,
        p95_m=float(np.percentile(values, 95)) if len(values) else None,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cases", nargs="+")
    a = p.parse_args()
    base = ROOT / "outputs/mesh"
    cfg = json.loads((base / "registration.json").read_text())
    protocol = json.loads(
        (ROOT / "outputs/quality/D/evaluation-protocol.json").read_text()
    )
    with np.load(base / "R0/mvs.npz") as m:
        i = m["names"].tolist().index(cfg["roi_reference"])
        T = m["T"][i]
        f = float(m["f"])
        H, W = m["depth"].shape[1:]
    M = np.asarray(protocol["matrix_sfm_to_laser"])
    scale = float(np.cbrt(np.linalg.det(M[:3, :3])))
    x = transform(
        np.load(ROOT / "outputs/quality/D/laser-evaluation-queries.npy"),
        np.linalg.inv(M),
    )
    q = x @ T[:, :3].T + T[:, 3]
    with np.errstate(divide="ignore", invalid="ignore"):
        uv = np.floor(q[:, :2] / q[:, 2:] * f + [W / 2, H / 2])
    good = (
        np.isfinite(uv).all(1)
        & (q[:, 2] > 0)
        & (uv[:, 0] >= 0)
        & (uv[:, 0] < W)
        & (uv[:, 1] >= 0)
        & (uv[:, 1] < H)
    )
    uv = uv[good].astype(int)
    ref = np.full(H * W, np.inf)
    np.minimum.at(ref, uv[:, 1] * W + uv[:, 0], q[good, 2])
    ref = ref.reshape(H, W)
    result = dict(
        reference=cfg["roi_reference"],
        limitation="sparse projected FARO samples affected by alignment/occlusion; not dense ground truth; small retained sample counts cannot establish accuracy",
        cases={},
    )
    for case in a.cases:
        folder = base / case
        with np.load(folder / "depth_candidates.npz") as c:
            before = c["unfiltered_depth"][i]
            raw = c["raw_depth"][i]
        with np.load(folder / "mvs.npz") as m:
            kept = m["depth"][i]
        rows = {}
        for label, box in cfg["rois"].items():
            x0, y0, x1, y1 = box
            sl = (slice(int(y0 * H), int(y1 * H)), slice(int(x0 * W), int(x1 * W)))
            r = ref[sl]
            support = np.isfinite(r)
            row = dict(reference_pixels=int(support.sum()))
            for name, z in [
                ("before_cost", before),
                ("after_cost", raw),
                ("after_geometry", kept),
            ]:
                d = z[sl]
                mask = support & (d > 0)
                row[name] = stats(np.abs(d[mask] - r[mask]) * scale)
            rows[label] = row
        result["cases"][case] = rows
    (base / "wall-reference-check.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
