"""Sequential and retrieval pairs, verified by COLMAP. No external camera information."""

import os
import sqlite3
import subprocess
import sys
import numpy as np
import pycolmap as pc
import torch


def verify(db_path, pairs, attempts=4):
    """COLMAP 3.11.1 occasionally aborts here (unordered_map::at in its threaded matcher cache).

    An abort would kill the whole job, so run it in a child process and retry. Finished pairs
    stay in the database. The last attempt uses one CPU core, which leaves a single verifier.
    """
    code = "import sys, pycolmap; pycolmap.verify_matches(sys.argv[1], sys.argv[2])"
    for n in range(attempts):
        last = n == attempts - 1
        pin = (
            (lambda: os.sched_setaffinity(0, {min(os.sched_getaffinity(0))}))
            if last
            else None
        )
        done = subprocess.run(
            [sys.executable, "-c", code, str(db_path), str(pairs)], preexec_fn=pin
        )
        if done.returncode == 0:
            return
        print(
            "match verification exited with",
            done.returncode,
            "attempt",
            n + 1,
            flush=True,
        )
    raise ValueError("Photo matching failed unexpectedly. Please try again.")


def pair_images(out, db_path, *, window=6, retrieval=8, bridges=5):
    db = sqlite3.connect(db_path)
    names = dict(db.execute("select image_id,name from images order by name"))
    desc = {
        i: torch.tensor(
            np.frombuffer(b, "u1").reshape(-1, 128)[:3000],
            device="cuda",
            dtype=torch.float16,
        )
        / 512
        for i, b in db.execute("select image_id,data from descriptors where rows>=30")
    }
    ids = [i for i in names if i in desc]
    if len(ids) < 10:
        raise ValueError("Too few photos with visible texture")
    L = 256
    a = torch.stack(
        [
            torch.nn.functional.pad(desc[i][:L], (0, 0, 0, max(0, L - len(desc[i]))))
            for i in ids
        ]
    )
    scores = []
    for batch in a.split(3):
        mat = (batch.flatten(0, 1) @ a.flatten(0, 1).T).reshape(
            len(batch), L, len(ids), L
        )
        scores.append((mat.amax(-1) > 0.87).sum(1))
    s = torch.cat(scores).cpu().numpy()
    # On resume, only schedule new pairs. Try links outside well-connected components.
    existing = {key for (key,) in db.execute("SELECT pair_id FROM matches")}
    import networkx as nx

    graph = nx.Graph()
    graph.add_nodes_from(ids)
    graph.add_edges_from(
        divmod(key, 2147483647)
        for (key,) in db.execute(
            "SELECT pair_id FROM two_view_geometries WHERE rows>=40"
        )
    )
    component = {k: n for n, g in enumerate(nx.connected_components(graph)) for k in g}
    pairs = set()
    for i, row in enumerate(s + s.T):
        js = (
            list(range(i + 1, min(i + window + 1, len(ids))))
            + [j for j in np.argsort(-row) if abs(i - j) > 10][:retrieval]
        )
        if existing:
            js.extend(
                [j for j in np.argsort(-row) if component[ids[i]] != component[ids[j]]][
                    :bridges
                ]
            )
        for j in js:
            pairs.add(tuple(sorted((ids[i], ids[j]))))
    with (out / "pairs.txt").open("w") as f:
        for i, j in sorted(pairs):
            if i * 2147483647 + j in existing:
                continue
            sim = desc[i] @ desc[j].T
            vals, js = sim.topk(2, 1)
            ii = torch.arange(len(sim), device="cuda")
            keep = (sim.argmax(0)[js[:, 0]] == ii) & (
                (1 - vals[:, 0]) < 0.64 * (1 - vals[:, 1])
            )
            ij = torch.stack([ii, js[:, 0]], 1)[keep].int().cpu().numpy()
            if len(ij) < 20:
                continue
            db.execute(
                "insert into matches(pair_id,rows,cols,data) values(?,?,2,?)",
                (i * 2147483647 + j, len(ij), ij.tobytes()),
            )
            print(names[i], names[j], file=f)
    db.commit()
    db.close()
    if not (out / "pairs.txt").stat().st_size:
        if existing:
            return
        raise ValueError("No matching views. Increase overlap.")
    verify(db_path, out / "pairs.txt")


def reconstruct(out, progress, *, matching=None):
    db = out / "sfm.db"
    imgs = str(out / "images")
    if not (out / "features.done").exists():
        pc.extract_features(
            str(db),
            imgs,
            camera_mode=pc.CameraMode.SINGLE,
            camera_model="SIMPLE_RADIAL",
            sift_options=pc.SiftExtractionOptions(
                max_image_size=800, max_num_features=1800, num_threads=4
            ),
            device=pc.Device.cpu,
        )
    (out / "features.done").touch()
    progress("matching", 19)
    pair_images(out, db, **(matching or {}))
    pair_images(out, db, **(matching or {}))
    torch.cuda.empty_cache()
    progress("mapping", 30)
    (out / "sparse").mkdir(exist_ok=True)
    opts = pc.IncrementalPipelineOptions(
        num_threads=4,
        ba_local_max_num_iterations=10,
        ba_local_max_refinements=1,
        ba_global_max_num_iterations=18,
        ba_global_max_refinements=1,
        ba_global_images_ratio=1.4,
        ba_global_points_ratio=1.4,
        ba_global_function_tolerance=1e-5,
        min_model_size=10,
        max_num_models=3,
    )
    models = pc.incremental_mapping(str(db), imgs, str(out / "sparse"), options=opts)
    if not models or max(m.num_reg_images() for m in models.values()) < 10:
        # Narrow-baseline streams can fail the default 16 degree seed requirement.
        opts.mapper.init_min_tri_angle = 4
        opts.mapper.init_min_num_inliers = 60
        opts.mapper.init_max_reg_trials = 5
        opts.ba_refine_extra_params = False
        (out / "retry").mkdir(exist_ok=True)
        models = pc.incremental_mapping(str(db), imgs, str(out / "retry"), options=opts)
    if not models:
        raise ValueError(
            "Camera registration failed. Capture more overlap and lateral movement."
        )
    key = max(models, key=lambda i: models[i].num_reg_images())
    rec = models[key]
    if rec.num_reg_images() < 10 or rec.num_points3D() < 100:
        raise ValueError("Insufficient registered views or triangulated points")
    (out / "registered").mkdir(exist_ok=True)
    rec.write_binary(str(out / "registered"))
    return rec, dict(
        model="registered",
        components=[m.num_reg_images() for m in models.values()],
        registered=rec.num_reg_images(),
        points=rec.num_points3D(),
        reprojection_px=rec.compute_mean_reprojection_error(),
    )
