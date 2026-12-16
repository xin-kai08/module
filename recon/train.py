"""RGB Gaussian splats: dense MVS initialisation, L1 + D-SSIM, SH degree 3, fading depth supervision.

Settings come from configuration C3 in docs/ablation-room.md."""

import math

import numpy as np, json, cv2, torch, time, pycolmap
import torch.nn.functional as F
from gsplat import rasterization, DefaultStrategy
from scipy.spatial import cKDTree
from PIL import Image
from .geometry import gpu


C0 = 0.28209479177387814
CAP = 1000000


def ssim(a, b, window):
    x, y = a.permute(2, 0, 1)[None], b.permute(2, 0, 1)[None]

    def s(v):
        return F.conv2d(v, window, groups=3)

    mx, my = s(x), s(y)
    return (
        (2 * mx * my + 1e-4)
        * (2 * (s(x * y) - mx * my) + 9e-4)
        / ((mx**2 + my**2 + 1e-4) * (s(x * x) - mx**2 + s(y * y) - my**2 + 9e-4))
    ).mean()


def dense_points(data, med):
    """Fuse depth pixels into one averaged point per small voxel, seen at least three times."""
    D, T, f = data["depth"], data["T"], float(data["f"])
    H, W = D.shape[1:]
    u, v = np.meshgrid(np.arange(W) + 0.5 - W / 2, np.arange(H) + 0.5 - H / 2)
    ray = np.stack([u / f, v / f, np.ones_like(u)], -1)
    P = np.concatenate(
        [(ray[z > 0] * z[z > 0][:, None] - t[:, 3]) @ t[:, :3] for z, t in zip(D, T)]
    )
    c = np.concatenate([im[z > 0] for z, im in zip(D, data["rgb"])]).astype(float)
    key = np.floor(P / (0.006 * med)).astype(np.int64)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()

    def mean(a):
        return np.stack([np.bincount(inv, a[:, k]) for k in range(3)], 1) / cnt[:, None]

    P, c = mean(P)[cnt >= 3], mean(c)[cnt >= 3]
    if len(P) > 250000:
        pick = np.random.default_rng(0).choice(len(P), 250000, replace=False)
        P, c = P[pick], c[pick]
    return P, c


def train(out, steps, progress):
    torch.manual_seed(42)
    data = np.load(out / "mvs.npz")
    cams = json.loads((out / "cameras.json").read_text())
    key = json.loads((out / "registration.json").read_text())["model"]
    rec = pycolmap.Reconstruction(str(out / str(key)))
    W, H, f = [cams[0][k] for k in ["width", "height", "f"]]
    intr = gpu([[[f, 0, W / 2], [0, f, H / 2], [0, 0, 1]]])
    views = gpu([np.vstack([c["T_camera_world_3x4"], [0, 0, 0, 1]]) for c in cams])
    targets = [
        torch.from_numpy(
            cv2.cvtColor(cv2.imread(str(out / "rgb" / c["name"])), cv2.COLOR_BGR2RGB)
        ).cuda()
        for c in cams
    ]
    test = [i for i, c in enumerate(cams) if c["held_out"]]
    train = [i for i, c in enumerate(cams) if not c["held_out"]]
    assert [cams[i]["name"] for i in train] == data["names"].tolist()
    depths = gpu(data["depth"])
    med = json.loads((out / "depth.json").read_text())["median_z"]
    points = list(rec.points3D.values())
    xyz = np.array([p.xyz for p in points])
    scene = float(np.median(np.linalg.norm(xyz - np.median(xyz, axis=0), axis=1)))
    dense, dense_rgb = dense_points(data, med)
    rgb0 = np.concatenate([np.array([p.color for p in points], float), dense_rgb])
    xyz = np.concatenate([xyz, dense])
    n = len(xyz)
    dist = cKDTree(xyz).query(xyz, k=4)[0][:, 1:].mean(1)
    g = cv2.getGaussianKernel(11, 1.5)
    window = gpu(g @ g.T)[None, None].repeat(3, 1, 1, 1)
    values = dict(
        means=gpu(xyz),
        scales=gpu(dist.clip(1e-5)).log()[:, None].repeat(1, 3),
        quats=torch.randn(n, 4, device="cuda"),
        opacities=gpu(np.full(n, -2.2)),
        sh0=((gpu(rgb0) / 255 - 0.5) / C0)[:, None],
        shN=torch.zeros(n, 15, 3, device="cuda"),
    )
    rates = dict(
        means=0.00016 * scene,
        scales=0.005,
        quats=0.001,
        opacities=0.05,
        sh0=0.0025,
        shN=0.0025 / 20,
    )
    params = {k: torch.nn.Parameter(v) for k, v in values.items()}
    opts = {k: torch.optim.Adam([v], lr=rates[k], eps=1e-15) for k, v in params.items()}
    strategy = DefaultStrategy(
        refine_start_iter=300,
        refine_stop_iter=2800,
        refine_every=150,
        grow_grad2d=0.00035,
    )
    strategy.check_sanity(params, opts)
    state = strategy.initialize_state(scene_scale=scene)

    def render(view, depth=False, degree=3):
        return rasterization(
            params["means"],
            params["quats"],
            params["scales"].exp(),
            params["opacities"].sigmoid(),
            torch.cat([params["sh0"], params["shN"]], 1),
            view[None],
            intr,
            W,
            H,
            sh_degree=degree,
            packed=False,
            render_mode="RGB+ED" if depth else "RGB",
        )

    def pixels(t):
        return (255 * t.detach().clamp(0, 1)).round().byte().cpu().numpy()

    @torch.no_grad()
    def evaluate(name):
        rows, scores = [], []
        for i in test:
            pred = render(views[i])[0][0]
            pred = pred.clamp(0, 1)
            scores.append(
                -10 * math.log10(float((pred - (targets[i] / 255)).square().mean()))
            )
            if len(rows) < 12:
                rows.append(torch.cat([(targets[i] / 255), pred], 1))
        Image.fromarray(pixels(torch.cat(rows))).save(out / (name + ".png"))
        return scores

    start = time.time()
    before = evaluate("before")
    for step in range(steps):
        if step % len(train) == 0:
            order = torch.randperm(len(train)).tolist()
        j = order[step % len(train)]
        i = train[j]
        use_depth = step >= steps // 10 and step % 2 == 0
        rgb, _, info = render(views[i], use_depth, min(3, step // 1000))
        strategy.step_pre_backward(params, opts, state, step, info)
        opts["means"].param_groups[0]["lr"] = rates["means"] * 0.02 ** (step / steps)
        gt = targets[i] / 255
        loss = 0.8 * (rgb[0, :, :, :3] - gt).abs().mean() + 0.2 * (
            1 - ssim(rgb[0, :, :, :3], gt, window)
        )
        if use_depth:
            pred = F.avg_pool2d(rgb[0, :, :, 3][None], H // depths.shape[1])[0]
            z = depths[j]
            valid = z > 0
            loss = loss + 0.035 * 0.01 ** (step / steps) * (
                (pred - z).abs() / z.clamp_min(0.2 * med) * valid
            ).sum() / valid.sum().clamp_min(1)
        loss.backward()
        for opt in opts.values():
            opt.step()
            opt.zero_grad(set_to_none=True)
        if len(params["means"]) > CAP:
            strategy.refine_stop_iter = min(strategy.refine_stop_iter, step)
        strategy.step_post_backward(params, opts, state, step, info, packed=False)
        if step % 200 == 0:
            progress(
                "training",
                68 + 27 * step / steps,
                step=step,
                total=steps,
                loss=float(loss),
            )

    after = evaluate("after")
    report = dict(
        steps=steps,
        config="C3: dense init, D-SSIM 0.2, SH3, depth 0.035 to 0.00035",
        train=len(train),
        held_out=[cams[i]["name"] for i in test],
        initial=n,
        final=len(params["means"]),
        before=before,
        after=after,
        mean_psnr_db=float(np.mean(after)),
        seconds=time.time() - start,
    )
    torch.save({k: v.detach().cpu() for k, v in params.items()}, out / "params.pt")

    if not np.isfinite(after).all():
        raise ValueError("Training did not converge")
    return report
