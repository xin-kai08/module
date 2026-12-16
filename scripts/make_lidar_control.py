"""Control input for an MVS export: the ARKit LiDAR depth of the same frames, with the same poses.

For each frame of <mvs-run>/export/frames.json, the LiDAR frame (lowres_depth, ~60 Hz) closest in
time (within --time-tolerance) is resampled by nearest neighbour into that frame's image geometry
through the two sets of intrinsics (both come from the same wide camera, so no pose is involved).
Pixels below the config's confidence are dropped; run_tsdf.py applies the depth range itself.

The result is a frames.json that run_tsdf.py --frames-manifest reads like an MVS export: same
frames, same poses, same depth unit and PNG scale, only the depth differs. Fusing it separates
the effect of the poses from the effect of the MVS depth.

Depth in SfM units needs --alignment: its metres-per-unit scale converts the LiDAR metres.
Evaluation only: this reads LiDAR, so it is never part of an RGB-only reconstruction.
"""
import argparse
import json
import os
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from tsdf_common import (ROOT, cli_path, find_dir, load_alignment, nearest, require_file, show_path,
                         timestamp_of)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mvs-run', type=cli_path, required=True, help='outputs/<run> of run_mvs.py')
    parser.add_argument('--output', type=cli_path, required=True,
                        help='new directory for depth/ and frames.json (refuses to overwrite)')
    parser.add_argument('--alignment', type=cli_path, default=None,
                        help='alignment.json from align_to_arkit.py; required for depth in SfM units')
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml',
                        help='TSDF config: LiDAR location and confidence threshold')
    parser.add_argument('--time-tolerance', type=float, default=0.005,
                        help='max seconds between a frame and its LiDAR frame')
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Refusing to overwrite {show_path(args.output)}')

    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    manifest_path = args.mvs_run / 'export/frames.json'
    manifest = json.loads(require_file(manifest_path).read_text(encoding='utf-8'))
    depth_scale = float(manifest.get('depth_scale', 1000.0))
    if manifest.get('depth_unit', 'metre') == 'metre':
        if args.alignment:
            parser.error('--alignment is only for depth in SfM units; this depth is in metres')
        metres_per_unit = 1.0
    elif args.alignment:
        metres_per_unit, _ = load_alignment(args.alignment)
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

    # Check every frame first, so a failure leaves no half-written directory.
    pairs = []
    for frame in manifest['frames']:
        hit = nearest(depth_ts, frame['timestamp'], args.time_tolerance)
        if hit is None:
            raise FileNotFoundError(f"No LiDAR frame within {args.time_tolerance} s of {frame['name']}")
        lidar_path = depth_paths[hit[1]]
        intr_hit = nearest(intr_ts, timestamp_of(lidar_path), 0.0015)
        if intr_hit is None:
            raise FileNotFoundError(f'No lowres intrinsics for {lidar_path.name}')
        pairs.append((frame, hit[0], lidar_path, intr_paths[intr_hit[1]]))

    out_depth = args.output / 'depth'
    out_depth.mkdir(parents=True)
    export_dir = args.mvs_run / 'export'
    frames, dropped = [], 0
    for frame, gap, lidar_path, intr_path in pairs:
        _, _, fx_l, fy_l, cx_l, cy_l = np.loadtxt(intr_path)
        lidar = np.asarray(Image.open(lidar_path), dtype=np.float64) / 1000.0
        conf = np.asarray(Image.open(require_file(conf_dir / lidar_path.name)))
        lidar[conf < min_conf] = 0.0
        intr = frame['intrinsics']
        v, u = np.mgrid[0:intr['height'], 0:intr['width']]
        u_l = np.rint((u - intr['cx']) / intr['fx'] * fx_l + cx_l).astype(int)
        v_l = np.rint((v - intr['cy']) / intr['fy'] * fy_l + cy_l).astype(int)
        inside = (u_l >= 0) & (u_l < lidar.shape[1]) & (v_l >= 0) & (v_l < lidar.shape[0])
        depth_m = np.zeros(u.shape)
        depth_m[inside] = lidar[v_l[inside], u_l[inside]]
        raw = np.rint(depth_m / metres_per_unit * depth_scale)
        dropped += int((raw > 65535).sum())
        raw[raw > 65535] = 0
        name = Path(frame['depth']).name
        Image.fromarray(raw.astype(np.uint16)).save(out_depth / name)
        rgb = require_file(export_dir / frame['rgb'])
        frames.append({**frame, 'rgb': show_rel(rgb, args.output), 'depth': f'depth/{name}',
                       'lidar_frame': lidar_path.name, 'lidar_time_gap_s': round(gap, 6),
                       'valid_depth_fraction': round(float((raw > 0).mean()), 4)})

    result = {k: v for k, v in manifest.items() if k != 'frames'}
    result.update({
        'depth_source': f'control: ARKit LiDAR lowres_depth (confidence >= {min_conf}) resampled into '
                        'the frames of the MVS export; evaluation only',
        'control_of': show_path(manifest_path),
        'lidar_metres_per_unit': metres_per_unit,
        'alignment_used': show_path(args.alignment) if args.alignment else None,
        'frames': frames})
    (args.output / 'frames.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    print(json.dumps({'output': show_path(args.output), 'frames': len(frames),
                      'max_lidar_time_gap_s': round(max(f['lidar_time_gap_s'] for f in frames), 6),
                      'pixels_dropped_out_of_range': dropped,
                      'valid_depth_fraction_mean': round(float(np.mean(
                          [f['valid_depth_fraction'] for f in frames])), 4)}, indent=2))


def show_rel(path, base):
    """POSIX path of path relative to base (base may be a sibling folder)."""
    return os.path.relpath(path.resolve(), base.resolve()).replace(os.sep, '/')


if __name__ == '__main__':
    main()
