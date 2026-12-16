"""Mesh helpers: depth-buffer rasteriser in PyTorch, held-out mesh scores, depth checks, box-projected UVs and texture baking."""
import json, struct, sys
from pathlib import Path
import cv2, numpy as np, torch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recon.geometry import gpu


from recon.texture import raster, project, view, unwrap, bake, texture_shader, write_glb


@torch.no_grad()
def mesh_score(base, mesh, split="val", shade=None):
    """Coverage of held-out photos, and PSNR on covered pixels only (so coverage and colour are reported separately)."""
    V, Fa, Co = gpu(mesh["vertices"]), torch.as_tensor(mesh["faces"].astype(np.int64)).cuda(), gpu(mesh["colors"])
    cov, se, n = [], 0.0, 0
    sample = None
    for i, c, T, im in view(base, split):
        W, H = c["width"], c["height"]
        z, ib, bb = raster(project(V, T, c["f"], W, H), Fa, W, H)
        m = ib >= 0
        col = torch.zeros_like(im)
        col[m] = shade(ib[m], bb[m]) if shade else (Co[Fa[ib[m]]] * bb[m][..., None]).sum(1)
        cov.append(float(m.float().mean()))
        se += float(((col[m] - im[m]) / 255).square().mean(-1).sum()); n += int(m.sum())
    return dict(coverage=float(np.mean(cov)), psnr_on_covered=float(-10 * np.log10(se / n)))


@torch.no_grad()
def depth_check(base, mvsfile):
    """Depth vs triangulated SfM points. Shares the camera solution, so a consistency check and not ground truth."""
    import pycolmap
    rec = pycolmap.Reconstruction(str(base / "registered"))
    pts = {k: p.xyz for k, p in rec.points3D.items() if p.track.length() >= 5 and p.error < 1}
    ims = {im.name: im for im in rec.images.values()}
    m = np.load(mvsfile); D, f = m["depth"], float(m["f"]); H, W = D.shape[1:]
    err, hit, tot = [], 0, 0
    for name, z, T in zip(m["names"], D, m["T"]):
        X = np.array([pts[q.point3D_id] for q in ims[str(name)].points2D if q.has_point3D() and q.point3D_id in pts])
        X = X @ T[:, :3].T + T[:, 3]
        u = (X[:, 0] / X[:, 2] * f + W / 2).astype(int); v = (X[:, 1] / X[:, 2] * f + H / 2).astype(int)
        ok = (u >= 0) & (u < W) & (v >= 0) & (v < H) & (X[:, 2] > 0)
        d = z[v[ok], u[ok]]; g = X[ok, 2]; h = d > 0
        err.append(np.abs(d[h] - g[h]) / g[h]); hit += h.sum(); tot += ok.sum()
    e = np.concatenate(err)
    return dict(valid_pixels=float((D > 0).mean()), at_sfm_points=float(hit / tot), median_rel_err=float(np.median(e)),
                p90_rel_err=float(np.percentile(e, 90)), over_5pct=float((e > 0.05).mean()))
