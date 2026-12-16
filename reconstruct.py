"""One RGB directory or video -> registered cameras, depths, mesh, 3DGS and viewer."""

import argparse, json
from pathlib import Path


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--steps", type=int, default=10000)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="reuse completed stages in your own unchanged local job",
    )
    args = parser.parse_args()
    if not 12 <= args.limit <= 600 or not 100 <= args.steps <= 100000:
        parser.error("limit 12..600, steps 100..100000")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=args.resume)
    config = dict(source=str(args.input.resolve()), limit=args.limit, steps=args.steps)
    if args.resume:
        if json.loads((out / "config.json").read_text()) != config:
            parser.error("Use original input and settings")
    else:
        save(out / "config.json", config)

    def progress(stage, percent, **extra):
        info = dict(state="running", stage=stage, percent=int(percent), **extra)
        save(out / "status.json", info)
        print(info, flush=True)

    def stage(name, fn):
        marker = out / (name + ".json")
        if args.resume and marker.exists():
            return json.loads(marker.read_text())
        value = fn()
        save(marker, value)
        return value

    try:
        progress("prepare", 1)
        import torch, cv2
        from recon import inputs, sfm

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA GPU required")
        cv2.setNumThreads(2)

        def setup():
            count = (
                len(json.loads((out / "frames.json").read_text()))
                if args.resume and (out / "frames.json").exists()
                else inputs.prepare(args.input, out, args.limit, resume=args.resume)
            )
            progress("features", 10, images=count)
            rec, stats = sfm.reconstruct(out, progress)
            return dict(images=count, **stats)

        stats = stage("registration", setup)
        from recon.geometry import depth_maps, fuse
        from recon.stereo import patchmatch

        progress("mvs", 45, registered=stats["registered"])
        depth = stage("depth", lambda: depth_maps(out, stats, progress, stereo=patchmatch))
        if depth["views"] <= 12 and not depth.get("consistency_excludes_reference", False):
            raise ValueError("Cached small-scene depth predates the self-view fix; use a new output directory")
        torch.cuda.empty_cache()
        progress("tsdf", 60)
        mesh = stage("geometry", lambda: fuse(out))
        torch.cuda.empty_cache()
        from recon.train import train

        progress("training", 68)
        metrics = stage("metrics", lambda: train(out, args.steps, progress))
        progress("export", 96)
        from recon.export import bundle

        bundle(out)
        files = [
            "viewer.html",
            "scene.ply",
            "mesh.ply",
            "scene.glb",
            "cameras.json",
            "metrics.json",
            "preview.jpg",
            "mvs.npz",
            "tour.mp4",
        ]
        if not all((out / f).stat().st_size for f in files):
            raise RuntimeError("Incomplete export")
        save(
            out / "manifest.json",
            dict(
                version=1,
                rgb_only=True,
                units="SfM",
                registration=stats,
                depth=depth,
                mesh=mesh,
                metrics=metrics,
                files=files,
            ),
        )
        save(out / "status.json", dict(state="completed", stage="done", percent=100))
    except Exception as exc:
        info = json.loads((out / "status.json").read_text())
        save(out / "status.json", dict(info, state="failed", error=str(exc)[:500]))
        raise


if __name__ == "__main__":
    main()
