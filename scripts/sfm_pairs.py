"""Add bounded extra pair comparisons while preserving cached baseline rows."""
from pathlib import Path
import sqlite3
import time

import numpy as np
import pycolmap

PAIR_BASE = 2147483647


def cache_compatible(previous, current):
    """Only the pair-supplement strategy may differ when sharing a database."""
    def unchanged(cfg):
        return {k: v for k, v in cfg.items() if k != 'matching' and not k.startswith('supplemental_')}
    modes = {'sequential', 'sequential_plus_subset_exhaustive'}
    return previous.get('matching') in modes and current.get('matching') in modes and unchanged(previous) == unchanged(current)


def add_subset_matches(database, manifest, cfg, sift_options):
    database = Path(database)
    frames = manifest['frames']
    first, last = cfg['supplemental_frame_window']
    if not 0 <= first <= last < len(frames):
        raise ValueError('Supplemental window is outside the input manifest')
    count = cfg['supplemental_global_frames']
    if not 0 <= count <= len(frames):
        raise ValueError('Invalid supplemental global frame count')
    indices = set(range(first, last+1))
    indices.update(np.linspace(0, len(frames)-1, count, dtype=int).tolist())
    selected_names = [frames[i]['filename'] for i in sorted(indices)]
    possible_pairs = len(indices)*(len(indices)-1)//2
    if len(indices) > cfg['supplemental_max_images'] or possible_pairs > cfg['supplemental_max_pairs']:
        raise ValueError('Supplemental matching exceeds the configured budget')
    subset = database.parent/'supplement.db'
    if subset.exists():
        raise FileExistsError(f'Refusing to overwrite {subset}')
    with sqlite3.connect(database) as con:
        if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Baseline copy integrity check failed')
        lookup = {name: image_id for image_id, name in con.execute('SELECT image_id,name FROM images')}
        selected_ids = sorted(lookup[name] for name in selected_names)
        before_pairs = {row[0] for row in con.execute('SELECT pair_id FROM two_view_geometries')}
        with sqlite3.connect(subset) as sub:
            con.backup(sub)
    # Match the same stored descriptors and camera priors; only reduce the image
    # list in a separate database so the native exhaustive matcher stays bounded.
    placeholders = ','.join('?' for _ in selected_ids)
    with sqlite3.connect(subset) as sub:
        sub.execute('PRAGMA foreign_keys=OFF')
        for table in ('matches', 'two_view_geometries'):
            sub.execute(f'DELETE FROM {table} WHERE (pair_id / {PAIR_BASE}) NOT IN ({placeholders}) '
                        f'OR (pair_id % {PAIR_BASE}) NOT IN ({placeholders})', selected_ids+selected_ids)
        for table in ('keypoints', 'descriptors', 'images'):
            sub.execute(f'DELETE FROM {table} WHERE image_id NOT IN ({placeholders})', selected_ids)
    options = pycolmap.ExhaustiveMatchingOptions()
    start = time.monotonic()
    pycolmap.match_exhaustive(str(subset), sift_options=sift_options,
                             matching_options=options, device=pycolmap.Device.cpu)
    elapsed = time.monotonic()-start
    with sqlite3.connect(database) as con:
        con.execute('ATTACH DATABASE ? AS supplement', (str(subset.resolve()),))
        # Existing rows, including failed baseline pairs, are never overwritten.
        con.execute('INSERT OR IGNORE INTO main.matches SELECT * FROM supplement.matches')
        con.execute('INSERT OR IGNORE INTO main.two_view_geometries SELECT * FROM supplement.two_view_geometries')
        after = list(con.execute('SELECT pair_id,rows FROM main.two_view_geometries'))
    added = [(pid, n) for pid, n in after if pid not in before_pairs]
    return {
        'strategy': 'exhaustive within a fixed subset; merge only new rows into full input database',
        'selected_input_indices': sorted(indices), 'selected_images': selected_names,
        'selected_count': len(indices), 'possible_subset_pairs': possible_pairs,
        'added_pairs': len(added), 'added_verified_pairs_at_least_15': sum(n >= 15 for _, n in added),
        'elapsed_seconds': elapsed, 'matcher_options': options.summary(),
        'full_reconstruction_input_count': len(frames), 'subset_database': str(subset),
        'baseline_rows_overwritten': False,
    }
