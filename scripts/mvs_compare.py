"""Frozen local/global evaluation; no case-wise alignment or threshold changes."""

import json
from pathlib import Path
import numpy as np
from mvs_colmap_adapter import read_array, clean_depth
from quality_evaluate import evaluate
from quality_visualize import mesh_render

ROOT = Path(__file__).resolve().parents[1]


def sparse_reference(folder, cfg):
    """Frozen sparse projected laser diagnostic; not dense ground truth."""
    from quality_reference import transform

    protocol = json.loads(
        (ROOT / "outputs/quality/D/evaluation-protocol.json").read_text()
    )
    matrix = np.asarray(protocol["matrix_sfm_to_laser"])
    scale = float(np.cbrt(np.linalg.det(matrix[:3, :3])))
    with np.load(folder / "mvs.npz") as m:
        i = m["names"].tolist().index(cfg["roi_reference"])
        t, f, z = m["T"][i], float(m["f"]), m["depth"][i]
    h, w = z.shape
    xyz = transform(
        np.load(ROOT / "outputs/quality/D/laser-evaluation-queries.npy"),
        np.linalg.inv(matrix),
    )
    q = xyz @ t[:, :3].T + t[:, 3]
    with np.errstate(divide="ignore", invalid="ignore"):
        uv = np.floor(q[:, :2] / q[:, 2:] * f + [w / 2, h / 2])
    good = (
        np.isfinite(uv).all(1)
        & (q[:, 2] > 0)
        & (uv[:, 0] >= 0)
        & (uv[:, 0] < w)
        & (uv[:, 1] >= 0)
        & (uv[:, 1] < h)
    )
    uv = uv[good].astype(int)
    ref = np.full(h * w, np.inf)
    np.minimum.at(ref, uv[:, 1] * w + uv[:, 0], q[good, 2])
    ref = ref.reshape(h, w)
    result = {}
    for name, box in cfg["rois"].items():
        x0, y0, x1, y1 = box
        sl = (slice(int(y0 * h), int(y1 * h)), slice(int(x0 * w), int(x1 * w)))
        valid = np.isfinite(ref[sl]) & (z[sl] > 0)
        error = abs(ref[sl][valid] - z[sl][valid]) * scale
        result[name] = dict(
            reference_pixels=int(np.isfinite(ref[sl]).sum()),
            retained_samples=len(error),
            mean_absolute_Z_error_m=float(error.mean()) if len(error) else None,
            median_absolute_Z_error_m=float(np.median(error)) if len(error) else None,
        )
    return result


def main():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    root = ROOT / "outputs/mvs-comparison"
    out = root / "RESULT"
    base = (ROOT / "outputs/previous-mesh/R0").resolve()
    cfg = json.loads((ROOT / "docs/results/mesh/registration.json").read_text())
    summaries = {}
    pictures = {}
    for label, p in [("R0", base), ("COLMAP", out)]:
        with np.load(p / "mvs.npz") as m:
            names = m["names"].tolist()
            ref = names.index(cfg["roi_reference"])
            z = m["depth"][ref]
            rgb = m["rgb"][ref]
            H, W = z.shape
            common = {
                n: float((m["depth"][names.index(n)] > 0).mean())
                for n in cfg["common_reference_views"]
            }
            global_cov = float((m["depth"] > 0).mean())
        rendered, visible = mesh_render(p, cfg["roi_reference"])
        rois = {}
        for k, b in cfg["rois"].items():
            x0, y0, x1, y1 = b
            sl = (slice(int(y0 * H), int(y1 * H)), slice(int(x0 * W), int(x1 * W)))
            rois[k] = dict(
                kept_fraction=float((z[sl] > 0).mean()),
                mesh_visible_fraction=float(visible[sl].mean()),
            )
        summaries[label] = dict(
            global_coverage=global_cov,
            common_coverage=float(np.mean(list(common.values()))),
            common_each=common,
            rois=rois,
            sparse_projected_reference=sparse_reference(p, cfg),
        )
        pictures[label] = [rgb, np.ma.masked_where(z <= 0, z), rendered]
    metrics = evaluate(out / "mesh.ply", label="MVS-COLMAP")
    baseline = json.loads((ROOT / "docs/results/mesh/D/R0/metrics.json").read_text())
    g = cfg["development_gates"]
    s = metrics["scores"]["0.05"]
    b = baseline["scores"]["0.05"]
    checks = dict(
        fscore_gain=s["approximate_fscore"] - b["approximate_fscore"]
        >= g["min_fscore_5cm_absolute_gain"],
        recall_gain=s["triangle_recall"] - b["triangle_recall"]
        >= g["min_laser_triangle_recall_5cm_absolute_gain"],
        surface_distance=metrics["mesh_to_laser_sampled_nn"]["mean_m"]
        <= baseline["mesh_to_laser_sampled_nn"]["mean_m"]
        * g["max_surface_nn_mean_ratio"],
    )
    report = dict(
        cases=summaries,
        metrics=metrics,
        baseline_metrics=baseline,
        checks=checks,
        eligible_development_candidate=all(checks.values()),
        not_full_room_acceptance=True,
        source="same R0 camera/RGB/held-out and TSDF; complete MVS implementation comparison",
        limitations=metrics["alignment_limitations"],
    )
    (root / "comparison.json").write_text(json.dumps(report, indent=2) + "\n")
    fig, axes = plt.subplots(2, 3, figsize=(12, 6.5))
    for row, label in enumerate(["R0", "COLMAP"]):
        for col, (im, title) in enumerate(
            zip(pictures[label], ["RGB", "Filtered camera-Z depth", "Same-volume TSDF"])
        ):
            ax = axes[row, col]
            ax.imshow(im, cmap="viridis", vmin=0, vmax=8.52)
            ax.set_title(label + ": " + title)
            ax.axis("off")
            ax.set_facecolor("#101820")
            for k, b in cfg["rois"].items():
                x0, y0, x1, y1 = b
                ax.add_patch(
                    plt.Rectangle(
                        (x0 * W, y0 * H),
                        (x1 - x0) * W,
                        (y1 - y0) * H,
                        fill=False,
                        color="#ff5644" if k == "wall" else "#32e4b9",
                        lw=1,
                    )
                )
    fig.tight_layout()
    fig.savefig(root / "comparison.png", dpi=160)
    plt.close(fig)
    print(
        json.dumps(
            dict(checks=checks, eligible=all(checks.values()), rois=summaries), indent=2
        )
    )


if __name__ == "__main__":
    main()
