"""Export the RGB splats, TSDF and registered cameras as a portable viewer."""

import json, base64, re, subprocess
from pathlib import Path
import numpy as np, torch
from scipy.spatial.transform import Rotation
from gsplat import rasterization
from PIL import Image
from .geometry import gpu
from .texture import textured_glb
from .train import C0


def bundle(root, kind="all"):
    if kind not in ("all", "mesh", "gaussians"):
        raise ValueError("Unsupported export kind")
    texture = textured_glb(root) if kind in ("all", "mesh") else None
    if kind == "mesh":
        return dict(files=["scene.glb"], texture=texture)
    folder = root
    p = torch.load(root / "params.pt", map_location="cpu", weights_only=True)
    n = len(p["means"])
    dc, rest = p["sh0"][:, 0], p["shN"]
    quats = torch.nn.functional.normalize(p["quats"])
    fields = ["x", "y", "z", "nx", "ny", "nz", "f_dc_0", "f_dc_1", "f_dc_2"]
    fields += [f"f_rest_{i}" for i in range(45)]
    fields += ["opacity", "scale_0", "scale_1", "scale_2"]
    fields += ["rot_0", "rot_1", "rot_2", "rot_3"]
    table = torch.cat(
        [
            p["means"],
            torch.zeros(n, 3),
            dc,
            rest.transpose(1, 2).reshape(n, 45),
            p["opacities"][:, None],
            p["scales"],
            quats,
        ],
        1,
    )
    assert table.isfinite().all() and table.shape[1] == len(fields)
    with (root / "scene.ply").open("wb") as f:
        f.write(
            (
                "ply\nformat binary_little_endian 1.0\nelement vertex "
                + str(n)
                + "\n"
                + "".join("property float " + k + "\n" for k in fields)
                + "end_header\n"
            ).encode()
        )
        table.numpy().astype("<f4").tofile(f)
    # Viewer data: 14 floats per splat, plus SH bands 1-3 as 8-bit texels.
    L = (
        Rotation.from_quat(quats.numpy()[:, [1, 2, 3, 0]]).as_matrix()
        * np.exp(p["scales"].numpy())[:, None]
    )
    S = L @ L.transpose(0, 2, 1)
    data = np.column_stack(
        [
            p["means"],
            S[:, 0],
            S[:, 1, 1:],
            S[:, 2, 2],
            0.5 + C0 * dc.numpy(),
            p["opacities"].sigmoid(),
            np.arange(n),
        ]
    ).astype("<f4")
    values = rest.reshape(n, 45).numpy()
    sh_range = max(float(np.percentile(np.abs(values), 99.9)), 1e-6)
    sh = np.full((-(-n // 341) * 341, 48), 128, "u1")
    sh[:n, :45] = np.clip(np.round(values / sh_range * 127) + 128, 1, 255)
    cams = json.loads((folder / "cameras.json").read_text())
    mesh = np.load(folder / "mesh.npz") if kind == "all" else dict(vertices=np.empty((0,3), "<f4"), faces=np.empty((0,3), "<u4"), colors=np.empty((0,3), "u1"))

    def enc(x):
        return base64.b64encode(x.tobytes()).decode()

    scale = json.loads((root / "depth.json").read_text())["median_z"]
    w, h, f = [cams[0][k] for k in ("width", "height", "f")]
    html = Path(__file__).with_name("viewer.html").read_text()
    tokens = dict(
        FOCAL=float(f),
        HALFW=w / 2,
        HALFH=h / 2,
        WIDTH=w,
        HEIGHT=h,
        ASPECT_PCT=100 * w / h,
        SCENE_SCALE=scale,
        NEAR=scale * 0.01,
        CLIPX=w / f,
        CLIPY=h / f,
    )
    tokens["SHRANGE"] = f"{sh_range:.8f}"
    html = re.sub(
        r"(?<![A-Z_.])(" + "|".join(tokens) + r")(?![A-Z_(])",
        lambda m: str(tokens[m.group()]),
        html,
    )
    html = html.replace(
        "POSES_HERE",
        json.dumps([[c["name"][:4], c["T_camera_world_3x4"]] for c in cams]),
    )
    blocks = {
        "DATA_HERE": data,
        "SH_HERE": sh,
        **{"MESH_" + k: mesh[k] for k in ("vertices", "faces", "colors")},
    }
    html = re.sub("|".join(blocks), lambda m: enc(blocks[m.group()]), html)
    (root / "viewer.html").write_text(html)
    p = {k: v.cuda() for k, v in p.items()}
    intr = gpu([[[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]])
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h}",
            "-r",
            "24",
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "17",
            "-movflags",
            "+faststart",
            str(root / "tour.mp4"),
        ],
        stdin=subprocess.PIPE,
    )
    try:
        for i in np.linspace(0.1, 0.9, 5):
            T = np.vstack(
                [cams[int(i * len(cams))]["T_camera_world_3x4"], [0, 0, 0, 1]]
            )
            start = T[0, 3]
            for t in np.linspace(0, 2 * np.pi, 72, endpoint=False):
                T[0, 3] = start + 0.04 * scale * np.sin(t)
                rgb = rasterization(
                    p["means"],
                    p["quats"],
                    p["scales"].exp(),
                    p["opacities"].sigmoid(),
                    torch.cat([p["sh0"], p["shN"]], 1),
                    gpu(T[None]),
                    intr,
                    w,
                    h,
                    sh_degree=3,
                    packed=False,
                )[0][0]
                pixels = (rgb.clamp(0, 1) * 255).byte().cpu().numpy()
                if i == 0.5 and t == 0:
                    Image.fromarray(pixels).save(root / "preview.jpg", quality=94)
                proc.stdin.write(pixels.tobytes())
    finally:
        proc.stdin.close()
        code = proc.wait()
    if code:
        raise RuntimeError("FFmpeg encoding failed")
    return dict(files=["viewer.html", "scene.ply", "preview.jpg", "tour.mp4"] + (["scene.glb"] if kind == "all" else []), texture=texture)
