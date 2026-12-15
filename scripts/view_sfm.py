"""Export a standalone interactive SfM inspection page and a static overview."""
import argparse
import json
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
import pycolmap
from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('run_dir', type=Path)
    args = parser.parse_args()
    run = args.run_dir
    report = json.loads((run/'report.json').read_text())
    model = pycolmap.Reconstruction(str(run/'sparse'/str(report['best_model_id'])))
    points = list(model.points3D.values())
    xyz = np.array([p.xyz for p in points])
    rgb = np.array([p.color for p in points])
    # Keep the full PLY intact; only subsample the browser preview for responsiveness.
    indices = np.linspace(0, len(points)-1, min(len(points), 25000), dtype=int)
    names, centers = [], []
    for image in sorted(model.images.values(), key=lambda image: image.name):
        if image.has_pose:
            names.append(image.name)
            centers.append(image.projection_center())
    centers = np.array(centers)
    colors = [f'rgb({r},{g},{b})' for r, g, b in rgb[indices]]
    figure = go.Figure([
        go.Scatter3d(x=xyz[indices, 0], y=xyz[indices, 1], z=xyz[indices, 2], mode='markers',
                     marker={'size': 1.5, 'color': colors}, name='SfM sparse points', hoverinfo='skip'),
        go.Scatter3d(x=centers[:, 0], y=centers[:, 1], z=centers[:, 2], mode='markers+lines',
                     marker={'size': 3, 'color': '#ff8c32'}, line={'width': 2, 'color': '#ff8c32'},
                     name='Camera centers in image order', text=names, hoverinfo='text'),
    ])
    figure.update_layout(title=f'SfM: {len(centers)}/{report["input_images"]} cameras, {len(points)} points',
                         template='plotly_dark', scene={'aspectmode': 'data'},
                         margin={'l': 0, 'r': 0, 'b': 20, 't': 60},
                         annotations=[{'text': 'Arbitrary coordinates and scale; sparse points, not a mesh.',
                                       'xref': 'paper', 'yref': 'paper', 'x': 0, 'y': 0, 'showarrow': False}])
    figure.write_html(str(run/'overview.html'), include_plotlyjs=True, full_html=True)
    # An explicitly schematic PCA projection, useful without a browser or display server.
    median = np.median(xyz, axis=0)
    centered = xyz-median
    distances = np.linalg.norm(centered, axis=1)
    keep = distances <= np.quantile(distances, .98)
    _, _, axes = np.linalg.svd(centered[keep], full_matrices=False)
    p = centered @ axes[:2].T
    c = (centers-median) @ axes[:2].T
    all_xy = np.vstack((p[keep], c))
    low, high = all_xy.min(axis=0), all_xy.max(axis=0)
    scale = min(1120/max(high[0]-low[0], 1e-8), 650/max(high[1]-low[1], 1e-8))
    def pixel(v):
        return int(40+(v[0]-low[0])*scale), int(730-(v[1]-low[1])*scale)
    canvas = Image.new('RGB', (1200, 800), '#15191f')
    draw = ImageDraw.Draw(canvas)
    for point, color in zip(p[keep], rgb[keep]):
        draw.point(pixel(point), fill=tuple(int(v) for v in color))
    for i, center in enumerate(c):
        x, y = pixel(center)
        if i:
            draw.line([pixel(c[i-1]), (x, y)], fill='#bd702c', width=1)
        draw.ellipse((x-2, y-2, x+2, y+2), fill='#ff9c42')
    draw.text((20, 15), f'SfM: {len(centers)}/{report["input_images"]} cameras, {len(points)} sparse points', fill='white')
    draw.text((20, 35), 'Schematic PCA projection; 2% distant points hidden in this PNG only. Orange: cameras.', fill='white')
    draw.text((20, 55), 'Arbitrary scale. This is NOT a mesh or depth reconstruction.', fill='white')
    canvas.save(run/'overview.png')
    print(run/'overview.html')


if __name__ == '__main__':
    main()
