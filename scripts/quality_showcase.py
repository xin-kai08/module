"""Generate a local, bounded experiment showcase from existing outputs.

No server is started. Viewers and model downloads remain local, outside Git.
"""

import argparse
import html
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def extract(folder):
    import numpy as np
    import pycolmap

    rec = pycolmap.Reconstruction(str(folder / "registered"))
    xyz = np.array([p.xyz for p in rec.points3D.values()])
    centers = np.array([im.projection_center() for im in rec.images.values()])
    # An evenly spaced, bounded plot sample, not a change to reconstruction.
    np.savez_compressed(
        folder / "sfm-plot.npz", xyz=xyz[:: max(1, len(xyz) // 12000)], centers=centers
    )


def build():
    import numpy as np
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image
    from quality_visualize import mesh_render

    base = ROOT / "outputs/quality"
    ledger = json.loads((base / "budget.json").read_text())
    chosen = ledger["B_selected"]
    folder = base / chosen
    subprocess.run(
        [
            str(ROOT / ".venv-recon/bin/python"),
            str(Path(__file__).resolve()),
            "--extract",
            str(folder),
        ],
        check=True,
    )
    cams = json.loads((folder / "cameras.json").read_text())
    # Match the existing Viewer default (45% through camera list), not an error-picked view.
    name = cams[int(len(cams) * 0.45)]["name"]
    with np.load(folder / "mvs.npz") as m:
        i = m["names"].tolist().index(name)
        rgb, depth = m["rgb"][i], m["depth"][i]
    mesh, _ = mesh_render(folder, name)
    with np.load(folder / "sfm-plot.npz") as s:
        xyz, centers = s["xyz"], s["centers"]
    fig, axes = plt.subplots(2, 3, figsize=(13, 7))
    axes[0, 0].imshow(rgb)
    axes[0, 0].set_title("1. Prepared RGB (MVS reference)")
    axes[0, 1].scatter(xyz[:, 0], xyz[:, 2], s=0.2, c="#6c8190")
    axes[0, 1].scatter(centers[:, 0], centers[:, 2], s=4, c="#df8051")
    axes[0, 1].set_aspect("equal")
    axes[0, 1].set_title("2. New SfM: points and camera centres, XZ")
    im = axes[0, 2].imshow(np.ma.masked_where(depth <= 0, depth), cmap="viridis")
    fig.colorbar(im, ax=axes[0, 2], fraction=0.04)
    axes[0, 2].set_title("3. MVS camera-Z depth (SfM units)")
    axes[1, 0].imshow(depth > 0, cmap="gray", vmin=0, vmax=1)
    axes[1, 0].set_title("4. Valid depth mask (white = retained)")
    axes[1, 1].imshow(mesh)
    axes[1, 1].set_title("5. TSDF mesh, same reference camera")
    screenshot = folder / "splat.png"
    if screenshot.exists():
        axes[1, 2].imshow(Image.open(screenshot))
        axes[1, 2].set_title("6. New 3DGS, SAME viewer initial camera")
    else:
        axes[1, 2].text(0.5, 0.5, "3DGS browser preview unavailable", ha="center")
    for ax in axes.flat:
        ax.axis("off")
    fig.suptitle(
        chosen
        + " | same initial camera / one new SfM frame; partial room, not a full-room quality pass"
    )
    fig.tight_layout()
    figures = base / "figures"
    figures.mkdir(exist_ok=True)
    fig.savefig(figures / "pipeline.png", dpi=150)
    plt.close(fig)
    cases = ["A300", "A600-fixed", "C-off", chosen, "ARKit"]
    rows = []
    for case in cases:
        p = base / "D" / case / "metrics.json"
        if not p.exists():
            continue
        m = json.loads(p.read_text())
        rows.append(
            f"<tr><td>{html.escape(case)}</td><td>{100*m['mesh_to_laser_sampled_nn']['mean_m']:.2f}</td><td>{100*m['laser_to_mesh_triangles']['mean_m']:.2f}</td><td>{m['scores']['0.05']['approximate_fscore']:.3f}</td></tr>"
        )
    target = base / "showcase"
    target.mkdir(exist_ok=True)
    pictures = [
        ("pipeline.png", "完整中間流程"),
        ("common-depth-coverage.png", "共同12視角有效深度"),
        ("filter-local-mesh.png", "固定局部：表面與缺洞"),
        ("filter-depth-full.png", "深度與移除遮罩"),
        ("laser-to-mesh-heatmaps.png", "固定雷射範圍的缺失與距離"),
    ]
    body = "".join(
        f'<h2>{t}</h2><img src="../figures/{f}" alt="{t}">'
        for f, t in pictures
        if (figures / f).exists()
    )
    doc = f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>四組重建實驗</title><style>body{{font:17px sans-serif;background:#101a23;color:#e9f0f4;max-width:1100px;margin:36px auto;padding:20px;line-height:1.6}}img{{width:100%;background:white}}a{{color:#7bd6e3}}td,th{{padding:10px;border-bottom:1px solid #496073}}table{{border-collapse:collapse}}</style><h1>四組實驗與中間流程</h1><p>同一開發場景，仍有分塊與缺洞。數字是兩站雷射、固定範圍的描述性評估；不是完整房間驗收。ARKit參與對齊，具有比較上的優勢。2cm門檻不代表標定精度。B600尺度校準P95=22.37cm，未通過20cm門檻，因此不列其公尺誤差。</p><p><a href="../{chosen}/viewer.html">開啟新SfM的3DGS／網格Viewer</a> · <a href="../{chosen}/scene.glb" download>下載新SfM網格GLB</a> · <a href="../A600-fixed/scene.glb" download>下載固定SfM的600視角GLB</a></p><table><tr><th>版本</th><th>網格→雷射平均 cm ↓</th><th>雷射→網格平均 cm ↓</th><th>近似F@5cm ↑</th></tr>{''.join(rows)}</table>{body}<h2>對齊檢查</h2><img src="../D/alignment-overlay.png" alt="雷射與ARKit對齊"><p>完整控制變因、失敗結果、重現指令及限制見 docs/quality-experiments-stage.md。此頁只讀既有產物，不重新訓練。</p></html>"""
    (target / "index.html").write_text(doc)
    print(target / "index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    extract(args.extract) if args.extract else build()
