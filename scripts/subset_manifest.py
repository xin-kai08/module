"""Copy a frames.json (MVS export or LiDAR control) without some frames, for what-if TSDF runs.

Frames are dropped by image index: the leading number of the handoff image names
(e.g. 0943_47333462_<ts>.png -> 943). Paths in the copy point back to the original files,
so nothing is duplicated. The reason for the cut is recorded in the copy.

    python scripts/subset_manifest.py --manifest outputs/mvs_rgb1805_001/export/frames.json \
        --drop 943-991 --drop 1414-1480 --reason "..." --output outputs/<new>
"""
import argparse
import json
import os

from tsdf_common import cli_path, require_file, show_path


def index_range(text):
    first, _, last = text.partition('-')
    first, last = int(first), int(last or first)
    if first > last:
        raise argparse.ArgumentTypeError(f'empty range {text}')
    return first, last


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', type=cli_path, required=True)
    parser.add_argument('--drop', type=index_range, action='append', required=True,
                        help='image index range A-B (inclusive); repeat for more ranges')
    parser.add_argument('--reason', required=True, help='why these frames are dropped (recorded)')
    parser.add_argument('--output', type=cli_path, required=True, help='new directory for frames.json')
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Refusing to overwrite {show_path(args.output)}')
    data = json.loads(require_file(args.manifest).read_text(encoding='utf-8'))
    base = args.manifest.parent

    def dropped(frame):
        k = int(frame['name'].split('_', 1)[0])
        return any(a <= k <= b for a, b in args.drop)

    def rel(p):
        return os.path.relpath((base / p).resolve(), args.output.resolve()).replace(os.sep, '/')

    kept = [f for f in data['frames'] if not dropped(f)]
    for f in kept:
        require_file(base / f['rgb'])
        require_file(base / f['depth'])
    keep = [{**f, 'rgb': rel(f['rgb']), 'depth': rel(f['depth'])} for f in kept]
    if not keep:
        raise ValueError('Every frame would be dropped')
    data.update(frames=keep, subset_of=show_path(args.manifest),
                dropped_index_ranges=[f'{a}-{b}' for a, b in args.drop], subset_reason=args.reason)
    args.output.mkdir(parents=True)
    (args.output / 'frames.json').write_text(json.dumps(data, indent=1) + '\n', encoding='utf-8')
    print(json.dumps({'output': show_path(args.output), 'kept': len(keep),
                      'dropped': len(json.loads(args.manifest.read_text(encoding='utf-8'))['frames']) - len(keep)}))


if __name__ == '__main__':
    main()
