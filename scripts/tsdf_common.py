"""Small helpers shared by the RGB-D TSDF scripts (paths and safe mesh I/O)."""
from pathlib import Path

import open3d as o3d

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


def read_mesh(path):
    """Read a triangle mesh; fail loudly instead of returning an empty mesh."""
    mesh = o3d.io.read_triangle_mesh(str(require_file(path)))
    if len(mesh.triangles) == 0:
        raise ValueError(f'Mesh has no triangles (unreadable or empty): {show_path(path)}')
    return mesh
