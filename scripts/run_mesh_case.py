"""Explicit mesh study cases; each creates a fresh formally validated workspace."""

import argparse, json, time, subprocess, sys
from pathlib import Path
import numpy as np
from recon.workspace import Workspace, save, validate_depth, sha
from recon.geometry import depth_maps, fuse
from recon.stereo import patchmatch
from recon.export import bundle
from mesh_sources import covisibility_scores

ROOT = Path(__file__).resolve().parents[1]


def progress(stage, percent, **kw):
    print(json.dumps(dict(stage=stage, percent=percent, **kw)), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("case", choices=["R0", "R1", "R2", "FINAL"])
    a = p.parse_args()
    cfg = json.loads((ROOT / "outputs/mesh/registration.json").read_text())
    src = Path(cfg["baseline"])
    out = ROOT / "outputs/mesh" / a.case
    if a.case == "FINAL":
        chosen = json.loads((ROOT / "outputs/mesh/selection.json").read_text())
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "reconstruct.py"),
                "--output",
                str(out),
                "--import-workspace",
                str(ROOT / "outputs/mesh" / chosen["case"]),
                "--from-stage",
                "train",
            ],
            cwd=ROOT,
            check=True,
        )
        return
    out.mkdir()
    frozen = json.loads((src / "depth.json").read_text())
    config = dict(Workspace(src).data["config"])
    ws = Workspace(out, config)
    ws.import_for(src, ["mvs", "tsdf", "export"], "mesh")
    save(out / "config.json", config)
    options = dict(
        source_strategy="covisibility" if a.case == "R1" else "geometry",
        patch_radius=8 if a.case == "R2" else 4,
        source_count=5,
        consistency_ranking="original geometry",
        candidate_schema=2,
    )
    save(out / "study-config.json", options)

    def stereo(folder, cams, scale, near, far, report):
        scores = None
        if options["source_strategy"] == "covisibility":
            scores, summary = covisibility_scores(folder, cams, frozen["median_z"])
            save(out / "source-selection.json", summary)
        return patchmatch(
            folder,
            cams,
            frozen["median_z"],
            frozen["near"],
            frozen["far"],
            report,
            diagnostics=True,
            stable_view_seeds=True,
            source_scores=scores,
            patch_radius=options["patch_radius"],
            diagnostics_full=True,
        )

    start = time.time()
    depth = depth_maps(out, ws.check("sfm"), progress, stereo=stereo)
    save(out / "depth.json", depth)
    validate_depth(out)
    if a.case == "R0":
        with np.load(out / "mvs.npz") as new, np.load(src / "mvs.npz") as old:
            for key in ["names", "T", "f", "rgb", "depth"]:
                assert np.array_equal(new[key], old[key]), (
                    "R0 differs from baseline: " + key
                )
        save(
            out / "baseline-equivalence.json",
            dict(
                exact=True,
                source=str(src),
                mvs_sha256=sha(src / "mvs.npz"),
                compared=["names", "T", "f", "rgb", "depth"],
            ),
        )
    ws.record(
        "mvs",
        ["mvs.npz", "cameras.json", "depth.json", "depth_candidates.npz"]
        + ["rgb/" + p.name for p in sorted((out / "rgb").iterdir())],
        dict(depth, stage_seconds=time.time() - start),
        params=dict(options, frozen_range=frozen),
    )
    volume = cfg["frozen_volume"]["volume"]
    start = time.time()
    mesh = fuse(out, volume=volume)
    save(out / "geometry.json", mesh)
    ws.record(
        "tsdf",
        ["mesh.npz", "mesh.ply", "geometry.json"],
        dict(mesh, stage_seconds=time.time() - start),
        params=dict(volume=volume),
    )
    exported = bundle(out, kind="mesh")
    ws.record(
        "export", exported["files"], exported, params=dict(kind="mesh"), kind="mesh"
    )
    save(
        out / "experiment.json",
        dict(
            case=a.case,
            options=options,
            depth=depth,
            mesh=mesh,
            baseline=str(src),
            baseline_registration_sha256=sha(ROOT / "outputs/mesh/registration.json"),
        ),
    )
    print("CASE COMPLETE", a.case, flush=True)


if __name__ == "__main__":
    main()
