"""Create a local gallery for already-produced, uncalibrated RGB reconstructions."""

import argparse
import html
import json
import os
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=Path, nargs="+", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    cards = []
    for run in a.runs:
        manifest = json.loads((run / "manifest.json").read_text())
        stats = manifest["registration"]
        depth = manifest["depth"]
        metrics = manifest["metrics"]

        def link(name):
            return html.escape(
                os.path.relpath((run / name).resolve(), a.output.parent.resolve()),
                quote=True,
            )

        label = html.escape(run.name)
        cards.append(
            f"""<article><img src="{link('preview.jpg')}" alt="{label} 的重建視角"><div class="body"><h2>{label}</h2>
<p>本次 {stats['registered']} 個定位視角 · 深度有效比例 {depth['coverage']:.1%}<br>保留視角 PSNR {metrics['mean_psnr_db']:.2f} dB</p>
<p class="note">展示已重建區域；網格仍有破洞。不同相機解的數字不能直接比較。</p>
<nav><a href="{link('viewer.html')}">開啟 3DGS／網格漫遊</a><a href="{link('tour.mp4')}">觀看預覽影片</a>
<a href="{link('scene.glb')}" download>下載貼圖 GLB</a><a href="{link('scene.ply')}" download>下載 Gaussian PLY</a></nav></div></article>"""
        )
    a.output.write_text(
        """<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RGB 室內重建展示</title>
<style>body{margin:0;background:#101d24;color:#e5edf0;font:16px/1.6 system-ui,sans-serif}header,main{max-width:1160px;margin:auto;padding:28px}h1{font-size:32px;margin:0 0 8px}header p{max-width:850px;color:#bfccd4}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px;padding-top:0}article{background:#1b2d37;border:1px solid #334953;border-radius:16px;overflow:hidden}img{width:100%;aspect-ratio:4/3;object-fit:cover}.body{padding:20px}h2{font-size:19px;margin:0}p{color:#bfccd4}.note{font-size:14px}nav{display:flex;gap:10px;flex-wrap:wrap}a{color:#142b2a;background:#99e7ca;text-decoration:none;padding:8px 12px;border-radius:8px;font-size:14px}a:hover{background:#c3f5df}</style>
<header><h1>用 RGB 照片重建室內場景</h1><p>可觀看外觀，也能下載網格。這些是流程驗證成果，尚未完成真實 iPhone／完整房間驗收。所有距離都是 SfM 相對尺度，未校準公尺與垂直方向；請勿直接拿來量測。</p></header><main>"""
        + "".join(cards)
        + "</main></html>"
    )
    print(a.output)


if __name__ == "__main__":
    main()
