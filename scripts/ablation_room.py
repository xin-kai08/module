"""Controlled 3DGS ablation on one fixed SfM solution.

prep   rebuild depth maps without validation/test photos
train  one run: --name E1 --set ssim=0.2 steps=30000 ...
Defaults reproduce recon/train.py. Test-set scores are written to a separate file.
"""
import argparse, json, math, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gsplat import rasterization, DefaultStrategy
from gsplat.strategy.ops import reset_opa
from recon.geometry import gpu, depth_maps

C0 = 0.28209479177387814
TEST = set(range(100, 112)) | set(range(204, 216))  # two contiguous blocks, fixed before any run
DEFAULT = dict(steps=10000, seed=42, ssim=0.0, refine_stop=2800, cap=260000, sh=0,
               depth=0.035, depth_final=0.035, reset=0, init="sfm", antialias=0, opacity_reg=0.0)


def split(i, test=TEST):
    return "test" if i in test else "val" if i % 8 == 0 else "train"


def prep(src, out, test=TEST):
    out.mkdir(parents=True)
    (out / "images").symlink_to((src / "images").resolve())
    (out / "registered").symlink_to((src / "registered").resolve())
    (out / "registration.json").write_text((src / "registration.json").read_text())
    stats = json.loads((out / "registration.json").read_text())
    depth = depth_maps(out, stats, lambda *a, **k: None, held_out=lambda i: split(i, test) != "train")
    (out / "depth.json").write_text(json.dumps(depth, indent=2))
    cams = json.loads((out / "cameras.json").read_text())
    for i, c in enumerate(cams):
        c["split"] = split(i, test)
    (out / "cameras.json").write_text(json.dumps(cams))
    print(depth, {s: sum(c["split"] == s for c in cams) for s in ("train", "val", "test")})


_g = cv2.getGaussianKernel(11, 1.5)
_win = None


def ssim_map(a, b):
    """a,b HWC in 0..1. Gaussian window, valid region."""
    global _win
    if _win is None:
        _win = gpu(_g @ _g.T)[None, None].repeat(3, 1, 1, 1)
    x, y = a.permute(2, 0, 1)[None], b.permute(2, 0, 1)[None]
    s = lambda v: F.conv2d(v, _win, groups=3)
    mx, my = s(x), s(y)
    return ((2 * mx * my + 1e-4) * (2 * (s(x * y) - mx * my) + 9e-4)
            / ((mx**2 + my**2 + 1e-4) * (s(x * x) - mx**2 + s(y * y) - my**2 + 9e-4)))


def detail(a, b):
    """Energy of fine texture in render / photo. 1 = same amount, <1 = blurred."""
    def hf(v):
        g = v.mean(-1)[None, None]
        return (g - F.avg_pool2d(g, 5, 1, 2, count_include_pad=False)).abs().mean()
    return float(hf(a) / hf(b))


def load(base):
    cams = json.loads((base / "cameras.json").read_text())
    views = gpu([np.vstack([c["T_camera_world_3x4"], [0, 0, 0, 1]]) for c in cams])
    imgs = [torch.from_numpy(cv2.imread(str(base / "rgb" / c["name"]))[:, :, ::-1].copy()).cuda() for c in cams]
    W, H, f = [cams[0][k] for k in ("width", "height", "f")]
    return cams, views, imgs, W, H, gpu([[[f, 0, W / 2], [0, f, H / 2], [0, 0, 1]]])


def make_render(p, intr, W, H, antialias=False):
    """Handles both the original sigmoid colours and spherical harmonics."""
    def render(view, depth=False, degree=None):
        if "sh0" in p:
            colors = torch.cat([p["sh0"], p["shN"]], 1)
            deg = int(math.sqrt(colors.shape[1])) - 1
            deg = deg if degree is None else min(deg, degree)
        else:
            colors, deg = p["colors"].sigmoid(), None
        return rasterization(p["means"], p["quats"], p["scales"].exp(), p["opacities"].sigmoid(), colors,
                             view[None], intr, W, H, sh_degree=deg, packed=False,
                             rasterize_mode="antialiased" if antialias else "classic",
                             render_mode="RGB+ED" if depth else "RGB")
    return render


@torch.no_grad()
def score(render, views, imgs, ids):
    rows = []
    for i in ids:
        a, b = render(views[i])[0][0, ..., :3].clamp(0, 1), imgs[i] / 255
        rows.append(dict(psnr=float(-10 * torch.log10((a - b).square().mean())),
                         ssim=float(ssim_map(a, b).mean()), detail=detail(a, b)))
    return rows


def summary(rows):
    p = np.sort([r["psnr"] for r in rows])
    return dict(psnr=float(p.mean()), ssim=float(np.mean([r["ssim"] for r in rows])),
                detail=float(np.mean([r["detail"] for r in rows])),
                worst10_psnr=float(p[: max(1, round(len(p) * 0.1))].mean()))


def init_points(base, cfg, depthfile):
    import pycolmap
    rec = pycolmap.Reconstruction(str(base / "registered"))
    xyz = np.array([p.xyz for p in rec.points3D.values()])
    col = np.array([p.color for p in rec.points3D.values()], float)
    if cfg["init"] == "mvs":
        m = np.load(depthfile)
        med = json.loads((base / "depth.json").read_text())["median_z"]
        D, T, f = m["depth"], m["T"], float(m["f"])
        H, W = D.shape[1:]
        u, v = np.meshgrid(np.arange(W) + 0.5 - W / 2, np.arange(H) + 0.5 - H / 2)
        ray = np.stack([u / f, v / f, np.ones_like(u)], -1)
        P = np.concatenate([(ray[z > 0] * z[z > 0][:, None] - t[:, 3]) @ t[:, :3] for z, t in zip(D, T)])
        c = np.concatenate([im[z > 0] for z, im in zip(D, m["rgb"])]).astype(float)
        key = np.floor(P / (0.006 * med)).astype(np.int64)
        _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        mean = lambda a: np.stack([np.bincount(inv, a[:, k]) for k in range(3)], 1) / cnt[:, None]
        P, c = mean(P)[cnt >= 3], mean(c)[cnt >= 3]
        if len(P) > 250000:
            pick = np.random.default_rng(0).choice(len(P), 250000, replace=False)
            P, c = P[pick], c[pick]
        xyz, col = np.concatenate([xyz, P]), np.concatenate([col, c])
    return xyz, col


def train(base, out, cfg, depthfile):
    from scipy.spatial import cKDTree
    out.mkdir(parents=True)
    torch.manual_seed(cfg["seed"])
    cams, views, imgs, W, H, intr = load(base)
    ids = {s: [i for i, c in enumerate(cams) if c["split"] == s] for s in ("train", "val", "test")}
    m = np.load(depthfile)
    assert [cams[i]["name"] for i in ids["train"]] == m["names"].tolist()
    depths = gpu(m["depth"])
    factor = H // depths.shape[1]
    med = json.loads((base / "depth.json").read_text())["median_z"]
    xyz, col = init_points(base, cfg, depthfile)
    n = len(xyz)
    dist = cKDTree(xyz).query(xyz, k=4)[0][:, 1:].mean(1)
    sfm = xyz if cfg["init"] == "sfm" else init_points(base, dict(init="sfm"), depthfile)[0]
    scene = float(np.median(np.linalg.norm(sfm - np.median(sfm, axis=0), axis=1)))
    v = dict(means=gpu(xyz), scales=gpu(dist.clip(1e-5)).log()[:, None].repeat(1, 3),
             quats=torch.randn(n, 4, device="cuda"), opacities=gpu(np.full(n, -2.2)))
    lr = dict(means=0.00016 * scene, scales=0.005, quats=0.001, opacities=0.05)
    if cfg["sh"]:
        v["sh0"] = ((gpu(col) / 255 - 0.5) / C0)[:, None]
        v["shN"] = torch.zeros(n, (cfg["sh"] + 1) ** 2 - 1, 3, device="cuda")
        lr.update(sh0=0.0025, shN=0.0025 / 20)
    else:
        v["colors"] = torch.logit(gpu(col) / 255, eps=0.01)
        lr["colors"] = 0.025
    p = {k: torch.nn.Parameter(x) for k, x in v.items()}
    opts = {k: torch.optim.Adam([x], lr=lr[k], eps=1e-15) for k, x in p.items()}
    strat = DefaultStrategy(refine_start_iter=300, refine_stop_iter=cfg["refine_stop"], refine_every=150, grow_grad2d=0.00035)
    strat.check_sanity(p, opts)
    state = strat.initialize_state(scene_scale=scene)
    render = make_render(p, intr, W, H, bool(cfg["antialias"]))
    steps, tr = cfg["steps"], ids["train"]
    torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    for step in range(steps):
        if step % len(tr) == 0:
            order = torch.randperm(len(tr)).tolist()
        j = order[step % len(tr)]
        i = tr[j]
        ud = cfg["depth"] > 0 and step >= steps // 10 and step % 2 == 0
        rgb, _, info = render(views[i], ud, step // 1000)
        strat.step_pre_backward(p, opts, state, step, info)
        opts["means"].param_groups[0]["lr"] = lr["means"] * 0.02 ** (step / steps)
        gt = imgs[i] / 255
        loss = (rgb[0, ..., :3] - gt).abs().mean()
        if cfg["ssim"]:
            loss = (1 - cfg["ssim"]) * loss + cfg["ssim"] * (1 - ssim_map(rgb[0, ..., :3], gt).mean())
        if cfg["opacity_reg"]:
            loss = loss + cfg["opacity_reg"] * p["opacities"].sigmoid().mean()
        if ud:
            z, pred = depths[j], F.avg_pool2d(rgb[0, ..., 3][None], factor)[0]
            ok = z > 0
            wd = cfg["depth"] * (cfg["depth_final"] / cfg["depth"]) ** (step / steps)
            loss = loss + wd * ((pred - z).abs() / z.clamp_min(0.2 * med) * ok).sum() / ok.sum().clamp_min(1)
        loss.backward()
        for o in opts.values():
            o.step()
            o.zero_grad(set_to_none=True)
        if len(p["means"]) > cfg["cap"]:
            strat.refine_stop_iter = min(strat.refine_stop_iter, step)
        strat.step_post_backward(p, opts, state, step, info, packed=False)
        # gsplat 1.5.3 never fires its own reset (operator precedence), so do it explicitly.
        if cfg["reset"] and 0 < step < strat.refine_stop_iter and step % cfg["reset"] == 0:
            reset_opa(params=p, optimizers=opts, state=state, value=0.01)
        if step % 2000 == 0:
            print(out.name, step, len(p["means"]), round(float(loss), 4), flush=True)
    torch.cuda.synchronize()
    seconds = time.time() - t0
    val = score(render, views, imgs, ids["val"])
    test = score(render, views, imgs, ids["test"])
    torch.save({k: x.detach().cpu() for k, x in p.items()}, out / "params.pt")
    info = dict(name=out.name, config=cfg, depthfile=str(depthfile), initial=n, final=len(p["means"]), seconds=seconds,
                peak_gb=torch.cuda.max_memory_allocated() / 1e9, size_mb=(out / "params.pt").stat().st_size / 1e6,
                val=summary(val), val_images=dict(zip([cams[i]["name"] for i in ids["val"]], val)))
    (out / "metrics.json").write_text(json.dumps(info, indent=2))
    (out / "test_sealed.json").write_text(json.dumps(dict(test=summary(test), images=dict(zip([cams[i]["name"] for i in ids["test"]], test))), indent=2))
    print("DONE", out.name, {k: round(x, 4) for k, x in info["val"].items()}, info["final"], round(seconds), "s", flush=True)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("cmd", choices=["prep", "train"])
    a.add_argument("--src", type=Path, default=ROOT / "outputs/indoor_demo")
    a.add_argument("--test", default="", help="contiguous test blocks, e.g. 500-540,1200-1240 (prep only)")
    a.add_argument("--base", type=Path, required=True)
    a.add_argument("--runs", type=Path)
    a.add_argument("--name")
    a.add_argument("--depthfile", type=Path)
    a.add_argument("--set", nargs="*", default=[])
    a = a.parse_args()
    if a.cmd == "prep":
        blocks = [range(*map(int, b.split("-"))) for b in a.test.split(",") if b]
        prep(a.src, a.base, set().union(*blocks) if blocks else TEST)
    else:
        cfg = dict(DEFAULT)
        for kv in a.set:
            k, x = kv.split("=")
            cfg[k] = type(DEFAULT[k])(x)
        train(a.base, a.runs / a.name, cfg, a.depthfile or a.base / "mvs.npz")
