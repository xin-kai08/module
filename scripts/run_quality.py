"""Bounded, explicit experiment cases; production CLI defaults are unchanged.

The C-off control is an experimental NPZ consumed by the low-level TSDF function,
not a completed/accepted production MVS workspace.
"""

import argparse, json, shutil, time, os
from pathlib import Path
import numpy as np
from recon.workspace import Workspace, save, sha, validate_depth
from recon.pipeline import import_sfm

ROOT = Path(__file__).resolve().parents[1]
OLD = Path(
    os.environ.get(
        "QUALITY_BASELINE_ROOT", "/root/.codex/worktrees/staged-reconstruction/module"
    )
)


def progress(stage, percent, **kw):
    print(json.dumps(dict(stage=stage, percent=percent, **kw)), flush=True)


def setup_selection():
    import pycolmap as pc

    rec = pc.Reconstruction(str(ROOT / "handoff/rgb1805/sparse/0"))
    all_names = sorted(im.name for im in rec.images.values() if im.has_pose)
    old = json.loads((OLD / "outputs/p1-pr2-300-v1/registration.json").read_text())
    base = old["image_names"]
    remaining = sorted(set(all_names) - set(base))
    extra = [remaining[i] for i in np.linspace(0, len(remaining) - 1, 300, dtype=int)]
    dense = sorted(base + extra)
    train = lambda names: set(n for i, n in enumerate(sorted(names)) if i % 8)
    common = sorted(train(base) & train(dense))
    refs = [common[i] for i in np.linspace(0, len(common) - 1, 12, dtype=int)]
    # Select a central image and central crop from RGB before any new depth result.
    roi_name = refs[len(refs) // 2]
    plan = dict(
        schema_version=1,
        base=base,
        dense=dense,
        common_reference_views=refs,
        common_training_views=common,
        roi=dict(name=roi_name, crop_fraction=[0.25, 0.25, 0.75, 0.75]),
        selection="original300 plus uniform300 from remaining registered views",
        comparison="depth/geometry only; different held-out lists forbid direct GS PSNR ranking",
        model_hashes={
            p.name: sha(p) for p in (ROOT / "handoff/rgb1805/sparse/0").glob("*.bin")
        },
    )
    out = ROOT / "outputs/quality"
    out.mkdir(parents=True, exist_ok=True)
    if (out / "selection.json").exists():
        raise FileExistsError(out / "selection.json")
    save(out / "selection.json", plan)
    return plan


def mvs(case):
    from recon.geometry import depth_maps, fuse
    from recon.stereo import patchmatch

    plan = json.loads((ROOT / "outputs/quality/selection.json").read_text())
    names = plan["base"] if case == "A300" else plan["dense"]
    out = ROOT / "outputs/quality" / case
    out.mkdir()
    photos = OLD / "data/prepared/47333462_vga_wide_all/images"
    cfg = dict(source=str(photos), source_hashes=None, limit=len(names), steps=10000)
    # Explicit SfM import validates source photo checksums and copies model bytes.
    ws = Workspace(out, cfg)
    import_sfm(
        ws,
        ROOT / "handoff/rgb1805/sparse/0",
        photos,
        ROOT / "handoff/rgb1805/images.sha256",
        len(names),
        selected_names=names,
    )
    # This experimental run is consumed via import, not resume against a raw input inventory.
    ws.data["config"]["source"] = None
    ws.data["config"]["source_hashes"] = None
    ws.write()
    save(out / "config.json", ws.data["config"])
    frozen = json.loads((OLD / "outputs/p1-pr2-300-v1/depth.json").read_text())

    def stereo(folder, cams, scale, near, far, report):
        return patchmatch(
            folder,
            cams,
            frozen["median_z"],
            frozen["near"],
            frozen["far"],
            report,
            diagnostics=True,
            stable_view_seeds=True,
        )

    started = time.time()
    depth = depth_maps(out, ws.check("sfm"), progress, stereo=stereo)
    save(out / "depth.json", depth)
    validate_depth(out)
    ws.record(
        "mvs",
        ["mvs.npz", "cameras.json", "depth.json"]
        + ["rgb/" + p.name for p in sorted((out / "rgb").iterdir())],
        dict(depth, stage_seconds=time.time() - started),
        params=dict(frozen_search_range=frozen, stable_view_seeds=True),
    )
    import torch

    torch.cuda.empty_cache()
    started = time.time()
    mesh = fuse(out)
    save(out / "geometry.json", mesh)
    ws.record(
        "tsdf",
        ["mesh.npz", "mesh.ply", "geometry.json"],
        dict(mesh, stage_seconds=time.time() - started),
    )
    from recon.export import bundle

    started = time.time()
    result = bundle(out, kind="mesh")
    ws.record(
        "export",
        result["files"],
        dict(result, stage_seconds=time.time() - started),
        params=dict(kind="mesh"),
        kind="mesh",
    )
    save(
        out / "experiment.json",
        dict(
            case=case,
            conventions=ws.data["conventions"],
            depth=depth,
            mesh=mesh,
            selection_sha256=sha(ROOT / "outputs/quality/selection.json"),
            model_preserved=True,
        ),
    )


def replay():
    import torch
    from recon.stereo import geometric_consistency, gpu
    from recon.geometry import fuse

    src = ROOT / "outputs/quality/A300"
    out = ROOT / "outputs/quality/C-off"
    out.mkdir()
    with np.load(src / "depth_candidates.npz", allow_pickle=False) as d:
        if int(d["schema_version"]) != 1:
            raise ValueError("candidate schema")
        raw, T, rank = [gpu(d[k]) for k in ["raw_depth", "T", "rank"]]
        f = float(d["f"])
        on = geometric_consistency(raw, T, f, rank, 2).cpu().numpy()
        with np.load(src / "mvs.npz") as original:
            if not np.array_equal(on, original["depth"]):
                raise AssertionError("Replay differs from original filtering")
        off = geometric_consistency(raw, T, f, rank, 0).cpu().numpy()
        np.savez_compressed(
            out / "mvs.npz", names=d["names"], T=d["T"], f=f, rgb=d["rgb"], depth=off
        )
        summary = dict(
            views=len(raw),
            width=off.shape[2],
            height=off.shape[1],
            coverage=float((off > 0).mean()),
            median_z=json.loads((src / "depth.json").read_text())["median_z"],
            geometric_filter_enabled=False,
            photometric_filter_enabled=True,
            experimental_only=True,
        )
    for name in ["cameras.json"]:
        shutil.copy2(src / name, out / name)
    shutil.copytree(src / "rgb", out / "rgb")
    save(out / "depth.json", summary)
    torch.cuda.empty_cache()
    mesh = fuse(out, volume=frozen_volume())
    save(out / "geometry.json", mesh)
    from recon.texture import textured_glb

    texture = textured_glb(out)
    save(
        out / "experiment.json",
        dict(
            case="C",
            experimental_only=True,
            production_workspace=False,
            changed_only="cross-view geometric consistency",
            source_candidate=str(src / "depth_candidates.npz"),
            candidate_sha256=sha(src / "depth_candidates.npz"),
            on_replay_exact=True,
            on=str(src),
            off=str(out),
            depth=summary,
            mesh=mesh,
            texture=texture,
        ),
    )


def sfm_bridge():
    from recon.sfm import reconstruct

    src = ROOT / "outputs/quality/B600"
    out = ROOT / "outputs/quality/B600-match"
    out.mkdir()
    source = Workspace(src)
    config = dict(source.data["config"])
    ws = Workspace(out, config)
    ws.import_for(src, ["sfm"], "all")
    save(out / "config.json", config)
    for name in ["sfm.db", "features.done"]:
        shutil.copy2(src / name, out / name)
    settings = dict(window=12, retrieval=16, bridges=10)
    rec, stats = reconstruct(out, progress, matching=settings)
    stats = dict(images=ws.check("prepare")["images"], **stats)
    save(out / "registration.json", stats)
    from recon.workspace import validate_sfm

    validate_sfm(out, stats)
    ws.record(
        "sfm",
        ["registration.json"]
        + ["registered/" + n for n in ["cameras.bin", "images.bin", "points3D.bin"]],
        stats,
        params=dict(matching=settings),
    )
    save(
        out / "experiment.json",
        dict(
            case="B",
            changed_only="pair coverage using same images/features",
            matching=settings,
            baseline=str(src),
            registration=stats,
        ),
    )


def frozen_volume():
    from recon.geometry import volume_from_depth

    target = ROOT / "outputs/quality/frozen-tsdf-volume.json"
    if not target.exists():
        volume = volume_from_depth(ROOT / "outputs/quality/A300/mvs.npz")
        save(
            target,
            dict(
                volume=volume, source_sha256=sha(ROOT / "outputs/quality/A300/mvs.npz")
            ),
        )
    data = json.loads(target.read_text())
    if sha(ROOT / "outputs/quality/A300/mvs.npz") != data["source_sha256"]:
        raise ValueError("frozen volume source changed")
    return data["volume"]


def fixed_dense_mesh():
    from recon.geometry import fuse
    from recon.export import bundle

    src = ROOT / "outputs/quality/A600"
    out = ROOT / "outputs/quality/A600-fixed"
    out.mkdir()
    config = dict(Workspace(src).data["config"])
    ws = Workspace(out, config)
    ws.import_for(src, ["tsdf", "export"], "mesh")
    save(out / "config.json", config)
    volume = frozen_volume()
    result = fuse(out, volume=volume)
    save(out / "geometry.json", result)
    ws.record(
        "tsdf",
        ["mesh.npz", "mesh.ply", "geometry.json"],
        result,
        params=dict(volume=volume),
    )
    exported = bundle(out, kind="mesh")
    ws.record(
        "export", exported["files"], exported, params=dict(kind="mesh"), kind="mesh"
    )
    save(
        out / "experiment.json",
        dict(
            case="A600-fixed",
            primary_comparison=True,
            source=str(src),
            mvs_sha256=sha(out / "mvs.npz"),
            frozen_volume=volume,
            mesh=result,
        ),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "case", choices=["select", "A300", "A600", "C", "Bmatch", "A600-fixed"]
    )
    a = p.parse_args()
    if a.case == "select":
        print(
            json.dumps(
                {
                    k: v
                    for k, v in setup_selection().items()
                    if k not in ["base", "dense", "common_training_views"]
                },
                indent=2,
            )
        )
    elif a.case in ["A300", "A600"]:
        mvs(a.case)
    elif a.case == "C":
        replay()
    elif a.case == "A600-fixed":
        fixed_dense_mesh()
    else:
        sfm_bridge()


if __name__ == "__main__":
    main()
