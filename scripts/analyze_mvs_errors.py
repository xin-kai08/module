"""Where an MVS reconstruction goes wrong, checked against the ARKit mesh and LiDAR (evaluation only).

Depth level: every MVS depth map (every --step-th pixel, inside the TSDF depth range) is
back-projected into the ARKit world with the frame's pose and the alignment, and each point's
distance to the ARKit mesh is measured; a point more than --far metres away is "far". Reported:
the far share overall and per time segment, whether LiDAR had a return at those pixels (from a
make_lidar_control.py output), whether they lie outside the ARKit room box, and runs of nearby
frames in which many points are far, with MVS against LiDAR depth inside each run.

Mesh level (--mesh, repeatable): each TSDF mesh is split into connected pieces; reported are
the area far from the ARKit mesh, the largest pieces, and what dropping small pieces would change.

This uses the ARKit mesh and LiDAR, so it explains errors after the fact. Do not use its
findings to tune the reconstruction of this same scene.
"""
import argparse
import json

import numpy as np
import yaml
from PIL import Image

from tsdf_common import ROOT, cli_path, load_alignment, read_mesh, require_file, show_path


def image_index(name):
    return int(name.split('_', 1)[0])


def depth_level(manifest, export_dir, control, control_dir, sim3, mpu, scene, room_min, room_max, args, cfg):
    depth_min, depth_max = float(cfg['depth_min_m']), float(cfg['depth_max_m'])
    scale = float(manifest['depth_scale'])
    rows = []
    for frame, ctl in zip(manifest['frames'], control['frames']):
        if frame['name'] != ctl['name']:
            raise ValueError(f"Control frames do not match the MVS export: {frame['name']} vs {ctl['name']}")
        step = args.step
        mvs = np.asarray(Image.open(require_file(export_dir / frame['depth'])), dtype=np.float64)[::step, ::step] / scale * mpu
        lidar = np.asarray(Image.open(require_file(control_dir / ctl['depth'])), dtype=np.float64)[::step, ::step] / scale * mpu
        intr = frame['intrinsics']
        v, u = np.mgrid[0:intr['height']:step, 0:intr['width']:step]
        ok = (mvs > depth_min) & (mvs < depth_max)
        z = mvs[ok] / mpu
        cam = np.stack([(u[ok] - intr['cx']) / intr['fx'] * z, (v[ok] - intr['cy']) / intr['fy'] * z,
                        z, np.ones_like(z)])
        world = (sim3 @ np.array(frame['cam_to_world'], dtype=float) @ cam)[:3].T
        dist = scene.compute_distance(_tensor(world)).numpy() if len(world) else np.zeros(0)
        far = dist > args.far
        no_lidar = ~(lidar[ok] > 0)
        outside = np.any((world < room_min - 0.2) | (world > room_max + 0.2), axis=1)
        both = (mvs > 0) & (lidar > 0)
        rows.append({'name': frame['name'], 'index': image_index(frame['name']), 't': float(frame['timestamp']),
                     'points': int(ok.sum()), 'far': int(far.sum()), 'far_no_lidar': int((far & no_lidar).sum()),
                     'far_outside': int((far & outside).sum()), 'no_lidar': int(no_lidar.sum()),
                     'far_xyz': world[far], 'mvs_m': mvs[both], 'lidar_m': lidar[both]})
    t0 = rows[0]['t']
    total = sum(r['points'] for r in rows)
    far_total = sum(r['far'] for r in rows)

    def share(a, b):
        return round(a / b, 4) if b else None

    segments = []
    for part in np.array_split(np.arange(len(rows)), args.segments):
        seg = [rows[i] for i in part]
        f = sum(r['far'] for r in seg)
        segments.append({'from_s': round(seg[0]['t'] - t0, 1), 'to_s': round(seg[-1]['t'] - t0, 1),
                         'frames': len(seg), 'far_share': share(f, sum(r['points'] for r in seg)),
                         'of_far_no_lidar': share(sum(r['far_no_lidar'] for r in seg), f),
                         'of_far_outside_room': share(sum(r['far_outside'] for r in seg), f)})

    bad = [i for i, r in enumerate(rows) if r['points'] and r['far'] / r['points'] > args.run_threshold]
    groups = []
    for i in bad:
        if groups and i - groups[-1][-1] <= args.max_gap + 1:
            groups[-1].append(i)
        else:
            groups.append([i])
    runs = []
    for g in groups:
        if len(g) < args.min_run:
            continue
        seg = rows[g[0]:g[-1] + 1]
        f = sum(r['far'] for r in seg)
        xyz = np.concatenate([r['far_xyz'] for r in seg])
        mvs_m = np.concatenate([r['mvs_m'] for r in seg])
        lidar_m = np.concatenate([r['lidar_m'] for r in seg])
        runs.append({
            'image_index_from': seg[0]['index'], 'image_index_to': seg[-1]['index'],
            'from_s': round(seg[0]['t'] - t0, 1), 'to_s': round(seg[-1]['t'] - t0, 1),
            'frames': len(seg), 'frames_over_threshold': len(g),
            'far_share_in_run': share(f, sum(r['points'] for r in seg)),
            'share_of_all_far_points': share(f, far_total),
            'of_far_outside_room': share(sum(r['far_outside'] for r in seg), f),
            'of_far_no_lidar': share(sum(r['far_no_lidar'] for r in seg), f),
            'far_points_median_xyz_m': np.round(np.median(xyz, axis=0), 2).tolist() if len(xyz) else None,
            'median_mvs_depth_m': round(float(np.median(mvs_m)), 3) if mvs_m.size else None,
            'median_lidar_depth_m': round(float(np.median(lidar_m)), 3) if lidar_m.size else None,
            'median_abs_mvs_minus_lidar_m': round(float(np.median(np.abs(mvs_m - lidar_m))), 3) if mvs_m.size else None,
            'example_images': [seg[0]['name'], seg[len(seg) // 2]['name'], seg[-1]['name']]})
    worst = sorted(rows, key=lambda r: -r['far'])[:10]
    return {
        'points': total, 'far_share': share(far_total, total),
        'of_far_no_lidar': share(sum(r['far_no_lidar'] for r in rows), far_total),
        'of_far_outside_room': share(sum(r['far_outside'] for r in rows), far_total),
        'mvs_points_without_lidar': share(sum(r['no_lidar'] for r in rows), total),
        'segments': segments, 'runs': runs,
        'worst_frames': [{'name': r['name'], 't_s': round(r['t'] - t0, 1), 'far_points': r['far'],
                          'far_share': share(r['far'], r['points'])} for r in worst]}


def mesh_level(path, sim3, scene, far):
    mesh = read_mesh(path)
    mesh.transform(sim3)
    verts, tris = np.asarray(mesh.vertices), np.asarray(mesh.triangles)
    centres = verts[tris].mean(axis=1)
    area = 0.5 * np.linalg.norm(np.cross(verts[tris[:, 1]] - verts[tris[:, 0]],
                                         verts[tris[:, 2]] - verts[tris[:, 0]]), axis=1)
    dist = scene.compute_distance(_tensor(centres)).numpy()
    labels, counts, _ = mesh.cluster_connected_triangles()
    labels, counts = np.asarray(labels), np.asarray(counts)
    total = float(area.sum())
    pieces = []
    for k in np.argsort(-counts)[:6]:
        s = labels == k
        pieces.append({'triangles': int(counts[k]), 'area_m2': round(float(area[s].sum()), 2),
                       'median_distance_m': round(float(np.median(dist[s])), 3),
                       'far_area_share': round(float(area[s & (dist > far)].sum() / area[s].sum()), 3),
                       'centre_xyz_m': np.round(np.average(centres[s], axis=0, weights=area[s]), 2).tolist()})
    drops = []
    for min_tri in (100, 1000, 10000):
        keep = counts[labels] >= min_tri
        drops.append({'keep_pieces_with_at_least_triangles': min_tri,
                      'area_kept': round(float(area[keep].sum() / total), 3),
                      'far_area_share': round(float(area[keep & (dist > far)].sum() / area[keep].sum()), 3),
                      'area_within_5cm': round(float(area[keep & (dist <= 0.05)].sum() / area[keep].sum()), 3)})
    return {'mesh': show_path(path), 'area_m2': round(total, 2),
            'far_area_share': round(float(area[dist > far].sum() / total), 3),
            'area_over_1m_share': round(float(area[dist > 1.0].sum() / total), 3),
            'connected_pieces': int(len(counts)), 'largest_pieces': pieces, 'drop_small_pieces': drops}


def _tensor(points):
    import open3d as o3d

    return o3d.core.Tensor(np.asarray(points, dtype=np.float32))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mvs-run', type=cli_path, required=True, help='outputs/<run> of run_mvs.py')
    parser.add_argument('--control', type=cli_path, required=True, help='output folder of make_lidar_control.py')
    parser.add_argument('--alignment', type=cli_path, required=True, help='alignment.json from align_to_arkit.py')
    parser.add_argument('--mesh', type=cli_path, action='append', default=[],
                        help='TSDF mesh.ply in the same world as the MVS run (repeatable)')
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml')
    parser.add_argument('--far', type=float, default=0.3, help='metres from the ARKit mesh counted as far')
    parser.add_argument('--step', type=int, default=4, help='use every step-th pixel in each direction')
    parser.add_argument('--segments', type=int, default=8)
    parser.add_argument('--run-threshold', type=float, default=0.05,
                        help='a frame is bad when more than this share of its points is far')
    parser.add_argument('--max-gap', type=int, default=2, help='good frames allowed inside a run')
    parser.add_argument('--min-run', type=int, default=3, help='bad frames needed for a run')
    parser.add_argument('--output', type=cli_path, required=True, help='JSON file to write (refuses to overwrite)')
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Refusing to overwrite {show_path(args.output)}')

    import open3d as o3d

    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    scene_id = str(cfg['scene_id'])
    arkit = read_mesh(ROOT / 'data/raw' / scene_id / f'{scene_id}_3dod_mesh.ply')
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(arkit))
    room_min, room_max = np.asarray(arkit.get_min_bound()), np.asarray(arkit.get_max_bound())
    mpu, sim3 = load_alignment(args.alignment)
    export_dir = args.mvs_run / 'export'
    manifest = json.loads(require_file(export_dir / 'frames.json').read_text(encoding='utf-8'))
    control = json.loads(require_file(args.control / 'frames.json').read_text(encoding='utf-8'))
    if len(manifest['frames']) != len(control['frames']):
        raise ValueError('The control does not have the same frames as the MVS export')

    result = {
        'purpose': 'evaluation only: explains errors with the ARKit mesh and LiDAR; not for tuning this scene',
        'mvs_run': show_path(args.mvs_run), 'control': show_path(args.control),
        'alignment': show_path(args.alignment), 'reference': f'{scene_id}_3dod_mesh.ply (ARKit, not laser)',
        'room_box_m': {'min': np.round(room_min, 2).tolist(), 'max': np.round(room_max, 2).tolist()},
        'settings': {'far_m': args.far, 'pixel_step': args.step, 'run_threshold': args.run_threshold,
                     'max_gap': args.max_gap, 'min_run': args.min_run,
                     'depth_range_m': [cfg['depth_min_m'], cfg['depth_max_m']]},
        'depth_level': depth_level(manifest, export_dir, control, args.control, sim3, mpu, scene,
                                   room_min, room_max, args, cfg),
        'mesh_level': [mesh_level(m, sim3, scene, args.far) for m in args.mesh],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    d = result['depth_level']
    print(json.dumps({'output': show_path(args.output), 'far_share': d['far_share'],
                      'runs': [{k: r[k] for k in ('image_index_from', 'image_index_to', 'from_s', 'to_s',
                                                  'share_of_all_far_points', 'of_far_outside_room',
                                                  'median_mvs_depth_m', 'median_lidar_depth_m')} for r in d['runs']],
                      'meshes': [{k: m[k] for k in ('mesh', 'far_area_share', 'area_over_1m_share')}
                                 for m in result['mesh_level']]}, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
