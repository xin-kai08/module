"""Reproduce the frozen MVS-002 synthetic probe and/or real input preparation."""

import argparse, json
from pathlib import Path
import numpy as np
from PIL import Image
from mvs_colmap_adapter import prepare, write_model

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, default=ROOT / "outputs/previous-mesh/R0")
    p.add_argument("--output", type=Path, default=ROOT / "outputs/mvs-comparison")
    p.add_argument("--case", choices=["smoke", "full"], required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    cfg = dict(
        max_image_size=320,
        gpu_index="0",
        depth_min=0.7477864100024304,
        depth_max=8.518755882726655,
        window_radius=5,
        window_step=1,
        num_samples=10,
        num_iterations=3,
        geom_consistency=True,
        filter=True,
        filter_min_ncc=0.1,
        filter_min_triangulation_angle=3.0,
        filter_min_num_consistent=2,
        filter_geom_consistency_max_cost=1.0,
        num_threads=4,
        cache_size=8.0,
    )
    target = a.output / ("SMOKE" if a.case == "smoke" else "COLMAP")
    options = a.output / ("smoke-options.json" if a.case == "smoke" else "options.json")
    if target.exists() or options.exists():
        raise FileExistsError("Refusing to overwrite prepared inputs")
    if a.case == "full":
        print(prepare(a.source, target))
    else:
        target.mkdir()
        (target / "images").mkdir()
        (target / "stereo").mkdir()
        for name in ["depth_maps", "normal_maps", "consistency_graphs"]:
            (target / "stereo" / name).mkdir()
        names = [f"plane{i}.png" for i in range(6)]
        T = np.tile(np.eye(4)[:3], (6, 1, 1))
        T[:, 0, 3] = -np.arange(6) * 0.1
        write_model(target / "sparse", names, T, 60.0, 80, 64)
        im = np.random.default_rng(17).integers(0, 256, (64, 110, 3), dtype=np.uint8)
        for i, n in enumerate(names):
            Image.fromarray(im[:, i * 3 : i * 3 + 80]).save(target / "images" / n)
        (target / "stereo/patch-match.cfg").write_text(
            "\n".join(
                v
                for i, n in enumerate(names)
                for v in [n, ", ".join(x for j, x in enumerate(names) if j != i)]
            )
            + "\n"
        )
        cfg.update(
            depth_min=1.5,
            depth_max=2.5,
            max_image_size=80,
            num_iterations=3,
            num_samples=15,
        )
    options.write_text(json.dumps(cfg, indent=2) + "\n")


if __name__ == "__main__":
    main()
