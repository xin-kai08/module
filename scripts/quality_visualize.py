"""Reproducible common-view depth/mask and mesh rendering evidence."""

import argparse, json
from pathlib import Path
import numpy as np
from PIL import Image
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.spatial import cKDTree
from quality_reference import transform

ROOT = Path(__file__).resolve().parents[1]


def save(p, d):
    p.write_text(json.dumps(d, indent=2, allow_nan=False) + "\n")


def finite_mean(x):
    return float(np.mean(x)) if len(x) else None


def mesh_render(folder, name):
    import open3d as o3d

    cams = json.loads((folder / "cameras.json").read_text())
    cam = next(c for c in cams if c["name"] == name)
    with np.load(folder / "mvs.npz") as m:
        H, W = m["depth"].shape[1:]
        f = float(m["f"])
    mesh = o3d.io.read_triangle_mesh(str(folder / "mesh.ply"))
    faces = np.asarray(mesh.triangles)
    colors = np.asarray(mesh.vertex_colors)
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1.0]])
    T = np.eye(4)
    T[:3] = cam["T_camera_world_3x4"]
    rays = scene.create_rays_pinhole(K, T, W, H)
    hit = scene.cast_rays(rays)
    ids = hit["primitive_ids"].numpy()
    uv = hit["primitive_uvs"].numpy()
    valid = ids < len(faces)
    rgb = np.zeros((H, W, 3))
    rgb[:] = [0.04, 0.07, 0.09]
    bary = np.column_stack([1 - uv[valid].sum(1), uv[valid]])
    rgb[valid] = (colors[faces[ids[valid]]] * bary[:, :, None]).sum(1)
    return np.clip(rgb, 0, 1), valid


def summaries():
    base = ROOT / "outputs/quality"
    plan = json.loads((base / "selection.json").read_text())
    out = base / "figures"
    out.mkdir(exist_ok=True)
    rows = {}
    loaded = {}
    for case in ["A300", "A600", "A600-fixed", "C-off"]:
        folder = base / case
        if not (folder / "mvs.npz").exists():
            continue
        with np.load(folder / "mvs.npz") as m:
            loaded[case] = {k: m[k].copy() for k in m.files}
        d = loaded[case]
        names = d["names"].tolist()
        ids = [names.index(n) for n in plan["common_reference_views"]]
        rows[case] = dict(
            total_views=len(names),
            global_coverage=float((d["depth"] > 0).mean()),
            common_reference_views=plan["common_reference_views"],
            common_coverage=float((d["depth"][ids] > 0).mean()),
            common_each={
                n: float((d["depth"][names.index(n)] > 0).mean())
                for n in plan["common_reference_views"]
            },
        )
    for case in ["A600", "A600-fixed", "C-off"]:
        if case not in loaded:
            continue
        for name in plan["common_reference_views"]:
            a = loaded["A300"]
            b = loaded[case]
            i = a["names"].tolist().index(name)
            j = b["names"].tolist().index(name)
            if not np.array_equal(a["rgb"][i], b["rgb"][j]) or not np.array_equal(
                a["T"][i], b["T"][j]
            ):
                raise AssertionError("Common RGB/camera changed")
    save(base / "common-depth-summary.json", rows)
    fig, ax = plt.subplots(figsize=(9, 4))
    cases = list(rows)
    vals = [rows[c]["common_coverage"] * 100 for c in cases]
    ax.bar(
        cases, vals, color=["#316da4", "#99b9d5", "#4aa58a", "#d6a25e"][: len(cases)]
    )
    ax.set_ylabel("Valid depth pixels on SAME 12 views (%)")
    ax.set_ylim(0, 100)
    ax.grid(axis="y", alpha=0.2)
    for i, v in enumerate(vals):
        ax.text(i, v + 1, f"{v:.2f}%", ha="center")
    fig.tight_layout()
    fig.savefig(out / "common-depth-coverage.png", dpi=150)
    plt.close(fig)
    if "C-off" in loaded:
        filter_figure(base, plan, loaded, out)


def filter_figure(base, plan, loaded, out):
    a = loaded["A300"]
    b = loaded["C-off"]
    name = plan["roi"]["name"]
    i = a["names"].tolist().index(name)
    on = a["depth"][i]
    off = b["depth"][i]
    rgb = a["rgb"][i] / 255
    H, W = on.shape
    T = a["T"][i]
    f = float(a["f"])
    protocol = json.loads((base / "D/evaluation-protocol.json").read_text())
    M = np.asarray(protocol["matrix_sfm_to_laser"])
    scale = float(np.cbrt(np.linalg.det(M[:3, :3])))
    points = transform(
        np.load(base / "D/laser-evaluation-queries.npy"), np.linalg.inv(M)
    )
    q = points @ T[:, :3].T + T[:, 3]
    with np.errstate(divide="ignore", invalid="ignore"):
        uv = np.floor(q[:, :2] / q[:, 2:] * f + [W / 2, H / 2])
    valid = (
        np.isfinite(uv).all(1)
        & (q[:, 2] > 0)
        & (uv[:, 0] >= 0)
        & (uv[:, 0] < W)
        & (uv[:, 1] >= 0)
        & (uv[:, 1] < H)
    )
    uv = uv[valid].astype(int)
    z = np.full(H * W, np.inf)
    np.minimum.at(z, uv[:, 1] * W + uv[:, 0], q[valid, 2])
    z = z.reshape(H, W)
    gt = np.isfinite(z)
    error = np.abs(off - z) * scale
    removed = (off > 0) & (on == 0)
    retained = on > 0
    x0, y0, x1, y1 = plan["roi"]["crop_fraction"]
    sl = (slice(int(y0 * H), int(y1 * H)), slice(int(x0 * W), int(x1 * W)))

    def measures(mask):
        m = mask & gt
        return dict(
            pixels=int(mask.sum()),
            laser_supported_pixels=int(m.sum()),
            projected_sampled_laser_mean_abs_z_m=finite_mean(error[m]),
        )

    report = dict(
        reference_name=name,
        crop_fraction=plan["roi"]["crop_fraction"],
        filter_changed_only="geometry; upstream cost and TSDF support retained",
        on_off_values_equal_where_retained=bool(
            np.array_equal(on[retained], off[retained])
        ),
        full_frame=dict(
            before=measures(off > 0),
            retained=measures(retained),
            removed=measures(removed),
        ),
        roi={},
        laser_projection_limitation="sampled projected Z, sparse and affected by registration/visibility; not dense depth ground truth",
    )
    for label, mask in [
        ("before", off > 0),
        ("retained", retained),
        ("removed", removed),
    ]:
        active = mask[sl]
        supported = active & gt[sl]
        report["roi"][label] = dict(
            pixels=int(active.sum()),
            laser_supported_pixels=int(supported.sum()),
            projected_sampled_laser_mean_abs_z_m=finite_mean(error[sl][supported]),
        )
    save(base / "C-comparison.json", report)
    before = np.where(off > 0, off * scale, np.nan)
    after = np.where(on > 0, on * scale, np.nan)
    overlay = rgb.copy()
    overlay[removed] = 0.35 * overlay[removed] + 0.65 * np.array([1, 0.12, 0.05])
    fig, axes = plt.subplots(2, 3, figsize=(13, 7))
    images = [
        rgb,
        np.ma.masked_invalid(before),
        np.ma.masked_invalid(after),
        overlay,
        np.ma.masked_where(~((off > 0) & gt), error),
        np.ma.masked_where(~((on > 0) & gt), error),
    ]
    titles = [
        "Same reference RGB",
        "Geometry filter OFF (metres)",
        "Geometry filter ON (metres)",
        "Removed pixels (red)",
        "OFF abs Z error (sampled laser)",
        "ON abs Z error (sampled laser)",
    ]
    for k, (ax, img, title) in enumerate(zip(axes.flat, images, titles)):
        if k in [1, 2]:
            im = ax.imshow(img, cmap="viridis", vmin=0, vmax=3)
            fig.colorbar(im, ax=ax, fraction=0.035)
        elif k in [4, 5]:
            im = ax.imshow(img, cmap="magma", vmin=0, vmax=0.3)
            fig.colorbar(im, ax=ax, fraction=0.035)
        else:
            ax.imshow(img)
        ax.set_title(title, fontsize=10)
        ax.axis("off")
        ax.set_facecolor("#1c2b34")
    fig.suptitle(
        name
        + " | ROI fixed before new depth results; red = removed, not corrected values",
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(out / "filter-depth-full.png", dpi=150)
    plt.close(fig)
    renders = []
    for case in ["C-off", "A300"]:
        image, mask = mesh_render(base / case, name)
        Image.fromarray((image * 255).astype("u1")).save(
            out / (case + "-mesh-reference.png")
        )
        renders.append(image)
    fig, axes = plt.subplots(1, 3, figsize=(12, 4))
    for ax, img, title in zip(
        axes,
        [rgb[sl], renders[0][sl], renders[1][sl]],
        [
            "Predeclared RGB crop",
            "Mesh: geometry filter OFF",
            "Mesh: geometry filter ON",
        ],
    ):
        ax.imshow(img)
        ax.set_title(title, fontsize=10)
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(out / "filter-local-mesh.png", dpi=160)
    plt.close(fig)


def heatmaps():
    base = ROOT / "outputs/quality"
    out = base / "figures"
    out.mkdir(exist_ok=True)
    cases = [
        p
        for p in (base / "D").iterdir()
        if p.is_dir() and (p / "metrics.json").exists()
    ]
    if not cases:
        return
    fig, axes = plt.subplots(2, len(cases), figsize=(4 * len(cases), 7), squeeze=False)
    for j, p in enumerate(cases):
        with np.load(p / "distance-queries.npz") as d:
            xyz = d["laser_points"][::15]
            errors = d["laser_to_mesh"][::15]
        for row, (a, b) in enumerate([(0, 1), (0, 2)]):
            ax = axes[row, j]
            im = ax.scatter(
                xyz[:, a], xyz[:, b], c=errors, s=2, vmin=0, vmax=0.3, cmap="magma"
            )
            ax.set_aspect("equal")
            ax.set_title(p.name + (" XY" if row == 0 else " XZ"))
            ax.set_xlabel("metres")
    fig.colorbar(
        im,
        ax=axes.ravel().tolist(),
        label="FARO point to mesh triangle distance (m), clipped at0.3",
    )
    fig.savefig(out / "laser-to-mesh-heatmaps.png", dpi=140, bbox_inches="tight")
    plt.close(fig)


def alignment_overlay():
    import open3d as o3d

    base = ROOT / "outputs/quality"
    out = base / "D"
    with np.load(out / "laser_sample.npz") as d:
        laser = d["points"][::12]
    rec = json.loads((out / "arkit_to_laser.json").read_text())
    mesh = o3d.io.read_triangle_mesh(
        str(ROOT / "data/reference/47333462_3dod_mesh.ply")
    )
    arkit = transform(
        np.asarray(mesh.vertices)[::8], np.asarray(rec["matrix_arkit_to_laser"])
    )
    fig, axes = plt.subplots(1, 3, figsize=(14, 5))
    for ax, (i, j), title in zip(axes, [(0, 1), (0, 2), (1, 2)], ["XY", "XZ", "YZ"]):
        ax.scatter(
            laser[:, i],
            laser[:, j],
            s=0.6,
            c="#267cb7",
            alpha=0.3,
            label="FARO, fixed two stations",
        )
        ax.scatter(
            arkit[:, i],
            arkit[:, j],
            s=0.5,
            c="#e78136",
            alpha=0.2,
            label="ARKit, frozen transform",
        )
        ax.set_aspect("equal")
        ax.set_title(title)
        ax.set_xlabel("metres")
    axes[0].legend(markerscale=5, fontsize=8)
    fig.suptitle(
        "Alignment inspection only: ARKit used for registration; custom meshes were not optimized"
    )
    fig.tight_layout()
    fig.savefig(out / "alignment-overlay.png", dpi=150)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["summary", "heatmaps", "alignment"])
    a = p.parse_args()
    {"summary": summaries, "heatmaps": heatmaps, "alignment": alignment_overlay}[
        a.command
    ]()


if __name__ == "__main__":
    main()
