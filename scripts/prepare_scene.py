"""Download one ARKitScenes RGB asset and prepare a deterministic SfM subset.

Does not download or use ground-truth intrinsics, poses, depth or meshes.
"""
import argparse
import hashlib
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import requests
import yaml
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def timestamp(name):
    return float(Path(name).stem.rsplit('_', 1)[-1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, default=ROOT / 'configs/sfm_baseline.yaml')
    args = parser.parse_args()
    cfg = yaml.safe_load(args.config.read_text())
    scene = str(cfg['scene_id'])
    asset = cfg['asset']
    if asset not in {'lowres_wide', 'vga_wide', 'ultrawide'}:
        raise ValueError('Only RGB image assets are allowed')
    url = ('https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/'
           f"raw/{cfg['split']}/{scene}/{asset}.zip")
    archive = ROOT / 'data/raw' / scene / f'{asset}.zip'
    target = ROOT / 'data/prepared' / f'{scene}_{asset}_{cfg["max_frames"]}'
    if target.exists():
        raise FileExistsError(f'Refusing to overwrite prepared data: {target}')
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        partial = archive.with_suffix('.zip.partial')
        total = 0
        start = time.monotonic()
        with requests.get(url, stream=True, timeout=(30, 120)) as response:
            response.raise_for_status()
            expected = int(response.headers.get('content-length', 0))
            if expected > 2_000_000_000:
                raise ValueError('Asset exceeds the 2 GB download limit')
            with partial.open('wb') as out:
                for chunk in response.iter_content(1024 * 1024):
                    out.write(chunk)
                    total += len(chunk)
                    if total > 2_000_000_000:
                        raise ValueError('Asset exceeds the 2 GB download limit')
            if expected and total != expected:
                raise ValueError(f'Incomplete download: {total} != {expected}')
        partial.replace(archive)
        print(f'Downloaded {total} bytes in {time.monotonic()-start:.1f}s', flush=True)
    hasher = hashlib.sha256()
    with archive.open('rb') as inp:
        for chunk in iter(lambda: inp.read(1024 * 1024), b''):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    with zipfile.ZipFile(archive) as zf:
        names = sorted((n for n in zf.namelist() if n.lower().endswith(('.png', '.jpg', '.jpeg'))
                        and not n.startswith('__MACOSX/')), key=timestamp)
        if not names:
            raise ValueError('No RGB images in archive')
        count = min(int(cfg['max_frames']), len(names))
        indices = np.linspace(0, len(names)-1, count, dtype=int)
        image_dir = target / 'images'
        image_dir.mkdir(parents=True)
        manifest = []
        preview = Image.new('RGB', (4*240, 4*200), '#202020')
        draw = ImageDraw.Draw(preview)
        preview_indices = set(np.linspace(0, count-1, min(16, count), dtype=int).tolist())
        preview_slot = 0
        for sequence, index in enumerate(indices):
            name = names[int(index)]
            content = zf.read(name)
            output = image_dir / f'{sequence:04d}_{Path(name).name}'
            output.write_bytes(content)
            with Image.open(output) as image:
                image.load()
                record = {'filename': output.name, 'source': name, 'timestamp': timestamp(name),
                          'width': image.width, 'height': image.height,
                          'sha256': hashlib.sha256(content).hexdigest()}
                if sequence in preview_indices:
                    thumb = image.convert('RGB')
                    thumb.thumbnail((240, 174))
                    x, y = preview_slot % 4 * 240, preview_slot // 4 * 200
                    preview.paste(thumb, (x, y))
                    draw.text((x+4, y+178), f'{sequence}: {record["timestamp"]:.3f}s', fill='white')
                    preview_slot += 1
            manifest.append(record)
    report = {'url': url, 'archive_sha256': digest, 'total_rgb_frames': len(names),
              'selected_frames': count, 'selection': 'uniform index sampling in timestamp order',
              'config': cfg, 'frames': manifest}
    (target / 'manifest.json').write_text(json.dumps(report, indent=2)+'\n')
    preview.save(target / 'contact_sheet.jpg')
    print(json.dumps({'prepared': str(target), 'total': len(names), 'selected': count,
                      'resolution': [manifest[0]['width'], manifest[0]['height']]}, indent=2))


if __name__ == '__main__':
    main()
