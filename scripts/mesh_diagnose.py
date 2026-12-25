"""Bounded CPU diagnosis from fixed saved candidates, no depth recomputation."""

import json
from pathlib import Path
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from quality_visualize import mesh_render

ROOT = Path(__file__).resolve().parents[1]


def main():
    cfg = json.loads((ROOT / "outputs/mesh/registration.json").read_text())
    src = Path(cfg["baseline"])
    out = ROOT / "outputs/mesh/diagnosis"
    out.mkdir(exist_ok=False)
    with np.load(src / "depth_candidates.npz") as d:
        names = d["names"].tolist()
        i = names.index(cfg["roi_reference"])
        raw = d["raw_depth"]
        cost = d["photometric_cost"]
        rgb = d["rgb"][i] / 255
        H, W = raw.shape[1:]
        candidate = raw[i].copy()
        photometric = cost[i] < float(d["photometric_threshold"])
        assert np.array_equal(raw > 0, cost < float(d["photometric_threshold"]))
        global_candidate = float((raw > 0).mean())
    with np.load(src / "mvs.npz") as d:
        depth = d["depth"]
        kept = depth[i].copy()
        global_kept = float((depth > 0).mean())
    rendered, visible = mesh_render(src, cfg["roi_reference"])
    roi = {}
    for label, box in cfg["rois"].items():
        x0, y0, x1, y1 = box
        sl = (slice(int(y0 * H), int(y1 * H)), slice(int(x0 * W), int(x1 * W)))
        a = candidate[sl] > 0
        b = kept[sl] > 0
        roi[label] = dict(
            box=box,
            pixels=int(a.size),
            cost_pass_fraction=float(a.mean()),
            geometry_kept_fraction=float(b.mean()),
            geometry_removed_of_cost_pass=float((a & ~b).sum() / max(1, a.sum())),
            mesh_visible_fraction=float(visible[sl].mean()),
            valid_depth_without_visible_mesh_fraction=float((b & ~visible[sl]).mean()),
        )
    fig, axes = plt.subplots(2, 3, figsize=(13, 7))
    images = [
        rgb,
        photometric,
        kept > 0,
        rendered,
        np.ma.masked_where(candidate <= 0, candidate),
        np.ma.masked_where(kept <= 0, kept),
    ]
    titles = [
        "RGB; ROIs fixed before new results",
        "After photometric gate",
        "After geometric gate",
        "TSDF mesh, same camera",
        "Candidate depth (SfM units)",
        "Retained depth (SfM units)",
    ]
    for k, (ax, img, title) in enumerate(zip(axes.flat, images, titles)):
        im = ax.imshow(
            img,
            cmap="viridis" if k >= 4 else "gray",
            vmin=0 if k >= 4 else None,
            vmax=8.52 if k >= 4 else None,
        )
        if k >= 4:
            fig.colorbar(im, ax=ax, fraction=0.035)
        ax.set_title(title)
        ax.axis("off")
        ax.set_facecolor("#0a1117")
        for label, box in cfg["rois"].items():
            x0, y0, x1, y1 = box
            ax.add_patch(
                plt.Rectangle(
                    (x0 * W, y0 * H),
                    (x1 - x0) * W,
                    (y1 - y0) * H,
                    fill=False,
                    color="#ff5644" if label == "wall" else "#32e4b9",
                    lw=1.3,
                )
            )
    fig.tight_layout()
    fig.savefig(out / "stages.png", dpi=150)
    plt.close(fig)
    result = dict(
        reference=cfg["roi_reference"],
        global_candidate_coverage=global_candidate,
        global_kept_coverage=global_kept,
        rois=roi,
        pre_cost_depth_available=False,
        limitations=[
            "mesh projection visibility is not a unique causal attribution of fusion loss",
            "raw_depth was already photometrically filtered",
            "no ground truth inference from valid fraction",
        ],
    )
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
