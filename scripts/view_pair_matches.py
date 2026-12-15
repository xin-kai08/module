"""Draw verified feature matches for visual diagnosis; does not change matches."""
import argparse
from pathlib import Path
import sqlite3

import numpy as np
from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--images', type=Path, required=True)
    parser.add_argument('--a', required=True)
    parser.add_argument('--b', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    with sqlite3.connect(f'file:{args.database.resolve()}?mode=ro', uri=True) as con:
        lookup = {name: key for key, name in con.execute('SELECT image_id,name FROM images')}
        a, b = lookup[args.a], lookup[args.b]
        first, second = sorted((a, b))
        row = con.execute('SELECT rows,cols,data FROM two_view_geometries WHERE pair_id=?',
                          (first*2147483647+second,)).fetchone()
        if row is None or row[0] == 0:
            raise ValueError('No verified correspondences for this pair')
        matches = np.frombuffer(row[2], dtype=np.uint32).reshape(row[:2]).copy()
        if a != first:
            matches = matches[:, ::-1]
        keypoints = []
        for image_id in (a, b):
            n, cols, data = con.execute('SELECT rows,cols,data FROM keypoints WHERE image_id=?', (image_id,)).fetchone()
            keypoints.append(np.frombuffer(data, dtype=np.float32).reshape(n, cols)[:, :2])
    with Image.open(args.images/args.a) as image:
        left = image.convert('RGB')
    with Image.open(args.images/args.b) as image:
        right = image.convert('RGB')
    canvas = Image.new('RGB', (left.width+right.width, max(left.height, right.height)+50), '#202020')
    canvas.paste(left, (0, 50))
    canvas.paste(right, (left.width, 50))
    draw = ImageDraw.Draw(canvas)
    draw.text((10, 5), f'{len(matches)} geometrically verified correspondences; visual check is still required', fill='white')
    draw.text((10, 25), args.a, fill='white')
    draw.text((left.width+10, 25), args.b, fill='white')
    for i, (ia, ib) in enumerate(matches):
        x, y = keypoints[0][ia]
        u, v = keypoints[1][ib]
        p, q = (float(x), float(y)+50), (float(u)+left.width, float(v)+50)
        color = ((i*67+100)%256, (i*131+130)%256, (i*199+160)%256)
        draw.line((p, q), fill=color, width=1)
        for px, py in (p, q):
            draw.ellipse((px-3, py-3, px+3, py+3), outline=color, width=2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(args.output)
    print(args.output)


if __name__ == '__main__':
    main()
