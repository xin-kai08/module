"""One implementation for full runs, stage ranges and verified handoffs."""

import argparse
import json
import os
import shutil
import time
from pathlib import Path
from .workspace import (
    Workspace,
    STAGES,
    PUBLIC_FILES,
    dependencies,
    inventory,
    safe,
    save,
    sha,
    validate_sfm,
    validate_depth,
)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--limit", type=int)
    p.add_argument("--steps", type=int)
    p.add_argument("--resume", action="store_true")
    p.add_argument(
        "--mvs-patch-radius",
        type=int,
        choices=range(2, 17, 2),
        help="MVS patch radius; default4, or RGB_MVS_PATCH_RADIUS for fresh jobs",
    )
    p.add_argument("--stages", nargs="+", choices=STAGES)
    p.add_argument("--from-stage", choices=STAGES)
    p.add_argument("--to-stage", choices=STAGES)
    p.add_argument(
        "--sfm-model",
        type=Path,
        help="Original single SIMPLE_RADIAL COLMAP binary model",
    )
    p.add_argument(
        "--image-hashes", type=Path, help="sha256sum list matching model RGB bytes"
    )
    p.add_argument(
        "--import-workspace",
        type=Path,
        help="Versioned workspace providing upstream stages",
    )
    p.add_argument("--export-kind", choices=["all", "mesh", "gaussians"], default="all")
    a = p.parse_args(argv)
    if a.stages and (a.from_stage or a.to_stage):
        p.error("Use --stages OR a stage range")
    a.requested = a.stages or list(
        STAGES[
            STAGES.index(a.from_stage or "prepare") : STAGES.index(
                a.to_stage or "export"
            )
            + 1
        ]
    )
    if (
        not a.requested
        or len(set(a.requested)) != len(a.requested)
        or a.requested != sorted(a.requested, key=STAGES.index)
    ):
        p.error("Stages must be unique and in pipeline order")
    if a.sfm_model and (not a.input or not a.image_hashes or a.import_workspace):
        p.error("SfM import requires --input and --image-hashes; no workspace import")
    if a.image_hashes and not a.sfm_model:
        p.error("--image-hashes requires --sfm-model")
    if a.import_workspace and (a.input or a.resume):
        p.error("Import into a fresh output; omit --input/--resume")
    return a


def import_sfm(ws, model, photos, hashfile, limit, *, selected_names=None):
    import numpy as np, pycolmap as pc

    model = model.resolve()
    photos = photos.resolve()
    hashes = {}
    for line in hashfile.read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        name = Path(name.lstrip("*")).name
        if name in hashes or len(digest) != 64:
            raise ValueError("Invalid/duplicate image hash manifest")
        hashes[name] = digest
    rec = pc.Reconstruction(str(model))
    all_names = sorted(im.name for im in rec.images.values() if im.has_pose)
    names = [
        all_names[i]
        for i in np.linspace(
            0, len(all_names) - 1, min(limit, len(all_names)), dtype=int
        )
    ]
    if selected_names is not None:
        names = sorted(selected_names)
        if (
            len(names) < 10
            or len(names) > limit
            or len(names) != len(set(names))
            or not set(names).issubset(all_names)
        ):
            raise ValueError(
                "Explicit selection must be unique registered model views within limit"
            )
    (ws.root / "images").mkdir()
    for name in names:
        src = safe(photos, name)
        if name not in hashes or sha(src) != hashes[name]:
            raise ValueError(f"Photo hash mismatch: {name}")
        dst = safe(ws.root, "images/" + name)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    dest = ws.root / "registered"
    dest.mkdir()
    for name in ["cameras.bin", "images.bin", "points3D.bin"]:
        shutil.copy2(model / name, dest / name)
    stats = dict(
        images=len(names),
        model="registered",
        registered=len(names),
        source_registered=len(all_names),
        components=[len(all_names)],
        points=rec.num_points3D(),
        reprojection_px=rec.compute_mean_reprojection_error(),
        image_names=names,
        selection=(
            "explicit registered views; source model unchanged"
            if selected_names is not None
            else "uniform sorted registered views; source model unchanged"
        ),
    )
    validate_sfm(ws.root, stats)
    frames = [dict(name=n, source=str(photos / n)) for n in names]
    save(ws.root / "frames.json", frames)
    shutil.copy2(hashfile, ws.root / "source-images.sha256")
    save(
        ws.root / "sfm-import.json",
        dict(
            model=str(model),
            hash_manifest=str(hashfile.resolve()),
            hash_manifest_sha256=sha(hashfile),
            model_hashes={
                n: sha(model / n) for n in ["cameras.bin", "images.bin", "points3D.bin"]
            },
            source_registered=len(all_names),
            selected=len(names),
            coordinate_transform="identity",
            units="SfM",
        ),
    )
    ws.record(
        "prepare",
        ["frames.json", "source-images.sha256", "sfm-import.json"]
        + ["images/" + n for n in names],
        dict(images=len(names)),
        origin="validated_sfm_import",
    )
    save(ws.root / "registration.json", stats)
    ws.record(
        "sfm",
        ["registration.json"]
        + ["registered/" + n for n in ["cameras.bin", "images.bin", "points3D.bin"]],
        stats,
        origin="validated_sfm_import",
    )


def effective_patch_radius(ws):
    """Inherit the actual imported MVS setting; legacy workspaces default to4."""
    config = ws.data["config"]
    params = ws.data.get("stages", {}).get("mvs", {}).get("parameters", {})
    stored = config.get("mvs_patch_radius")
    backend = params.get("backend", "pytorch_patchmatch")
    if backend != "pytorch_patchmatch":
        if backend != "colmap_patchmatch":
            raise ValueError("Unsupported imported MVS backend")
        if stored is not None:
            raise ValueError("External MVS cannot carry a PyTorch patch radius")
        return None
    radius = params.get("patch_radius", stored if stored is not None else 4)
    if stored is not None and stored != radius:
        raise ValueError("Stored MVS patch setting differs from stage parameters")
    if (
        isinstance(radius, bool)
        or not isinstance(radius, int)
        or radius not in range(2, 17, 2)
    ):
        raise ValueError("Invalid MVS patch radius")
    return radius


def execute(a):
    out = a.output.resolve()
    # Reject incompatible resumes before touching a completed/legacy job's status.
    if a.resume:
        existing = Workspace(out)
        original = existing.data["config"]
        if (
            a.mvs_patch_radius is not None
            and a.mvs_patch_radius != effective_patch_radius(existing)
        ):
            raise ValueError("Resume requires original MVS patch radius")
        if a.sfm_model:
            raise ValueError("Use --sfm-model only for initial import")
        if a.input and str(a.input.resolve()) != original["source"]:
            raise ValueError("Resume requires original source path")
        for key in ("limit", "steps"):
            if getattr(a, key) is not None and getattr(a, key) != original[key]:
                raise ValueError(f"Resume requires original {key}")
        if (
            original["source"]
            and inventory(Path(original["source"])) != original["source_hashes"]
        ):
            raise ValueError("Resume input contents changed")
        for stage in existing.data["stages"]:
            existing.check(stage)
        if "export" in a.requested and "export" in existing.data["stages"]:
            if existing.data["stages"]["export"]["parameters"]["kind"] != a.export_kind:
                raise ValueError("Export kind changed; import into a fresh output")
    out.mkdir(parents=True, exist_ok=a.resume)
    progress = lambda stage, percent, **extra: report(stage, percent, **extra)

    def report(stage, percent, **extra):
        info = dict(state="running", stage=stage, percent=int(percent), **extra)
        save(out / "status.json", info)
        print(json.dumps(info), flush=True)

    report("validation", 0)
    try:
        if a.resume:
            ws = Workspace(out)
            config = ws.data["config"]
            if a.input and str(a.input.resolve()) != config["source"]:
                raise ValueError("Resume requires original source path")
            for k in ["limit", "steps"]:
                if getattr(a, k) is not None and getattr(a, k) != config[k]:
                    raise ValueError(f"Resume requires original {k}")
            if a.sfm_model:
                raise ValueError("Use --sfm-model only for initial import")
            source = Path(config["source"]) if config["source"] else None
            if source and inventory(source) != config["source_hashes"]:
                raise ValueError("Resume input contents changed")
        else:
            upstream = (
                Workspace(a.import_workspace.resolve()) if a.import_workspace else None
            )
            limit = (
                a.limit
                if a.limit is not None
                else upstream.data["config"]["limit"] if upstream else 300
            )
            steps = (
                a.steps
                if a.steps is not None
                else upstream.data["config"]["steps"] if upstream else 10000
            )
            if not 12 <= limit <= 600 or not 100 <= steps <= 100000:
                raise ValueError("limit 12..600, steps 100..100000")
            if not a.input and not upstream:
                raise ValueError("--input required for a fresh RGB/SfM run")
            external_mvs = (
                upstream is not None
                and "mvs" in upstream.data["stages"]
                and "mvs" not in a.requested
                and effective_patch_radius(upstream) is None
            )
            radius = a.mvs_patch_radius
            if external_mvs:
                if radius is not None:
                    raise ValueError("Cannot relabel external MVS with a PyTorch patch radius")
            else:
                if radius is None:
                    inherited = effective_patch_radius(upstream) if upstream else None
                    radius = (
                        inherited
                        if inherited is not None
                        else int(os.environ.get("RGB_MVS_PATCH_RADIUS", "4"))
                    )
                if (
                    isinstance(radius, bool)
                    or not isinstance(radius, int)
                    or radius not in range(2, 17, 2)
                ):
                    raise ValueError("MVS patch radius must be even, between2 and16")
            config = dict(
                mvs_patch_radius=radius,
                source=str(a.input.resolve()) if a.input else None,
                limit=limit,
                steps=steps,
                source_hashes=inventory(a.input.resolve()) if a.input else None,
            )
            ws = Workspace(out, config)
            save(out / "config.json", config)
            if upstream:
                ws.import_for(upstream.root, a.requested, a.export_kind)
                if "mvs" in ws.data["stages"] and radius != effective_patch_radius(
                    upstream
                ):
                    raise ValueError(
                        "Cannot relabel imported MVS patch radius; compute MVS in a fresh run"
                    )
                # Upstream selection is immutable: a limit flag cannot change imported images.
                if limit != upstream.data["config"]["limit"]:
                    raise ValueError("Cannot change imported image limit")
                if (
                    "train" in ws.data["stages"]
                    and steps != upstream.data["config"]["steps"]
                ):
                    raise ValueError("Cannot relabel imported training steps")
            if a.sfm_model:
                import_sfm(ws, a.sfm_model, a.input, a.image_hashes, limit)
        if not 12 <= config["limit"] <= 600 or not 100 <= config["steps"] <= 100000:
            raise ValueError("Invalid stored settings")
        for stage in a.requested:
            if stage in ws.data["stages"]:
                ws.check(stage)
                if (
                    stage == "export"
                    and ws.data["stages"][stage]["parameters"]["kind"] != a.export_kind
                ):
                    raise ValueError("Export kind changed; import into a fresh output")
                continue
            for dep in dependencies(stage, a.export_kind):
                ws.check(dep)
            if (
                stage in ("mvs", "tsdf", "train", "export")
                and "sfm" in ws.data["stages"]
            ):
                validate_sfm(out, ws.check("sfm"))
            if stage in ("tsdf", "train", "export") and "mvs" in ws.data["stages"]:
                validate_depth(out)
            report(
                stage,
                dict(prepare=1, sfm=10, mvs=45, tsdf=60, train=68, export=96)[stage],
            )
            start = time.monotonic()
            params = {}
            if stage == "prepare":
                from .inputs import prepare

                if a.resume and (out / "frames.json").exists():
                    records = json.loads((out / "frames.json").read_text())
                    names = [r["name"] for r in records]
                    actual = sorted(
                        p.name for p in (out / "images").iterdir() if p.is_file()
                    )
                    if (
                        len(names) < 12
                        or len(names) != len(set(names))
                        or sorted(names) != actual
                    ):
                        raise ValueError("Incomplete prepared frame transaction")
                    from PIL import Image

                    for name in names:
                        with Image.open(safe(out, "images/" + name)) as im:
                            im.verify()
                    count = len(records)
                else:
                    count = prepare(
                        Path(config["source"]), out, config["limit"], resume=a.resume
                    )
                result = dict(images=count)
                files = ["frames.json"] + [
                    "images/" + p.name
                    for p in sorted((out / "images").iterdir())
                    if p.is_file()
                ]
            else:
                import torch, cv2

                cv2.setNumThreads(2)
                if not torch.cuda.is_available():
                    raise RuntimeError("CUDA GPU required")
                torch.cuda.empty_cache()
                if stage == "sfm":
                    from .sfm import reconstruct

                    _, result = reconstruct(out, progress)
                    result = dict(images=ws.check("prepare")["images"], **result)
                    save(out / "registration.json", result)
                    validate_sfm(out, result)
                    files = ["registration.json"] + [
                        "registered/" + n
                        for n in ["cameras.bin", "images.bin", "points3D.bin"]
                    ]
                elif stage == "mvs":
                    from .geometry import depth_maps
                    from .stereo import patchmatch

                    from functools import partial

                    radius = effective_patch_radius(ws)
                    result = depth_maps(
                        out,
                        ws.check("sfm"),
                        progress,
                        stereo=partial(patchmatch, patch_radius=radius),
                    )
                    params = dict(patch_radius=radius, source_strategy="geometry")
                    save(out / "depth.json", result)
                    validate_depth(out)
                    files = ["depth.json", "cameras.json", "mvs.npz"] + [
                        "rgb/" + p.name
                        for p in sorted((out / "rgb").iterdir())
                        if p.is_file()
                    ]
                elif stage == "tsdf":
                    from .geometry import fuse

                    result = fuse(out)
                    save(out / "geometry.json", result)
                    files = ["geometry.json", "mesh.npz", "mesh.ply"]
                elif stage == "train":
                    from .train import train

                    params = dict(steps=config["steps"])
                    result = train(out, config["steps"], progress)
                    save(out / "metrics.json", result)
                    files = ["metrics.json", "params.pt", "before.png", "after.png"]
                else:
                    from .export import bundle

                    params = dict(kind=a.export_kind)
                    result = bundle(out, kind=a.export_kind)
                    files = result["files"]
            result = dict(result, stage_seconds=time.monotonic() - start)
            ws.record(stage, files, result, params=params, kind=a.export_kind)
        for stage in ws.data["stages"]:
            ws.check(stage)
        stages = ws.data["stages"]
        full = (
            all(s in stages for s in STAGES)
            and stages["export"]["parameters"]["kind"] == "all"
        )
        existing_files = {n for e in stages.values() for n in e["files"]}
        files = [name for name in PUBLIC_FILES if name in existing_files]
        manifest = dict(
            version=2,
            rgb_only=True,
            units="SfM",
            pose="world_to_camera_OpenCV",
            complete=full,
            stages=list(stages),
            files=files,
            workspace="workspace.json",
        )
        for key, stage in [
            ("registration", "sfm"),
            ("depth", "mvs"),
            ("mesh", "tsdf"),
            ("metrics", "train"),
        ]:
            if stage in stages:
                manifest[key] = stages[stage]["result"]
        save(out / "manifest.json", manifest)
        save(
            out / "status.json",
            dict(
                state="completed" if full else "stages_completed",
                stage="done",
                percent=100,
                stages=list(stages),
            ),
        )
        return manifest
    except Exception as exc:
        save(out / "status.json", dict(state="failed", error=str(exc)[:500]))
        raise


def main(argv=None):
    return execute(parse_args(argv))
