"""Validate complete external CUDA depths, retain original upstream, fuse/export."""

import json, shutil, time
from pathlib import Path
import numpy as np
from mvs_colmap_adapter import read_array, clean_depth
from recon.workspace import Workspace, save, sha, validate_depth
from recon.geometry import fuse
from recon.export import bundle

ROOT = Path(__file__).resolve().parents[1]


def main():
    root = ROOT / "outputs/mvs-comparison"
    source = (ROOT / "outputs/previous-mesh/R0").resolve()
    tool = root / "COLMAP"
    out = root / "RESULT"
    if not (tool / "completed.json").exists():
        raise ValueError("Incomplete mature MVS")
    frozen = json.loads((ROOT / "docs/results/mesh/registration.json").read_text())
    expected = Workspace(source)
    expected.check("mvs")
    out.mkdir()
    cfg = dict(expected.data["config"], mvs_patch_radius=None)
    ws = Workspace(out, cfg)
    ws.import_for(source, ["mvs", "tsdf", "export"], "mesh")
    save(out / "config.json", cfg)
    shutil.copy2(source / "cameras.json", out / "cameras.json")
    shutil.copytree(source / "rgb", out / "rgb")
    metadata = json.loads((source / "depth.json").read_text())
    near, far = metadata["near"], metadata["far"]
    with np.load(source / "mvs.npz") as m:
        shared = {k: m[k].copy() for k in ["names", "T", "f", "rgb"]}
        shape = m["depth"].shape[1:]
    names = shared["names"].tolist()
    depth = []
    hashes = {}
    invalid = {}
    for n in names:
        p = tool / "stereo/depth_maps" / (n + ".geometric.bin")
        a = read_array(p)
        z = clean_depth(a, shape, near, far)
        depth.append(z)
        hashes[n] = sha(p)
        invalid[n] = int(((a > 0) & (z == 0)).sum())
    depth = np.stack(depth)
    if not np.any(depth > 0):
        raise ValueError("No usable external depth")
    np.savez_compressed(out / "mvs.npz", **shared, depth=depth)
    summary = dict(
        views=len(names),
        width=shape[1],
        height=shape[0],
        coverage=float((depth > 0).mean()),
        median_z=metadata["median_z"],
        near=near,
        far=far,
        consistency_min_other_views=2,
        consistency_excludes_reference=True,
        backend="colmap_patchmatch",
    )
    save(out / "depth.json", summary)
    provenance = dict(
        backend="colmap_patchmatch",
        tool=str(tool),
        source_workspace=str(source),
        source_workspace_sha256=sha(source / "workspace.json"),
        tool_runtime=json.loads((tool / "tool-runtime.json").read_text()),
        source_configuration_sha256=sha(tool / "stereo/patch-match.cfg"),
        adapter_check=json.loads((tool / "adapter-check.json").read_text()),
        raw_depth_sha256=hashes,
        out_of_range_removed=invalid,
        conversion="float32 camera-Z in same SfM units; negative/nonfinite/out-of-range ->0; no millimetre conversion",
    )
    save(out / "external-mvs.json", provenance)
    valid = validate_depth(out)
    with np.load(out / "mvs.npz") as m:
        for k, a in shared.items():
            assert np.array_equal(m[k], a)
    save(
        out / "depth-handoff-check.json",
        dict(
            **valid,
            common_names_T_f_RGB_exact=True,
            source_mvs_sha256=sha(source / "mvs.npz"),
            output_mvs_sha256=sha(out / "mvs.npz")
        ),
    )
    files = [
        "mvs.npz",
        "cameras.json",
        "depth.json",
        "external-mvs.json",
        "depth-handoff-check.json",
    ] + ["rgb/" + p.name for p in sorted((out / "rgb").iterdir())]
    ws.record(
        "mvs",
        files,
        summary,
        params=dict(
            backend="colmap_patchmatch",
            tool_options=provenance["tool_runtime"]["options"],
        ),
        origin="validated_external_mvs",
    )
    start = time.monotonic()
    geometry = fuse(out, volume=frozen["frozen_volume"]["volume"])
    save(out / "geometry.json", geometry)
    ws.record(
        "tsdf",
        ["mesh.npz", "mesh.ply", "geometry.json"],
        dict(geometry, stage_seconds=time.monotonic() - start),
        params=dict(volume=frozen["frozen_volume"]["volume"]),
    )
    exported = bundle(out, kind="mesh")
    ws.record(
        "export", exported["files"], exported, params=dict(kind="mesh"), kind="mesh"
    )
    save(out / "completed.json", dict(geometry=geometry, depth=summary))
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
