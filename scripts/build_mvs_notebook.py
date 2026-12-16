"""Build the standalone official-pose MVS Colab notebook.

Rebuild after changing FILES: python scripts/build_mvs_notebook.py
"""
import json
from tsdf_common import ROOT, show_path

RUN = 'mvs_known_pose_001'
FILES = ['scripts/tsdf_common.py', 'scripts/download_rgbd.py', 'scripts/run_mvs.py',
         'configs/mvs_known_pose.yaml']
OUTPUT = ROOT / 'notebooks/mvs_known_pose_colab.ipynb'

def md(text):
    return {'cell_type': 'markdown', 'metadata': {}, 'source': text.strip('\n').splitlines(True)}

def code(text):
    return {'cell_type': 'code', 'metadata': {}, 'execution_count': None, 'outputs': [],
            'source': text.strip('\n').splitlines(True)}

def main():
    cells = [md(f"""
# MVS 深度圖（Colab GPU）：場景 47333462，vga_wide 照片＋官方位姿

只用 **RGB 照片** 算深度，不讀 LiDAR；相機位姿使用官方 lowres_wide.traj，深度為公尺。
本筆記本由 scripts/build_mvs_notebook.py 產生，內嵌程式與專案一致。

1. 選「執行階段 → 變更執行階段類型」為 T4／L4 GPU，再由上往下執行。
2. **RUN、DEVICE、SAVE_TO_DRIVE 都只在第 3 步的設定格修改**；下游執行、紀錄、壓縮與下載共用同一組值。
3. 預設下載 {RUN}.zip，解壓至專案根目錄後，以 outputs/<實際 RUN>/export/frames.json 交給 TSDF。
4. 只有明確將 SAVE_TO_DRIVE 設成 True 才會啟動 Drive 授權與複製；預設全部執行不存入 Drive。

**GPU 特徵擷取失敗時**：在第 3 步設定格把 RUN 改成 mvs_known_pose_002、DEVICE 改成 cpu，
重新執行設定格及後面的格子。CPU 只用於 prepare；PatchMatch 仍需要 CUDA。
不要只改第 5 步命令。已完成階段的同名輸出不會被覆寫。

下載約 1–3 分鐘，特徵與三角化約 1–5 分鐘；PatchMatch 時間依 GPU、場景而異。
保持分頁開著，並檢查所有階段成功後再下載。
"""), code("""
# 1. 確認 GPU
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
"""), code("""
# 2. 安裝 CUDA PyCOLMAP
!pip install -q pycolmap-cuda12==4.2.1 pyyaml requests
import pycolmap
print('pycolmap', pycolmap.__version__, '| CUDA:', pycolmap.has_cuda)
assert pycolmap.has_cuda, '請先選 GPU 執行階段'
"""), code(f"""
# 3. 共用設定（備援時只改這裡）
from pathlib import Path
RUN = {RUN!r}
DEVICE = 'auto'  # GPU 特徵失敗時改 cpu，並更換 RUN
SAVE_TO_DRIVE = False
PROJECT = Path('/content/module')
for name in ('scripts', 'configs'):
    (PROJECT / name).mkdir(parents=True, exist_ok=True)
%cd /content/module
""")]
    for rel in FILES:
        cells.append(code(f'%%writefile {rel}\n{(ROOT / rel).read_text(encoding="utf-8")}'))
    cells += [code("""
# 4. 下載 RGB、官方內參與位姿
import subprocess, sys
subprocess.run([sys.executable, 'scripts/download_rgbd.py', '--config',
                'configs/mvs_known_pose.yaml'], cwd=PROJECT, check=True)
"""), code("""
# 5. 任一階段失敗就停止，不打包失敗的任務
subprocess.run([sys.executable, 'scripts/run_mvs.py', '--config',
                'configs/mvs_known_pose.yaml', '--run-name', RUN, '--device', DEVICE],
               cwd=PROJECT, check=True)
run_dir = PROJECT / 'outputs' / RUN
gpu_info = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total,driver_version',
                           '--format=csv'], check=True, capture_output=True, text=True)
(run_dir / 'gpu.txt').write_text(gpu_info.stdout)
"""), code("""
# 6. 驗證同一 RUN 的完成狀態，打包並下載
import json, zipfile
run_dir = PROJECT / 'outputs' / RUN
report = json.loads((run_dir / 'report.json').read_text())
assert report['run_name'] == RUN
assert all(report['stages'].get(s, {}).get('status') == 'ok'
           for s in ('prepare', 'stereo', 'export')), '任務未完成，不能打包'
archive = Path('/content') / f'{RUN}.zip'
paths = [run_dir / n for n in ('export', 'sparse', 'report.json', 'selected_frames.json', 'gpu.txt')]
assert all(p.exists() for p in paths), '缺少交付檔案'
with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
    for p in paths:
        for f in sorted(p.rglob('*')) if p.is_dir() else [p]:
            if f.is_file():
                z.write(f, f.relative_to(PROJECT))
print(archive, archive.stat().st_size, 'bytes')
from google.colab import files
files.download(str(archive))
"""), md("""
**選用 Drive 備份**：若要使用，先在第 3 步設定 SAVE_TO_DRIVE=True，
再執行下格；會要求授權。RUN 與 zip 名稱沿用前面的共用設定。
"""), code("""
# 7. 選用；預設不要求 Drive 授權
if SAVE_TO_DRIVE:
    import shutil
    from google.colab import drive
    assert archive.is_file()
    drive.mount('/content/drive')
    dest = Path('/content/drive/MyDrive/module_mvs')
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(archive, dest / archive.name)
    print(dest / archive.name)
else:
    print('未啟用 Drive 備份')
""")]
    notebook = {'cells': cells, 'metadata': {
        'accelerator': 'GPU', 'colab': {'gpuType': 'T4', 'provenance': []},
        'kernelspec': {'display_name': 'Python 3', 'name': 'python3'},
        'language_info': {'name': 'python'}}, 'nbformat': 4, 'nbformat_minor': 0}
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + '\n',
                      encoding='utf-8', newline='\n')
    print(f'wrote {show_path(OUTPUT)} ({len(cells)} cells)')

if __name__ == '__main__':
    main()
