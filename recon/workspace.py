"""Versioned, content-addressed handoff contract for the RGB pipeline.

Hashes detect changed inputs; they are not an authenticity signature. Only import
trusted workspaces. Internal paths are always relative and cannot escape root.
"""

import hashlib
import json
import shutil
import time
from pathlib import Path, PurePosixPath

SCHEMA = 1
CONVENTIONS = dict(
    world_units="SfM",
    pose="world_to_camera_OpenCV",
    depth="camera_Z",
    invalid_depth=0,
    split="sorted_every_8th_held_out",
)
STAGES = ("prepare", "sfm", "mvs", "tsdf", "train", "export")
# Keep the public manifest compatible with server.py's downloadable artifact set.
PUBLIC_FILES = (
    "viewer.html",
    "scene.ply",
    "mesh.ply",
    "scene.glb",
    "cameras.json",
    "metrics.json",
    "preview.jpg",
    "mvs.npz",
    "tour.mp4",
)


def save(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
    tmp.replace(path)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def safe(root, name):
    p = PurePosixPath(name)
    if not name or p.is_absolute() or ".." in p.parts or "\\" in name:
        raise ValueError(f"Unsafe artifact path: {name}")
    target = root / str(p)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Artifact escapes workspace: {name}")
    return target


def inventory(source):
    source = Path(source)
    paths = (
        sorted(p for p in source.rglob("*") if p.is_file())
        if source.is_dir()
        else [source]
    )
    if not paths:
        raise ValueError("Empty input")
    return {
        str(p.relative_to(source)) if source.is_dir() else p.name: sha(p) for p in paths
    }


def dependencies(stage, kind="all"):
    return dict(
        prepare=[],
        sfm=["prepare"],
        mvs=["sfm"],
        tsdf=["mvs"],
        train=["mvs"],
        export=(
            ["tsdf"]
            if kind == "mesh"
            else ["train"] if kind == "gaussians" else ["tsdf", "train"]
        ),
    )[stage]


class Workspace:
    def __init__(self, root, config=None):
        self.root = Path(root)
        if config is None:
            self.data = json.loads((self.root / "workspace.json").read_text())
            if (
                self.data.get("schema_version") != SCHEMA
                or self.data.get("conventions") != CONVENTIONS
            ):
                raise ValueError(
                    "Unsupported workspace schema or camera/depth/unit convention"
                )
        else:
            self.data = dict(
                schema_version=SCHEMA,
                conventions=CONVENTIONS.copy(),
                config=config,
                stages={},
            )
            self.write()

    def write(self):
        save(self.root / "workspace.json", self.data)

    def check(self, stage, seen=None):
        seen = set() if seen is None else seen
        if stage in seen:
            raise ValueError("Cyclic stage dependencies")
        seen = seen | {stage}
        entry = self.data["stages"].get(stage)
        if not entry:
            raise ValueError(f"Missing upstream stage {stage}")
        body = {k: v for k, v in entry.items() if k != "signature"}
        if fingerprint(body) != entry.get("signature"):
            raise ValueError(f"Invalid stage metadata: {stage}")
        for dep, signature in entry["dependencies"].items():
            self.check(dep, seen)
            if self.data["stages"][dep]["signature"] != signature:
                raise ValueError(f"Changed dependency {dep}")
        if not entry["files"]:
            raise ValueError(f"Empty stage {stage}")
        for name, expected in entry["files"].items():
            p = safe(self.root, name)
            if not p.is_file() or p.stat().st_size == 0 or sha(p) != expected:
                raise ValueError(f"Changed/missing artifact: {name}")
        if stage == "prepare":
            actual = {
                str(p.relative_to(self.root))
                for p in (self.root / "images").rglob("*")
                if p.is_file()
            }
            expected = {p for p in entry["files"] if p.startswith("images/")}
            if actual != expected:
                raise ValueError("Unexpected image inventory")
        return entry["result"]

    def record(self, stage, files, result, params=None, origin="computed", kind="all"):
        files = sorted(set(files))
        entry = dict(
            files={p: sha(safe(self.root, p)) for p in files},
            result=result,
            parameters=params or {},
            dependencies={
                d: self.data["stages"][d]["signature"]
                for d in dependencies(stage, kind)
            },
            origin=origin,
            finished_unix=time.time(),
        )
        entry["signature"] = fingerprint(entry)
        previous = self.data["stages"].get(stage)
        self.data["stages"][stage] = entry
        try:
            result = self.check(stage)
        except Exception:
            if previous is None:
                del self.data["stages"][stage]
            else:
                self.data["stages"][stage] = previous
            raise
        self.write()
        return result

    def import_for(self, source, requested, kind):
        src = Workspace(Path(source).resolve())
        needed = set()

        def include(s):
            if s in requested:
                return
            if s in needed:
                return
            src.check(s)
            needed.add(s)
            for d in src.data["stages"][s]["dependencies"]:
                include(d)

        for stage in requested:
            for dep in dependencies(stage, kind):
                include(dep)
        for stage in STAGES:
            if stage not in needed:
                continue
            entry = src.data["stages"][stage]
            for name in entry["files"]:
                dest = safe(self.root, name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(safe(src.root, name), dest)
            # Keep upstream signatures byte-for-byte so downstream dependencies remain valid.
            self.data["stages"][stage] = entry
        self.data["imported_from"] = dict(
            path=str(src.root),
            workspace_sha256=sha(src.root / "workspace.json"),
            stages=sorted(needed),
        )
        self.write()
        for s in needed:
            self.check(s)
        return src


def validate_sfm(root, stats):
    import numpy as np, pycolmap as pc
    from PIL import Image

    rec = pc.Reconstruction(str(safe(root, stats["model"])))
    if len(rec.cameras) != 1:
        raise ValueError("Only single-camera models supported")
    cam = next(iter(rec.cameras.values()))
    if cam.model.name != "SIMPLE_RADIAL" or len(cam.params) != 4:
        raise ValueError("Only SIMPLE_RADIAL supported")
    if not np.isfinite(cam.params).all() or cam.params[0] <= 0:
        raise ValueError("Invalid intrinsics")
    if cam.width < 16 or cam.height < 16:
        raise ValueError("Invalid camera resolution")
    registered = {im.name: im for im in rec.images.values() if im.has_pose}
    selected = stats.get("image_names", sorted(registered))
    if (
        len(selected) != len(set(selected))
        or not set(selected) <= registered.keys()
        or len(selected) < 10
    ):
        raise ValueError("Invalid registered image selection")
    for name in selected:
        p = safe(root, "images/" + name)
        with Image.open(p) as im:
            if im.size != (cam.width, cam.height):
                raise ValueError("Photo dimensions do not match model")
            if im.getexif().get(274, 1) != 1:
                raise ValueError("Imported RGB must already be oriented")
        T = registered[name].cam_from_world.matrix()
        if (
            not np.isfinite(T).all()
            or not np.allclose(T[:, :3] @ T[:, :3].T, np.eye(3), atol=1e-5)
            or not np.isclose(np.linalg.det(T[:, :3]), 1, atol=1e-5)
        ):
            raise ValueError("Invalid world-to-camera pose")
    xyz = np.asarray([p.xyz for p in rec.points3D.values()])
    if len(xyz) < 100 or not np.isfinite(xyz).all():
        raise ValueError("Invalid sparse points")
    return rec, selected


def validate_depth(root):
    import numpy as np
    from PIL import Image

    stats = json.loads((root / "registration.json").read_text())
    rec, names = validate_sfm(root, stats)
    cameras = json.loads((root / "cameras.json").read_text())
    if [c["name"] for c in cameras] != sorted(names):
        raise ValueError("Camera image order mismatch")
    lookup = {im.name: im for im in rec.images.values()}
    cam = next(iter(rec.cameras.values()))
    r = min(1, 640 / max(cam.width, cam.height))
    expected_size = tuple(8 * round(v * r / 8) for v in (cam.width, cam.height))
    for i, c in enumerate(cameras):
        if type(c["held_out"]) is not bool or c["held_out"] != (i % 8 == 0):
            raise ValueError("Changed train/held-out split")
        if not np.allclose(
            c["T_camera_world_3x4"],
            lookup[c["name"]].cam_from_world.matrix(),
            atol=1e-7,
        ):
            raise ValueError("Changed SfM pose or scale")
        if (
            not np.isclose(c["f"], cam.params[0] * r)
            or (c["width"], c["height"]) != expected_size
        ):
            raise ValueError("Rectified intrinsics changed from source camera")
        if any(c[k] != cameras[0][k] for k in ("width", "height", "f")):
            raise ValueError("Mixed rectified intrinsics")
        with Image.open(safe(root, "rgb/" + c["name"])) as im:
            if im.size != (c["width"], c["height"]):
                raise ValueError("Rectified RGB dimensions mismatch")
    training = [c for c in cameras if not c["held_out"]]
    with np.load(root / "mvs.npz", allow_pickle=False) as m:
        if set(m.files) != {"names", "T", "f", "rgb", "depth"}:
            raise ValueError("Unsupported depth NPZ format")
        if m["names"].tolist() != [c["name"] for c in training]:
            raise ValueError("Depth image order mismatch")
        if not np.allclose(
            m["T"], [c["T_camera_world_3x4"] for c in training], atol=1e-6
        ):
            raise ValueError("Depth pose mismatch")
        d, rgb = m["depth"], m["rgb"]
        n = len(training)
        if (
            d.ndim != 3
            or d.shape[0] != n
            or rgb.shape != (*d.shape, 3)
            or rgb.dtype != np.uint8
        ):
            raise ValueError("Depth/RGB dimensions or dtype mismatch")
        h, w = d.shape[1:]
        c = training[0]
        ratio = c["width"] / w
        if not np.isclose(c["height"] / h, ratio) or not np.isclose(
            float(m["f"]), c["f"] / ratio
        ):
            raise ValueError("Depth intrinsics mismatch")
        if (
            d.dtype.kind != "f"
            or not np.isfinite(d).all()
            or (d < 0).any()
            or not (d > 0).any()
        ):
            raise ValueError("Depth must be finite camera-Z float, invalid=0")
    summary = json.loads((root / "depth.json").read_text())
    if not summary.get("consistency_excludes_reference", False):
        raise ValueError("Depth predates self-view consistency fix")
    if summary["views"] != n or not summary["median_z"] > 0:
        raise ValueError("Invalid depth summary")
    return dict(views=n, width=w, height=h, pose_unchanged=True, units="SfM")
