"""Compare exported MVS depth maps with the ARKit LiDAR depth of the same instants.

For each frame in <mvs-run>/export/frames.json, the LiDAR depth frame
(lowres_depth, ~60 Hz) closest in time is used, keeping only the pixels that
run_tsdf.py would keep (confidence and depth range from the TSDF config).
Both images come from the same wide camera, so a LiDAR pixel is mapped into the
MVS image with the two sets of intrinsics alone; no pose is involved.

Depth in an SfM model's own unit (frames.json depth_unit 'sfm_unit') is converted
to metres with the scale of --alignment (align_to_arkit.py). That scale comes from
the official camera path, so it is an evaluation aid, not part of the reconstruction.

Writes <mvs-run>/compare_lidar.json (refuses to overwrite).
"""
import argparse
import json

import numpy as np
import yaml
from PIL import Image

from tsdf_common import (ROOT, cli_path, find_dir, load_alignment, nearest, require_file, show_path,
                         timestamp_of)


def summarize(errors):
    abs_err = np.abs(errors)
    return {'pixels': int(errors.size),
            'abs_error_mean_m': round(float(abs_err.mean()), 4),
            'abs_error_median_m': round(float(np.median(abs_err)), 4),
            'abs_error_p90_m': round(float(np.percentile(abs_err, 90)), 4),
            'signed_error_median_m': round(float(np.median(errors)), 4),
            'within_2cm': round(float((abs_err <= 0.02).mean()), 4),
            'within_5cm': round(float((abs_err <= 0.05).mean()), 4),
            'within_10cm': round(float((abs_err <= 0.10).mean()), 4)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mvs-run', type=cli_path, required=True, help='outputs/<run> of run_mvs.py')
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml',
                        help='TSDF config: LiDAR location, confidence and depth range')
    parser.add_argument('--time-tolerance', type=float, default=0.005,
                        help='max seconds between an MVS image and its LiDAR frame')
    parser.add_argument('--alignment', type=cli_path, default=None,
                        help='alignment.json from align_to_arkit.py; required when the depth is '
                             'in SfM units, its scale converts them to metres')
    parser.add_argument('--output-name', default='compare_lidar.json')
    args = parser.parse_args()
    out_path = args.mvs_run / args.output_name
    if out_path.exists():
        raise FileExistsError(f'Refusing to overwrite {show_path(out_path)}')

    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    manifest_path = args.mvs_run / 'export/frames.json'
    manifest = json.loads(require_file(manifest_path).read_text(encoding='utf-8'))
    depth_scale = float(manifest.get('depth_scale', 1000.0))
    if manifest.get('depth_unit', 'metre') == 'metre':
        if args.alignment:
            parser.error('--alignment is only for depth in SfM units; this depth is in metres')
        metres_per_unit, scale_source = 1.0, 'metric depth'
    elif args.alignment:
        metres_per_unit, _ = load_alignment(args.alignment)
        scale_source = f'{show_path(args.alignment)} (evaluation only)'
    else:
        parser.error('This depth is in SfM units: pass --alignment outputs/<run>/alignment.json')
    extracted = ROOT / 'data/raw' / str(cfg['scene_id']) / 'extracted'
    depth_dir = find_dir(extracted, 'lowres_depth')
    conf_dir = find_dir(extracted, 'confidence')
    intr_dir = find_dir(extracted, 'lowres_wide_intrinsics')
    depth_paths = sorted(depth_dir.glob('*.png'), key=timestamp_of)
    depth_ts = np.array([timestamp_of(p) for p in depth_paths])
    intr_paths = sorted(intr_dir.glob('*.pincam'), key=timestamp_of)
    intr_ts = np.array([timestamp_of(p) for p in intr_paths])
    min_conf = int(cfg['min_confidence'])
    depth_min, depth_max = float(cfg['depth_min_m']), float(cfg['depth_max_m'])

    errors, rel_errors, ratios, per_frame = [], [], [], []
    lidar_valid_total = covered_total = 0
    skipped = {'no_lidar_frame': 0}
    max_gap = 0.0
    for frame in manifest['frames']:
        hit = nearest(depth_ts, frame['timestamp'], args.time_tolerance)
        if hit is None:
            skipped['no_lidar_frame'] += 1
            continue
        gap, idx = hit
        max_gap = max(max_gap, gap)
        lidar_path = depth_paths[idx]
        intr_hit = nearest(intr_ts, timestamp_of(lidar_path), 0.0015)
        if intr_hit is None:
            raise FileNotFoundError(f'No lowres intrinsics for {lidar_path.name}')
        _, _, fx_l, fy_l, cx_l, cy_l = np.loadtxt(intr_paths[intr_hit[1]])
        lidar = np.asarray(Image.open(lidar_path), dtype=np.float64) / 1000.0
        conf = np.asarray(Image.open(require_file(conf_dir / lidar_path.name)))
        mvs = np.asarray(Image.open(require_file(args.mvs_run / 'export' / frame['depth'])),
                         dtype=np.float64) / depth_scale * metres_per_unit
        intr = frame['intrinsics']
        v, u = np.nonzero((conf >= min_conf) & (lidar >= depth_min) & (lidar <= depth_max))
        u_m = np.rint((u - cx_l) / fx_l * intr['fx'] + intr['cx']).astype(int)
        v_m = np.rint((v - cy_l) / fy_l * intr['fy'] + intr['cy']).astype(int)
        inside = (u_m >= 0) & (u_m < mvs.shape[1]) & (v_m >= 0) & (v_m < mvs.shape[0])
        ref = lidar[v[inside], u[inside]]
        est = mvs[v_m[inside], u_m[inside]]
        has_mvs = est > 0
        lidar_valid_total += ref.size
        covered_total += int(has_mvs.sum())
        err = est[has_mvs] - ref[has_mvs]
        errors.append(err)
        rel_errors.append(np.abs(err) / ref[has_mvs])
        ratios.append(ref[has_mvs] / est[has_mvs])
        if err.size:
            per_frame.append({'name': frame['name'], 'coverage': round(float(has_mvs.mean()), 4),
                              'abs_error_median_m': round(float(np.median(np.abs(err))), 4)})
    if not per_frame:
        raise RuntimeError(f'No frame had both MVS and LiDAR depth: {skipped}')
    errors = np.concatenate(errors)
    rel_errors = np.concatenate(rel_errors)
    frame_medians = np.array([f['abs_error_median_m'] for f in per_frame])
    result = {
        'mvs_run': show_path(args.mvs_run), 'depth_source': manifest.get('depth_source'),
        'reference': 'ARKit LiDAR lowres_depth, confidence >= {}, {}-{} m'.format(
            min_conf, depth_min, depth_max),
        'mvs_metres_per_unit': metres_per_unit, 'mvs_scale_source': scale_source,
        'median_ratio_lidar_to_mvs': round(float(np.median(np.concatenate(ratios))), 4),
        'frames_compared': len(per_frame), 'skipped': skipped,
        'max_time_gap_s': round(max_gap, 6),
        'coverage': round(covered_total / max(lidar_valid_total, 1), 4),
        'all_pixels': summarize(errors),
        'abs_rel_error_median': round(float(np.median(rel_errors)), 4),
        'per_frame_abs_error_median_m': {
            'median': round(float(np.median(frame_medians)), 4),
            'p90': round(float(np.percentile(frame_medians, 90)), 4),
            'worst': sorted(per_frame, key=lambda f: -f['abs_error_median_m'])[:5]},
    }
    out_path.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'per_frame_abs_error_median_m'}, indent=2))


if __name__ == '__main__':
    main()
