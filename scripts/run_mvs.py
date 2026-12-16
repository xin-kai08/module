"""Multi-view stereo depth maps from RGB images (COLMAP PatchMatch).

Only RGB images are used to compute depth; the LiDAR depth is never read here.
The camera poses come from one of two sources (config key pose_source):

  official_traj  the official lowres_wide.traj poses (metric). prepare pairs vga_wide
                 images with them, extracts SIFT features, matches sequential pairs
                 and triangulates sparse points with the poses held fixed.
                 Depth is in metres.
  sfm_model      an existing COLMAP model built from the RGB images alone, e.g. the
                 team's handoff/rgb1805/sparse/0. prepare keeps every frame_stride-th
                 registered image (the others are deregistered, so PatchMatch works
                 on that subset only). Depth is in the model's own unit, whose scale
                 to metres is unknown (see align_to_arkit.py for an evaluation).

Stages (all three by default, or pick with --stages):
  prepare  build the sparse model above and undistort it into a COLMAP MVS workspace.
           Runs on CPU; a GPU only makes feature extraction faster.
  stereo   COLMAP PatchMatch stereo. Needs a CUDA build of pycolmap
           (pip install pycolmap-cuda12 on a GPU machine, e.g. Colab).
  export   depth maps as uint16 PNG (value / depth_scale = depth along the optical
           axis), the undistorted RGB as JPEG and a frames.json that
           run_tsdf.py --frames-manifest reads.

Outputs in outputs/<run-name>/:
  database.db, sparse/, mvs/   COLMAP database (official_traj only), sparse model, MVS workspace
  selected_frames.json         frames used, with timestamps (and pose time gaps)
  export/                      depth/*.png, rgb/*.jpg, frames.json
  report.json                  config, versions, counts and timing per stage
"""
import argparse
import json
import platform
import threading
import time
from collections import Counter

import numpy as np
import pycolmap
import yaml
from PIL import Image

from tsdf_common import (ROOT, cli_path, find_dir, load_traj, nearest, require_file, show_path,
                         timestamp_of)

STAGES = ('prepare', 'stereo', 'export')
POSE_SOURCES = ('official_traj', 'sfm_model')


def versions():
    return {'python': platform.python_version(), 'pycolmap': pycolmap.__version__,
            'pycolmap_cuda': bool(pycolmap.has_cuda), 'numpy': np.__version__,
            'platform': platform.platform()}


def pose_source(cfg):
    source = cfg.get('pose_source', 'official_traj')
    if source not in POSE_SOURCES:
        raise ValueError(f'pose_source must be one of {POSE_SOURCES}, got {source!r}')
    return source


def subsample(items, cfg):
    """Every frame_stride-th item, then at most max_frames spread uniformly (0 = no limit)."""
    items = items[::int(cfg['frame_stride'])]
    max_frames = int(cfg.get('max_frames') or 0)
    if max_frames and len(items) > max_frames:
        idx = np.linspace(0, len(items) - 1, max_frames, dtype=int)
        items = [items[i] for i in idx]
    return items


def select_frames(cfg, raw_dir):
    """Images paired with a pose within the tolerance; the closest image per pose."""
    extracted = raw_dir / 'extracted'
    asset = cfg['image_asset']
    image_dir = find_dir(extracted, asset)
    intr_dir = find_dir(extracted, f'{asset}_intrinsics')
    traj_ts, traj_mats = load_traj(raw_dir / 'lowres_wide.traj')
    intr_paths = sorted(intr_dir.glob('*.pincam'), key=timestamp_of)
    intr_ts = np.array([timestamp_of(p) for p in intr_paths])
    tol = float(cfg['pose_time_tolerance_s'])
    images = sorted(image_dir.glob('*.png'), key=timestamp_of)
    best, skipped = {}, Counter()
    for path in images:
        t = timestamp_of(path)
        pose_hit = nearest(traj_ts, t, tol)
        if pose_hit is None:
            skipped['no_pose_within_tolerance'] += 1
            continue
        intr_hit = nearest(intr_ts, t, 0.0015)
        if intr_hit is None:
            skipped['no_intrinsics'] += 1
            continue
        gap, pose_idx = pose_hit
        previous = best.get(pose_idx)
        if previous is not None:
            skipped['same_pose_farther_frame'] += 1
            if previous['pose_time_gap_s'] <= gap:
                continue
        w, h, fx, fy, cx, cy = np.loadtxt(intr_paths[intr_hit[1]])
        best[pose_idx] = {'name': path.name, 'timestamp': t, 'pose_time_gap_s': round(gap, 6),
                          'intrinsics': {'width': int(w), 'height': int(h), 'fx': fx, 'fy': fy,
                                         'cx': cx, 'cy': cy},
                          'world_to_cam': np.round(traj_mats[pose_idx], 10).tolist()}
    frames = sorted(best.values(), key=lambda f: f['timestamp'])
    available = len(frames)
    frames = subsample(frames, cfg)
    info = {'images_total': len(images), 'traj_rows': len(traj_ts),
            'paired_frames_available': available, 'frames_selected': len(frames),
            'skipped': dict(skipped)}
    return image_dir, frames, info


def build_reconstruction(db_path, by_name):
    """Cameras, rigs, frames and images from the database, with the known poses set and fixed."""
    db = pycolmap.Database.open(db_path)
    try:
        cameras, rigs = db.read_all_cameras(), db.read_all_rigs()
        frames, images = db.read_all_frames(), db.read_all_images()
    finally:
        db.close()
    image_by_id = {image.image_id: image for image in images}
    rec = pycolmap.Reconstruction()
    for camera in cameras:
        rec.add_camera(camera)
    for rig in rigs:
        rec.add_rig(rig)
    for frame in frames:
        data_ids = list(frame.data_ids)
        if len(data_ids) != 1:
            raise ValueError(f'Expected one image per frame, frame {frame.frame_id} has {len(data_ids)}')
        image = image_by_id[data_ids[0].id]
        world_to_cam = np.array(by_name[image.name]['world_to_cam'], dtype=float)
        frame.rig_from_world = pycolmap.Rigid3d(world_to_cam[:3, :4])
        rec.add_frame(frame)
    for image in images:
        rec.add_image(image)
    for frame in frames:
        rec.register_frame(frame.frame_id)
    return rec


def sparse_summary(rec):
    return {'registered_images': rec.num_reg_images(), 'points3D': rec.num_points3D(),
            'mean_track_length': round(float(rec.compute_mean_track_length()), 3),
            'mean_reprojection_error_px': round(float(rec.compute_mean_reprojection_error()), 4)}


def prepare_known_pose(cfg, run_dir, raw_dir, device):
    timing = {}
    start = time.monotonic()
    image_dir, frames, info = select_frames(cfg, raw_dir)
    if not frames:
        raise RuntimeError(f'No image could be paired with a pose: {info}')
    run_dir.mkdir(parents=True)
    (run_dir / 'selected_frames.json').write_text(json.dumps({
        'image_dir': show_path(image_dir), 'frames': frames}, indent=1) + '\n', encoding='utf-8')
    by_name = {f['name']: f for f in frames}
    db_path = run_dir / 'database.db'

    t0 = time.monotonic()
    reader = pycolmap.ImageReaderOptions()
    reader.camera_model = 'PINHOLE'
    extraction = pycolmap.FeatureExtractionOptions()
    extraction.sift.max_num_features = int(cfg['max_num_features'])
    pycolmap.extract_features(db_path, image_dir, image_names=list(by_name),
                              camera_mode=pycolmap.CameraMode.PER_IMAGE, reader_options=reader,
                              extraction_options=extraction, device=device)
    timing['extract_features'] = round(time.monotonic() - t0, 2)

    db = pycolmap.Database.open(db_path)
    try:
        keypoints = []
        for image in db.read_all_images():
            camera = db.read_camera(image.camera_id)
            intr = by_name[image.name]['intrinsics']
            if (camera.width, camera.height) != (intr['width'], intr['height']):
                raise ValueError(f'{image.name}: image size {camera.width}x{camera.height} does not '
                                 f'match its intrinsics {intr["width"]}x{intr["height"]}')
            camera.params = [intr['fx'], intr['fy'], intr['cx'], intr['cy']]
            camera.has_prior_focal_length = True
            db.update_camera(camera)
            keypoints.append(db.num_keypoints_for_image(image.image_id))
    finally:
        db.close()

    t0 = time.monotonic()
    pairing = pycolmap.SequentialPairingOptions()
    pairing.overlap = int(cfg['sequential_overlap'])
    pairing.quadratic_overlap = bool(cfg['quadratic_overlap'])
    pycolmap.match_sequential(db_path, pairing_options=pairing, device=device)
    timing['match_sequential'] = round(time.monotonic() - t0, 2)
    db = pycolmap.Database.open(db_path)
    try:
        verified_pairs = db.num_verified_image_pairs()
    finally:
        db.close()

    t0 = time.monotonic()
    rec = build_reconstruction(db_path, by_name)
    sparse_dir = run_dir / 'sparse'
    sparse_dir.mkdir()
    rec = pycolmap.triangulate_points(rec, db_path, image_dir, sparse_dir, clear_points=True,
                                      refine_intrinsics=False)
    timing['triangulate_points'] = round(time.monotonic() - t0, 2)
    if rec.num_points3D() == 0:
        raise RuntimeError('Triangulation produced no 3D points; PatchMatch needs them for depth ranges')
    pose_change = max(
        float(np.abs(image.cam_from_world().matrix()
                     - np.array(by_name[image.name]['world_to_cam'])[:3, :4]).max())
        for image in rec.images.values())

    t0 = time.monotonic()
    pycolmap.undistort_images(run_dir / 'mvs', sparse_dir, image_dir, output_type='COLMAP')
    timing['undistort_images'] = round(time.monotonic() - t0, 2)
    timing['total'] = round(time.monotonic() - start, 2)
    return {'status': 'ok', 'versions': versions(), 'pose_source': 'official_traj',
            'device': device.name, **info,
            'keypoints_per_image': {'mean': round(float(np.mean(keypoints)), 1),
                                    'min': int(np.min(keypoints)), 'max': int(np.max(keypoints))},
            'verified_image_pairs': int(verified_pairs),
            'sparse': {**sparse_summary(rec), 'max_pose_change_after_triangulation': pose_change},
            'timing_s': timing}


def prepare_sfm_model(cfg, run_dir):
    """Subset of an existing RGB-only COLMAP model, undistorted into an MVS workspace."""
    start = time.monotonic()
    model_dir = ROOT / cfg['sfm_model']
    for name in ('cameras.bin', 'images.bin', 'points3D.bin'):
        require_file(model_dir / name)
    image_dir = ROOT / cfg['image_dir']
    if not image_dir.is_dir():
        raise FileNotFoundError(f'Missing image folder: {show_path(image_dir)} '
                                '(prepare it with scripts/prepare_scene.py)')
    rec = pycolmap.Reconstruction(model_dir)
    before = sparse_summary(rec)
    expected = cfg.get('expected_registered_images')
    if expected is not None and rec.num_reg_images() != int(expected):
        raise ValueError(f'{show_path(model_dir)} has {rec.num_reg_images()} registered images, '
                         f'expected {expected}: is it the model this config was written for?')
    registered = sorted((im for im in rec.images.values() if im.has_pose), key=lambda im: im.name)
    keep = subsample(registered, cfg)
    missing = [im.name for im in keep if not (image_dir / im.name).is_file()]
    if missing:
        raise FileNotFoundError(f'{len(missing)} model images are not in {show_path(image_dir)}, '
                                f'e.g. {missing[:3]}')
    keep_frames = {im.frame_id for im in keep}
    for frame_id in list(rec.reg_frame_ids()):
        if frame_id not in keep_frames:
            rec.deregister_frame(frame_id)
    if rec.num_points3D() == 0:
        raise RuntimeError('No 3D point is left in the subset; PatchMatch needs them for depth ranges')

    run_dir.mkdir(parents=True)
    frames = [{'name': im.name, 'timestamp': timestamp_of(im.name), 'sfm_image_id': im.image_id}
              for im in keep]
    (run_dir / 'selected_frames.json').write_text(json.dumps({
        'image_dir': show_path(image_dir), 'sfm_model': show_path(model_dir),
        'frames': frames}, indent=1) + '\n', encoding='utf-8')
    sparse_dir = run_dir / 'sparse'
    sparse_dir.mkdir()
    rec.write(sparse_dir)
    cameras = {int(cid): {'model': cam.model.name, 'width': int(cam.width),
                          'height': int(cam.height), 'params': np.round(cam.params, 6).tolist()}
               for cid, cam in rec.cameras.items()}

    t0 = time.monotonic()
    pycolmap.undistort_images(run_dir / 'mvs', sparse_dir, image_dir, output_type='COLMAP')
    undistort_s = round(time.monotonic() - t0, 2)
    written = len(list((run_dir / 'mvs/images').iterdir()))
    if written != len(keep):
        raise RuntimeError(f'Undistortion wrote {written} images for {len(keep)} selected frames')
    return {'status': 'ok', 'versions': versions(), 'pose_source': 'sfm_model',
            'sfm_model': show_path(model_dir), 'image_dir': show_path(image_dir),
            'sfm_model_before_subset': before, 'frames_selected': len(keep),
            'sparse': sparse_summary(rec), 'cameras': cameras,
            'timing_s': {'undistort_images': undistort_s,
                         'total': round(time.monotonic() - start, 2)}}


def report_progress(depth_dir, total, stop, every_s=60):
    """Print how many depth maps PatchMatch has written, so a long run shows it is alive."""
    start = time.monotonic()
    while not stop.wait(every_s):
        photometric = len(list(depth_dir.glob('*.photometric.bin'))) if depth_dir.is_dir() else 0
        geometric = len(list(depth_dir.glob('*.geometric.bin'))) if depth_dir.is_dir() else 0
        print(f'  PatchMatch {(time.monotonic() - start) / 60:.0f} min: photometric '
              f'{photometric}/{total}, geometric {geometric}/{total}', flush=True)


def stage_stereo(cfg, run_dir):
    if not pycolmap.has_cuda:
        raise RuntimeError('PatchMatch stereo needs a CUDA build of pycolmap: on a GPU machine run '
                           '"pip install pycolmap-cuda12" (see the notebooks/ folder)')
    workspace = run_dir / 'mvs'
    if not (workspace / 'stereo/patch-match.cfg').is_file():
        raise FileNotFoundError(f'Run the prepare stage first: {show_path(workspace)} is incomplete')
    options = pycolmap.PatchMatchOptions()
    for key, value in cfg['patch_match'].items():
        if not hasattr(options, key):
            raise KeyError(f'Unknown PatchMatch option in config: {key}')
        setattr(options, key, value)
    total = len(list((workspace / 'images').iterdir()))
    print(f'  PatchMatch on {total} images; progress every minute', flush=True)
    stop = threading.Event()
    watcher = threading.Thread(target=report_progress, daemon=True,
                               args=(workspace / 'stereo/depth_maps', total, stop))
    watcher.start()
    start = time.monotonic()
    try:
        pycolmap.patch_match_stereo(workspace, options=options)
    finally:
        stop.set()
    seconds = round(time.monotonic() - start, 2)
    kind = 'geometric' if cfg['patch_match'].get('geom_consistency', True) else 'photometric'
    written = len(list((workspace / 'stereo/depth_maps').glob(f'*.{kind}.bin')))
    return {'status': 'ok', 'versions': versions(), 'depth_map_type': kind, 'images': total,
            'depth_maps_written': written, 'timing_s': {'patch_match_stereo': seconds}}


def read_colmap_array(path):
    """COLMAP dense array (.bin): text header 'width&height&channels&', then float32, column-major."""
    raw = require_file(path).read_bytes()
    header_end = 0
    for _ in range(3):
        header_end = raw.index(b'&', header_end) + 1
    width, height, channels = (int(v) for v in raw[:header_end].split(b'&')[:3])
    data = np.frombuffer(raw, dtype=np.float32, offset=header_end)
    if data.size != width * height * channels:
        raise ValueError(f'Truncated COLMAP array: {show_path(path)}')
    array = data.reshape((width, height, channels), order='F')
    return np.transpose(array, (1, 0, 2)).squeeze()


def depth_png_scale(depth_paths, metric):
    """PNG value per depth unit: 1000 (mm) for metric depth, else as fine as uint16 allows.

    For a model of unknown scale the range is set from the data: twice the largest
    99.9th percentile over all maps still fits in uint16, rarer far outliers are dropped.
    """
    if metric:
        return 1000.0
    p999 = [float(np.percentile(d[d > 0], 99.9)) for d in
            (np.nan_to_num(read_colmap_array(p)) for p in depth_paths) if (d > 0).any()]
    if not p999:
        raise RuntimeError('All depth maps are empty')
    return float(max(1, int(65535 / (2.0 * max(p999)))))


def stage_export(cfg, run_dir, scene):
    workspace = run_dir / 'mvs'
    export_dir = run_dir / 'export'
    if export_dir.exists():
        raise FileExistsError(f'Refusing to overwrite: {show_path(export_dir)}')
    source = pose_source(cfg)
    metric = source == 'official_traj'
    selected = json.loads(require_file(run_dir / 'selected_frames.json').read_text(encoding='utf-8'))
    by_name = {f['name']: f for f in selected['frames']}
    kind = 'geometric' if cfg['patch_match'].get('geom_consistency', True) else 'photometric'
    rec = pycolmap.Reconstruction(workspace / 'sparse')
    start = time.monotonic()
    images = sorted(rec.images.values(), key=lambda im: im.name)
    depth_paths = {im.name: workspace / 'stereo/depth_maps' / f'{im.name}.{kind}.bin' for im in images}
    present = [p for p in depth_paths.values() if p.is_file()]
    if not present:
        raise RuntimeError(f'No {kind} depth map found in {show_path(workspace)}; run the stereo stage')
    scale = depth_png_scale(present, metric)
    (export_dir / 'depth').mkdir(parents=True)
    (export_dir / 'rgb').mkdir()
    frames, missing, medians = [], [], []
    dropped = 0
    for image in images:
        depth_path = depth_paths[image.name]
        if not depth_path.is_file():
            missing.append(image.name)
            continue
        depth = np.nan_to_num(read_colmap_array(depth_path), nan=0.0)
        camera = rec.cameras[image.camera_id]
        if depth.shape != (camera.height, camera.width):
            raise ValueError(f'{image.name}: depth map {depth.shape} vs camera '
                             f'{camera.height}x{camera.width}')
        raw = np.round(depth * scale)
        dropped += int(np.count_nonzero(raw > 65535))
        raw[(raw <= 0) | (raw > 65535)] = 0
        raw = raw.astype(np.uint16)
        stem = image.name.rsplit('.', 1)[0]
        Image.fromarray(raw).save(export_dir / 'depth' / f'{stem}.png')
        Image.open(workspace / 'images' / image.name).convert('RGB').save(
            export_dir / 'rgb' / f'{stem}.jpg', quality=95)
        valid = raw > 0
        if valid.any():
            medians.append(float(np.median(raw[valid])) / scale)
        world_to_cam = np.vstack([image.cam_from_world().matrix(), [0, 0, 0, 1]])
        fx, fy, cx, cy = (float(v) for v in camera.params)
        info = by_name.get(image.name, {})
        frames.append({'name': image.name, 'timestamp': info.get('timestamp', timestamp_of(image.name)),
                       'pose_time_gap_s': info.get('pose_time_gap_s'),
                       'rgb': f'rgb/{stem}.jpg', 'depth': f'depth/{stem}.png',
                       'intrinsics': {'width': int(camera.width), 'height': int(camera.height),
                                      'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy},
                       'valid_depth_fraction': round(float(valid.mean()), 4),
                       'cam_to_world': np.round(np.linalg.inv(world_to_cam), 8).tolist(),
                       'world_to_cam': np.round(world_to_cam, 8).tolist()})
    if metric:
        unit, world = 'metre', 'ARKitScenes world (Z up), metres'
        pose_text = 'official lowres_wide.traj, held fixed during triangulation'
    else:
        unit = 'sfm_unit'
        world = (f'COLMAP model {selected.get("sfm_model")}: arbitrary origin, orientation and '
                 'scale (metres per unit unknown)')
        pose_text = f'RGB-only SfM model {selected.get("sfm_model")} (poses and intrinsics as given)'
    (export_dir / 'frames.json').write_text(json.dumps({
        'scene_id': scene, 'depth_source': f'colmap_patch_match_{kind}', 'pose_source': pose_text,
        'depth_format': 'uint16 PNG; depth = value / depth_scale, in depth_unit; 0 = no depth',
        'depth_scale': scale, 'depth_unit': unit, 'metres_per_unit': 1.0 if metric else None,
        'depth_definition': 'z-depth along the optical axis (not the length of the ray)',
        'valid_mask': 'depth > 0',
        'world_frame': world,
        'camera_convention': 'OpenCV pinhole on the undistorted images: x right, y down, z forward; '
                             'world_to_cam: X_cam = R X_world + t; cam_to_world is its inverse',
        'frames': frames}, indent=1) + '\n', encoding='utf-8')
    fractions = [f['valid_depth_fraction'] for f in frames]
    return {'status': 'ok', 'versions': versions(), 'depth_map_type': kind,
            'frames_exported': len(frames), 'missing_depth_maps': len(missing),
            'depth_unit': unit, 'depth_scale': scale, 'pixels_dropped_out_of_range': dropped,
            'valid_depth_fraction_mean': round(float(np.mean(fractions)), 4),
            'median_depth_mean': round(float(np.mean(medians)), 3) if medians else None,
            'timing_s': {'export': round(time.monotonic() - start, 2)}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/mvs_known_pose.yaml')
    parser.add_argument('--run-name', required=True)
    parser.add_argument('--stages', default=','.join(STAGES),
                        help='comma-separated subset of prepare,stereo,export (in this order)')
    parser.add_argument('--device', choices=['auto', 'cpu', 'cuda'], default='auto',
                        help='device for feature extraction and matching (official_traj only)')
    args = parser.parse_args()
    stages = [s.strip() for s in args.stages.split(',') if s.strip()]
    if not stages or any(s not in STAGES for s in stages) or stages != sorted(stages, key=STAGES.index):
        parser.error(f'--stages must be a subset of {",".join(STAGES)} in that order')

    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    scene = str(cfg['scene_id'])
    source = pose_source(cfg)
    run_dir = ROOT / 'outputs' / args.run_name
    report_path = run_dir / 'report.json'
    if 'prepare' in stages and run_dir.exists():
        raise FileExistsError(f'Refusing to overwrite run: {show_path(run_dir)}')
    if 'prepare' not in stages and not report_path.is_file():
        raise FileNotFoundError(f'No prepared run at {show_path(run_dir)}; run the prepare stage first')
    report = (json.loads(report_path.read_text(encoding='utf-8')) if 'prepare' not in stages else
              {'run_name': args.run_name, 'scene_id': scene, 'pose_source': source, 'config': cfg,
               'config_file': show_path(args.config), 'stages': {}})
    for stage in stages:
        if report['stages'].get(stage, {}).get('status') == 'ok':
            raise FileExistsError(f'Stage {stage} already finished for {args.run_name}')

    device = getattr(pycolmap.Device, args.device)
    for stage in stages:
        print(f'== {stage}', flush=True)
        try:
            if stage == 'prepare' and source == 'official_traj':
                result = prepare_known_pose(cfg, run_dir, ROOT / 'data/raw' / scene, device)
            elif stage == 'prepare':
                result = prepare_sfm_model(cfg, run_dir)
            elif stage == 'stereo':
                result = stage_stereo(cfg, run_dir)
            else:
                result = stage_export(cfg, run_dir, scene)
        except Exception as exc:
            if run_dir.is_dir():
                report['stages'][stage] = {'status': f'failed: {type(exc).__name__}: {exc}',
                                           'versions': versions()}
                report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            raise
        report['stages'][stage] = result
        report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(result, indent=2), flush=True)


if __name__ == '__main__':
    main()
