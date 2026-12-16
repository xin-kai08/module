"""Bounded RGB-only experiment preparation; does not read ground truth assets."""

import argparse, hashlib, json, time, zipfile
from pathlib import Path
import requests
from PIL import Image


def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--scene", required=True)
    p.add_argument("--split", required=True)
    a = p.parse_args()
    root = a.root
    archive = root / "data/raw" / a.scene / "vga_wide.zip"
    url = f"https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/raw/{a.split}/{a.scene}/vga_wide.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    if not archive.exists():
        part = archive.with_suffix(".zip.partial")
        total = 0
        with requests.get(url, stream=True, timeout=(30, 120)) as r:
            r.raise_for_status()
            expected = int(r.headers.get("content-length", 0))
            if expected > 5 * 1024**3:
                raise ValueError("download budget")
            with part.open("wb") as f:
                for b in r.iter_content(4 * 1024**2):
                    total += len(b)
                    if total > 5 * 1024**3:
                        raise ValueError("download budget")
                    f.write(b)
            if expected and expected != total:
                raise ValueError("truncated download")
        part.replace(archive)
    target = root / "data/prepared" / f"{a.scene}_vga_wide_all"
    target.mkdir(exist_ok=False, parents=True)
    images = target / "images"
    images.mkdir()
    frames = []
    with zipfile.ZipFile(archive) as z:
        names = sorted(
            (
                n
                for n in z.namelist()
                if n.lower().endswith((".png", ".jpg", ".jpeg"))
                and not n.startswith("__MACOSX/")
            ),
            key=lambda n: float(Path(n).stem.rsplit("_", 1)[-1]),
        )
        for i, name in enumerate(names):
            data = z.read(name)
            out = images / f"{i:04d}_{Path(name).name}"
            out.write_bytes(data)
            with Image.open(out) as im:
                frames.append(
                    dict(
                        name=out.name,
                        sha256=hashlib.sha256(data).hexdigest(),
                        width=im.width,
                        height=im.height,
                    )
                )
    report = dict(
        scene=a.scene,
        split=a.split,
        url=url,
        rgb_only=True,
        archive_sha256=digest(archive),
        frames=frames,
        seconds=time.time() - started,
    )
    (target / "dataset.json").write_text(json.dumps(report, indent=2))
    print(
        json.dumps({k: v for k, v in report.items() if k != "frames"}, indent=2),
        len(frames),
        flush=True,
    )


if __name__ == "__main__":
    main()
