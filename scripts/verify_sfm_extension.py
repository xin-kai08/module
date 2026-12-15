"""Validate the real experiment's input preservation and baseline immutability."""
import argparse
import json
from pathlib import Path
import sqlite3

from diagnose_sfm import file_sha256


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline', type=Path, default=Path('outputs/sfm_dense_003'))
    parser.add_argument('--candidate', type=Path, default=Path('outputs/sfm_bridge_004'))
    parser.add_argument('--before', type=Path, default=Path('docs/sfm-bridge-before.json'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Refusing to overwrite verification: {args.output}')
    old, new = args.baseline, args.candidate
    before = json.loads(args.before.read_text())
    report = json.loads((new/'report.json').read_text())
    checks = {
        'completed': report['status'] == 'completed',
        'original_database_sha256_unchanged': file_sha256(old/'database.db') == before['database_sha256'],
        'identical_input_manifest': json.loads((old/'input_manifest.json').read_text()) == json.loads((new/'input_manifest.json').read_text()),
        'identical_existing_colmap_options': (old/'resolved_options.txt').read_text() == (new/'resolved_options.txt').read_text(),
    }
    tables = {}
    with sqlite3.connect(f'file:{(new/"database.db").resolve()}?mode=ro', uri=True) as con:
        con.execute('ATTACH DATABASE ? AS baseline', (f'file:{(old/"database.db").resolve()}?mode=ro',))
        for table in ('cameras', 'images', 'keypoints', 'descriptors', 'matches', 'two_view_geometries'):
            missing = con.execute(f'SELECT COUNT(*) FROM (SELECT * FROM baseline.{table} EXCEPT SELECT * FROM main.{table})').fetchone()[0]
            old_count = con.execute(f'SELECT COUNT(*) FROM baseline.{table}').fetchone()[0]
            new_count = con.execute(f'SELECT COUNT(*) FROM main.{table}').fetchone()[0]
            tables[table] = {'baseline_rows': old_count, 'candidate_rows': new_count,
                             'baseline_rows_missing_or_changed': missing}
            checks[f'{table}_baseline_rows_preserved'] = missing == 0
            if table in {'cameras', 'images', 'keypoints', 'descriptors'}:
                checks[f'{table}_row_count_unchanged'] = old_count == new_count
    supplemental = report['supplemental_matching']
    cfg = report['config']
    checks['within_image_budget'] = supplemental['selected_count'] <= cfg['supplemental_max_images']
    checks['within_pair_budget'] = supplemental['possible_subset_pairs'] <= cfg['supplemental_max_pairs']
    result = {'checks': checks, 'table_comparison': tables, 'passed': all(checks.values())}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
