"""Compare shared camera poses after fitting a similarity; no model changes."""
import argparse
import json
from pathlib import Path

import numpy as np
import pycolmap


def fit_similarity(source, target):
    source_mean, target_mean = source.mean(axis=0), target.mean(axis=0)
    x, y = source-source_mean, target-target_mean
    variance = np.mean(np.sum(x*x, axis=1))
    if variance <= 1e-15:
        raise ValueError('Camera centers have insufficient spatial spread')
    u, d, vt = np.linalg.svd(y.T@x/len(x))
    signs = np.ones(3)
    signs[-1] = np.sign(np.linalg.det(u@vt))
    rotation = u@np.diag(signs)@vt
    scale = float(np.sum(d*signs)/variance)
    translation = target_mean-scale*rotation@source_mean
    return scale, rotation, translation


def compare(source_path, target_path):
    source, target = pycolmap.Reconstruction(str(source_path)), pycolmap.Reconstruction(str(target_path))
    a = {im.name: im for im in source.images.values() if im.has_pose}
    b = {im.name: im for im in target.images.values() if im.has_pose}
    names = sorted(a.keys() & b.keys())
    if len(names) < 3:
        return {'source': str(source_path), 'target': str(target_path), 'shared_cameras': len(names),
                'status': 'insufficient_shared_cameras'}
    x = np.array([a[name].projection_center() for name in names])
    y = np.array([b[name].projection_center() for name in names])
    scale, rotation, translation = fit_similarity(x, y)
    residual = np.linalg.norm((scale*(rotation@x.T)).T+translation-y, axis=1)
    spread = np.sqrt(np.mean(np.sum((y-y.mean(axis=0))**2, axis=1)))
    angles = []
    for name in names:
        ra, rb = a[name].cam_from_world.rotation.matrix(), b[name].cam_from_world.rotation.matrix()
        relative = rb@rotation@ra.T
        angles.append(float(np.degrees(np.arccos(np.clip((np.trace(relative)-1)/2, -1, 1)))))
    return {
        'source': str(source_path), 'target': str(target_path), 'shared_cameras': len(names),
        'shared_image_names': names, 'status': 'computed',
        'center_rmse_normalized_by_target_rms_spread': float(np.sqrt(np.mean(residual**2))/spread) if spread > 1e-15 else None,
        'rotation_difference_degrees_median': float(np.median(angles)),
        'rotation_difference_degrees_p95': float(np.percentile(angles, 95)),
        'fitted_scale_source_to_target': scale,
        'source_camera_parameters': {str(k): v.params.tolist() for k, v in source.cameras.items()},
        'target_camera_parameters': {str(k): v.params.tolist() for k, v in target.cameras.items()},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline', type=Path, default=Path('outputs/sfm_dense_003'))
    parser.add_argument('--candidate', type=Path, default=Path('outputs/sfm_bridge_004'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    pairs = [(args.baseline/'sparse/0', args.candidate/'sparse/0'),
             (args.baseline/'sparse/1', args.candidate/'sparse/1'),
             (args.candidate/'sparse/0', args.candidate/'sparse/1')]
    result = {'comparisons': [compare(a, b) for a, b in pairs],
              'limits': 'Unweighted least-squares similarity on shared camera centers, then rotation comparison. Internal consistency only; no ground truth or metric accuracy. No reconstruction merging performed.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
