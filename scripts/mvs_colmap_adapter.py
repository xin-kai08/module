"""CPU-only conversion of fixed RGB camera-Z inputs to COLMAP MVS workspace.

COLMAP MVS uses integer pixel coordinates, the RGB pipeline uses pixel centres
x+.5. Only the temporary tool camera principal point is shifted -.5; the formal
cameras/NPZ remain unchanged. No new SfM/triangulation or metric scale is used.
"""

import json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation


def read_array(path):
    with Path(path).open("rb") as f:
        header = bytearray()
        while header.count(b"&") < 3:
            b = f.read(1)
            if not b or len(header) > 80:
                raise ValueError("Invalid COLMAP dense header")
            header.extend(b)
        try:
            w, h, c = map(int, header[:-1].split(b"&"))
        except ValueError:
            raise ValueError("Invalid COLMAP dense dimensions")
        if min(w, h, c) <= 0 or c not in (1, 3):
            raise ValueError("Unsupported dense dimensions")
        data = np.frombuffer(f.read(), dtype="<f4")
    if data.size != w * h * c:
        raise ValueError("Truncated or extra dense payload")
    a = data.reshape((w, h, c), order="F").transpose(1, 0, 2)
    return a[:, :, 0] if c == 1 else a


def clean_depth(a, shape, near, far):
    if a.shape != shape:
        raise ValueError("Depth resolution mismatch")
    return np.where(np.isfinite(a) & (a >= near) & (a <= far), a, 0).astype(np.float32)


def write_model(folder, names, T, f, W, H):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    if len(names) != len(set(names)) or len(names) != len(T):
        raise ValueError("Invalid image inventory")
    if not np.isfinite(T).all() or f <= 0:
        raise ValueError("Invalid camera")
    for name, t in zip(names, T):
        if Path(name).name != name or any(c.isspace() for c in name):
            raise ValueError("Unsafe image name")
        if not np.allclose(
            t[:, :3] @ t[:, :3].T, np.eye(3), atol=1e-5
        ) or not np.isclose(np.linalg.det(t[:, :3]), 1, atol=1e-5):
            raise ValueError("Invalid rotation")
    (folder / "cameras.txt").write_text(
        f"1 PINHOLE {W} {H} {f:.17g} {f:.17g} {W/2-.5:.17g} {H/2-.5:.17g}\n"
    )
    lines = []
    max_error = 0.0
    for i, (name, t) in enumerate(zip(names, T)):
        rot = Rotation.from_matrix(t[:, :3])
        x, y, z, w = rot.as_quat()
        max_error = max(max_error, float(abs(rot.as_matrix() - t[:, :3]).max()))
        lines.append(
            " ".join(map(str, [i + 1, w, x, y, z, *t[:, 3], 1, name])) + "\n\n"
        )
    (folder / "images.txt").write_text("".join(lines))
    (folder / "points3D.txt").write_text("")
    return max_error


def prepare(source, target):
    source = Path(source)
    target = Path(target)
    target.mkdir(exist_ok=False)
    with np.load(source / "mvs.npz", allow_pickle=False) as m:
        names = m["names"].tolist()
        T = m["T"]
        rgb = m["rgb"]
        f = float(m["f"])
        H, W = m["depth"].shape[1:]
    with np.load(source / "depth_candidates.npz", allow_pickle=False) as c:
        scores = c["source_scores"].copy()
        assert c["names"].tolist() == names
    np.fill_diagonal(scores, np.inf)
    ids = np.argsort(scores, axis=1)[:, :5]
    err = write_model(target / "sparse", names, T, f, W, H)
    images = target / "images"
    images.mkdir()
    for name, im in zip(names, rgb):
        Image.fromarray(im).save(images / name, format="PNG")
        assert np.array_equal(np.asarray(Image.open(images / name)), im)
    stereo = target / "stereo"
    stereo.mkdir()
    for s in ["depth_maps", "normal_maps", "consistency_graphs"]:
        (stereo / s).mkdir()
    rows = []
    for i, name in enumerate(names):
        assert i not in ids[i]
        rows.extend([name, ", ".join(names[j] for j in ids[i])])
    (stereo / "patch-match.cfg").write_text("\n".join(rows) + "\n")
    # Compare tool integer-coordinate rays to the formal half-pixel rays.
    xy = np.array([[0.0, 0.0], [W - 1.0, H - 1.0], [W // 2, H // 2]])
    tool = (xy - [W / 2 - 0.5, H / 2 - 0.5]) / f
    formal = (xy + 0.5 - [W / 2, H / 2]) / f
    assert np.array_equal(tool, formal)
    info = dict(
        views=len(names),
        width=W,
        height=H,
        source_count=5,
        source_strategy="same R0 geometry top5",
        held_out_excluded=True,
        RGB_exact=True,
        max_quaternion_roundtrip_error=err,
        pixel_origin="tool integer vs formal +0.5; temporary cx/cy subtract 0.5",
        ray_max_error=float(abs(tool - formal).max()),
        model_points=0,
        no_sfm_or_triangulation=True,
    )
    (target / "adapter-check.json").write_text(json.dumps(info, indent=2) + "\n")
    return info
