# 手機 RGB 室內 3D 重建

目標：上傳多視角 RGB 照片，估計相機位置，分別產生可整合的網格與供展示的 3DGS。
開發資料先使用 ARKitScenes 的 RGB；自拍資料作完整應用驗收。

## 組員從這裡開始

- [專案快速導覽](docs/team-guide.md)：目標、架構、已完成工作、目前問題及閱讀順序。
- [第一階段實驗與決策](docs/sfm-stage.md)：真實結果、成功／失敗紀錄、設定與指令。
- [分塊診斷與補配對](docs/sfm-bridge-stage.md)：同樣 360 張照片，檢驗額外配對與接合線索。
- [技術理解筆記](docs/learning-notes.md)：整理討論後的概念，供組員查閱。
- [每階段交付範本](docs/stage-template.md)：後續沿用同一格式，避免保存整份聊天紀錄。

**目前狀態：RGB → SfM 已可執行。補配對候選最大分塊為 189/360，兩塊共用 20 張照片但尚未合併；原 baseline 保留。MVS、GLB、3DGS 及上傳網站尚未完成。**

![360 張實驗最大分塊的稀疏點雲與相機位置](docs/assets/sfm_dense_003.png)

上圖是 PCA 二維投影示意，橘色為相機中心；只顯示最大分塊，並在 PNG 中隱藏最遠 2% 點以便閱讀。
它不是完整房間、網格或 3DGS，尺度也未校正。使用 ARKitScenes RGB 建立，資料來源見階段報告。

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
