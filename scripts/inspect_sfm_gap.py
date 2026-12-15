"""Inspect selected frames around a registration gap without changing inputs."""
import argparse
import json
from pathlib import Path

import cv2
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('run_dir', type=Path)
    parser.add_argument('--start', type=int, default=188)
    parser.add_argument('--end', type=int, default=205)
    args = parser.parse_args()
    manifest = json.loads((args.run_dir/'input_manifest.json').read_text())
    cfg = manifest['config']
    image_dir = ROOT/'data/prepared'/f'{cfg["scene_id"]}_{cfg["asset"]}_{cfg["max_frames"]}'/'images'
    frames = manifest['frames'][args.start:args.end+1]
    canvas = Image.new('RGB', (4*240, ((len(frames)+3)//4)*205), '#202020')
    draw = ImageDraw.Draw(canvas)
    details = []
    for slot, frame in enumerate(frames):
        path = image_dir/frame['filename']
        gray = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        details.append(dict(frame, laplacian_variance=sharpness))
        with Image.open(path) as source:
            thumbnail = source.convert('RGB')
            thumbnail.thumbnail((240, 174))
        x, y = slot%4*240, slot//4*205
        canvas.paste(thumbnail, (x, y))
        draw.text((x+3, y+177), f'{args.start+slot}: {frame["timestamp"]:.3f}s', fill='white')
        draw.text((x+3, y+190), f'Laplacian variance {sharpness:.1f}', fill='white')
    canvas.save(args.run_dir/'gap_contact_sheet.jpg')
    (args.run_dir/'gap_frames.json').write_text(json.dumps(details, indent=2)+'\n')


if __name__ == '__main__':
    main()
