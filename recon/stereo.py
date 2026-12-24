"""Slanted-plane PatchMatch stereo in PyTorch. Training photos only, shared COLMAP units."""

import cv2, numpy as np, torch
import torch.nn.functional as F


def gpu(x):
    return torch.as_tensor(np.asarray(x), device="cuda", dtype=torch.float32)


@torch.no_grad()
def patchmatch(
    out,
    cams,
    scale,
    near,
    far,
    progress,
    *,
    diagnostics=False,
    stable_view_seeds=False,
    source_scores=None,
    patch_radius=4,
    diagnostics_full=False
):
    """cams: training cameras only. Writes mvs.npz at half the rectified resolution."""
    if (
        isinstance(patch_radius, bool)
        or not isinstance(patch_radius, int)
        or patch_radius not in range(2, 17, 2)
    ):
        raise ValueError("patch_radius must be even, between 2 and 16")
    if diagnostics_full and not diagnostics:
        raise ValueError("full diagnostics require diagnostics=True")
    source_scores = validate_source_scores(source_scores, len(cams))
    torch.manual_seed(0)
    med = scale
    W, H = cams[0]["width"] // 2, cams[0]["height"] // 2
    f = cams[0]["f"] / 2
    rgb = (
        gpu(
            np.stack(
                [
                    cv2.resize(
                        cv2.imread(str(out / "rgb" / c["name"])),
                        (W, H),
                        interpolation=cv2.INTER_AREA,
                    )[:, :, ::-1]
                    for c in cams
                ]
            )
        )
        / 255
    )
    gray = rgb.mean(-1)
    T = gpu([c["T_camera_world_3x4"] for c in cams])
    R = T[:, :, :3]
    C = -(R.mT @ T[:, :, 3:]).squeeze(-1)
    # same neighbour preference as the existing plane sweep
    Dm = torch.cdist(C, C)
    A = (R[:, 2] @ R[:, 2].T).clamp(-1, 1)
    along = torch.einsum("ijc,ic->ij", C[None] - C[:, None], R[:, 2])
    rank = (
        (Dm / med - 0.08).abs()
        + along.abs() / med * 0.6
        + 1.2 * (1 - A)
        + 0.5 * (Dm < 0.02 * med)
    )
    rank.fill_diagonal_(float("inf"))
    source_rank = rank if source_scores is None else gpu(source_scores)
    yy, xx = torch.meshgrid(
        torch.arange(H, device="cuda"), torch.arange(W, device="cuda"), indexing="ij"
    )
    ray = torch.stack(
        [(xx + 0.5 - W / 2) / f, (yy + 0.5 - H / 2) / f, torch.ones_like(xx)], -1
    )
    r = patch_radius
    off = [(dx, dy) for dy in range(-r, r + 1, 2) for dx in range(-r, r + 1, 2)]
    pad = lambda v: F.pad(v, (r, r, r, r), mode="replicate")

    def shifts(v):  # HWc -> HW S c
        q = pad(v.permute(2, 0, 1)[None])[0]
        return torch.stack(
            [q[:, r + dy : r + dy + H, r + dx : r + dx + W] for dx, dy in off], 0
        ).permute(2, 3, 0, 1)

    rays = torch.stack([ray + gpu([dx / f, dy / f, 0]) for dx, dy in off], 2)  # H W S 3

    def cost(i, ids, z, n, ref, w):
        """1-NCC over a slanted patch, mean of the best 3 of 5 neighbours."""
        num = (n * ray).sum(-1)
        den = (n[:, :, None] * rays).sum(-1)
        zq = (z * num)[..., None] / torch.where(
            den.abs() < 1e-3, torch.full_like(den, -1e-3), den
        )
        bad = (zq <= 0.3 * near).any(-1) | (zq > 3 * far).any(-1)
        X = rays * zq[..., None]
        Xw = (X - T[i, :, 3]) @ R[i]
        out = []
        for j in ids:
            q = Xw @ R[j].T + T[j, :, 3]
            g = q[..., :2] / q[..., 2:].clamp_min(1e-3) * gpu([2 * f / W, 2 * f / H])
            s = F.grid_sample(
                gray[j][None, None], g.view(1, H, -1, 2), align_corners=False
            ).view(H, W, -1)
            ms = (w * s).sum(-1, keepdim=True)
            ds = s - ms
            mr = (w * ref).sum(-1, keepdim=True)
            dr = ref - mr
            vs, vr = (w * ds**2).sum(-1), (w * dr**2).sum(-1)
            ncc = (w * ds * dr).sum(-1) / (vs * vr).clamp_min(1e-12).sqrt()
            c = 1 - ncc
            c = torch.where((vs < 2e-6) | (vr < 2e-6), torch.full_like(c, 1.2), c)
            mid = g[:, :, len(off) // 2]
            out.append(
                torch.where(
                    (mid.abs() > 0.98).any(-1) | (q[..., 2] <= 0).any(-1),
                    torch.full_like(c, 2.0),
                    c,
                )
            )
        c = torch.stack(out).topk(3, 0, largest=False).values.mean(0)
        return torch.where(bad, torch.full_like(c, 2.0), c)

    def face(n):
        n = F.normalize(n, dim=-1)
        return torch.where(
            (n * ray).sum(-1, keepdim=True) > -0.1 * ray.norm(dim=-1, keepdim=True),
            F.normalize(-ray, dim=-1),
            n,
        )

    @torch.no_grad()
    def solve(i):
        ids = source_rank[i].argsort()[:5].tolist()
        ref = shifts(gray[i][..., None])[..., 0]
        diff = (shifts(rgb[i]) - rgb[i][:, :, None]).abs().mean(-1)
        w = torch.exp(-diff / 0.07)
        w = w / w.sum(-1, keepdim=True)
        front = F.normalize(-ray, dim=-1)
        z = torch.full((H, W), med, device="cuda")
        n = front.clone()
        best = torch.full((H, W), 9.0, device="cuda")

        def attempt(zn, nn):
            nonlocal z, n, best
            c = cost(i, ids, zn, nn, ref, w)
            m = c < best
            z = torch.where(m, zn, z)
            n = torch.where(m[..., None], nn, n)
            best = torch.where(m, c, best)

        flat = torch.zeros_like(ray)
        flat[..., 2] = -1
        for inv in torch.linspace(1 / far, 1 / near, 96):
            attempt(
                1
                / (
                    inv
                    + (torch.rand(H, W, device="cuda") - 0.5)
                    * (1 / near - 1 / far)
                    / 96
                ).clamp(1 / far, 1 / near),
                flat,
            )
        for it in range(6):
            for d in (1, 3, 9) if it % 2 == 0 else (2, 5, 15):
                for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d)):
                    zs, ns = torch.roll(z, (dy, dx), (0, 1)), torch.roll(
                        n, (dy, dx), (0, 1)
                    )
                    rs = torch.roll(ray, (dy, dx), (0, 1))
                    den = (ns * ray).sum(-1)
                    zn = (
                        zs
                        * (ns * rs).sum(-1)
                        / torch.where(
                            den.abs() < 1e-3, torch.full_like(den, -1e-3), den
                        )
                    )
                    attempt(zn.clamp(near, far), ns)
            s = 0.5**it
            attempt((z * (1 + 0.06 * s * torch.randn_like(z))).clamp(near, far), n)
            attempt(z, face(n + 0.6 * s * torch.randn_like(n)))
            attempt(
                (z * (1 + 0.01 * s * torch.randn_like(z))).clamp(near, far),
                face(n + 0.2 * s * torch.randn_like(n)),
            )
        return z, best

    raw = []
    costs = []
    unfiltered = []
    for i in range(len(cams)):
        if stable_view_seeds:
            import hashlib

            seed = int(hashlib.sha256(cams[i]["name"].encode()).hexdigest()[:8], 16)
            torch.manual_seed(seed)
        z, c = solve(i)
        if diagnostics:
            costs.append(c.cpu().numpy())
        if diagnostics_full:
            unfiltered.append(z.cpu().numpy())
        raw.append(torch.where(c < 0.45, z, torch.zeros_like(z)))
        if i % 5 == 0:
            progress("mvs", 45 + 14 * i / len(cams), view=i, total=len(cams))
    raw = torch.stack(raw)
    if diagnostics:
        np.savez_compressed(
            out / "depth_candidates.npz",
            schema_version=2 if diagnostics_full else 1,
            names=[c["name"] for c in cams],
            T=T.cpu().numpy(),
            f=f,
            rgb=(rgb * 255).byte().cpu().numpy(),
            raw_depth=raw.cpu().numpy(),
            photometric_cost=np.stack(costs),
            rank=rank.cpu().numpy(),
            photometric_threshold=0.45,
            near=float(near),
            far=float(far),
            stable_view_seeds=stable_view_seeds,
            **(
                dict(
                    unfiltered_depth=np.stack(unfiltered),
                    source_scores=source_rank.cpu().numpy(),
                    patch_radius=patch_radius,
                )
                if diagnostics_full
                else {}
            ),
        )
    depth = geometric_consistency(raw, T, f, rank)
    coverage = float((depth > 0).float().mean())
    if coverage < 0.001:
        raise ValueError(
            "Too few consistent depth pixels. Capture more overlapping views."
        )
    np.savez_compressed(
        out / "mvs.npz",
        names=[c["name"] for c in cams],
        T=T.cpu().numpy(),
        f=f,
        rgb=(rgb * 255).byte().cpu().numpy(),
        depth=depth.cpu().numpy(),
    )
    return dict(
        views=len(cams),
        width=W,
        height=H,
        coverage=coverage,
        median_z=scale,
        near=float(near),
        far=float(far),
        consistency_min_other_views=2,
        consistency_excludes_reference=True,
    )


@torch.no_grad()
def geometric_consistency(raw, T, f, rank, min_other_views=2):
    """Replay geometry filtering from fixed, photometrically filtered candidates.

    min_other_views=0 disables ONLY this geometry check. Positive finite values
    and the upstream photometric gate remain mandatory in both arms.
    """
    if (
        raw.ndim != 3
        or T.shape != (len(raw), 3, 4)
        or rank.shape != (len(raw), len(raw))
    ):
        raise ValueError("Candidate depth/camera dimensions mismatch")
    if min_other_views < 0 or not torch.isfinite(raw).all() or (raw < 0).any():
        raise ValueError("Candidates must be finite nonnegative camera-Z depths")
    if min_other_views == 0:
        return raw.clone()
    H, W = raw.shape[1:]
    yy, xx = torch.meshgrid(
        torch.arange(H, device=raw.device),
        torch.arange(W, device=raw.device),
        indexing="ij",
    )
    ray = torch.stack(
        [(xx + 0.5 - W / 2) / f, (yy + 0.5 - H / 2) / f, torch.ones_like(xx)], -1
    )
    R = T[:, :, :3]
    depth = []
    for i in range(len(raw)):
        ok = torch.zeros(H, W, device=raw.device)
        X = ray * raw[i][..., None]
        Xw = (X - T[i, :, 3]) @ R[i]
        neighbors = [j for j in rank[i].argsort().tolist() if j != i][:12]
        for j in neighbors:
            q = Xw @ R[j].T + T[j, :, 3]
            scale = raw.new_tensor([2 * f / W, 2 * f / H])
            g = q[..., :2] / q[..., 2:].clamp_min(1e-3) * scale
            zj = F.grid_sample(
                raw[j][None, None], g[None], mode="nearest", align_corners=False
            )[0, 0]
            ok += (
                (zj > 0)
                & ((zj - q[..., 2]).abs() < 0.015 * q[..., 2])
                & (q[..., 2] > 0)
            )
        depth.append(
            torch.where(
                (ok >= min_other_views) & (raw[i] > 0), raw[i], torch.zeros_like(raw[i])
            )
        )
    return torch.stack(depth)


def validate_source_scores(scores, n):
    """Optional source-only ranking; geometric validation ranking stays unchanged."""
    if scores is None:
        return None
    a = np.asarray(scores, dtype=np.float32).copy()
    if a.shape != (n, n) or n < 6:
        raise ValueError("source scores require NxN with at least six cameras")
    mask = ~np.eye(n, dtype=bool)
    if not np.isfinite(a[mask]).all():
        raise ValueError("source scores off diagonal must be finite")
    np.fill_diagonal(a, np.inf)
    return a
