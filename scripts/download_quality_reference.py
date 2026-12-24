"""Bounded official ARKitScenes reference assets for QUALITY-001.

Only the first two scan IDs of visit467138 are selected, before viewing errors.
Counts dependency wheel bytes conservatively; does not download RGB again.
"""

import argparse, csv, hashlib, io, json, time
from pathlib import Path
import requests

BASE = (
    "https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/raw/"
)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(4 * 1024**2), b""):
            h.update(b)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--limit-bytes", type=int, default=5 * 1024**3)
    a = p.parse_args()
    ref = a.root / "data/reference"
    ref.mkdir(parents=True, exist_ok=True)
    for name in [
        "metadata.csv",
        "laser_scanner_point_clouds/laser_scanner_point_clouds_mapping.csv",
    ]:
        target = ref / Path(name).name
        if not target.exists():
            r = requests.get(BASE + name, timeout=30)
            r.raise_for_status()
            if len(r.content) > 2 * 1024**2:
                raise ValueError("unexpectedly large metadata")
            target.write_bytes(r.content)
    metadata = list(csv.DictReader(io.StringIO((ref / "metadata.csv").read_text())))
    row = next(r for r in metadata if r["video_id"] == "47333462")
    if row["visit_id"] != "467138" or row["has_laser_scanner_point_clouds"] != "True":
        raise ValueError("reference availability changed")
    mapping = list(
        csv.DictReader(
            io.StringIO((ref / "laser_scanner_point_clouds_mapping.csv").read_text())
        )
    )
    scans = sorted(
        r["laser_scanner_point_clouds_id"] for r in mapping if r["visit_id"] == "467138"
    )
    if scans[:2] != ["190170", "190171"]:
        raise ValueError("preselected scan mapping changed")
    names = [
        f"laser_scanner_point_clouds/467138/{n}{ext}"
        for n in scans[:2]
        for ext in [".ply", "_pose.txt"]
    ] + [
        "Training/47333462/47333462_3dod_mesh.ply",
        "Training/47333462/lowres_wide.traj",
    ]
    dep = sum(f.stat().st_size for f in (a.root / "data/dependency-wheels").glob("*"))
    # Reserve optional browser downloads too when validation tools share this budget.
    browser = sum(
        f.stat().st_size
        for f in (a.root / "data/browser-runtime").rglob("*")
        if f.is_file()
    )
    support = sum(
        f.stat().st_size
        for f in (a.root / "data/browser-libs").glob("*")
        if f.suffix in (".deb", ".xz")
    )
    selected_basenames = {Path(name).name for name in names}
    extra_reference = sum(
        f.stat().st_size
        for f in ref.glob("*_pose.txt")
        if f.name not in selected_basenames
    )
    reserved = (
        dep
        + browser
        + support
        + extra_reference
        + sum(f.stat().st_size for f in ref.glob("*.csv"))
    )
    heads = []
    for name in names:
        r = requests.head(BASE + name, timeout=30)
        r.raise_for_status()
        size = int(r.headers["content-length"])
        reserved += size
        heads.append(dict(path=name, url=BASE + name, bytes=size))
    if reserved > a.limit_bytes:
        raise ValueError(
            f"reference+dependency reservation {reserved} exceeds {a.limit_bytes}"
        )
    old = (
        {
            r["path"]: r
            for r in json.loads((ref / "downloads.json").read_text())["assets"]
        }
        if (ref / "downloads.json").exists()
        else {}
    )
    records = []
    for row in heads:
        target = ref / Path(row["path"]).name
        start = time.time()
        if target.exists():
            actual = digest(target)
            if target.stat().st_size != row["bytes"] or (
                row["path"] in old and actual != old[row["path"]]["sha256"]
            ):
                raise ValueError("existing reference differs; do not overwrite")
        else:
            temp = target.with_suffix(target.suffix + ".partial")
            count = 0
            if temp.exists():
                raise FileExistsError(
                    "partial asset retained; inspect before a new download"
                )
            with requests.get(row["url"], stream=True, timeout=(30, 120)) as r:
                r.raise_for_status()
                with temp.open("wb") as f:
                    for b in r.iter_content(4 * 1024**2):
                        count += len(b)
                        if count > row["bytes"]:
                            raise ValueError("asset exceeds reservation")
                        f.write(b)
            if count != row["bytes"]:
                raise ValueError("truncated reference asset")
            temp.replace(target)
            actual = digest(target)
        records.append(dict(row, sha256=actual, seconds=time.time() - start))
    target = ref / "downloads-verified.json"
    target.write_text(
        json.dumps(
            dict(
                assets=records,
                dependency_wheel_bytes=dep,
                reserved_total=reserved,
                limit=a.limit_bytes,
                partial_two_station_reference=True,
            ),
            indent=2,
        )
    )
    print(target)


if __name__ == "__main__":
    main()
