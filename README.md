# 手機 RGB 室內 3D 重建

目標：上傳多視角 RGB 照片，估計相機位置，分別產生可整合的網格與供展示的 3DGS。
開發資料先使用 ARKitScenes 的 RGB；自拍資料作完整應用驗收。

## 共同流程與 Agent 接手

- [固定流程、目前進度、接口與下一階段](docs/project-plan.md)
- [Agent 接手、PR 登記與人工合併規範](docs/agent-handoff.md)
- [工作登記入口與本組員下一步](docs/work-register.md)
- [分段執行、SfM／深度接手使用方式](docs/staged-reconstruction.md)
- [本次實作與場景驗證交付](docs/staged-reconstruction-stage.md)
- [原共同流程文件交付](docs/collaboration-stage.md)

三位組員不固定分工，接手者需遵守階段接口並公開工作登記。**Agent 只能提交／更新 PR，合併 main 由組員本人操作。** 本分支新增分段執行與成果接手；場景驗證的實際結果及限制見本次實作交付。

## 四組品質實驗與目前結果

PR #10 完成首輪四組開發實驗，**流程可用，完整房間品質仍未通過**。詳細配置、成功／失敗、資源與理解檢查見[本輪交付](docs/quality-experiments-stage.md)，圖與小型數據隨Git保存。

| 組別 | 實際結果 |
|---|---|
| A：固定SfM／TSDF空間，300→600視角 | 雷射→網格平均距離43.05→37.61cm，完整度改善；表面→雷射4.73→5.03cm略退步；共同12視角有效深度44.14%→43.63%，不宣稱全面變好 |
| B：RGB密集取樣／配對 | 最大定位塊131→310張，仍分兩塊；加廣配對沒有再改善。新SfM已接完整MVS／TSDF／3DGS／GLB／Viewer |
| C：同候選有無幾何一致性 | 保留表面較接近參考、缺洞增加；只關幾何檢查，成本過濾保留，不冒稱完全無過濾 |
| D：自建／ARKit各對FARO | 完成兩站雷射、凍結座標與ROI的雙向評估；ARKit參與配準，存在比較優勢。新B尺度校準未過，沒有強算公尺誤差 |

完整中間流程圖見[流程圖](docs/assets/quality/pipeline.png)；本機展示入口是實作worktree的`outputs/quality/showcase/index.html`，大型GLB／3DGS／雷射不提交Git。雷射與官方位姿只供評估，手機主流程仍為RGB。GPU保守累計約0.604小時／3小時，新下載約4.433GiB／5GiB。

## 已確定的下一階段：先改善網格，再驗收真實iPhone

現有成品有大面積表面缺失。使用者已確認下一輪優先處理**固定SfM下的MVS深度與TSDF網格**，正式iPhone整房驗收排在配置固定後。PR #10已由使用者合併；MESH-001已完成本輪診斷／兩項比較與正式接手，預算3 GPU小時／新下載1GiB。進度與限制見[本輪交付](docs/mesh-improvement-stage.md)，本輪比較已完成：兩項改善均未達事前門檻，因此保留R0原設定作正式分段驗收，沒有為了洞少而降低標準或宣布改善成功。

| 順序 | 工作 | 要留下的證據 |
|---|---|---|
| 1 | 固定照片／SfM，找出缺洞出現在估深度、幾何過濾還是TSDF融合 | 同視角RGB、成本過濾前後／幾何過濾遮罩、深度及網格；預先固定牆面與有紋理區域，記錄各階段流失 |
| 2 | 優先研究MVS來源視角選擇 | 依共同特徵、畫面重疊及適當視差，檢查現有距離／朝向排序；先保留來源數量，隔離選圖策略的效果 |
| 3 | 依診斷決定是否比較深度解析度、比對區塊或由粗到細估計 | 每次一個明確變因，重跑必要MVS；與相同照片／相機／融合設定的基準比較 |
| 4 | 深度候選固定後，檢查可靠度過濾與TSDF支持／融合條件 | 同候選重放、固定融合空間，並報錯面與缺洞；不以全部關過濾或單純增加面數當成功 |
| 5 | 凍結有證據支持的設定，回接完整產品流程與展示 | 核對MVS／TSDF／3DGS依賴、座標與hash，驗收GLB與Viewer；若上述仍大面積缺失，再另評估成熟MVS同SfM對照 |
| 6 | 真實iPhone影片從網站做小區域驗收，再擴到整房 | 解碼／抽幀、上傳排隊、定位、深度、網格、3DGS及下載；手機解碼／抽幀可在取得素材後提早做小型檢查 |

第1項必做；第2～4項依診斷**優先選一到兩項有理由的改善**，不當作全部參數都要搜尋。主要診斷基準使用PR2相機的A300固定照片清單，A600-fixed與B600既有成果只作分清版本的輔助觀察。若後續擴到600張或重算SfM，另立run與比較條件。

驗收同時看固定局部／共同視角的深度、網格缺口與錯面，以及同一雷射變換／ROI下的雙向距離；有效深度率、面數或Viewer可開啟都不能單獨證明改善。保留校準與部分參考限制，不為數字好看而改評估門檻。具體run、數字品質門檻與新GPU／下載上限在開工前另登記，舊剩餘預算不自動沿用。

詳細接手與驗收見[工作登記MESH-001](docs/work-register.md#mesh-001)，原四組規劃保留於[四組實驗計畫](docs/quality-experiment-plan.md)。**真實iPhone尚未驗收；Agent只提出／更新PR，合併由使用者操作。**

## 成熟MVS同SfM對照結果（MVS-002／PR #12）

PR #11 的R1／R2未達改善門檻，本輪固定相同照片、SfM、320×240深度與TSDF，比較COLMAP CUDA MVS和目前自製PatchMatch；V100環境與深度適配已驗證。沿用相同雷射評估及原門檻，不能用洞少取代正確性。本輪已在最多3 GPU小時／新下載1 GiB內完成；工具相容與局部／整體取捨已實測。

完整順序、接口與停止條件見[下一輪計畫](docs/mvs-comparison-plan.md)，登記見[工作入口](docs/work-register.md#mvs-002)。PR #11合併後已建立新工作樹、保存資產並移除舊checkout。PR #11已由使用者合併至main `67c5870`；PR #12已完成同SfM成熟MVS、原TSDF、正式深度接手與新10000步GS／GLB／Viewer。近似F@5cm .323→.365、雷射5cm召回21.46%→25.66%，三項開發門檻通過；表面NN均值4.73→4.90cm略退步，固定白牆深度仍為0，不能宣稱完整房間已修好。正式網站預設保留，真實iPhone驗收仍必要。詳見[七項交付](docs/mvs-comparison-stage.md)與[固定視角比較](docs/assets/mvs-comparison/comparison.png)。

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
| 官方位姿 COLMAP MVS | Colab，或獨立 `.venv-mvs`，PyCOLMAP 4.2.1 CUDA | 官方位姿驗證線；不裝入正式 RGB 後端環境 |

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

有 GPU 的 Linux 機器若自行執行，請另建 `.venv-mvs` 安裝 `pycolmap-cuda12==4.2.1 pyyaml requests pillow`，不要升級 `.venv` 或 `.venv-recon` 的 PyCOLMAP。本機 CUDA PatchMatch 的驅動組合仍需個別驗證；目前完整 GPU 紀錄來自 Colab。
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
