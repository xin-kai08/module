"""Download the ARKitScenes raw assets listed in a config (TSDF or MVS).

Unlike prepare_scene.py (RGB only, for SfM), the default TSDF config fetches the
official LiDAR depth, confidence, intrinsics, camera trajectory and ARKit mesh;
configs/mvs_known_pose.yaml fetches the vga_wide images, intrinsics and trajectory.
Files go to data/raw/<scene>/ and are never overwritten.
"""
import argparse
import hashlib
import json
import shutil
import time
import zipfile

import requests
import yaml

from tsdf_common import ROOT, cli_path, require_file, show_path

BASE_URL = 'https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/raw'
LIMIT = 2_000_000_000


def sha256(path):
    hasher = hashlib.sha256()
    with path.open('rb') as inp:
        for chunk in iter(lambda: inp.read(1024 * 1024), b''):
            hasher.update(chunk)
    return hasher.hexdigest()


def download(url, target):
    partial = target.with_name(target.name + '.partial')
    total = 0
    start = time.monotonic()
    with requests.get(url, stream=True, timeout=(30, 120)) as response:
        response.raise_for_status()
        expected = int(response.headers.get('content-length', 0))
        if expected > LIMIT:
            raise ValueError(f'Asset exceeds the 2 GB download limit: {url}')
        with partial.open('wb') as out:
            for chunk in response.iter_content(1024 * 1024):
                out.write(chunk)
                total += len(chunk)
                if total > LIMIT:
                    raise ValueError(f'Asset exceeds the 2 GB download limit: {url}')
    if expected and total != expected:
        raise ValueError(f'Incomplete download: {total} != {expected} ({url})')
    partial.replace(target)
    return total, time.monotonic() - start


def extract_missing(zf, out_dir):
    """Extract members that are absent or have the wrong size (e.g. an interrupted run).

    Each file is written to a .partial name first and renamed when complete.
    Returns the number of files written.
    """
    base = out_dir.resolve()
    written = 0
    for info in zf.infolist():
        name = info.filename
        if info.is_dir() or name.startswith('__MACOSX/'):
            continue
        dest = (out_dir / name).resolve()
        if base not in dest.parents:
            raise ValueError(f'Unsafe path in archive: {name}')
        if dest.exists() and dest.stat().st_size == info.file_size:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name + '.partial')
        with zf.open(info) as src, partial.open('wb') as out:
            shutil.copyfileobj(src, out)
        partial.replace(dest)
        written += 1
    return written


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=cli_path, default=ROOT / 'configs/tsdf_baseline.yaml')
    args = parser.parse_args()
    cfg = yaml.safe_load(require_file(args.config).read_text(encoding='utf-8'))
    scene = str(cfg['scene_id'])
    raw_dir = ROOT / 'data/raw' / scene
    raw_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for pattern in cfg['assets']:
        name = pattern.format(scene=scene)
        url = f"{BASE_URL}/{cfg['split']}/{scene}/{name}"
        target = raw_dir / name
        if target.exists():
            print(f'skip (exists) {name}', flush=True)
        else:
            size, seconds = download(url, target)
            print(f'downloaded {name}: {size} bytes in {seconds:.1f}s', flush=True)
        record = {'asset': name, 'url': url, 'bytes': target.stat().st_size,
                  'sha256': sha256(target)}
        if name.endswith('.zip'):
            out_dir = raw_dir / 'extracted'
            with zipfile.ZipFile(target) as zf:
                members = [m for m in zf.namelist()
                           if not m.startswith('__MACOSX/') and not m.endswith('/')]
                record['members'] = len(members)
                record['example_member'] = members[0] if members else None
                written = extract_missing(zf, out_dir)
            print(f'extracted {name}: {written} file(s) written', flush=True)
            record['extracted_to'] = show_path(out_dir)
        records.append(record)
    # Merge by asset name, so running with another config (e.g. MVS) keeps earlier records.
    manifest = raw_dir / 'rgbd_download_manifest.json'
    merged = {}
    if manifest.exists():
        merged = {r['asset']: r for r in json.loads(manifest.read_text(encoding='utf-8'))['assets']}
    merged.update({r['asset']: r for r in records})
    manifest.write_text(json.dumps({'scene_id': scene, 'split': cfg['split'],
                                    'assets': list(merged.values())}, indent=2) + '\n',
                        encoding='utf-8')
    print(json.dumps(records, indent=2))


if __name__ == '__main__':
    main()
