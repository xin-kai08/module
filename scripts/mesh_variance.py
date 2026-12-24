"""CPU diagnostic of the fixed reference-contrast gate, not depth accuracy."""

import json
from pathlib import Path
import cv2, numpy as np, torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]


def main():
    cfg = json.loads((ROOT / "outputs/mesh/registration.json").read_text())
    src = Path(cfg["baseline"])
    image = cv2.imread(str(src / "rgb" / cfg["roi_reference"]))[:, :, ::-1]
    image = cv2.resize(image, (320, 240), interpolation=cv2.INTER_AREA).copy()
    rgb = torch.from_numpy(image).float() / 255
    gray = rgb.mean(-1)
    H, W = gray.shape
    results = {}
    torch.set_num_threads(4)
    for r in [4, 8]:
        offsets = [(dx, dy) for dy in range(-r, r + 1, 2) for dx in range(-r, r + 1, 2)]
        p = F.pad(rgb.permute(2, 0, 1)[None], (r, r, r, r), mode="replicate")[0]
        patches = torch.stack(
            [p[:, r + dy : r + dy + H, r + dx : r + dx + W] for dx, dy in offsets], 0
        ).permute(2, 3, 0, 1)
        w = torch.exp(-(patches - rgb[:, :, None]).abs().mean(-1) / 0.07)
        w = w / w.sum(-1, keepdim=True)
        ref = patches.mean(-1)
        mean = (w * ref).sum(-1, keepdim=True)
        variance = (w * (ref - mean) ** 2).sum(-1).numpy()
        rows = {}
        for label, box in cfg["rois"].items():
            x0, y0, x1, y1 = box
            a = variance[int(y0 * H) : int(y1 * H), int(x0 * W) : int(x1 * W)]
            rows[label] = dict(
                reference_variance_below_gate_fraction=float((a < 2e-6).mean()),
                variance_median=float(np.median(a)),
            )
        results[str(r)] = rows
        np.save(
            ROOT / "outputs/mesh/diagnosis" / f"reference-variance-radius{r}.npy",
            variance,
        )
    report = dict(
        reference=cfg["roi_reference"],
        threshold=2e-6,
        results=results,
        limitation="CPU reference-side diagnostic; target variance and depth correspondence also affect cost; not proof of depth correctness",
    )
    (ROOT / "outputs/mesh/diagnosis/reference-variance.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
