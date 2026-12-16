"""Similarity transform from an RGB-only SfM world to the ARKitScenes world (evaluation only).

An SfM model built from RGB alone has an arbitrary origin, orientation and scale.
To compare its depth maps and meshes with the LiDAR data, this script fits one
similarity (scale s, rotation R, translation t; Umeyama) that maps the SfM camera
centres onto the official camera centres at the same instants. The official
trajectory (10 Hz) is linearly interpolated to each image timestamp.

The official trajectory is used here for evaluation only; run_mvs.py never reads it
in sfm_model mode. For a scene without ground truth (e.g. phone photos), the scale
would come from a measured length instead.

Writes <mvs-run>/alignment.json (refuses to overwrite):
  scale_m_per_unit, rotation, translation, sim3_matrix (4x4, x_arkit = s R x_sfm + t),
  camera-centre residuals (overall and per time segment) and the rotation error of
  the aligned cameras at frames that lie within 5 ms of an official pose.
"""
import argparse
import json

import numpy as np
import yaml

from tsdf_common import ROOT, cli_path, load_traj, nearest, require_file, show_path, umeyama


def rotation_deg(a, b):
    cos = (np.trace(a.T @ b) - 1.0) / 2.0
    return float(np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mvs-run', type=cli_path, required=True, help='outputs/<run> of run_mvs.py')
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml',
                        help='config naming the scene (its lowres_wide.traj is the reference)')
    parser.add_argument('--segments', type=int, default=8, help='time segments for the residual table')
    args = parser.parse_args()
    out_path = args.mvs_run / 'alignment.json'
    if out_path.exists():
        raise FileExistsError(f'Refusing to overwrite {show_path(out_path)}')
    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    scene = str(cfg['scene_id'])
    manifest = json.loads(require_file(args.mvs_run / 'export/frames.json').read_text(encoding='utf-8'))
    traj_ts, traj_w2c = load_traj(ROOT / 'data/raw' / scene / 'lowres_wide.traj')
    gt_centers = np.array([-m[:3, :3].T @ m[:3, 3] for m in traj_w2c])

    frames = [f for f in manifest['frames'] if traj_ts[0] <= f['timestamp'] <= traj_ts[-1]]
    if len(frames) < 3:
        raise RuntimeError('Fewer than 3 frames fall inside the official trajectory time range')
    times = np.array([f['timestamp'] for f in frames])
    sfm_c2w = np.array([f['cam_to_world'] for f in frames], dtype=float)
    src = sfm_c2w[:, :3, 3]
    dst = np.stack([np.interp(times, traj_ts, gt_centers[:, k]) for k in range(3)], axis=1)
    scale, rot, trans = umeyama(src, dst)
    residual = np.linalg.norm(scale * src @ rot.T + trans - dst, axis=1)

    rot_errors = []
    for frame, c2w in zip(frames, sfm_c2w):
        hit = nearest(traj_ts, frame['timestamp'], 0.005)
        if hit is not None:
            gt_c2w = np.linalg.inv(traj_w2c[hit[1]])[:3, :3]
            rot_errors.append(rotation_deg(rot @ c2w[:3, :3], gt_c2w))
    order = np.argsort(times)
    segments = []
    for idx in np.array_split(order, args.segments):
        segments.append({'from_s': round(float(times[idx].min() - traj_ts[0]), 1),
                         'to_s': round(float(times[idx].max() - traj_ts[0]), 1),
                         'frames': int(idx.size),
                         'centre_residual_median_m': round(float(np.median(residual[idx])), 4)})
    sim3 = np.eye(4)
    sim3[:3, :3] = scale * rot
    sim3[:3, 3] = trans
    result = {
        'mvs_run': show_path(args.mvs_run),
        'purpose': 'evaluation only: maps the SfM world onto the ARKitScenes world (metres, Z up)',
        'reference': f'official {scene} lowres_wide.traj camera centres, linearly interpolated '
                     'to each image timestamp',
        'source_world': manifest.get('world_frame'),
        'frames_used': len(frames),
        'scale_m_per_unit': round(scale, 8),
        'rotation': np.round(rot, 8).tolist(), 'translation': np.round(trans, 8).tolist(),
        'sim3_matrix': np.round(sim3, 8).tolist(),
        'centre_residual_m': {'median': round(float(np.median(residual)), 4),
                              'mean': round(float(residual.mean()), 4),
                              'p90': round(float(np.percentile(residual, 90)), 4),
                              'max': round(float(residual.max()), 4)},
        'centre_residual_by_time': segments,
        'rotation_error_deg': ({'frames': len(rot_errors),
                                'median': round(float(np.median(rot_errors)), 3),
                                'p90': round(float(np.percentile(rot_errors, 90)), 3),
                                'max': round(float(np.max(rot_errors)), 3)}
                               if rot_errors else None),
    }
    out_path.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k not in ('rotation', 'translation')},
                     indent=2))


if __name__ == '__main__':
    main()
