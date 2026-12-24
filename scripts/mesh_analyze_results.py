"""CPU evaluation of frozen cases; never adjusts alignment or thresholds."""

import argparse, json, time
from pathlib import Path
import numpy as np
from quality_visualize import mesh_render
from quality_evaluate import evaluate

ROOT = Path(__file__).resolve().parents[1]


def analyze(case):
    cfg = json.loads((ROOT / "outputs/mesh/registration.json").read_text())
    folder = ROOT / "outputs/mesh" / case
    with np.load(folder / "depth_candidates.npz") as c:
        assert int(c["schema_version"]) == 2
        raw = c["raw_depth"]
        before = c["unfiltered_depth"]
        cost = c["photometric_cost"]
        names = c["names"].tolist()
        assert np.array_equal(
            raw, np.where(cost < float(c["photometric_threshold"]), before, 0)
        )
        ref = names.index(cfg["roi_reference"])
        raw_ref = raw[ref]
        H, W = raw.shape[1:]
        global_candidate = float((raw > 0).mean())
    with np.load(folder / "mvs.npz") as m:
        depth = m["depth"]
        kept = depth[ref]
        global_kept = float((depth > 0).mean())
        rgb = m["rgb"][ref].copy()
        common = {
            n: float((depth[names.index(n)] > 0).mean())
            for n in cfg["common_reference_views"]
        }
        with np.load(Path(cfg["baseline"]) / "mvs.npz") as base:
            for k in ["names", "T", "f", "rgb"]:
                assert np.array_equal(m[k], base[k]), "Changed common data " + k
    rendered, visible = mesh_render(folder, cfg["roi_reference"])
    roi = {}
    for label, box in cfg["rois"].items():
        x0, y0, x1, y1 = box
        sl = (slice(int(y0 * H), int(y1 * H)), slice(int(x0 * W), int(x1 * W)))
        a = raw_ref[sl] > 0
        b = kept[sl] > 0
        roi[label] = dict(
            cost_pass_fraction=float(a.mean()),
            geometry_kept_fraction=float(b.mean()),
            mesh_visible_fraction=float(visible[sl].mean()),
            geometry_removed_of_cost_pass=float((a & ~b).sum() / max(1, a.sum())),
        )
    summary = dict(
        case=case,
        global_candidate_coverage=global_candidate,
        global_kept_coverage=global_kept,
        common_coverage=float(np.mean(list(common.values()))),
        common_each=common,
        rois=roi,
        full_candidate_gate_reproduced=True,
        common_names_cameras_intrinsics_RGB_exact=True,
    )
    (folder / "diagnostic-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 4, figsize=(13, 3.5))
    for ax, img, title in zip(
        axes,
        [
            rgb,
            np.ma.masked_where(raw_ref <= 0, raw_ref),
            np.ma.masked_where(kept <= 0, kept),
            rendered,
        ],
        ["RGB", "After photometric gate", "After geometry gate", "TSDF mesh"],
    ):
        im = ax.imshow(img, cmap="viridis", vmin=0, vmax=8.52)
        ax.set_title(case + ": " + title)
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
                    lw=1,
                )
            )
    fig.tight_layout()
    fig.savefig(folder / "comparison.png", dpi=160)
    plt.close(fig)
    metric = evaluate(folder / "mesh.ply", label=case)
    baseline = json.loads(
        (Path(cfg["baseline"]).parent / "D/A300/metrics.json").read_text()
    )
    g = cfg["development_gates"]
    fscore = metric["scores"]["0.05"]["approximate_fscore"]
    recall = metric["scores"]["0.05"]["triangle_recall"]
    precision_distance = metric["mesh_to_laser_sampled_nn"]["mean_m"]
    passed = dict(
        fscore_gain=fscore - baseline["scores"]["0.05"]["approximate_fscore"]
        >= g["min_fscore_5cm_absolute_gain"],
        recall_gain=recall - baseline["scores"]["0.05"]["triangle_recall"]
        >= g["min_laser_triangle_recall_5cm_absolute_gain"],
        surface_distance=precision_distance
        <= baseline["mesh_to_laser_sampled_nn"]["mean_m"]
        * g["max_surface_nn_mean_ratio"],
    )
    result = dict(
        case=case,
        eligible_development_candidate=all(passed.values()),
        checks=passed,
        approx_fscore_5cm=fscore,
        triangle_recall_5cm=recall,
        surface_nn_mean_m=precision_distance,
        not_full_room_acceptance=True,
    )
    (folder / "gate-check.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--wait", action="store_true")
    p.add_argument("--cases", nargs="+", default=["R0", "R1", "R2"])
    a = p.parse_args()
    deadline = time.time() + 11100
    for case in a.cases:
        folder = ROOT / "outputs/mesh" / case
        while not (folder / "experiment.json").exists():
            if not a.wait or time.time() > deadline:
                raise RuntimeError("Case unavailable: " + case)
            ledger = ROOT / "outputs/mesh/budget.json"
            if ledger.exists():
                d = json.loads(ledger.read_text())
                j = next((j for j in d["jobs"] if j["case"] == case), None)
                if j and j["state"] == "failed":
                    print("Skipping failed case " + case, flush=True)
                    break
                if d["state"] == "finished" and not j:
                    print("Skipping unrun case " + case, flush=True)
                    break
            time.sleep(3)
        else:
            analyze(case)


if __name__ == "__main__":
    main()
