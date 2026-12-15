"""Run a COLMAP SfM baseline via PyCOLMAP and preserve every run separately."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sqlite3
import sys
import time
import traceback

import numpy as np
import pycolmap
import yaml

from sfm_pairs import add_subset_matches, cache_compatible

ROOT = Path(__file__).resolve().parents[1]


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False)+'\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, default=ROOT/'configs/sfm_baseline.yaml')
    parser.add_argument('--run-name', default=datetime.now(timezone.utc).strftime('sfm_%Y%m%dT%H%M%SZ'))
    parser.add_argument('--reuse-database', type=Path,
                        help='Reuse a previous run database with identical config and input frames')
    args = parser.parse_args()
    cfg = yaml.safe_load(args.config.read_text())
    if cfg['device'] != 'cpu' or cfg['camera_mode'] != 'SINGLE' or cfg['matching'] not in {
        'sequential', 'sequential_plus_subset_exhaustive'
    }:
        raise ValueError('Supported: CPU, SINGLE camera, sequential matching with optional subset supplement')
    prepared = ROOT/'data/prepared'/f'{cfg["scene_id"]}_{cfg["asset"]}_{cfg["max_frames"]}'
    manifest = json.loads((prepared/'manifest.json').read_text())
    if Path(args.run_name).name != args.run_name:
        raise ValueError('Run name must be one path component')
    output = ROOT/'outputs'/args.run_name
    output.mkdir(parents=True, exist_ok=False)
    (output/'config.yaml').write_text(args.config.read_text())
    write_json(output/'input_manifest.json', manifest)
    report = {'status': 'running', 'started_utc': datetime.now(timezone.utc).isoformat(),
              'command': [sys.executable, *sys.argv], 'config': cfg,
              'pycolmap_version': pycolmap.__version__, 'pycolmap_has_cuda': pycolmap.has_cuda,
              'python': platform.python_version(), 'input_images': manifest['selected_frames'],
              'used_provided_depth': False, 'used_provided_intrinsics': False,
              'used_provided_poses': False, 'timings_seconds': {}}
    write_json(output/'report.json', report)
    database = output/'database.db'
    image_dir = prepared/'images'
    start = time.monotonic()
    try:
        if args.reuse_database:
            previous_dir = args.reuse_database.resolve().parent
            previous_manifest = json.loads((previous_dir/'input_manifest.json').read_text())
            previous_cfg = yaml.safe_load((previous_dir/'config.yaml').read_text())
            previous_report = json.loads((previous_dir/'report.json').read_text())
            if previous_manifest != manifest or not cache_compatible(previous_cfg, cfg):
                raise ValueError('Cannot reuse database with changed inputs, features or baseline options')
            if previous_report['pycolmap_version'] != pycolmap.__version__:
                raise ValueError('Cannot reuse database from a different PyCOLMAP version')
            with sqlite3.connect(f'file:{args.reuse_database.resolve()}?mode=ro', uri=True) as source:
                with sqlite3.connect(database) as destination:
                    if source.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise ValueError('Source database integrity check failed')
                    source.backup(destination)
            report['database_reused_from'] = str(args.reuse_database)
        pycolmap.set_random_seed(cfg['seed'])
        extraction = pycolmap.SiftExtractionOptions()
        extraction.num_threads = cfg['num_threads']
        extraction.max_image_size = cfg['max_image_size']
        extraction.max_num_features = cfg['max_num_features']
        matching = pycolmap.SiftMatchingOptions()
        matching.num_threads = cfg['num_threads']
        pairs = pycolmap.SequentialMatchingOptions()
        pairs.overlap = cfg['sequential_overlap']
        pairs.quadratic_overlap = cfg['quadratic_overlap']
        pairs.loop_detection = cfg['loop_detection']
        mapping = pycolmap.IncrementalPipelineOptions()
        mapping.num_threads = cfg['num_threads']
        mapping.mapper.num_threads = cfg['num_threads']
        # Some options contain enums/sets, so retain their complete textual summaries.
        (output/'resolved_options.txt').write_text('\n\n'.join(
            f'{name}\n{options.summary()}' for name, options in
            [('extraction', extraction), ('matching', matching), ('pairs', pairs), ('mapping', mapping)]))
        print(f'RUN {output}', flush=True)
        stage = time.monotonic()
        pycolmap.extract_features(str(database), str(image_dir),
                                 camera_mode=pycolmap.CameraMode.SINGLE,
                                 camera_model=cfg['camera_model'], sift_options=extraction,
                                 device=pycolmap.Device.cpu)
        report['timings_seconds']['extraction'] = time.monotonic()-stage
        report['stage'] = 'matching'
        write_json(output/'report.json', report)
        stage = time.monotonic()
        pycolmap.match_sequential(str(database), sift_options=matching,
                                 matching_options=pairs, device=pycolmap.Device.cpu)
        report['timings_seconds']['matching'] = time.monotonic()-stage
        if cfg['matching'] == 'sequential_plus_subset_exhaustive':
            report['stage'] = 'supplemental_matching'
            write_json(output/'report.json', report)
            report['supplemental_matching'] = add_subset_matches(database, manifest, cfg, matching)
            report['timings_seconds']['supplemental_matching'] = report['supplemental_matching']['elapsed_seconds']
            write_json(output/'report.json', report)
        report['stage'] = 'mapping'
        with sqlite3.connect(database) as con:
            feature_counts = [row[0] for row in con.execute('SELECT rows FROM keypoints')]
            report['features'] = {'min': min(feature_counts), 'max': max(feature_counts),
                                  'mean': float(np.mean(feature_counts))}
            report['verified_pairs'] = con.execute(
                'SELECT COUNT(*) FROM two_view_geometries WHERE rows >= 15').fetchone()[0]
        write_json(output/'report.json', report)
        stage = time.monotonic()
        sparse = output/'sparse'
        sparse.mkdir()
        models = pycolmap.incremental_mapping(str(database), str(image_dir), str(sparse), options=mapping)
        report['timings_seconds']['mapping'] = time.monotonic()-stage
        if not models:
            raise RuntimeError('SfM produced no reconstruction; inspect matching and initialization logs')
        stats = []
        for key, model in models.items():
            model_dir = sparse/str(key)
            model.write(str(model_dir))
            model.write_text(str(model_dir))
            model.export_PLY(str(model_dir/'points.ply'))
            stats.append({'id': int(key), 'registered_images': model.num_reg_images(),
                          'points3D': model.num_points3D(),
                          'mean_reprojection_error_px': model.compute_mean_reprojection_error(),
                          'mean_track_length': model.compute_mean_track_length()})
        best_id = max(models, key=lambda k: models[k].num_reg_images())
        best = models[best_id]
        cameras = []
        for image in best.images.values():
            if not image.has_pose:
                continue
            camera = best.cameras[image.camera_id]
            cameras.append({'name': image.name, 'camera_id': image.camera_id,
                            'width': camera.width, 'height': camera.height,
                            'model': camera.model.name, 'params': camera.params.tolist(),
                            'T_camera_world_3x4': image.cam_from_world.matrix().tolist(),
                            'center_world': image.projection_center().tolist()})
        write_json(output/'cameras.json', cameras)
        registered = {c['name'] for c in cameras}
        report.update(status='completed', models=stats, best_model_id=int(best_id),
                      stage='finished',
                      registration_ratio=best.num_reg_images()/manifest['selected_frames'],
                      unregistered_images=[f['filename'] for f in manifest['frames']
                                           if f['filename'] not in registered],
                      scale='arbitrary; not meters', coordinate_system='COLMAP reconstruction frame')
        print(best.summary(), flush=True)
    except Exception as exc:
        report.update(status='failed', error=str(exc))
        (output/'error.txt').write_text(traceback.format_exc())
        raise
    finally:
        report['timings_seconds']['total'] = time.monotonic()-start
        write_json(output/'report.json', report)


if __name__ == '__main__':
    main()
