# 手機 RGB 室內 3D 重建

目標：上傳多視角 RGB 照片，估計相機位置，分別產生可整合的網格與供展示的 3DGS。
開發資料先使用 ARKitScenes 的 RGB；自拍資料作完整應用驗收。

## 組員從這裡開始

- [專案快速導覽](docs/team-guide.md)：目標、架構、已完成工作、目前問題及閱讀順序。
- [第一階段實驗與決策](docs/sfm-stage.md)：真實結果、成功／失敗紀錄、設定與指令。
- [技術理解筆記](docs/learning-notes.md)：整理討論後的概念，供組員查閱。
- [每階段交付範本](docs/stage-template.md)：後續沿用同一格式，避免保存整份聊天紀錄。
- [RGB-D TSDF 保底線](docs/tsdf-stage.md)：官方 LiDAR 深度＋位姿 → TSDF 網格 → GLB → 網頁瀏覽。

**目前狀態：RGB → SfM 已可執行，360 張實驗仍分成兩塊；MVS、GLB、3DGS 及上傳網站尚未完成。**

![360 張實驗最大分塊的稀疏點雲與相機位置](docs/assets/sfm_dense_003.png)

上圖是 PCA 二維投影示意，橘色為相機中心；只顯示最大分塊，並在 PNG 中隱藏最遠 2% 點以便閱讀。
它不是完整房間、網格或 3DGS，尺度也未校正。使用 ARKitScenes RGB 建立，資料來源見階段報告。

**RGB-D 保底線：同場景以官方 LiDAR 深度與位姿完成 TSDF 網格（596 張影格、359,520 面），未對齊下與 ARKit 網格 F-score@5cm 0.958（點到網格面距離）；已輸出 GLB 與網頁檢視。雷射真值評估尚未進行。** 詳見 [TSDF 階段報告](docs/tsdf-stage.md)。

![TSDF 保底網格在網頁檢視頁的畫面](docs/assets/tsdf_baseline_002.jpg)

**MVS（只用 RGB 算深度）：同場景 vga 照片＋官方位姿在 Colab T4 跑完 PatchMatch，358 張深度圖和 LiDAR 比中位數誤差 2.5 cm、涵蓋 50% 像素；融合成網格後 F-score@5cm 0.536（相同時刻的 LiDAR 為 0.764）。目前只用到掃描前 60%。** 詳見 [MVS 階段報告](docs/mvs-stage.md)。

**只用照片（薪愷 SfM 位姿＋MVS 深度）：577 張涵蓋整段掃描，在 Colab L4 跑 1 小時 51 分；深度和 LiDAR 比中位數誤差 4.0 cm，網格 F-score@5cm 0.457（同位姿的 LiDAR 對照為 0.654）。主要錯誤來自窗戶和電視螢幕的倒影。** 詳見 [MVS 第二階段報告](docs/mvs-rgb1805-stage.md)。

## 使用專案環境

```bash
cd /root/module/final
source .venv/bin/activate
python --version
python scripts/check_environment.py
```

VS Code 已設定預設 interpreter 為 `${workspaceFolder}/.venv/bin/python`。
若既有視窗沒有切換，使用 `Python: Select Interpreter` 選取該路徑，再開新終端機。
後續 Python 套件一律使用這個環境的 `python -m pip` 安裝。
`.python/` 放置本專案下載的 Python；`.venv/` 不繼承系統 site-packages。

## 重建環境

```bash
UV_PYTHON_INSTALL_DIR="$PWD/.python" UV_CACHE_DIR="$PWD/.cache/uv" uv venv --python 3.10 --seed .venv
source .venv/bin/activate
python -m pip install torch==2.1.2 torchvision==0.16.2 --index-url https://download.pytorch.org/whl/cu118
python -m pip install -r requirements.txt -c constraints.txt
```

完整已安裝版本見 `requirements.lock.txt`。在相同 Python／平台重現套件時，使用：

```bash
python -m pip install -r requirements.lock.txt --extra-index-url https://download.pytorch.org/whl/cu118
python -m pip check
```

已加入 PyCOLMAP 3.11.1（COLMAP 核心的 Python 介面、CPU build），以及離線視覺化用的 Plotly。
獨立 `colmap` CLI、CUDA 編譯工具和 Nerfstudio/Splatfacto 尚未安裝；MVS、3DGS 未驗證。
GPU 基礎測試通過不代表 PyCOLMAP 使用 GPU；本階段 SfM 明確使用 CPU，最多 8 threads。

## 第一個 SfM baseline

```bash
source .venv/bin/activate
python scripts/prepare_scene.py --config configs/sfm_baseline.yaml
OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 python scripts/run_sfm.py --run-name my_sfm_001
python scripts/view_sfm.py outputs/my_sfm_001
```

`prepare_scene.py` 只下載 RGB，從 1,805 張 640×480 影像中依時間順序均勻抽取 180 張。
它保留原始 ZIP、來源 URL、SHA-256 和逐張影像 manifest。已有 prepared 目錄時不要重做準備；程式會拒絕覆寫。
資料來源：[ARKitScenes 官方下載程式](https://github.com/apple-aiml-research/ARKitScenes/blob/main/download_data.py)。

每次 `run_sfm.py` 必須使用新 run 名稱；輸出包含資料庫、完整設定、相機參數、各重建分塊的 COLMAP binary/text 模型與 PLY。
`report.json` 保存註冊率、點數、重投影誤差與時間；`resolved_options.txt` 保存 COLMAP 完整預設值。
`view_sfm.py` 產生不依賴 CDN 的 `overview.html`，下載後以瀏覽器開啟即可旋轉觀看；PNG 為 PCA 投影示意。

最大分塊只是按註冊照片數選出的預覽對象，各分塊座標與尺度獨立，不能直接拼在一起。
這些成果是稀疏點雲，不是完整房間網格，也沒有公尺尺度。
實驗結論、比較與後續工作見 [SfM 階段紀錄](docs/sfm-stage.md)。

## RGB-D TSDF 保底線（只需 CPU，Windows／Linux 皆可）

請另建 `.venv-tsdf`，不要裝進 SfM 用的 `.venv`：`requirements-tsdf.txt` 的 `requests` 版本與 Open3D 的相依套件（dash、flask 等）會改動 SfM 環境鎖定的版本。

```bash
python -m venv .venv-tsdf
source .venv-tsdf/bin/activate  # Windows：.venv-tsdf\Scripts\activate
python -m pip install -r requirements-tsdf.txt
python scripts/download_rgbd.py                           # 約 380 MB；已存在的檔案不重下，中斷的解壓會補齊
python scripts/run_tsdf.py --run-name tsdf_baseline_002   # 約 20 秒
python scripts/compare_to_arkit.py --run outputs/tsdf_baseline_002
python scripts/export_glb.py --input outputs/tsdf_baseline_002/mesh.ply --output outputs/tsdf_baseline_002/mesh_web.glb --up-axis z
python scripts/export_glb.py --input data/raw/47333462/47333462_3dod_mesh.ply --output outputs/tsdf_baseline_002/arkit_mesh_web.glb --up-axis z
python -m http.server 8765                                # 開 http://localhost:8765/web/
```

`open3d` 需固定 0.19.0（0.20.0 的 TSDF 會產出空網格）。`frames.json` 內有每張影格的 RGB／深度檔路徑、內參與 camera→world 位姿（OpenCV 慣例），可供 3DGS 使用。
網頁要顯示的模型列在 `web/models.json`，路徑相對於 `web/`；run 名稱改了就要同步修改，否則網頁會顯示「模型載入失敗」。

## MVS 深度圖（只用 RGB；PatchMatch 需要 CUDA，可用 Colab）

手機照片沒有深度，所以改用 COLMAP PatchMatch 從多張照片算深度，再丟進同一套 TSDF。
目前先用同場景的 vga_wide 照片（640x480，358 張）＋官方位姿（固定不動、公尺尺度），算深度時不讀 LiDAR；之後換成 SfM 的位姿即可接手機照片。

1. 在 Colab 開 `notebooks/mvs_known_pose_colab.ipynb`，執行階段選 T4 GPU，全部執行，下載 `mvs_known_pose_001.zip`。
2. 把 zip 解壓到專案根目錄（得到 `outputs/mvs_known_pose_001/export/`），然後：

```bash
python scripts/compare_depth.py --mvs-run outputs/mvs_known_pose_001      # 和同一時刻的 LiDAR 深度比較
python scripts/run_tsdf.py --frames-manifest outputs/mvs_known_pose_001/export/frames.json --run-name tsdf_mvs_001
python scripts/compare_to_arkit.py --run outputs/tsdf_mvs_001
# 公平對照：LiDAR 只用和 MVS 相同的時刻
python scripts/run_tsdf.py --run-name tsdf_lidar_same_frames_001 --same-frames-as outputs/mvs_known_pose_001/export/frames.json
```

**只用 RGB 的版本（薪愷的 SfM 模型 `handoff/rgb1805`）**：位姿和內參都來自 SfM，完全不讀資料集的深度、內參或軌跡；
1,730 張已定位照片每 3 張取 1 張（577 張），深度單位是 SfM 自己的單位，網格留在 SfM 座標系（和 3DGS 相同）。

1. 在 Colab 開 `notebooks/mvs_rgb1805_colab.ipynb`（執行階段選 L4 或 T4 GPU），全部執行，下載 `mvs_rgb1805_001.zip`。
2. 解壓到專案根目錄，然後：

```bash
# 評估用：用官方軌跡的相機中心求 SfM→ARKit 的相似轉換（尺度、旋轉、平移）；重建本身沒用到軌跡
python scripts/align_to_arkit.py --mvs-run outputs/mvs_rgb1805_001
python scripts/compare_depth.py --mvs-run outputs/mvs_rgb1805_001 --alignment outputs/mvs_rgb1805_001/alignment.json
# TSDF 留在 SfM 座標系；--alignment 只提供「每單位幾公尺」，讓 2 cm 體素等設定維持實際大小
python scripts/run_tsdf.py --frames-manifest outputs/mvs_rgb1805_001/export/frames.json --alignment outputs/mvs_rgb1805_001/alignment.json --run-name tsdf_rgb1805_001
python scripts/compare_to_arkit.py --run outputs/tsdf_rgb1805_001 --alignment outputs/mvs_rgb1805_001/alignment.json
python scripts/export_glb.py --input outputs/tsdf_rgb1805_001/mesh.ply --output outputs/tsdf_rgb1805_001/mesh_web.glb --up-axis z --alignment outputs/mvs_rgb1805_001/alignment.json
# 對照組（評估用，會讀 LiDAR）：同樣的影格和 SfM 位姿，只把深度換成 LiDAR，用來分開位姿誤差和深度誤差
python scripts/make_lidar_control.py --mvs-run outputs/mvs_rgb1805_001 --alignment outputs/mvs_rgb1805_001/alignment.json --output outputs/control_lidar_sfmpose_001
python scripts/run_tsdf.py --frames-manifest outputs/control_lidar_sfmpose_001/frames.json --alignment outputs/mvs_rgb1805_001/alignment.json --run-name tsdf_control_lidar_sfmpose_001
# 誤差位置分析（評估用）：哪些影格、哪些表面離 ARKit 網格很遠
python scripts/analyze_mvs_errors.py --mvs-run outputs/mvs_rgb1805_001 --control outputs/control_lidar_sfmpose_001 --alignment outputs/mvs_rgb1805_001/alignment.json --mesh outputs/tsdf_rgb1805_001/mesh.ply --output outputs/mvs_rgb1805_001/error_analysis.json
```

`scripts/subset_manifest.py` 可以依影像編號拿掉一段影格，做 what-if 比較。完整指令見 [MVS 第二階段報告](docs/mvs-rgb1805-stage.md)。

手機自拍的場景沒有官方軌跡，尺度要改用量得到長度的物體（例如桌寬）來定。

有 GPU 的 Linux 機器可直接 `pip install pycolmap-cuda12==4.2.1` 後執行 `python scripts/run_mvs.py --config <設定檔> --run-name <名稱>`。
筆記本內嵌 `run_mvs.py` 等檔案的副本，改過這些檔案要重跑 `python scripts/build_mvs_notebook.py`（兩本筆記本一起重建）。

## 環境決策與紀錄

- 系統 GPU：Tesla V100-PCIE-32GB，驅動 535.309.01，`nvidia-smi` 顯示 CUDA 12.2。
- 系統預裝 Python 3.12.3、PyTorch 2.13.0a0（CUDA 13.3）：實際 GPU 測試失敗，驅動不相容，編譯架構也缺少 V100 的 sm_70。
- 因此建立獨立 Python 3.10 + PyTorch 2.1.2/cu118，保留系統環境。
- 固定 NumPy 1.26.4，避免舊版 PyTorch 與 NumPy 2 的介面相容問題。
- 選擇依據：[Nerfstudio 安裝說明](https://docs.nerf.studio/quickstart/installation.html)、[PyTorch 版本說明](https://pytorch.org/get-started/previous-versions/)。
- 實際驗證結果見 `docs/environment-check.json`；此檔只有環境測試，沒有重建品質數據。
- 已完成資料下載及 CPU SfM baseline；尚無 MVS 網格、3DGS 訓練或上傳網站。

## 理解檢查

1. 啟用 `.venv` 後，如何確認執行的是哪個 Python？
2. 為什麼 `nvidia-smi` 看得到 GPU，不代表 PyTorch 一定能運算？
3. CUDA runtime 與編譯 CUDA 擴充所需的 toolkit 有什麼差別？
