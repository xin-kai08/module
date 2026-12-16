"""Build notebooks/mvs_known_pose_colab.ipynb, which runs run_mvs.py on a Colab GPU.

The notebook carries its own copy of the scripts it needs (one %%writefile cell
per file), so it works without cloning the repository. Rebuild it after
changing any of FILES:  python scripts/build_mvs_notebook.py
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

只用 **RGB 照片** 算深度（COLMAP PatchMatch），不讀 LiDAR；位姿用官方 `lowres_wide.traj`，所以深度是公尺。
本筆記本由 `scripts/build_mvs_notebook.py` 產生，程式與專案的 `scripts/run_mvs.py` 相同。

**使用方式**
1. 選單「執行階段 → 變更執行階段類型」選 **T4 GPU**（或 L4），按儲存。
2. 「執行階段 → 全部執行」，或由上往下逐格執行。Colab 若提示「這個筆記本不是由 Google 撰寫」，
   按「仍要執行」。除了最後選用的 Google Drive 那格，都不需要授權。
3. 最後一格會下載 `{RUN}.zip`（約 150 MB）。把它解壓到電腦上的專案資料夾（`module`），
   得到 `outputs/{RUN}/export/...`，再交給 TSDF：
   `python scripts/run_tsdf.py --frames-manifest outputs/{RUN}/export/frames.json --run-name tsdf_mvs_001`

**大約時間**：下載資料 1–3 分鐘、特徵與三角化 1–5 分鐘、PatchMatch 10–30 分鐘。
Colab 閒置太久會斷線，執行中請保持分頁開著。

**出錯時**：把錯誤訊息最後幾行截圖。若是特徵擷取在 GPU 上失敗，把第 5 格改成
`--device cpu --run-name mvs_known_pose_002` 再執行（同一個 run 名稱不會覆寫）。
"""),
             code("""
# 1. 確認有 GPU
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
"""),
             code("""
# 2. 安裝有 CUDA 的 pycolmap（PatchMatch 需要 CUDA）
!pip install -q pycolmap-cuda12==4.2.1 pyyaml requests
import pycolmap
print('pycolmap', pycolmap.__version__, '| CUDA:', pycolmap.has_cuda)
assert pycolmap.has_cuda, '沒有 CUDA：請確認執行階段類型選了 GPU，再重新執行這一格'
"""),
             code("""
# 3. 建立專案資料夾
!mkdir -p /content/module/scripts /content/module/configs
%cd /content/module
""")]
    for rel in FILES:
        text = (ROOT / rel).read_text(encoding='utf-8')
        cells.append(code(f'%%writefile {rel}\n{text}'))
    cells += [
        code("""
# 4. 下載 vga_wide 照片（約 670 MB）、內參與位姿
!python scripts/download_rgbd.py --config configs/mvs_known_pose.yaml
"""),
        code(f"""
# 5. MVS：prepare（特徵、配對、三角化）→ stereo（PatchMatch）→ export（深度 PNG）
!python scripts/run_mvs.py --config configs/mvs_known_pose.yaml --run-name {RUN}
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv > outputs/{RUN}/gpu.txt
"""),
        code(f"""
# 6. 打包並下載（export、sparse 模型與紀錄；不含 1 GB 以上的 MVS 工作區）
!cd /content/module && rm -f /content/{RUN}.zip && zip -qr /content/{RUN}.zip outputs/{RUN}/export outputs/{RUN}/sparse outputs/{RUN}/report.json outputs/{RUN}/selected_frames.json outputs/{RUN}/gpu.txt
!ls -lh /content/{RUN}.zip
from google.colab import files
files.download('/content/{RUN}.zip')
"""),
        md("""
**下載很慢或失敗時**：執行下面這格，把 zip 存到自己的 Google Drive（會要求授權存取 Drive），
再從 Drive 下載。
"""),
        code(f"""
# （選用）存到 Google Drive：我的雲端硬碟/module_mvs/
from google.colab import drive
drive.mount('/content/drive')
!mkdir -p /content/drive/MyDrive/module_mvs && cp /content/{RUN}.zip /content/drive/MyDrive/module_mvs/
!ls -lh /content/drive/MyDrive/module_mvs/
"""),
    ]
    notebook = {'cells': cells, 'metadata': {
        'accelerator': 'GPU', 'colab': {'gpuType': 'T4', 'provenance': []},
        'kernelspec': {'display_name': 'Python 3', 'name': 'python3'},
        'language_info': {'name': 'python'}}, 'nbformat': 4, 'nbformat_minor': 0}
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + '\n', encoding='utf-8',
                      newline='\n')
    print(f'wrote {show_path(OUTPUT)} ({len(cells)} cells)')


if __name__ == '__main__':
    main()
