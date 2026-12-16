"""TSDF fusion of depth maps into a colored mesh: the RGB-D baseline of the project report.

Default inputs (from download_rgbd.py): lowres_wide RGB, lowres_depth (uint16, mm),
confidence (0-2), per-frame .pincam intrinsics and lowres_wide.traj poses.
Depth arrives at ~60 Hz but poses at ~10 Hz, so frames are paired with poses
first (one depth frame per pose, the closest in time) and only then sub-sampled.

With --frames-manifest the depth comes from another source instead, such as the
MVS depth maps exported by run_mvs.py: the manifest lists, per frame, an RGB
image, a uint16 depth PNG (value / depth_scale = depth), pinhole intrinsics and a
4x4 cam_to_world. When the depth and poses are in an SfM model's own unit, the
mesh stays in that world, and --alignment (align_to_arkit.py) supplies only the
metres-per-unit scale so the metric settings of the config (voxel size,
truncation, depth range) keep their physical size.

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

import numpy as np
import open3d as o3d
import yaml

from tsdf_common import (ROOT, cli_path, find_dir, load_alignment, load_traj, nearest, read_image,
                         require_file, show_path, timestamp_of)

ARKIT_WORLD = 'ARKitScenes world (Z up), metres'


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


def arkit_items(cfg, scene, pose_mode):
    """Frames from the ARKitScenes LiDAR assets, paired with the official poses."""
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
    pairs, skipped = pair_frames(depth_paths, rgb_dir, traj_ts, intr_ts,
                                 float(cfg['pose_time_tolerance_s']))
    items = []
    for pose_gap, pose_idx, depth_path, intr_idx in pairs:
        traj_mat = traj_mats[pose_idx]
        world_to_cam = traj_mat if pose_mode == 'official' else np.linalg.inv(traj_mat)
        items.append({'timestamp': timestamp_of(depth_path), 'rgb': rgb_dir / depth_path.name,
                      'depth': depth_path, 'confidence': conf_dir / depth_path.name,
                      'intrinsics': np.loadtxt(intr_paths[intr_idx]),
                      'world_to_cam': world_to_cam, 'pose_time_gap_s': pose_gap})
    info = {'depth_frames_total': len(depth_paths), 'traj_rows': len(traj_ts)}
    return items, skipped, info


def manifest_items(manifest_path):
    """Frames listed in a frames.json written by run_mvs.py (paths relative to the manifest)."""
    data = json.loads(require_file(manifest_path).read_text(encoding='utf-8'))
    base = manifest_path.parent
    items = []
    for frame in data['frames']:
        intr = frame['intrinsics']
        items.append({'timestamp': frame.get('timestamp'), 'rgb': require_file(base / frame['rgb']),
                      'depth': require_file(base / frame['depth']), 'confidence': None,
                      'intrinsics': [intr[k] for k in ('width', 'height', 'fx', 'fy', 'cx', 'cy')],
                      'world_to_cam': np.linalg.inv(np.array(frame['cam_to_world'], dtype=float)),
                      'pose_time_gap_s': frame.get('pose_time_gap_s')})
    info = {'manifest_frames': len(items), 'manifest_depth_source': data.get('depth_source'),
            'manifest_pose_source': data.get('pose_source')}
    units = {'depth_scale': float(data.get('depth_scale', 1000.0)),
             'depth_unit': data.get('depth_unit', 'metre'),
             'world_frame': data.get('world_frame', ARKIT_WORLD)}
    return items, Counter(), info, units


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml')
    parser.add_argument('--run-name', required=True)
    parser.add_argument('--pose-mode', choices=['official', 'inverted'], default='official',
                        help='official: traj matrix is world->camera (ARKitScenes loader); '
                             'inverted: traj matrix is camera->world (used only as a check)')
    parser.add_argument('--frames-manifest', type=cli_path, default=None,
                        help='frames.json from run_mvs.py (export/frames.json): fuse that depth '
                             'instead of the ARKit LiDAR depth')
    parser.add_argument('--same-frames-as', type=cli_path, default=None,
                        help='a frames.json (e.g. an MVS export): keep only frames within 5 ms of '
                             'its timestamps, for comparisons at the same instants')
    parser.add_argument('--alignment', type=cli_path, default=None,
                        help='alignment.json from align_to_arkit.py: its scale (metres per SfM '
                             'unit) is required for a manifest in SfM units; the mesh stays in '
                             'the SfM world')
    parser.add_argument('--max-frames', type=int, default=0,
                        help='0 = all paired frames; otherwise uniform over paired frames')
    args = parser.parse_args()
    if args.frames_manifest and args.pose_mode != 'official':
        parser.error('--pose-mode applies to the ARKit poses only, not to --frames-manifest')

    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    scene = str(cfg['scene_id'])
    out_dir = ROOT / 'outputs' / args.run_name
    if out_dir.exists():
        raise FileExistsError(f'Refusing to overwrite run: {show_path(out_dir)}')
    units = {'depth_scale': 1000.0, 'depth_unit': 'metre', 'world_frame': ARKIT_WORLD}
    if args.frames_manifest:
        items, skipped, source_info, units = manifest_items(args.frames_manifest)
        depth_source = 'frames_manifest'
    else:
        items, skipped, source_info = arkit_items(cfg, scene, args.pose_mode)
        depth_source = 'arkit_lidar'
    if units['depth_unit'] == 'metre':
        if args.alignment:
            parser.error('--alignment is only for depth in SfM units; this depth is in metres')
        metres_per_unit, scale_source = 1.0, 'metric depth'
    elif args.alignment:
        metres_per_unit, _ = load_alignment(args.alignment)
        scale_source = f'{show_path(args.alignment)} (fitted to the official camera path)'
    else:
        parser.error('This manifest is in SfM units: pass --alignment outputs/<mvs-run>/alignment.json '
                     'so the voxel size and depth range keep their size in metres')
    depth_scale = units['depth_scale']
    paired_available = len(items)
    if args.same_frames_as:
        wanted = np.sort([f['timestamp'] for f in json.loads(
            require_file(args.same_frames_as).read_text(encoding='utf-8'))['frames']])
        items = [it for it in items if nearest(wanted, it['timestamp'], 0.005) is not None]
        source_info['same_frames_as'] = show_path(args.same_frames_as)
        source_info['frames_at_same_instants'] = len(items)
    selected = items[::int(cfg['frame_stride'])]
    if args.max_frames and len(selected) > args.max_frames:
        idx = np.linspace(0, len(selected) - 1, args.max_frames, dtype=int)
        selected = [selected[i] for i in idx]

    # Metric settings expressed in the world unit (identical values for metric depth).
    voxel_length = float(cfg['voxel_length_m']) / metres_per_unit
    sdf_trunc = float(cfg['sdf_trunc_m']) / metres_per_unit
    depth_min_raw = float(cfg['depth_min_m']) / metres_per_unit * depth_scale
    depth_max = float(cfg['depth_max_m']) / metres_per_unit
    volume = o3d.pipelines.integration.ScalableTSDFVolume(
        voxel_length=voxel_length, sdf_trunc=sdf_trunc,
        color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8)
    min_conf = int(cfg['min_confidence'])

    warnings = Counter()
    frames = []
    valid_fractions = []
    start = time.monotonic()
    for item in selected:
        w, h, fx, fy, cx, cy = item['intrinsics']
        depth = read_image(item['depth']).astype(np.uint16)
        color = np.ascontiguousarray(read_image(item['rgb'], rgb=True))
        if depth.shape != color.shape[:2] or depth.shape != (int(h), int(w)):
            skipped['size_mismatch'] += 1
            continue
        conf_path = item['confidence']
        if conf_path is not None and conf_path.exists():
            conf = read_image(conf_path)
            if conf.shape != depth.shape:
                skipped['confidence_size_mismatch'] += 1
                continue
            depth[conf < min_conf] = 0
        elif conf_path is not None:
            warnings['integrated_without_confidence'] += 1
        depth[depth < depth_min_raw] = 0
        valid = float(np.count_nonzero((depth > 0) & (depth <= depth_max * depth_scale))) / depth.size
        valid_fractions.append(valid)

        world_to_cam = item['world_to_cam']
        cam_to_world = np.linalg.inv(world_to_cam)
        rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(
            o3d.geometry.Image(color), o3d.geometry.Image(depth), depth_scale=depth_scale,
            depth_trunc=depth_max, convert_rgb_to_intensity=False)
        intrinsic = o3d.camera.PinholeCameraIntrinsic(int(w), int(h), fx, fy, cx, cy)
        volume.integrate(rgbd, intrinsic, world_to_cam)
        gap = item['pose_time_gap_s']
        frames.append({'timestamp': item['timestamp'], 'rgb': show_path(item['rgb']),
                       'depth': show_path(item['depth']),
                       'pose_time_gap_s': None if gap is None else round(gap, 6),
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
    pose_mode = args.pose_mode if depth_source == 'arkit_lidar' else 'frames_manifest'
    (out_dir / 'frames.json').write_text(json.dumps({
        'scene_id': scene, 'pose_mode': pose_mode, 'depth_source': depth_source,
        'camera_convention': 'OpenCV pinhole: x right, y down, z forward; '
                             'cam_to_world maps camera points to ' + units['world_frame'],
        'frames': frames}, indent=1) + '\n', encoding='utf-8')

    centers = np.array([f['cam_to_world'] for f in frames])[:, :3, 3]
    mesh_stats = {'vertices': len(mesh.vertices), 'triangles': len(mesh.triangles)}
    if len(mesh.vertices):
        bbox = mesh.get_axis_aligned_bounding_box()
        mesh_stats.update({'bbox_min': np.round(bbox.min_bound, 4).tolist(),
                           'bbox_max': np.round(bbox.max_bound, 4).tolist(),
                           'bbox_extent_m': np.round(bbox.get_extent() * metres_per_unit, 4).tolist()})
        if metres_per_unit != 1.0:
            mesh_stats['bbox_extent_units'] = np.round(bbox.get_extent(), 4).tolist()
    gaps = [f['pose_time_gap_s'] for f in frames if f['pose_time_gap_s'] is not None]
    report = {
        'run_name': args.run_name, 'status': status, 'scene_id': scene, 'pose_mode': pose_mode,
        'depth_source': depth_source,
        'frames_manifest': show_path(args.frames_manifest) if args.frames_manifest else None,
        'config': cfg, 'config_file': show_path(args.config), 'max_frames': args.max_frames,
        'world_frame': units['world_frame'], 'depth_unit': units['depth_unit'],
        'depth_png_scale': depth_scale, 'metres_per_unit': metres_per_unit,
        'metres_per_unit_source': scale_source,
        'tsdf_in_world_units': {'voxel_length': round(voxel_length, 6),
                                'sdf_trunc': round(sdf_trunc, 6), 'depth_max': round(depth_max, 6)},
        'versions': {'python': platform.python_version(), 'open3d': o3d.__version__,
                     'numpy': np.__version__, 'platform': platform.platform()},
        **source_info,
        'paired_frames_available': paired_available, 'frames_selected': len(selected),
        'frames_integrated': len(frames), 'skipped': dict(skipped), 'warnings': dict(warnings),
        'max_pose_time_gap_s': max(gaps) if gaps else None,
        'valid_depth_fraction_mean': round(float(np.mean(valid_fractions)), 4),
        'mesh': mesh_stats,
        'camera_center_std_m': np.round(centers.std(axis=0) * metres_per_unit, 4).tolist(),
        'timing_s': {'integrate': round(integrate_s, 2),
                     'total': round(time.monotonic() - start, 2)},
    }
    (out_dir / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('run_name', 'status', 'depth_source',
                                             'paired_frames_available', 'frames_integrated',
                                             'skipped', 'mesh', 'timing_s')},
                     indent=2))
    if status != 'ok':
        raise RuntimeError(f'{args.run_name}: {status} (details in report.json)')


if __name__ == '__main__':
    main()
