"""Small helpers shared by the RGB-D scripts (paths, ARKitScenes poses, safe mesh I/O).

Open3D is imported only where a mesh is read, so run_mvs.py also runs where
Open3D is not installed (for example on Colab).
"""
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def cli_path(value):
    """Resolve a command-line path the usual way: relative to the current directory."""
    return Path(value).expanduser().resolve()


def show_path(path):
    """POSIX path relative to the project when inside it, else absolute (never raises)."""
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def require_file(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f'Missing input file: {show_path(path)}')
    return path


def find_dir(base, name):
    """The single directory called name under base (ARKitScenes zips nest folders)."""
    hits = sorted(p for p in Path(base).rglob(name) if p.is_dir())
    if len(hits) != 1:
        raise FileNotFoundError(f'Expected one {name}/ under {show_path(base)}, found {len(hits)}')
    return hits[0]


def timestamp_of(path):
    """ARKitScenes file names end with _<timestamp>, e.g. 47333462_57395.071.png."""
    return float(Path(path).stem.rsplit('_', 1)[-1])


def nearest(sorted_ts, t, tol):
    """(gap, index) of the closest timestamp within tol seconds, else None."""
    i = int(np.searchsorted(sorted_ts, t))
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(sorted_ts):
            gap = abs(float(sorted_ts[j]) - t)
            if gap <= tol and (best is None or gap < best[0]):
                best = (gap, j)
    return best


def axis_angle_to_matrix(rotvec):
    """Rodrigues formula: rotation vector (axis times angle in radians) to a 3x3 matrix."""
    rotvec = np.asarray(rotvec, dtype=float)
    theta = float(np.linalg.norm(rotvec))
    if theta < 1e-12:
        return np.eye(3)
    k = rotvec / theta
    skew = np.array([[0.0, -k[2], k[1]], [k[2], 0.0, -k[0]], [-k[1], k[0], 0.0]])
    return np.eye(3) + np.sin(theta) * skew + (1.0 - np.cos(theta)) * skew @ skew


def load_traj(path):
    """Each line: timestamp, axis-angle rotation (rad, 3), translation (m, 3).

    Returns sorted timestamps and the 4x4 matrix [R|t] built directly from each
    line. The official ARKitScenes loader treats this matrix as world->camera
    and inverts it to move depth points into world coordinates.
    """
    rows = np.loadtxt(require_file(path), ndmin=2)
    rows = rows[np.argsort(rows[:, 0])]
    mats = []
    for row in rows:
        mat = np.eye(4)
        mat[:3, :3] = axis_angle_to_matrix(row[1:4])
        mat[:3, 3] = row[4:7]
        mats.append(mat)
    return rows[:, 0], mats


def umeyama(src, dst):
    """Similarity (scale s, rotation R, translation t) minimising |s R src + t - dst|^2 (Umeyama 1991)."""
    src, dst = np.asarray(src, dtype=float), np.asarray(dst, dtype=float)
    mu_s, mu_d = src.mean(axis=0), dst.mean(axis=0)
    xs, xd = src - mu_s, dst - mu_d
    u, d, vt = np.linalg.svd(xd.T @ xs / len(src))
    sign = np.eye(3)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        sign[2, 2] = -1.0
    rot = u @ sign @ vt
    scale = float(np.trace(np.diag(d) @ sign) / xs.var(axis=0).sum())
    return scale, rot, mu_d - scale * rot @ mu_s


def load_alignment(path):
    """(scale, 4x4 similarity matrix) from an alignment.json written by align_to_arkit.py."""
    import json

    data = json.loads(require_file(path).read_text(encoding='utf-8'))
    return float(data['scale_m_per_unit']), np.array(data['sim3_matrix'], dtype=float)


def read_image(path, rgb=False):
    """Image file as a numpy array (uint16 stays uint16).

    Uses Pillow, not Open3D: Open3D 0.19 cannot open JPEG files on Windows when
    the path has non-ASCII characters (e.g. a Chinese user name), while PNG works.
    """
    from PIL import Image

    with Image.open(require_file(path)) as img:
        return np.asarray(img.convert('RGB') if rgb else img)


def read_mesh(path):
    """Read a triangle mesh; fail loudly instead of returning an empty mesh."""
    import open3d as o3d

    mesh = o3d.io.read_triangle_mesh(str(require_file(path)))
    if len(mesh.triangles) == 0:
        raise ValueError(f'Mesh has no triangles (unreadable or empty): {show_path(path)}')
    return mesh
