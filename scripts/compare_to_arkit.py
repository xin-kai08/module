"""Compare a TSDF mesh with the ARKit mesh shipped with the scene, without any alignment.

This is a consistency check, not an accuracy evaluation: the ARKit mesh comes from
the same LiDAR stream, and the laser scan (the real ground truth) is not used here.
Because no ICP is applied, a small distance also confirms that our poses put the
mesh in the same world frame as the ARKit mesh (i.e. the pose convention is right).

Distances are point-to-surface: points sampled uniformly on one mesh, measured to
the nearest triangle of the other mesh (Open3D RaycastingScene). Point-to-point
distances between two samplings would add sampling noise even for identical surfaces.

A mesh in an RGB-only SfM world is first mapped into the ARKitScenes world with
--alignment (align_to_arkit.py). That similarity comes from the official camera
path, so the comparison then also includes the error of fitting the camera path.
"""
import argparse
import json

import numpy as np
import open3d as o3d
import yaml

from tsdf_common import ROOT, cli_path, load_alignment, read_mesh, require_file, show_path

THRESHOLDS_M = (0.02, 0.05, 0.10)


def point_to_mesh(points_from, mesh_to):
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh_to))
    query = o3d.core.Tensor(np.asarray(points_from.points), dtype=o3d.core.Dtype.Float32)
    return scene.compute_distance(query).numpy().astype(np.float64)


def stats(dist):
    out = {'mean_m': round(float(dist.mean()), 4), 'median_m': round(float(np.median(dist)), 4),
           'p90_m': round(float(np.percentile(dist, 90)), 4)}
    for th in THRESHOLDS_M:
        out[f'within_{int(th * 100)}cm'] = round(float((dist <= th).mean()), 4)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml')
    parser.add_argument('--run', type=cli_path, required=True, help='outputs/<run-name>')
    parser.add_argument('--points', type=int, default=200000)
    parser.add_argument('--alignment', type=cli_path, default=None,
                        help='alignment.json from align_to_arkit.py, for a mesh in an SfM world')
    parser.add_argument('--output-name', default='compare_arkit.json')
    args = parser.parse_args()
    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    scene = str(cfg['scene_id'])
    target = args.run / args.output_name
    if target.exists():
        raise FileExistsError(f'Refusing to overwrite {show_path(target)}')
    if hasattr(o3d.utility, 'random'):
        o3d.utility.random.seed(0)

    ours = read_mesh(args.run / 'mesh.ply')
    alignment = 'none (raw world coordinates)'
    if args.alignment:
        _, sim3 = load_alignment(args.alignment)
        ours.transform(sim3)
        alignment = f'similarity from {show_path(args.alignment)} (fitted to the official camera path)'
    arkit = read_mesh(ROOT / 'data/raw' / scene / f'{scene}_3dod_mesh.ply')
    d_ours_to_arkit = point_to_mesh(ours.sample_points_uniformly(args.points), arkit)
    d_arkit_to_ours = point_to_mesh(arkit.sample_points_uniformly(args.points), ours)

    fscore = {}
    for th in THRESHOLDS_M:
        precision = float((d_ours_to_arkit <= th).mean())
        recall = float((d_arkit_to_ours <= th).mean())
        f = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        fscore[f'{int(th * 100)}cm'] = {'precision': round(precision, 4),
                                        'recall': round(recall, 4), 'f_score': round(f, 4)}
    a_box = arkit.get_axis_aligned_bounding_box()
    result = {
        'run': show_path(args.run), 'reference': f'{scene}_3dod_mesh.ply (ARKit, not laser)',
        'alignment': alignment, 'distance': 'sampled point to nearest triangle',
        'sample_points_each': args.points,
        'ours_to_arkit': stats(d_ours_to_arkit), 'arkit_to_ours': stats(d_arkit_to_ours),
        'chamfer_mean_m': round(float((d_ours_to_arkit.mean() + d_arkit_to_ours.mean()) / 2), 4),
        'f_score': fscore,
        'arkit_mesh': {'vertices': len(arkit.vertices), 'triangles': len(arkit.triangles),
                       'bbox_min': np.round(a_box.min_bound, 4).tolist(),
                       'bbox_max': np.round(a_box.max_bound, 4).tolist()},
    }
    target.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
