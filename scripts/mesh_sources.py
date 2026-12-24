"""Fixed source-count covisibility strategy using only the existing RGB SfM."""

import json
from pathlib import Path
import numpy as np
from scipy.sparse import csr_matrix


def covisibility_scores(folder, cams, median_z):
    import pycolmap as pc

    rec = pc.Reconstruction(str(Path(folder) / "registered"))
    imap = {im.name: im for im in rec.images.values() if im.has_pose}
    pids = {pid: i for i, pid in enumerate(rec.points3D)}
    rows = []
    cols = []
    centers = []
    R = []
    for i, c in enumerate(cams):
        im = imap[c["name"]]
        ids = {pids[p.point3D_id] for p in im.points2D if p.has_point3D()}
        rows.extend([i] * len(ids))
        cols.extend(ids)
        t = np.asarray(c["T_camera_world_3x4"])
        R.append(t[:, :3])
        centers.append(-t[:, :3].T @ t[:, 3])
    tracks = csr_matrix(
        (np.ones(len(rows), np.float32), (rows, cols)), shape=(len(cams), len(pids))
    )
    counts = np.asarray(tracks.sum(1)).ravel()
    shared = (tracks @ tracks.T).toarray()
    fraction = shared / np.maximum(1, counts[:, None])
    C = np.asarray(centers)
    R = np.asarray(R)
    dm = np.linalg.norm(C[:, None] - C[None], axis=-1)
    angle = np.clip(R[:, 2] @ R[:, 2].T, -1, 1)
    along = np.einsum("ijc,ic->ij", C[None] - C[:, None], R[:, 2])
    geometry = (
        np.abs(dm / median_z - 0.08)
        + np.abs(along) / median_z * 0.6
        + 1.2 * (1 - angle)
        + 0.5 * (dm < 0.02 * median_z)
    )
    np.fill_diagonal(geometry, np.inf)
    score = geometry + 2.0 * (1 - fraction)
    np.fill_diagonal(score, np.inf)
    baseline = np.argsort(geometry, axis=1)[:, :5]
    chosen = np.argsort(score, axis=1)[:, :5]
    report = dict(
        source_count=5,
        covisibility_weight=2.0,
        consistency_rank_changed=False,
        reference_feature_count=counts.tolist(),
        baseline_mean_reference_track_fraction=float(
            np.take_along_axis(fraction, baseline, axis=1).mean()
        ),
        candidate_mean_reference_track_fraction=float(
            np.take_along_axis(fraction, chosen, axis=1).mean()
        ),
        changed_source_rows=int(np.any(baseline != chosen, axis=1).sum()),
        names=[c["name"] for c in cams],
    )
    return score.astype(np.float32), report
