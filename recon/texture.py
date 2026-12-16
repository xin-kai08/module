"""Box-projected UVs, photo texture baking and a self-contained textured GLB."""

import json, struct
from pathlib import Path
import cv2, numpy as np, torch
from .geometry import gpu


def raster(P, faces, W, H, near=1e-3):
    """P: V x 3 (pixel x, pixel y, camera z). Returns z-buffer, face id (-1 empty), perspective-correct barycentrics."""
    tri = P[faces]
    lo = tri[..., :2].amin(1); hi = tri[..., :2].amax(1)
    ok = (tri[..., 2] > near).all(1) & (hi[:, 0] > 0) & (hi[:, 1] > 0) & (lo[:, 0] < W) & (lo[:, 1] < H)
    fid = ok.nonzero()[:, 0]; tri = tri[fid]
    x0 = (lo[fid] - 0.5).ceil().clamp_min(0).long(); x1 = torch.minimum((hi[fid] - 0.5).floor(), gpu([W - 1, H - 1])).long()
    size = (x1 - x0 + 1).clamp_min(0)
    cnt = size[:, 0] * size[:, 1]
    zb = torch.full((W * H,), float("inf"), device="cuda"); ib = torch.full((W * H,), -1, device="cuda"); bb = torch.zeros(W * H, 3, device="cuda")
    keep = cnt > 0
    fid, tri, x0, size, cnt = fid[keep], tri[keep], x0[keep], size[keep], cnt[keep]
    if not len(fid): return zb.view(H, W), ib.view(H, W), bb.view(H, W, 3)
    # chunks of at most ~8M candidate pixels
    edge = torch.cumsum(cnt, 0); group = (edge // 8000000)
    for g in group.unique():
        s = (group == g).nonzero()[:, 0]
        k = torch.repeat_interleave(s, cnt[s])
        start = torch.cumsum(cnt[s], 0) - cnt[s]
        l = torch.arange(len(k), device="cuda") - torch.repeat_interleave(start, cnt[s])
        px = x0[k, 0] + l % size[k, 0]; py = x0[k, 1] + l // size[k, 0]
        a, b, c = tri[k, 0], tri[k, 1], tri[k, 2]
        X, Y = px + 0.5, py + 0.5
        e = lambda p, q: (q[:, 0] - p[:, 0]) * (Y - p[:, 1]) - (q[:, 1] - p[:, 1]) * (X - p[:, 0])
        w = torch.stack([e(b, c), e(c, a), e(a, b)], 1)
        area = w.sum(1, keepdim=True)
        w = w / torch.where(area.abs() < 1e-12, torch.full_like(area, 1e-12), area)
        inside = (w >= -1e-5).all(1)
        k, w, idx = k[inside], w[inside], (py * W + px)[inside]
        w = w / tri[k, :, 2]; iz = w.sum(1); w = w / iz[:, None]; z = 1 / iz
        new = zb.scatter_reduce(0, idx, z, "amin")
        win = (z <= new[idx]) & (z < zb[idx])
        ib[idx[win]] = fid[k[win]]; bb[idx[win]] = w[win]; zb = new
    return zb.view(H, W), ib.view(H, W), bb.view(H, W, 3)


def project(V, T, f, W, H):
    q = V @ T[:3, :3].T + T[:3, 3]
    return torch.stack([q[:, 0] / q[:, 2] * f + W / 2, q[:, 1] / q[:, 2] * f + H / 2, q[:, 2]], 1)


def view(base, split):
    cams = json.loads((base / "cameras.json").read_text())
    for i, c in enumerate(cams):
        if c.get("split", "val" if c["held_out"] else "train") == split:
            im = torch.from_numpy(cv2.imread(str(base / "rgb" / c["name"]))[:, :, ::-1].copy()).cuda().float()
            yield i, c, gpu(c["T_camera_world_3x4"]), im


def unwrap(V, Fa, size=4096, pad=3):
    """Box-projected charts: connected faces with the same dominant normal axis, shelf-packed. Returns duplicated vertices, uv, faces."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n = np.cross(V[Fa[:, 1]] - V[Fa[:, 0]], V[Fa[:, 2]] - V[Fa[:, 0]])
    e = np.sort(np.concatenate([Fa[:, [0, 1]], Fa[:, [1, 2]], Fa[:, [2, 0]]]), 1)
    owner = np.tile(np.arange(len(Fa)), 3)
    key = e[:, 0].astype(np.int64) * len(V) + e[:, 1]
    o = np.argsort(key, kind="stable"); same = key[o][1:] == key[o][:-1]
    a, b = owner[o][:-1][same], owner[o][1:][same]
    adj = coo_matrix((np.ones(2 * len(a)), (np.r_[a, b], np.r_[b, a])), shape=(len(Fa),) * 2).tocsr()
    sm = n / np.linalg.norm(n, axis=1, keepdims=True).clip(1e-12)
    for _ in range(12):  # smooth normals so noise does not shatter charts
        sm = sm + adj @ sm; sm /= np.linalg.norm(sm, axis=1, keepdims=True).clip(1e-12)
    label = np.abs(sm).argmax(1) * 2 + (np.take_along_axis(sm, np.abs(sm).argmax(1)[:, None], 1)[:, 0] < 0)
    keep = label[a] == label[b]
    _, chart = connected_components(coo_matrix((np.ones(keep.sum()), (a[keep], b[keep])), shape=(len(Fa),) * 2), directed=False)
    cv, inv = np.unique(np.stack([np.repeat(chart, 3), Fa.ravel()], 1), axis=0, return_inverse=True)
    inv = inv.ravel()
    newF = inv.reshape(-1, 3); ch = cv[:, 0]; P = V[cv[:, 1]]
    axis = np.zeros(ch.max() + 1, int); axis[chart] = label // 2
    ax = axis[ch]
    uv = np.where((ax == 0)[:, None], P[:, [1, 2]], np.where((ax == 1)[:, None], P[:, [0, 2]], P[:, [0, 1]])).astype(float)
    k = ch.max() + 1
    lo = np.full((k, 2), np.inf); hi = np.full((k, 2), -np.inf)
    np.minimum.at(lo, ch, uv); np.maximum.at(hi, ch, uv)
    ext = hi - lo
    def pack(s):
        wh = np.ceil(ext * s).astype(int) + 2 * pad + 1
        order = np.argsort(-wh[:, 1]); pos = np.zeros((k, 2), int); x = y = row = 0
        for c in order:
            w, h = wh[c]
            if w > size: return None
            if x + w > size: x, y, row = 0, y + row, 0
            if y + h > size: return None
            pos[c] = x, y; x += w; row = max(row, h)
        return pos
    a0, b0 = 0.0, 4 * size / ext.max()
    for _ in range(18):
        mid = (a0 + b0) / 2
        a0, b0 = (mid, b0) if pack(mid) is not None else (a0, mid)
    pos = pack(a0)
    uv = (uv - lo[ch]) * a0 + pos[ch] + pad + 0.5
    return P.astype("<f4"), uv, newF, dict(charts=int(k), texels_per_unit=float(a0))


@torch.no_grad()
def bake(base, mesh, size=4096, power=6, robust=45.0):
    V, Fa = mesh["vertices"], mesh["faces"].astype(np.int64)
    P, uv, F2, info = unwrap(V, Fa, size)
    Pt, Ft = gpu(P), torch.as_tensor(F2).cuda()
    _, ib, bb = raster(torch.cat([gpu(uv), torch.ones(len(uv), 1, device="cuda")], 1), Ft, size, size)
    m = ib >= 0
    tri = Pt[Ft[ib[m]]]; X = (tri * bb[m][..., None]).sum(1)
    nrm = torch.nn.functional.normalize(torch.linalg.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), dim=1)
    vc = gpu(mesh["colors"])[torch.as_tensor(Fa).cuda()[ib[m]]]; fallback = (vc * bb[m][..., None]).sum(1)
    acc = torch.zeros(len(X), 3, device="cuda"); wt = torch.zeros(len(X), device="cuda")
    Fo = torch.as_tensor(Fa).cuda(); Vo = gpu(V)
    med = json.loads((base / "depth.json").read_text())["median_z"]
    for i, c, T, im in view(base, "train"):
        W, H, f = c["width"], c["height"], c["f"]
        zb, _, _ = raster(project(Vo, T, f, W, H), Fo, W, H)
        q = project(X, T, f, W, H)
        ok = (q[:, 2] > 0.05 * med) & (q[:, 0] > 2) & (q[:, 0] < W - 2) & (q[:, 1] > 2) & (q[:, 1] < H - 2)
        s = ok.nonzero()[:, 0]; qq = q[s]
        g = torch.stack([qq[:, 0] / W * 2 - 1, qq[:, 1] / H * 2 - 1], 1)[None, None]
        vis = (zb[qq[:, 1].long(), qq[:, 0].long()] - qq[:, 2]).abs() < 0.015 * qq[:, 2]
        s, qq, g = s[vis], qq[vis], g[:, :, vis]
        C = -(T[:, :3].T @ T[:, 3]); d = torch.nn.functional.normalize(C - X[s], dim=1)
        w = ((d * nrm[s]).sum(1).abs().clamp_min(0.05) * med / qq[:, 2]) ** power
        col = torch.nn.functional.grid_sample(im.permute(2, 0, 1)[None], g, align_corners=False)[0, :, 0].T
        if robust:  # thin objects missing from the mesh would otherwise be painted on the surface behind them
            w = w * torch.exp(-((col - fallback[s]).abs().mean(1) / robust) ** 2)
        acc.index_add_(0, s, col * w[:, None]); wt.index_add_(0, s, w)
    tex = torch.zeros(size, size, 3, device="cuda"); has = torch.zeros(size, size, dtype=torch.bool, device="cuda")
    good = wt > 0
    tex[m] = torch.where(good[:, None], acc / wt.clamp_min(1e-12)[:, None], fallback); has[m] = True
    for _ in range(4):  # bleed colours outwards so bilinear sampling does not pick up black
        t = tex.permute(2, 0, 1)[None]; h = has[None, None].float()
        num = torch.nn.functional.avg_pool2d(t * h, 3, 1, 1); den = torch.nn.functional.avg_pool2d(h, 3, 1, 1)
        fill = (~has) & (den[0, 0] > 0)
        tex[fill] = (num / den.clamp_min(1e-6))[0].permute(1, 2, 0)[fill]; has |= fill
    info.update(seen_texels=float(good.float().mean()), atlas_use=float(m.float().mean()))
    return P, uv / size, F2, tex.clamp(0, 255).byte().cpu().numpy(), info


def texture_shader(uv, faces, tex):
    U, Fa, t = gpu(uv), torch.as_tensor(faces).cuda(), torch.from_numpy(tex).cuda().float().permute(2, 0, 1)[None]
    def shade(i, b):
        g = (U[Fa[i]] * b[..., None]).sum(1) * 2 - 1
        return torch.nn.functional.grid_sample(t, g[None, None], align_corners=False)[0, :, 0].T
    return shade


def write_glb(path, P, uv, faces, tex, quality=90):
    ok, jpg = cv2.imencode(".jpg", tex[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, quality]); assert ok
    parts = [P.astype("<f4").tobytes(), uv.astype("<f4").tobytes(), faces.astype("<u4").tobytes(), jpg.tobytes()]
    views, blob = [], b""
    for k, x in enumerate(parts):
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(x), **({"target": 34963 if k == 2 else 34962} if k < 3 else {})))
        blob += x + b"\0" * (-len(x) % 4)
    doc = dict(asset=dict(version="2.0", generator="ablation_mesh", extras=dict(scale="unscaled SfM")), scene=0, scenes=[dict(nodes=[0])],
               nodes=[dict(mesh=0, name="RGB room")], extensionsUsed=["KHR_materials_unlit"],
               materials=[dict(doubleSided=True, pbrMetallicRoughness=dict(baseColorTexture=dict(index=0), metallicFactor=0.0), extensions=dict(KHR_materials_unlit={}))],
               textures=[dict(source=0, sampler=0)], samplers=[dict(magFilter=9729, minFilter=9987, wrapS=33071, wrapT=33071)], images=[dict(bufferView=3, mimeType="image/jpeg")],
               meshes=[dict(primitives=[dict(attributes=dict(POSITION=0, TEXCOORD_0=1), indices=2, material=0)])],
               buffers=[dict(byteLength=len(blob))], bufferViews=views,
               accessors=[dict(bufferView=0, componentType=5126, type="VEC3", count=len(P), min=P.min(0).tolist(), max=P.max(0).tolist()),
                          dict(bufferView=1, componentType=5126, type="VEC2", count=len(uv)), dict(bufferView=2, componentType=5125, type="SCALAR", count=int(faces.size))])
    h = json.dumps(doc, separators=(",", ":")).encode(); h += b" " * (-len(h) % 4)
    Path(path).write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(h) + len(blob), len(h), b"JSON") + h + struct.pack("<I4s", len(blob), b"BIN\0") + blob)


def textured_glb(out):
    with np.load(out / "mesh.npz") as m:
        mesh = {k: m[k] for k in m.files}
    P, uv, faces, tex, info = bake(out, mesh)
    tmp = out / "scene.glb.tmp"
    write_glb(tmp, P, uv, faces, tex)
    tmp.replace(out / "scene.glb")
    return info
