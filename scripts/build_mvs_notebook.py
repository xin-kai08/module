"""Build the Colab notebooks in notebooks/ that run run_mvs.py on a GPU.

  mvs_known_pose_colab.ipynb  vga_wide photos + official poses (metric depth)
  mvs_rgb1805_colab.ipynb     the team's RGB-only SfM model handoff/rgb1805 (depth in SfM units)

Each notebook carries its own copy of the scripts it needs (one %%writefile cell per
file), so it does not depend on unmerged branches. Rebuild after changing any of
the embedded files:  python scripts/build_mvs_notebook.py
"""
import json

from tsdf_common import ROOT, show_path

REPO_URL = 'https://github.com/xin-kai08/module.git'
# main after PR #2 (handoff/rgb1805): the SfM model and image list the MVS run must match
HANDOFF_COMMIT = 'a5f814b8cc8dbe428accfec7e293e59e33c5704c'


def md(text):
    return {'cell_type': 'markdown', 'metadata': {}, 'source': text.strip('\n').splitlines(True)}


def code(text):
    return {'cell_type': 'code', 'metadata': {}, 'execution_count': None, 'outputs': [],
            'source': text.strip('\n').splitlines(True)}


def embedded(files):
    return [code(f'%%writefile {rel}\n' + (ROOT / rel).read_text(encoding='utf-8')) for rel in files]


def gpu_and_pycolmap():
    return [code("""
# 1. 確認有 GPU
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
"""), code("""
# 2. 安裝有 CUDA 的 pycolmap（PatchMatch 需要 CUDA）
!pip install -q pycolmap-cuda12==4.2.1 pyyaml requests
import pycolmap
print('pycolmap', pycolmap.__version__, '| CUDA:', pycolmap.has_cuda)
assert pycolmap.has_cuda, '沒有 CUDA：請確認執行階段類型選了 GPU，再重新執行這一格'
""")]


def download_cells(run, size):
    return [code(f"""
# 6. 打包並下載（export、sparse 模型與紀錄；不含 1 GB 以上的 MVS 工作區）
!cd /content/module && rm -f /content/{run}.zip && zip -qr /content/{run}.zip outputs/{run}/export outputs/{run}/sparse outputs/{run}/report.json outputs/{run}/selected_frames.json outputs/{run}/gpu.txt
!ls -lh /content/{run}.zip
from google.colab import files
files.download('/content/{run}.zip')
"""), md(f"""
**下載很慢或失敗時**：執行下面這格，把 zip（約 {size}）存到自己的 Google Drive（會要求授權存取 Drive），
再從 Drive 下載。全部執行時這格若出現 `mount failed`，代表沒有完成授權，不影響上面已下載的結果。
"""), code(f"""
# （選用）存到 Google Drive：我的雲端硬碟/module_mvs/
from google.colab import drive
drive.mount('/content/drive')
!mkdir -p /content/drive/MyDrive/module_mvs && cp /content/{run}.zip /content/drive/MyDrive/module_mvs/
!ls -lh /content/drive/MyDrive/module_mvs/
""")]


def known_pose():
    run = 'mvs_known_pose_001'
    cells = [md(f"""
# MVS 深度圖（Colab GPU）：場景 47333462，vga_wide 照片＋官方位姿

只用 **RGB 照片** 算深度（COLMAP PatchMatch），不讀 LiDAR；位姿用官方 `lowres_wide.traj`，所以深度是公尺。
本筆記本由 `scripts/build_mvs_notebook.py` 產生，程式與專案的 `scripts/run_mvs.py` 相同。

**使用方式**
1. 選單「執行階段 → 變更執行階段類型」選 **T4 GPU**（或 L4），按儲存。
2. 「執行階段 → 全部執行」，或由上往下逐格執行。Colab 若提示「這個筆記本不是由 Google 撰寫」，
   按「仍要執行」。除了最後選用的 Google Drive 那格，都不需要授權。
3. 最後一格會下載 `{run}.zip`（約 90 MB）。把它解壓到電腦上的專案資料夾（`module`），
   得到 `outputs/{run}/export/...`，再交給 TSDF：
   `python scripts/run_tsdf.py --frames-manifest outputs/{run}/export/frames.json --run-name tsdf_mvs_001`

**大約時間**：下載資料 1–3 分鐘、特徵與三角化約 1 分鐘、PatchMatch 約 85 分鐘（T4 上 358 張實測 84 分鐘）。
Colab 閒置太久會斷線，執行中請保持分頁開著。

**出錯時**：把錯誤訊息最後幾行截圖。若是特徵擷取在 GPU 上失敗，把第 5 格改成
`--device cpu --run-name mvs_known_pose_002` 再執行（同一個 run 名稱不會覆寫）。
""")] + gpu_and_pycolmap() + [code("""
# 3. 建立專案資料夾
!mkdir -p /content/module/scripts /content/module/configs
%cd /content/module
""")]
    cells += embedded(['scripts/tsdf_common.py', 'scripts/download_rgbd.py', 'scripts/run_mvs.py',
                       'configs/mvs_known_pose.yaml'])
    cells += [code("""
# 4. 下載 vga_wide 照片（約 670 MB）、內參與位姿
!python scripts/download_rgbd.py --config configs/mvs_known_pose.yaml
"""), code(f"""
# 5. MVS：prepare（特徵、配對、三角化）→ stereo（PatchMatch）→ export（深度 PNG）
!python scripts/run_mvs.py --config configs/mvs_known_pose.yaml --run-name {run}
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv > outputs/{run}/gpu.txt
""")]
    return 'notebooks/mvs_known_pose_colab.ipynb', cells + download_cells(run, '90 MB')


def rgb1805():
    run = 'mvs_rgb1805_001'
    cells = [md(f"""
# MVS 深度圖（Colab GPU）：薪愷的 RGB-only SfM 模型 `handoff/rgb1805`

位姿和內參都來自 `handoff/rgb1805/sparse/0`（只用照片算出的 SfM），深度用 COLMAP PatchMatch 從照片算。
**完全不讀資料集的深度、內參或軌跡。** 深度單位是 SfM 模型自己的單位（和公尺的比例未知），
座標系和 3DGS 相同。本筆記本由 `scripts/build_mvs_notebook.py` 產生。

**做了什麼**：1,730 張已定位照片中，每 3 張取 1 張（約 577 張、10 Hz），去畸變後跑 PatchMatch。

**使用方式**
1. 選單「執行階段 → 變更執行階段類型」選 **L4 GPU**（沒有就選 T4），按儲存。
2. 「執行階段 → 全部執行」。Colab 若提示「這個筆記本不是由 Google 撰寫」，按「仍要執行」。
   除了最後選用的 Google Drive 那格，都不需要授權。
3. 最後一格會下載 `{run}.zip`（約 150 MB）。把它解壓到電腦上的專案資料夾（`module`），
   得到 `outputs/{run}/...`，接著的步驟見 README 的「MVS 深度圖」一節。

**大約時間**：下載與排好照片 2–5 分鐘、準備工作區 1 分鐘、PatchMatch 在 T4 上約 2–2.5 小時
（依上次 358 張 84 分鐘推估）；L4 通常比較快，但還沒實測。PatchMatch 每分鐘會印一次進度。
執行中請保持分頁開著；Colab 斷線的話，整個重跑並把 run 名稱改成 `mvs_rgb1805_002`。

**出錯時**：把錯誤訊息最後幾行截圖。
""")] + gpu_and_pycolmap() + [code(f"""
# 3. 下載專案，固定在薪愷交接 SfM 模型的版本（main，PR #2 合併後）
!rm -rf /content/module && git clone -q {REPO_URL} /content/module
%cd /content/module
!git checkout -q {HANDOFF_COMMIT} && git log -1 --format='%h %s'
!ls -l handoff/rgb1805/sparse/0
""")]
    cells += embedded(['scripts/tsdf_common.py', 'scripts/run_mvs.py', 'configs/mvs_rgb1805.yaml'])
    cells += [code("""
# 4. 下載 vga_wide 照片（約 670 MB），照 SfM 的設定排好 1,805 張，再核對每張照片的雜湊
!python scripts/prepare_scene.py --config configs/sfm_rgb1805.yaml
!sha256sum --quiet -c handoff/rgb1805/images.sha256 && echo '1,805 張照片都和 SfM 用的完全相同'
"""), code(f"""
# 5. MVS：prepare（取子集、去畸變）→ stereo（PatchMatch，最久）→ export（深度 PNG）
!python scripts/run_mvs.py --config configs/mvs_rgb1805.yaml --run-name {run}
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv > outputs/{run}/gpu.txt
""")]
    return 'notebooks/mvs_rgb1805_colab.ipynb', cells + download_cells(run, '150 MB')


def main():
    for build in (known_pose, rgb1805):
        rel, cells = build()
        notebook = {'cells': cells, 'metadata': {
            'accelerator': 'GPU', 'colab': {'gpuType': 'T4', 'provenance': []},
            'kernelspec': {'display_name': 'Python 3', 'name': 'python3'},
            'language_info': {'name': 'python'}}, 'nbformat': 4, 'nbformat_minor': 0}
        output = ROOT / rel
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + '\n',
                          encoding='utf-8', newline='\n')
        print(f'wrote {show_path(output)} ({len(cells)} cells)')


if __name__ == '__main__':
    main()
