"""TSDF fusion of ARKitScenes LiDAR depth: the RGB-D baseline of the project report.

Inputs (from download_rgbd.py): lowres_wide RGB, lowres_depth (uint16, mm),
confidence (0-2), per-frame .pincam intrinsics and lowres_wide.traj poses.
Depth arrives at ~60 Hz but poses at ~10 Hz, so frames are paired with poses
first (one depth frame per pose, the closest in time) and only then sub-sampled.
Outputs in outputs/<run-name>/:
  mesh.ply     colored triangle mesh from Open3D ScalableTSDFVolume
  frames.json  per-frame file paths, intrinsics and 4x4 poses actually used (reusable for 3DGS)
  report.json  status, config, versions, frame counts, mesh statistics, timing
"""
import argparse
import json
import platform
import time
from collections import Counter
from pathlib import Path

import numpy as np
import open3d as o3d
import yaml

from tsdf_common import ROOT, cli_path, require_file, show_path


def timestamp_of(path):
    return float(Path(path).stem.rsplit('_', 1)[-1])


def find_dir(base, name):
    hits = sorted(p for p in base.rglob(name) if p.is_dir())
    if len(hits) != 1:
        raise FileNotFoundError(f'Expected one {name}/ under {show_path(base)}, found {len(hits)}')
    return hits[0]


def nearest(sorted_ts, t, tol):
    """(gap, index) of the closest timestamp within tol seconds, else None."""
    i = int(np.searchsorted(sorted_ts, t))
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(sorted_ts):
            gap = abs(float(sorted_ts[j]) - t)
            if gap <= tol and (best is None or gap < best[0]):
                best = (gap, j)
    return best


def load_traj(path):
    """Each line: timestamp, axis-angle rotation (rad, 3), translation (m, 3).

    Returns timestamps and the 4x4 matrix [R|t] built directly from each line.
    The official ARKitScenes loader treats this matrix as world->camera and
    inverts it to move depth points into world coordinates.
    """
    rows = np.loadtxt(require_file(path), ndmin=2)
    order = np.argsort(rows[:, 0])
    rows = rows[order]
    mats = []
    for row in rows:
        mat = np.eye(4)
        mat[:3, :3] = o3d.geometry.get_rotation_matrix_from_axis_angle(row[1:4])
        mat[:3, 3] = row[4:7]
        mats.append(mat)
    return rows[:, 0], mats


def pair_frames(depth_paths, rgb_dir, traj_ts, intr_ts, tol):
    """Pair depth frames with poses and intrinsics; keep the closest depth frame per pose."""
    best = {}
    skipped = Counter()
    for depth_path in depth_paths:
        t = timestamp_of(depth_path)
        pose_hit = nearest(traj_ts, t, tol)
        if pose_hit is None:
            skipped['no_pose_within_tolerance'] += 1
            continue
        if not (rgb_dir / depth_path.name).exists():
            skipped['no_rgb'] += 1
            continue
        intr_hit = nearest(intr_ts, t, 0.0015)
        if intr_hit is None:
            skipped['no_intrinsics'] += 1
            continue
        gap, pose_idx = pose_hit
        previous = best.get(pose_idx)
        if previous is not None:
            skipped['same_pose_farther_frame'] += 1
            if previous[0] <= gap:
                continue
        best[pose_idx] = (gap, pose_idx, depth_path, intr_hit[1])
    pairs = sorted(best.values(), key=lambda item: timestamp_of(item[2]))
    return pairs, skipped


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml')
    parser.add_argument('--run-name', required=True)
    parser.add_argument('--pose-mode', choices=['official', 'inverted'], default='official',
                        help='official: traj matrix is world->camera (ARKitScenes loader); '
                             'inverted: traj matrix is camera->world (used only as a check)')
    parser.add_argument('--max-frames', type=int, default=0,
                        help='0 = all paired frames; otherwise uniform over paired frames')
    args = parser.parse_args()

    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    scene = str(cfg['scene_id'])
    out_dir = ROOT / 'outputs' / args.run_name
    if out_dir.exists():
        raise FileExistsError(f'Refusing to overwrite run: {show_path(out_dir)}')
    raw_dir = ROOT / 'data/raw' / scene
    extracted = raw_dir / 'extracted'
    depth_dir = find_dir(extracted, 'lowres_depth')
    rgb_dir = find_dir(extracted, 'lowres_wide')
    conf_dir = find_dir(extracted, 'confidence')
    intr_dir = find_dir(extracted, 'lowres_wide_intrinsics')
    traj_ts, traj_mats = load_traj(raw_dir / 'lowres_wide.traj')

    intr_paths = sorted(intr_dir.glob('*.pincam'), key=timestamp_of)
    intr_ts = np.array([timestamp_of(p) for p in intr_paths])
    depth_paths = sorted(depth_dir.glob('*.png'), key=timestamp_of)
    tol = float(cfg['pose_time_tolerance_s'])
    pairs, skipped = pair_frames(depth_paths, rgb_dir, traj_ts, intr_ts, tol)
    paired_available = len(pairs)
    selected = pairs[::int(cfg['frame_stride'])]
    if args.max_frames and len(selected) > args.max_frames:
        idx = np.linspace(0, len(selected) - 1, args.max_frames, dtype=int)
        selected = [selected[i] for i in idx]

    volume = o3d.pipelines.integration.ScalableTSDFVolume(
        voxel_length=float(cfg['voxel_length_m']), sdf_trunc=float(cfg['sdf_trunc_m']),
        color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8)
    min_conf = int(cfg['min_confidence'])
    depth_min_mm = float(cfg['depth_min_m']) * 1000.0
    depth_max = float(cfg['depth_max_m'])

    warnings = Counter()
    frames = []
    valid_fractions = []
    start = time.monotonic()
    for pose_gap, pose_idx, depth_path, intr_idx in selected:
        t = timestamp_of(depth_path)
        color_path = rgb_dir / depth_path.name
        conf_path = conf_dir / depth_path.name
        w, h, fx, fy, cx, cy = np.loadtxt(intr_paths[intr_idx])
        depth = np.asarray(o3d.io.read_image(str(depth_path))).astype(np.uint16).copy()
        color = np.ascontiguousarray(np.asarray(o3d.io.read_image(str(color_path)))[..., :3])
        if depth.shape != color.shape[:2] or depth.shape != (int(h), int(w)):
            skipped['size_mismatch'] += 1
            continue
        if conf_path.exists():
            conf = np.asarray(o3d.io.read_image(str(conf_path)))
            if conf.shape != depth.shape:
                skipped['confidence_size_mismatch'] += 1
                continue
            depth[conf < min_conf] = 0
        else:
            warnings['integrated_without_confidence'] += 1
        depth[depth < depth_min_mm] = 0
        valid = float(np.count_nonzero((depth > 0) & (depth <= depth_max * 1000.0))) / depth.size
        valid_fractions.append(valid)

        traj_mat = traj_mats[pose_idx]
        if args.pose_mode == 'official':
            world_to_cam = traj_mat
        else:
            world_to_cam = np.linalg.inv(traj_mat)
        cam_to_world = np.linalg.inv(world_to_cam)

        rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(
            o3d.geometry.Image(color), o3d.geometry.Image(depth), depth_scale=1000.0,
            depth_trunc=depth_max, convert_rgb_to_intensity=False)
        intrinsic = o3d.camera.PinholeCameraIntrinsic(int(w), int(h), fx, fy, cx, cy)
        volume.integrate(rgbd, intrinsic, world_to_cam)
        frames.append({'timestamp': t, 'rgb': show_path(color_path), 'depth': show_path(depth_path),
                       'pose_time_gap_s': round(pose_gap, 6),
                       'intrinsics': {'width': int(w), 'height': int(h), 'fx': fx, 'fy': fy,
                                      'cx': cx, 'cy': cy},
                       'valid_depth_fraction': round(valid, 4),
                       'cam_to_world': np.round(cam_to_world, 8).tolist()})
    integrate_s = time.monotonic() - start
    if not frames:
        raise RuntimeError(f'No frame was integrated: {dict(skipped)}')

    mesh = volume.extract_triangle_mesh()
    mesh.compute_vertex_normals()
    out_dir.mkdir(parents=True)
    if len(mesh.triangles) == 0:
        status = 'failed: empty mesh'
    elif not o3d.io.write_triangle_mesh(str(out_dir / 'mesh.ply'), mesh):
        status = 'failed: could not write mesh.ply'
    else:
        status = 'ok'
    (out_dir / 'frames.json').write_text(json.dumps({
        'scene_id': scene, 'pose_mode': args.pose_mode,
        'camera_convention': 'OpenCV pinhole: x right, y down, z forward; '
                             'cam_to_world maps camera points to ARKitScenes world (Z up)',
        'frames': frames}, indent=1) + '\n', encoding='utf-8')

    centers = np.array([f['cam_to_world'] for f in frames])[:, :3, 3]
    mesh_stats = {'vertices': len(mesh.vertices), 'triangles': len(mesh.triangles)}
    if len(mesh.vertices):
        bbox = mesh.get_axis_aligned_bounding_box()
        mesh_stats.update({'bbox_min': np.round(bbox.min_bound, 4).tolist(),
                           'bbox_max': np.round(bbox.max_bound, 4).tolist(),
                           'bbox_extent_m': np.round(bbox.get_extent(), 4).tolist()})
    report = {
        'run_name': args.run_name, 'status': status, 'scene_id': scene, 'pose_mode': args.pose_mode,
        'config': cfg, 'config_file': show_path(args.config), 'max_frames': args.max_frames,
        'versions': {'python': platform.python_version(), 'open3d': o3d.__version__,
                     'numpy': np.__version__, 'platform': platform.platform()},
        'depth_frames_total': len(depth_paths), 'traj_rows': len(traj_ts),
        'paired_frames_available': paired_available, 'frames_selected': len(selected),
        'frames_integrated': len(frames), 'skipped': dict(skipped), 'warnings': dict(warnings),
        'max_pose_time_gap_s': max(f['pose_time_gap_s'] for f in frames),
        'valid_depth_fraction_mean': round(float(np.mean(valid_fractions)), 4),
        'mesh': mesh_stats,
        'camera_center_std_m': np.round(centers.std(axis=0), 4).tolist(),
        'timing_s': {'integrate': round(integrate_s, 2),
                     'total': round(time.monotonic() - start, 2)},
    }
    (out_dir / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('run_name', 'status', 'paired_frames_available',
                                             'frames_integrated', 'skipped', 'mesh', 'timing_s')},
                     indent=2))
    if status != 'ok':
        raise RuntimeError(f'{args.run_name}: {status} (details in report.json)')


if __name__ == '__main__':
    main()
