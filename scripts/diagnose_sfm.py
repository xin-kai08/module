"""Inspect matching evidence against fixed reference reconstruction components."""
import argparse
from collections import Counter, deque
import hashlib
import json
from pathlib import Path
import sqlite3

import pycolmap

PAIR_BASE = 2147483647


def file_sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def diagnose(reference_run, database):
    reference_run, database = Path(reference_run), Path(database)
    with sqlite3.connect(f'file:{database.resolve()}?mode=ro', uri=True) as con:
        names = dict(con.execute('SELECT image_id,name FROM images'))
        inverse = {name: key for key, name in names.items()}
        groups, labels = {}, {}
        for path in sorted((reference_run/'sparse').iterdir()):
            if path.is_dir():
                model = pycolmap.Reconstruction(str(path))
                ids = {inverse[image.name] for image in model.images.values() if image.has_pose}
                groups[int(path.name)] = ids
                for image_id in ids:
                    labels.setdefault(image_id, set()).add(int(path.name))
        rows = list(con.execute('SELECT pair_id,rows,config FROM two_view_geometries'))
        features = dict(con.execute('SELECT image_id,rows FROM keypoints'))
        raw = dict(con.execute('SELECT pair_id,rows FROM matches'))
    adj = {image_id: [] for image_id in names}
    geometry = {}
    counts = Counter()
    cross = []
    configs = {int(value): key for key, value in pycolmap.TwoViewGeometryConfiguration.__members__.items()}
    for pair_id, inliers, config in rows:
        a, b = divmod(pair_id, PAIR_BASE)
        geometry[tuple(sorted((a, b)))] = (inliers, config)
        if inliers >= 15:
            adj[a].append(b)
            adj[b].append(a)
            counts[configs.get(config, str(config))] += 1
        if a in labels and b in labels and labels[a].isdisjoint(labels[b]):
            cross.append({'a': names[a], 'b': names[b], 'inliers': inliers,
                          'raw_matches_stored': raw.get(pair_id, 0),
                          'config': configs.get(config, str(config))})
    seen, components = set(), []
    for image_id in sorted(names):
        if image_id in seen:
            continue
        pending, members = [image_id], []
        seen.add(image_id)
        while pending:
            u = pending.pop()
            members.append(u)
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    pending.append(v)
        components.append({'size': len(members), 'reference_labels': dict(Counter(
            ','.join(map(str, sorted(labels.get(i, {-1})))) for i in members))})
    bridge = []
    ordered = sorted(groups, key=lambda k: len(groups[k]), reverse=True)
    if len(ordered) >= 2:
        start, goal = groups[ordered[0]], groups[ordered[1]]
        queue = deque(sorted(start))
        prev = {i: None for i in start}
        end = None
        while queue:
            u = queue.popleft()
            if u in goal:
                end = u
                break
            for v in sorted(adj[u]):
                if v not in prev:
                    prev[v] = u
                    queue.append(v)
        path = []
        while end is not None:
            path.append(end)
            end = prev[end]
        path.reverse()
        for a, b in zip(path, path[1:]):
            inliers, config = geometry[tuple(sorted((a, b)))]
            bridge.append({'a': names[a], 'b': names[b], 'inliers': inliers,
                           'config': configs.get(config, str(config))})
    return {
        'database': str(database), 'database_sha256': file_sha256(database),
        'reference_run': str(reference_run), 'reference_components': {str(k): len(v) for k, v in groups.items()},
        'images': len(names), 'attempted_pairs': len(rows),
        'verified_pairs_at_least_15': sum(n >= 15 for _, n, _ in rows),
        'verified_configs': dict(counts),
        'direct_cross_reference_pairs_tested': len(cross),
        'direct_cross_reference_pairs_verified': sum(p['inliers'] >= 15 for p in cross),
        'top_direct_cross_reference_pairs': sorted(cross, key=lambda p: p['inliers'], reverse=True)[:20],
        'matching_graph_components': sorted(components, key=lambda p: p['size'], reverse=True),
        'shortest_reference_bridge': bridge,
        'gap_feature_counts': [{'name': names[i], 'features': n} for i, n in sorted(features.items())
                               if 185 <= int(names[i].split('_')[0]) <= 205],
        'interpretation_limits': [
            'Graph edges with >=15 inliers can be planar/panoramic; connectivity does not prove usable 3D geometry.',
            'Zero stored matches does not prove zero candidate descriptor correspondences before filtering.',
            'Component labels always refer to the fixed reference run, not the new reconstruction.',
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reference-run', type=Path, default=Path('outputs/sfm_dense_003'))
    parser.add_argument('--database', type=Path, default=Path('outputs/sfm_dense_003/database.db'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Refusing to overwrite diagnostic report: {args.output}')
    report = diagnose(args.reference_run, args.database)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ('attempted_pairs', 'verified_pairs_at_least_15',
          'direct_cross_reference_pairs_verified', 'shortest_reference_bridge')}, indent=2))


if __name__ == '__main__':
    main()
