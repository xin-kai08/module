# 手機 RGB 室內 3D 重建

目標：一般iPhone拍照片／影片，上傳網頁後產生可匯入的三角網格與可觀看的3DGS。開發先使用ARKitScenes RGB，手機主流程不需要LiDAR或官方位姿。

## 本階段結案狀態

**已完成模組化重建原型、可展示／匯出的成果與受控品質實驗；整間房間可靠重建及真實iPhone驗收尚未完成。** 使用者決定本階段到此結束，暫停新增實驗；下方解法只作備忘，不自動開工。

先看[完整階段總結與交付清單](docs/stage-summary.md)，再看[PR #12本次七項交付](docs/mvs-comparison-stage.md)。PR #11／#12已由使用者合併；新增模型下載包位於PR #13，待使用者審查合併。

```text
照片／影片 → 上傳排隊 → 抽幀／整理 → SfM相機與稀疏點 → MVS深度
                                               ├→ TSDF → Mesh／GLB
                                               └→ 3DGS
                                                   ↓
                                    Viewer／下載／預覽圖片與影片
```

兩條下游在單GPU依序運算；3DGS另使用RGB、相機與SfM點。正式網站預設仍是自製PyTorch PatchMatch；本輪COLMAP CUDA是已驗證的研究／外部深度接手線，沒有自動取代網站預設。

## 已完成什麼

| 項目 | 目前狀態 |
|---|---|
| 網頁原型 | 照片／可解碼影片上傳、單工作排隊、進度、成果下載；歷史小型上傳案例跑通，真實iPhone未驗收 |
| 模組化流程 | 從頭跑、分段執行、resume、既有SfM／MVS工作區匯入；檢查來源hash、相機、深度格式與依賴 |
| 重建與展示 | RGB→SfM→MVS→TSDF／3DGS→GLB／Viewer；GLB獨立讀取與Viewer操作驗證通過 |
| 品質實驗 | 四組取樣／SfM／過濾／雷射對照、白牆診斷、來源選擇／比對區塊與成熟MVS比較；失敗紀錄保留 |
| 最新驗證 | 40項CPU回歸、262份成熟深度正式接手、新10000步GS、3份GLB與完整Viewer通過；不等於整房品質通過 |

## 現在可以交付什麼

**實際模型與簡報素材已納入本發布分支：[artifacts/mvs-002-final](artifacts/mvs-002-final/README.md)。** GLB、網格、預覽圖／影片與指標直接使用一般Git；大型Gaussian與Viewer以無損gzip分卷保存在一般Git，執行`python artifacts/mvs-002-final/restore.py`即可還原並核對SHA256，不需Git LFS或重建；模型來源／內容不變，不只提供圖片。


最新成品在`/root/.codex/worktrees/mvs-comparison/module/outputs/mvs-comparison/FINAL`。

| 檔案／內容 | 用途與交付方式 |
|---|---|
| `viewer.html` | 單檔自含網格／3DGS，可下載到本機瀏覽展示 |
| `scene.glb` | 內嵌貼圖的三角網格，可匯入一般3D引擎；有缺洞、相對尺度 |
| `mesh.ply`／Gaussian `scene.ply` | 前者是網格幾何，後者需支援3DGS的渲染器，不能混用 |
| `preview.jpg`／`tour.mp4` | 簡報與成果預覽，不代表任意自由視角的品質 |
| 完整工作區與`workspace.json`／`mvs.npz`／相機紀錄 | 組內接續，依[分段接口](docs/staged-reconstruction.md)交付並驗證；不是任意第三方模型都可直接匯入 |
| 程式、圖表、設定、實驗報告 | 程式與展示模型已交付GitHub（大檔用普通Git無損分卷，附還原程式）；原始資料、完整續跑中間檔與venv仍另外取得 |

最新同條件MVS比較：近似F@5cm **.323→.365**、雷射5cm召回 **21.46%→25.66%**，三項開發門檻通過；表面NN均值 **4.73→4.90cm**略退步。固定白牆有效深度仍為 **0%**，鍵盤區域改善，不能宣稱整房重建完成。新GS保留視角PSNR27.70dB也不代表幾何完整。見[比較圖](docs/assets/mvs-comparison/comparison.png)與[完整數據](docs/mvs-comparison-stage.md)。

## 尚有問題（括號內為未驗證方向）

- 白牆／低紋理表面仍缺深度與網格。（固定SfM比較其他深度方法；平面先驗若用於補全，明示哪些是推估表面）
- SfM在部分自建流程仍分塊，尚未完成所有區域連接。（補拍過渡／回訪視角，核對共同觀測與幾何，再驗證對齊）
- 模型不是通用公尺尺度，跨組座標也未保證。（用已知尺寸／控制點標定，對相機、點、網格與GS一致變換）
- 真實iPhone影片、HEIC與手機展示效能未完整驗收。（先用支援格式小區域從網站實測，再擴整房；有需要再做解碼適配與壓縮）
- 成熟MVS尚未成為網站可選／預設引擎。（若要採用，另做backend設定、環境與完整上傳回歸；現有研究成果可正式分段接手）
- 網格仍非水密，雷射參考也有部分覆蓋／配準限制。（同時檢查錯面與缺洞、補更獨立參考；不單用面數／有效率或PSNR判定成功）
- 公開多人部署與缺洞下的完整碰撞體驗未驗收。（需求確定後另做工作隔離、負載／手機與缺洞操作測試）

各問題的證據、限制與候選成本見[階段總結](docs/stage-summary.md)。本次只做結案文件；未啟動括號裡的工作，未更換正式預設。

## 文件與歷史實驗入口

- [實際模型／簡報素材下載](artifacts/mvs-002-final/README.md)、[模型發布七項交付](docs/model-delivery-stage.md)
- [階段總結／成果清單／問題與候選方向](docs/stage-summary.md)
- [共同流程與接口](docs/project-plan.md)、[Agent接手規範](docs/agent-handoff.md)、[工作登記](docs/work-register.md)
- [分段執行與接手](docs/staged-reconstruction.md)、[RGB API／上傳說明](docs/reconstruction-api.md)
- [PR #8分段化與場景驗證](docs/staged-reconstruction-stage.md)
- [PR #10四組品質實驗](docs/quality-experiments-stage.md)
- [PR #11缺洞診斷與兩項負結果](docs/mesh-improvement-stage.md)
- [PR #12成熟MVS比較與七項交付](docs/mvs-comparison-stage.md)、[獨立環境／適配](docs/mvs-comparison-environment.md)

下方保留執行與早期研究說明；歷史數字不可與不同相機、尺度或照片清單的最新成果直接排名。**Agent只能建立／更新PR，使用者自行合併；本階段已停止新增實驗。**

## 執行完整重建

[RGB 重建與網頁 API 串接說明](docs/reconstruction-api.md) 包含環境、命令列與上傳範例。需要 Linux、Python 3.10 和支援 CUDA 11.8 的 NVIDIA GPU，影片輸出需要 ffmpeg。
請另建一個環境安裝正式流程的套件，它和下方第一階段 SfM 的 `.venv` 不同：

```bash
python3.10 -m venv .venv-recon
source .venv-recon/bin/activate
python -m pip install -r requirements-reconstruction.txt
python reconstruct.py --input data/room/images --output outputs/my_room
python -m uvicorn server:app --host 127.0.0.1 --port 8000 --workers 1
```

`reconstruct.py` 重建一個場景，`--input` 請換成自己的照片資料夾或影片；`uvicorn` 啟動上傳測試頁，兩者可以單獨使用。

此環境固定 setuptools 75.8.0，因 PyTorch 2.1.2 載入 gsplat CUDA 時仍需要 pkg_resources。 若用 uv 安裝，使用 `uv pip install --index-strategy unsafe-best-match -r requirements-reconstruction.txt`，讓官方 PyPI 與 PyTorch 索引採用和 pip 相同的選版方式；uv 預設可能只查到 PyTorch 索引的舊 setuptools。完成狀態只表示產物齊全，仍須檢查定位比例、網格缺口與自拍資料畫質。

| 流程 | 環境 | 資料與用途 |
|---|---|---|
| 第一階段 SfM | `.venv`，PyCOLMAP 3.11.1 | 保存原 baseline、抽樣及補配對實驗 |
| 正式 RGB 後端 | `.venv-recon`，PyCOLMAP 3.11.1／gsplat | RGB→SfM→自製 PatchMatch→TSDF／3DGS→上傳成果 |
| 官方深度 TSDF／評估 | `.venv-tsdf`，Open3D 0.19.0 | LiDAR 保底或毫米深度 manifest 的融合與比較 |
| COLMAP CUDA MVS獨立工具 | `.venv-mvs`，PyCOLMAP 4.2.1 CUDA | 本輪同SfM研究接手已於V100驗證；官方位姿線是另一種輸入／尺度，不能混用 |

三條研究／產品流程可共存在儲存庫中；其深度檔案與座標不會因合併程式而自動互通。接口與驗證見 [整合交付](docs/integration-stage.md)。

## 系統流程

使用者上傳照片或影片，後端算出相機位置和 3D 模型，網頁再顯示結果。

```text
網頁上傳照片／影片
      │  POST /jobs
      ▼
後端排隊，一次處理一個工作                     server.py
      │
 1. 整理影像   抽影格、挑清楚的、去除近似重複     recon/inputs.py
      │
 2. SfM        算出每張照片的位置和稀疏 3D 點     recon/sfm.py
      │
 3. MVS        算出每張照片的深度，過濾不可靠處   recon/geometry.py、recon/stereo.py
      │
 4. TSDF       把深度融合成網格                   recon/geometry.py
      │
 5. 3DGS 訓練  由稠密點開始，學出逼真外觀         recon/train.py
      │
 6. 匯出       貼圖、Viewer、PLY、影片            recon/texture.py、recon/export.py
      │
      ▼
網頁查詢進度，完成後顯示 Viewer 並提供下載
```

第 1 到 6 步由 `reconstruct.py` 依序執行。網格和 3DGS 使用同一組相機座標，所以位置會對齊。

| 輸出 | 用途 |
|---|---|
| `viewer.html` | 可離線開啟的 3D 檢視器，顯示 3DGS，並用網格避免穿牆 |
| `scene.glb` | 有貼圖的網格，供 Blender、Unity、Three.js 使用 |
| `scene.ply` | 3DGS 模型，需用支援 3DGS 的軟體開啟 |
| `preview.jpg`、`tour.mp4` | 縮圖與短片 |
| `manifest.json` | 定位張數、深度比例、畫質分數等統計 |

目前限制：

- 沒拍到或角度太少的地方會模糊或缺塊，白牆的網格容易有破洞。
- 尺度是相對值，不是公尺，模型方向也不保證直立。
- 尚未用真實手機影片測試。
- API 沒有登入和流量限制，不可直接公開到網際網路。

## 檔案說明

### 正式流程

| 檔案 | 做什麼 |
|---|---|
| `server.py` | 網頁 API：接收上傳、排隊、回報進度、提供下載 |
| `reconstruct.py` | 主程式，依序執行所有步驟；也可直接用命令列執行 |
| `recon/inputs.py` | 讀取照片或影片，挑選影格並統一尺寸 |
| `recon/sfm.py` | 特徵擷取、照片配對、相機定位 |
| `recon/geometry.py` | 影像去畸變、準備深度計算、TSDF 融合成網格 |
| `recon/stereo.py` | PatchMatch 深度估計與多視角一致性過濾 |
| `recon/train.py` | 3DGS 訓練與畫質評分 |
| `recon/texture.py` | 展開 UV、把照片烘焙成貼圖、輸出 GLB |
| `recon/export.py` | 輸出 PLY、Viewer、縮圖和影片 |
| `recon/viewer.html` | Viewer 的網頁範本 |
| `recon/upload.html` | 上傳測試頁，供串接參考，不是正式網站 |
| `recon/glb.py` | 舊版的頂點色 GLB 匯出，供既有成果補匯出 |
| `requirements-reconstruction.txt` | 正式流程需要的套件 |

### 測試與實驗

| 檔案 | 做什麼 |
|---|---|
| `scripts/check_rgb_upload.py` | 測試影片上傳到完成的整個流程，需先備妥 `data/room/images` |
| `scripts/check_viewer.py` | 用無頭瀏覽器測試 Viewer 操作，需另裝 Playwright |
| `scripts/ablation_room.py` | 比較不同 3DGS 訓練設定 |
| `scripts/ablation_mvs.py` | 深度估計的實驗版本 |
| `scripts/ablation_mesh.py` | 網格與深度評分 |
| `scripts/ablation_export.py` | 匯出實驗結果；會讀取本機 `outputs/` 的舊版 Viewer，只有 clone 無法執行 |
| `scripts/prepare_scene.py`、`run_sfm.py`、`view_sfm.py` | 第一階段的資料準備、SfM 和檢視 |
| `scripts/sfm_pairs.py`、`diagnose_sfm.py`、`inspect_sfm_gap.py`、`compare_sfm_geometry.py`、`verify_sfm_extension.py`、`view_pair_matches.py` | 第一階段的補配對與分塊診斷 |
| `scripts/check_environment.py` | 檢查 Python 與 GPU 環境 |
| `configs/` | 第一階段 SfM 的設定檔 |

### 文件

| 檔案 | 內容 |
|---|---|
| `docs/reconstruction-api.md` | **網頁組先看這份**：API、JavaScript 範例、檔案格式、測試結果 |
| `docs/ablation-room.md` | 各項改動是否有效的實驗報告 |
| `docs/room-rgb.md`、`docs/v4-room.md` | 較早的客廳與臥室實驗紀錄，其中部分腳本未收錄 |
| `docs/team-guide.md`、`docs/sfm-stage.md`、`docs/sfm-bridge-stage.md` | 第一階段的導覽與報告 |
| `docs/learning-notes.md` | 名詞與觀念筆記 |

照片、模型、輸出結果和虛擬環境（`data/`、`outputs/`、`.venv/`）不放進 Git，需另外取得或自行產生。

## 組員從這裡開始

- [專案快速導覽](docs/team-guide.md)：目標、架構、已完成工作、目前問題及閱讀順序。
- [第一階段實驗與決策](docs/sfm-stage.md)：真實結果、成功／失敗紀錄、設定與指令。
- [分塊診斷與補配對](docs/sfm-bridge-stage.md)：同樣 360 張照片，檢驗額外配對與接合線索。
- [技術理解筆記](docs/learning-notes.md)：整理討論後的概念，供組員查閱。
- [每階段交付範本](docs/stage-template.md)：後續沿用同一格式，避免保存整份聊天紀錄。
- [RGB-D TSDF 保底線](docs/tsdf-stage.md)：官方 LiDAR 深度＋位姿 → TSDF 網格 → GLB → 網頁瀏覽。

目前已串接 RGB、SfM、MVS、TSDF、3DGS 和離線 Viewer。以下 360 張照片等舊紀錄僅供對照。

![360 張實驗最大分塊的稀疏點雲與相機位置](docs/assets/sfm_dense_003.png)

上圖是 PCA 二維投影示意，橘色為相機中心；只顯示最大分塊，並在 PNG 中隱藏最遠 2% 點以便閱讀。
它不是完整房間、網格或 3DGS，尺度也未校正。使用 ARKitScenes RGB 建立，資料來源見階段報告。

**RGB-D 保底線：同場景以官方 LiDAR 深度與位姿完成 TSDF 網格（596 張影格、359,520 面），未對齊下與 ARKit 網格 F-score@5cm 0.958（點到網格面距離）；已輸出 GLB 與網頁檢視。雷射真值評估尚未進行。** 詳見 [TSDF 階段報告](docs/tsdf-stage.md)。

![TSDF 保底網格在網頁檢視頁的畫面](docs/assets/tsdf_baseline_002.jpg)

**MVS（只用 RGB 算深度）：同場景 vga 照片＋官方位姿在 Colab T4 跑完 PatchMatch，358 張深度圖和 LiDAR 比中位數誤差 2.5 cm、涵蓋 50% 像素；融合成網格後 F-score@5cm 0.536（相同時刻的 LiDAR 為 0.764）。目前只用到掃描前 60%。** 詳見 [MVS 階段報告](docs/mvs-stage.md)。

## 使用專案環境（第一階段 SfM）

```bash
cd /root/module/final
source .venv/bin/activate
python --version
python scripts/check_environment.py
```

VS Code 已設定預設 interpreter 為 `${workspaceFolder}/.venv/bin/python`。
若既有視窗沒有切換，使用 `Python: Select Interpreter` 選取該路徑，再開新終端機。
本節第一階段的套件使用此環境的 `python -m pip`；正式 RGB、Open3D 與官方位姿 MVS 請依上表各用自己的環境。
`.python/` 放置本專案下載的 Python；`.venv/` 不繼承系統 site-packages。

## 重建第一階段環境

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
這個環境只用於第一階段 SfM，不含 3DGS 套件；MVS 與 3DGS 請用 `requirements-reconstruction.txt`。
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
python scripts/export_glb.py --input outputs/tsdf_mvs_001/mesh.ply --output outputs/tsdf_mvs_001/mesh_web.glb --up-axis z
python scripts/compare_to_arkit.py --run outputs/tsdf_mvs_001
# 公平對照：LiDAR 只用和 MVS 相同的時刻
python scripts/run_tsdf.py --run-name tsdf_lidar_same_frames_001 --same-frames-as outputs/mvs_known_pose_001/export/frames.json
```

有 GPU 的 Linux 機器若自行執行，請另建 `.venv-mvs` 安裝 `pycolmap-cuda12==4.2.1 pyyaml requests pillow`，不要升級 `.venv` 或 `.venv-recon` 的 PyCOLMAP。本輪RGB／SfM接手的CUDA組合已於V100實測，見[環境與適配](docs/mvs-comparison-environment.md)；本節官方位姿線的完整GPU紀錄仍來自Colab，兩條線的深度單位與相機來源不能混用。
續跑必須使用與 prepare 完全相同的 YAML；要改場景、抽樣或 PatchMatch 參數，請另開 run。Notebook 的 RUN／DEVICE 在共用設定格修改，執行與打包會同步沿用。
筆記本內嵌 `run_mvs.py` 等檔案的副本，改過這些檔案要重跑 `python scripts/build_mvs_notebook.py`。

## 環境決策與紀錄

- 系統 GPU：Tesla V100-PCIE-32GB，驅動 535.309.01，`nvidia-smi` 顯示 CUDA 12.2。
- 系統預裝 Python 3.12.3、PyTorch 2.13.0a0（CUDA 13.3）：實際 GPU 測試失敗，驅動不相容，編譯架構也缺少 V100 的 sm_70。
- 因此建立獨立 Python 3.10 + PyTorch 2.1.2/cu118，保留系統環境。
- 固定 NumPy 1.26.4，避免舊版 PyTorch 與 NumPy 2 的介面相容問題。
- 選擇依據：[Nerfstudio 安裝說明](https://docs.nerf.studio/quickstart/installation.html)、[PyTorch 版本說明](https://pytorch.org/get-started/previous-versions/)。
- 實際驗證結果見 `docs/environment-check.json`；此檔只有環境測試，沒有重建品質數據。
- 初期里程碑完成資料下載及 CPU SfM baseline。
