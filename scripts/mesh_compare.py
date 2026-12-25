"""Frozen development selection plus same-camera mesh evidence; no parameter search."""

import json
from pathlib import Path
import numpy as np
from quality_visualize import mesh_render

ROOT = Path(__file__).resolve().parents[1]


def main():
    base = ROOT / "outputs/mesh"
    cfg = json.loads((base / "registration.json").read_text())
    rows = []
    for case in ["R0", "R1", "R2"]:
        folder = base / case
        if not (folder / "gate-check.json").exists():
            continue
        gate = json.loads((folder / "gate-check.json").read_text())
        diag = json.loads((folder / "diagnostic-summary.json").read_text())
        metrics = json.loads(
            (ROOT / "outputs/quality/D" / case / "metrics.json").read_text()
        )
        rows.append(dict(case=case, gate=gate, diagnostics=diag, metrics=metrics))
    eligible = [
        r
        for r in rows
        if r["case"] != "R0" and r["gate"]["eligible_development_candidate"]
    ]
    best = (
        max(
            eligible,
            key=lambda r: (
                r["gate"]["triangle_recall_5cm"],
                r["gate"]["approx_fscore_5cm"],
                -r["gate"]["surface_nn_mean_m"],
            ),
        )
        if eligible
        else next(r for r in rows if r["case"] == "R0")
    )
    selection = dict(
        case=best["case"],
        improvement_adopted=bool(eligible),
        eligible_cases=[r["case"] for r in eligible],
        rule="all preregistered development gates, then max recall, Fscore, lower surface distance; otherwise baseline R0",
        full_room_pass=False,
        source=str(base / best["case"]),
    )
    target = base / "selection.json"
    if target.exists() and json.loads(target.read_text()) != selection:
        raise ValueError("Do not overwrite previous selection")
    target.write_text(json.dumps(selection, indent=2) + "\n")
    (base / "comparison-summary.json").write_text(json.dumps(rows, indent=2) + "\n")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    reference = cfg["roi_reference"]
    images = []
    labels = []
    with np.load(base / "R0/mvs.npz") as d:
        i = d["names"].tolist().index(reference)
        rgb = d["rgb"][i] / 255
        H, W = rgb.shape[:2]
    images.append(rgb)
    labels.append("Reference RGB")
    for row in rows:
        mesh, _ = mesh_render(base / row["case"], reference)
        images.append(mesh)
        labels.append(row["case"] + " TSDF mesh")
    fig, axes = plt.subplots(
        2, len(images), figsize=(4 * len(images), 7), squeeze=False
    )
    x0, y0, x1, y1 = cfg["rois"]["wall"]
    sl = (slice(int(y0 * H), int(y1 * H)), slice(int(x0 * W), int(x1 * W)))
    for k, (image, label) in enumerate(zip(images, labels)):
        axes[0, k].imshow(image)
        axes[0, k].set_title(label)
        axes[0, k].add_patch(
            plt.Rectangle(
                (x0 * W, y0 * H),
                (x1 - x0) * W,
                (y1 - y0) * H,
                fill=False,
                color="#ff5644",
            )
        )
        axes[1, k].imshow(image[sl], interpolation="nearest")
        axes[1, k].set_title("Same predeclared wall crop")
        for ax in axes[:, k]:
            ax.axis("off")
            ax.set_facecolor("#0a1117")
    fig.suptitle(
        "Fixed SfM, image and TSDF volume; black is missing mesh, not a wall texture"
    )
    fig.tight_layout()
    fig.savefig(base / "mesh-comparison.png", dpi=150)
    plt.close(fig)
    fig, axes = plt.subplots(1, 3, figsize=(12, 4))
    cases = [r["case"] for r in rows]
    data = [
        (
            [r["gate"]["approx_fscore_5cm"] for r in rows],
            "Approx. F @5cm (higher better)",
        ),
        (
            [r["gate"]["surface_nn_mean_m"] * 100 for r in rows],
            "Surface to laser mean cm (lower better)",
        ),
        (
            [
                r["diagnostics"]["rois"]["wall"]["mesh_visible_fraction"] * 100
                for r in rows
            ],
            "Wall crop visible mesh % (not accuracy)",
        ),
    ]
    for ax, (values, title) in zip(axes, data):
        ax.bar(cases, values, color=["#647789", "#35a18c", "#da9b40"][: len(cases)])
        ax.set_title(title, fontsize=10)
        for i, v in enumerate(values):
            ax.text(i, v, f"{v:.3f}", ha="center", va="bottom")
    fig.tight_layout()
    fig.savefig(base / "metrics-comparison.png", dpi=150)
    plt.close(fig)
    print(json.dumps(selection, indent=2))


if __name__ == "__main__":
    main()
