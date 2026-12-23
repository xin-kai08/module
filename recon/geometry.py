"""Rectification, multi-view plane sweep and projective TSDF. Shared COLMAP units."""

import json
import cv2, torch, pycolmap as pc, numpy as np
import torch.nn.functional as F
from skimage.measure import marching_cubes
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def gpu(x):
    return torch.as_tensor(np.asarray(x), device="cuda", dtype=torch.float32)


def depth_maps(out, stats, progress, held_out=lambda i: i % 8 == 0, stereo=None):
    rec = pc.Reconstruction(str(out / str(stats["model"])))
    (cam,) = rec.cameras.values()
    f, x, y, k = cam.params
    K = np.array([[f, 0, x], [0, f, y], [0, 0, 1.0]])
    ratio = min(1, 640 / max(cam.width, cam.height))
    w, h = [8 * round(s * ratio / 8) for s in (cam.width, cam.height)]
    f = f * ratio
    rect = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
    mx, my = cv2.initUndistortRectifyMap(
        K, np.array([k, 0.0, 0.0, 0.0]), None, rect, (w, h), cv2.CV_16SC2
    )
    (out / "rgb").mkdir(exist_ok=True)
    cams = []
    points = {j: p.xyz for j, p in rec.points3D.items()}
    values = []
    selected = set(
        stats.get("image_names", [im.name for im in rec.images.values() if im.has_pose])
    )
    for i, im in enumerate(
        sorted(
            (im for im in rec.images.values() if im.name in selected),
            key=lambda x: x.name,
        )
    ):
        t = im.cam_from_world.matrix()
        pts = np.asarray(
            [points[p.point3D_id] for p in im.points2D if p.has_point3D()]
        ).reshape(-1, 3)
        z = pts @ t[2, :3] + t[2, 3]
        values.extend(z[z > 0])
        img = cv2.remap(
            cv2.imread(str(out / "images" / im.name)), mx, my, cv2.INTER_LINEAR
        )
        if not cv2.imwrite(
            str(out / "rgb" / im.name), img, [cv2.IMWRITE_JPEG_QUALITY, 97]
        ):
            raise IOError("rectification failed")
        cams.append(
            dict(
                name=im.name,
                T_camera_world_3x4=t.tolist(),
                f=f,
                width=w,
                height=h,
                held_out=bool(held_out(i)),
            )
        )
    scale = float(np.median(values))
    near, far = np.percentile(values, [1, 99])
    near = max(0.08 * scale, 0.65 * near)
    far = min(6 * scale, 1.4 * far)
    (out / "cameras.json").write_text(json.dumps(cams))
    cams = [c for c in cams if not c["held_out"]]
    if stereo:
        return stereo(out, cams, scale, near, far, progress)
    W, H = w // 4, h // 4

    def read(c):
        im = cv2.imread(str(out / "rgb" / c["name"]))
        return cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA)[:, :, ::-1]

    rgb = gpu([read(c) for c in cams]) / 255
    T = gpu([c["T_camera_world_3x4"] for c in cams])
    R = T[:, :, :3]
    C = -(R.mT @ T[:, :, 3:]).squeeze(-1)
    y, x = torch.meshgrid(
        torch.arange(H, device="cuda"), torch.arange(W, device="cuda"), indexing="ij"
    )
    ray = torch.stack(
        [(x + 0.5 - W / 2) * 4 / f, (y + 0.5 - H / 2) * 4 / f, torch.ones_like(x)], -1
    )

    def project(i, ids, z):
        p = (ray @ R[i])[None] * z[..., None] + C[i]
        q = torch.einsum("dhwc,nac->ndhwa", p, R[ids]) + T[ids, None, None, None, :, 3]
        grid = q[..., :2] / q[..., 2:].clamp_min(0.01) * gpu([f / (2 * W), f / (2 * H)])
        return grid.flatten(1, 2), q[..., 2]

    n = len(cams)
    D = torch.cdist(C, C)
    A = (R[:, 2] @ R[:, 2].T).clamp(-1, 1)
    directions = torch.einsum("ijc,ic->ij", C[None] - C[:, None], R[:, 2])
    score = (
        (D / scale - 0.08).abs()
        + directions.abs() / scale * 0.6
        + 1.2 * (1 - A)
        + 0.5 * (D < 0.02 * scale)
    )
    score.fill_diagonal_(float("inf"))
    sources = score.argsort()[:, :5]
    gray = rgb.mean(-1)[:, None]
    feat = torch.cat(
        [rgb.permute(0, 3, 1, 2), 4 * (gray - F.avg_pool2d(gray, 5, 1, 2))], 1
    )
    zs = (
        1
        / torch.linspace(1 / float(far), 1 / float(near), 128, device="cuda")[
            :, None, None
        ]
    )
    raw = []
    for i, ids in enumerate(sources):
        grid, q = project(i, ids, zs)
        match = F.grid_sample(feat[ids], grid, align_corners=False).view(5, 4, -1, H, W)
        err = (match - feat[i, :, None]).abs().mean(1)
        err[(grid.abs().amax(-1).view_as(q) > 0.99) | (q <= 0)] = 1
        cost = (
            F.avg_pool2d(err, 5, 1, 2, count_include_pad=False)
            .topk(3, 0, largest=False)
            .values.mean(0)
        )
        best, ind = cost.min(0)
        raw.append(torch.where(best < 0.095, zs[:, 0, 0][ind], 0))
        if i % 10 == 0:
            progress("mvs", 45 + 14 * i / n, view=i, total=n)
    raw = torch.stack(raw)
    depth = []
    for i, z in enumerate(raw):
        ids = score[i].argsort()[: min(12, n - 1)]
        grid, q = project(i, ids, z[None])
        other = F.grid_sample(raw[ids, None], grid, mode="nearest", align_corners=False)
        valid = (((other - q).abs() < 0.035 * q) & (other > 0)).sum(0)[0] >= 2
        depth.append(torch.where(valid, z, 0))
    depth = torch.stack(depth)
    print("coverage", float((depth > 0).float().mean()))
    np.savez_compressed(
        out / "mvs.npz",
        names=[c["name"] for c in cams],
        T=T.cpu().numpy(),
        f=f / 4,
        rgb=(rgb * 255).byte().cpu().numpy(),
        depth=depth.cpu().numpy(),
    )

    coverage = float((depth > 0).float().mean())
    if coverage < 0.001:
        raise ValueError(
            "Too few consistent depth pixels. Capture more overlapping views."
        )
    return dict(
        views=n,
        width=W,
        height=H,
        coverage=coverage,
        median_z=scale,
        near=float(near),
        far=float(far),
    )


def fuse(out, grid=244, min_component=60, *, volume=None):

    m = np.load(out / "mvs.npz")
    D = m["depth"]
    rgb = m["rgb"]
    f = float(m["f"])
    T = m["T"]

    H, W = D.shape[1:]
    rays = np.stack(np.meshgrid(np.arange(W), np.arange(H)), axis=-1)
    rays = np.concatenate([(rays + 0.5 - [W / 2, H / 2]) / f, np.ones((H, W, 1))], 2)
    samples = []
    for z, t in zip(D, T):
        mask = z > 0
        if mask.sum() > 50:
            samples.append(
                (rays[mask][::20] * z[mask][::20, None] - t[:, 3]) @ t[:, :3]
            )
    if not samples:
        raise ValueError("No valid surface samples")
    if volume is None:
        lo0, hi0 = np.percentile(np.concatenate(samples), [0.3, 99.7], axis=0)
        voxel = float(np.max(hi0 - lo0) / grid)
        origin = lo0 - 6 * voxel
        shape = tuple(np.ceil((hi0 - lo0) / voxel).astype(int) + 12)
    else:
        voxel, origin, shape = validate_volume(volume)
    ts = torch.zeros(shape, device="cuda")
    w = torch.zeros_like(ts)
    cw = torch.zeros_like(ts)
    color = torch.zeros((*shape, 3), device="cuda")
    for i, (z, im, t) in enumerate(zip(D, rgb, T)):
        mask = z > 0
        if mask.sum() < 50:
            continue
        pts = ((rays[mask] * z[mask, None] - t[:, 3]) @ t[:, :3] - origin) / voxel
        lo = np.maximum(0, np.floor(np.percentile(pts, 0.5, 0) - 5).astype(int))
        hi = np.minimum(shape, np.ceil(np.percentile(pts, 99.5, 0) + 5).astype(int))
        if (hi <= lo).any():
            continue
        sl = tuple(slice(a, b) for a, b in zip(lo, hi))
        p = torch.stack(
            torch.meshgrid(
                *[
                    torch.arange(a, b, device="cuda", dtype=torch.float32)
                    for a, b in zip(lo, hi)
                ],
                indexing="ij",
            ),
            -1,
        )
        q = (p * voxel + gpu(origin)) @ gpu(t[:, :3]).T + gpu(t[:, 3])
        Z = q[..., 2]
        u, v = (
            (q[..., :2] / Z[..., None].clamp_min(0.01) * f + gpu([W / 2, H / 2]))
            .floor()
            .long()
        ).unbind(-1)
        ok = (Z > 0) & (u >= 0) & (u < W) & (v >= 0) & (v < H)
        u.clamp_(0, W - 1)
        v.clamp_(0, H - 1)
        depth = gpu(z)[v, u]
        sdf = (depth - Z) / (3 * voxel)
        valid = ok & (depth > 0) & (sdf >= -1)
        ts[sl] += valid * sdf.clamp(-1, 1)
        w[sl] += valid
        color[sl] += gpu(im)[v, u] * ((sdf.abs() < 1) & valid)[..., None]

        cw[sl] += (sdf.abs() < 1) & valid
    known = (cw >= 2).cpu().numpy()
    field = (ts / w.clamp_min(1)).cpu().numpy()
    field[~known] = 1
    verts, faces, _, _ = marching_cubes(field, 0, mask=known)

    def supported(v):
        a = np.floor(v).astype(int)
        b = np.ceil(v).astype(int)
        return known[tuple(a.T)] & known[tuple(b.T)]

    faces = faces[supported(verts)[faces].all(1)]
    graph = coo_matrix(
        (
            np.ones(faces.size, dtype=np.uint8),
            (faces.ravel(), np.roll(faces, 1, axis=1).ravel()),
        ),
        shape=(len(verts),) * 2,
    )
    _, labels = connected_components(graph, directed=False)
    faces = faces[np.bincount(labels)[labels[faces[:, 0]]] >= min_component]
    ids, indices = np.unique(faces.ravel(), return_inverse=True)
    faces = indices.reshape(-1, 3).astype("<u4")
    if not len(faces):
        raise ValueError("Insufficient connected surfaces for a mesh")
    verts = verts[ids]
    colors = (
        (color / cw.clamp_min(1)[..., None])
        .cpu()
        .numpy()[tuple(verts.round().astype(int).T)]
        .astype("u1")
    )
    verts = (verts * voxel + origin).astype("<f4")
    print(len(verts), len(faces))
    np.savez(out / "mesh.npz", vertices=verts, colors=colors, faces=faces)
    with open(out / "mesh.ply", "wb") as file:
        file.write(f"""ply
    format binary_little_endian 1.0
    element vertex {len(verts)}
    property float x
    property float y
    property float z
    property uchar red
    property uchar green
    property uchar blue
    element face {len(faces)}
    property list uchar uint vertex_indices
    end_header
    """.replace("\n    ", "\n").encode())
        np.column_stack([verts.view("u1"), colors]).tofile(file)
        np.column_stack([np.full(len(faces), 3, "u1"), faces.view("u1")]).tofile(file)

    return dict(
        voxel=voxel,
        vertices=len(verts),
        faces=len(faces),
        volume=dict(voxel=voxel, origin=origin.tolist(), shape=[int(v) for v in shape]),
    )


def validate_volume(volume):
    voxel = float(volume["voxel"])
    origin = np.asarray(volume["origin"], dtype=float)
    raw_shape = np.asarray(volume["shape"])
    if (
        not np.isfinite(voxel)
        or voxel <= 0
        or origin.shape != (3,)
        or not np.isfinite(origin).all()
        or raw_shape.shape != (3,)
        or not np.isfinite(raw_shape).all()
        or (raw_shape != raw_shape.astype(int)).any()
        or (raw_shape < 2).any()
        or (raw_shape > 2048).any()
        or float(np.prod(raw_shape.astype(float))) > 512**3
    ):
        raise ValueError("Invalid or oversized explicit TSDF volume")
    return voxel, origin, tuple(raw_shape.astype(int))


def volume_from_depth(path, grid=244):
    """Recover the production adaptive grid once, then freeze it across variants."""
    with np.load(path, allow_pickle=False) as m:
        D, T, f = m["depth"], m["T"], float(m["f"])
    H, W = D.shape[1:]
    rays = np.stack(np.meshgrid(np.arange(W), np.arange(H)), axis=-1)
    rays = np.concatenate([(rays + 0.5 - [W / 2, H / 2]) / f, np.ones((H, W, 1))], 2)
    samples = []
    for z, t in zip(D, T):
        mask = z > 0
        if mask.sum() > 50:
            samples.append(
                (rays[mask][::20] * z[mask][::20, None] - t[:, 3]) @ t[:, :3]
            )
    if not samples:
        raise ValueError("No valid surface samples")
    lo, hi = np.percentile(np.concatenate(samples), [0.3, 99.7], axis=0)
    voxel = float(np.max(hi - lo) / grid)
    origin = lo - 6 * voxel
    shape = np.ceil((hi - lo) / voxel).astype(int) + 12
    volume = dict(voxel=voxel, origin=origin.tolist(), shape=shape.tolist())
    validate_volume(volume)
    return volume
