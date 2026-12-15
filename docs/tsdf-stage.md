# RGB-D TSDF 保底線第一階段（2026-12-15）

## 1. 工作摘要

- 本階段目標：依專題報告的保底層，用 ARKitScenes 官方 LiDAR 深度與相機位姿做 TSDF 融合，產出場景網格、GLB 與網頁瀏覽頁。
- 完成事項與證據：
  - 下載與 SfM 相同場景 `47333462` 的 RGB-D 資產，共約 379 MB，並記錄 SHA-256。
  - 以「不做任何對齊、直接和 ARKit 網格比較」的方式確認位姿慣例。
  - 全場景 596 張影格做 TSDF 融合（CPU），產出 359,520 面的彩色網格。
  - 和 ARKit 內附網格在原始世界座標下比較（點到網格面距離），F-score@5cm 為 0.958。
  - 匯出 30 萬面、6.1 MB 的 GLB（線性頂點色＋unlit 材質）；`web/index.html` 可並排瀏覽自製網格與 ARKit 網格。
  - 經 agy（Gemini 4 Carbon High）review 後，修正 9 個問題並重跑；正式結果為 `tsdf_baseline_002`（見第 5 節）。
- 目前狀態／尚未完成：
  - 尚未用雷射真值做精度評估（含 ICP、Chamfer、F-score、誤差熱力圖）。本場景有雷射點雲（visit `467138`），但尚未下載。
  - 尚未接上 3DGS、MVS 深度圖、自拍場景及上傳網站。

## 2. 修改紀錄

| 檔案或程式位置 | 內容 | 原因與可能副作用 |
|---|---|---|
| `configs/tsdf_baseline.yaml` | 新增：資產清單、時間容許值、信心度、深度範圍、voxel、截斷距離 | 參數只跑過一組，沒有調參 |
| `scripts/tsdf_common.py` | 新增：命令列路徑解析（相對於目前目錄）、輸出用路徑格式、檔案存在檢查、讀網格時拒絕空網格 | 四支腳本共用；讓錯誤訊息清楚，不會默默產生空結果 |
| `scripts/download_rgbd.py` | 新增：下載官方 RGB-D 資產並解壓到 `data/raw/<scene>/extracted/`，寫入 SHA-256 manifest；已存在的檔案不重下；解壓時缺檔或大小不符才寫入，並先寫 `.partial` 再改名 | 和 `prepare_scene.py`（只下載 RGB）分開，不改動 SfM 流程；manifest 每次執行重寫，記錄當下狀態 |
| `scripts/run_tsdf.py` | 新增：先把深度影格配對到位姿（每個位姿只取時間最近的一張），再套用 `frame_stride`／`--max-frames`；用信心度過濾深度；以 Open3D `ScalableTSDFVolume` 融合；輸出 `mesh.ply`、`frames.json`（含 RGB／深度相對路徑）、`report.json`（含 `status`） | 拒絕覆寫既有 run；網格是空的或寫檔失敗時，記錄在 report 並以錯誤結束 |
| `scripts/compare_to_arkit.py` | 新增：不做對齊，在兩個網格各取樣 20 萬點，量到對方網格面的最近距離（`RaycastingScene`），計算 Chamfer 與 F-score | ARKit 網格和我們的網格同源於 LiDAR，這是一致性檢查，不是精度評估 |
| `scripts/export_glb.py` | 新增：quadric decimation 減面、Z-up 轉 glTF Y-up、sRGB 轉線性頂點色、加上 `KHR_materials_unlit` 材質後輸出 GLB；GLB 或同名 `.json` 已存在時拒絕 | 減面會損失細節，原始 PLY 不受影響 |
| `web/index.html`、`web/models.json` | 新增：model-viewer 並排檢視頁；模型清單或模型讀取失敗時，在畫面上顯示原因與路徑 | 從 CDN 載入 model-viewer，需要網路；要用本機 HTTP server 開啟 |
| `requirements-tsdf.txt`、`.gitignore` | 新增只需 CPU 的套件版本（固定 `open3d==0.19.0`）；`.gitignore` 加入 `.venv-tsdf/` | 建議另建 `.venv-tsdf`，不改動 SfM 的 `.venv` |
| `docs/tsdf-results.json`、`docs/assets/tsdf_baseline_002.jpg`、本文件 | 新增：所有 run 的結果證據、預覽圖與階段報告 | 只代表這一個開發場景 |
| `README.md`、`docs/team-guide.md`、`docs/learning-notes.md` | 只新增入口、狀態、重現指令與 TSDF 筆記，SfM 內容不動 | 和 `research/sfm-bridge-004` 分支修改的段落刻意分開，降低合併衝突 |

## 3. 實驗紀錄

### 資料與環境

- 資料：ARKitScenes raw / Training / `47333462`，資產網址為 `https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/raw/Training/47333462/<asset>`。

  | 資產 | 大小 | 內容 |
  |---|---:|---|
  | `lowres_wide.zip` | 268.4 MB | 3,611 張 256×192 RGB |
  | `lowres_depth.zip` | 88.4 MB | 3,610 張 uint16 深度（mm） |
  | `confidence.zip` | 3.6 MB | 3,610 張信心度（0–2） |
  | `lowres_wide_intrinsics.zip` | 0.7 MB | 每張一個 `.pincam`，例如 `256 192 212.811 212.811 126.595 93.1266` |
  | `lowres_wide.traj` | 60 KB | 596 列，約 10 Hz |
  | `47333462_3dod_mesh.ply` | 17.6 MB | ARKit 網格 |

  各檔 SHA-256 見 `docs/tsdf-results.json` 的 `inputs`。
- 本場景的 `highres_depth`、`wide`、`wide_intrinsics` 都回傳 HTTP 403，所以使用低解析度資產。低解析 RGB 和深度大小相同，而且已經對齊。
- 深度影格約 60 Hz，位姿約 10 Hz。只使用和 `.traj` 時間差 ≤ 5 ms 的影格（與官方 loader 的容許值相同）：596 個位姿各配到一張深度圖，最大時間差 0.5 ms，沒有重複配對；其餘 3,014 張因為沒有位姿而未使用。
- 設定：voxel 2 cm、`sdf_trunc` 8 cm、只保留信心度 2、深度 0.1–4.0 m、`frame_stride` 1。
- 環境：Windows 11、Python 3.10.9、Open3D 0.19.0、NumPy 1.26.4、trimesh 5.2.5，只用 CPU。

### 實驗結果

正式結果（review 修正後的程式，距離為「點到網格面」）：

| Run | 位姿模式 | 融合影格 | 三角形 | x 範圍 (m) | ours→ARKit ≤5cm | ARKit→ours ≤5cm | F@5cm | 結論 |
|---|---|---:|---:|---|---:|---:|---:|---|
| `check_pose_official_002` | official | 120（`--max-frames 120`） | 337,156 | −1.04 ~ 6.21 | 99.51% | 89.51% | 0.943 | 慣例正確；120 張已涵蓋整個房間 |
| `check_pose_inverted_002` | inverted | 120 | 1,025,753 | −4.69 ~ 4.36 | 2.29% | 4.81% | 0.031 | 慣例錯誤，對不上 |
| **`tsdf_baseline_002`** | official | **596** | **359,520** | −1.10 ~ 6.21 | **98.98%** | **92.88%** | **0.958** | 保底網格 |

`tsdf_baseline_002` 的細節：

- 188,583 個頂點，範圍 7.31 × 3.69 × 2.80 m。有效深度比例平均 93.25%。融合耗時：冷啟動 18.2 秒（`_001`），檔案已在磁碟快取時 6.1 秒（`_002`）。
- ours→ARKit：中位數 1.30 cm，p90 2.81 cm，≤2 cm 74.69%。
- ARKit→ours：中位數 1.49 cm，但平均 6.60 cm，因為 ARKit 網格包含 4 m 截斷外的遠處碎片（ARKit 的 x 範圍到 8.07 m，我們的只到 6.21 m）。
- Chamfer（兩方向平均的平均）4.04 cm；F@2cm 0.692、F@5cm 0.958、F@10cm 0.979。
- GLB：自製網格 359,520 面減到 300,000 面（6.13 MB）；ARKit 網格 813,586 面減到 299,999 面（6.30 MB）。

修正前的歷史紀錄（保留，不刪除）：

| Run | Open3D | 程式版本 | 融合影格 | 三角形 | 結果 |
|---|---|---|---:|---:|---|
| `check_pose_official`／`check_pose_inverted` | 0.20.0 | 修正前 | 114 | 0 | 網格是空的（Open3D 0.20.0 問題） |
| `check_pose_official_o3d019` | 0.19.0 | 修正前 | 114 | 111,707 | 點對點距離：P 98.55%、R 31.46%、F@5cm 0.477；`--max-frames 600` 先抽深度再配位姿，只配到 114 張且集中在 12 段時間中的 4 段，所以 recall 偏低 |
| `check_pose_inverted_o3d019` | 0.19.0 | 修正前 | 114 | 352,164 | 點對點距離：F@5cm 0.028 |
| `tsdf_baseline_001` | 0.19.0 | 修正前 | 596 | 359,520 | 點對點距離：F@5cm 0.951、F@2cm 0.587；網格和 `_002` 相同，差別在比對方法與 GLB 顏色 |

### 實際指令（Windows PowerShell；Linux 把 `.venv\Scripts\python.exe` 換成 `python`）

本機的 clone 沒有 SfM 環境，所以直接用 `.venv`；組員請照 README 另建 `.venv-tsdf`。

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-tsdf.txt
.venv\Scripts\python.exe scripts\download_rgbd.py
.venv\Scripts\python.exe scripts\run_tsdf.py --config configs\tsdf_baseline.yaml --run-name tsdf_baseline_002
.venv\Scripts\python.exe scripts\run_tsdf.py --run-name check_pose_official_002 --pose-mode official --max-frames 120
.venv\Scripts\python.exe scripts\run_tsdf.py --run-name check_pose_inverted_002 --pose-mode inverted --max-frames 120
.venv\Scripts\python.exe scripts\compare_to_arkit.py --run outputs\tsdf_baseline_002
.venv\Scripts\python.exe scripts\compare_to_arkit.py --run outputs\check_pose_official_002
.venv\Scripts\python.exe scripts\compare_to_arkit.py --run outputs\check_pose_inverted_002
.venv\Scripts\python.exe scripts\export_glb.py --input outputs\tsdf_baseline_002\mesh.ply --output outputs\tsdf_baseline_002\mesh_web.glb --up-axis z
.venv\Scripts\python.exe scripts\export_glb.py --input data\raw\47333462\47333462_3dod_mesh.ply --output outputs\tsdf_baseline_002\arkit_mesh_web.glb --up-axis z
.venv\Scripts\python.exe -m http.server 8765   # 再開 http://localhost:8765/web/
```

### 和 SfM baseline 的可比性

兩者的輸入不同：本階段使用官方位姿與 LiDAR 深度，SfM 只用 RGB 自己估計位姿，因此不能直接比較數值。
本網格是報告的保底成果，不取代 RGB 路線；之後可以作為 RGB 路線的參考網格。

![tsdf_baseline_002 在 web/index.html 的畫面](assets/tsdf_baseline_002.jpg)

## 4. 自主決策紀錄

- **位姿慣例**：官方 `tenFpsDataLoader.py` 把 `.traj` 每列組成的 `[R|t]` 當成 world→camera，再取反矩陣把點轉到世界座標。我們把兩種慣例都跑了一次，並且不做任何對齊就和 ARKit 網格比較：official 模式 99.5% 的點在 5 cm 內，inverted 只有 2.3%。所以採用 official，而且這也證明 ARKit 網格和 `.traj` 在同一個世界座標系。
- **上方軸是 Z**：在 ARKit 網格中統計法向量平行於 Z 的面，面積集中在 z≈−0.7（7.8 m²，地板）和 z≈1.9–2.2（5.1 m²，天花板），Y 軸沒有這種分布。轉成 Y-up 後，網頁中的房間是正立的。
- **Open3D 固定 0.19.0**：0.20.0 的 `ScalableTSDFVolume` 連單張影格的網格都是 0 頂點，但同一份資料在 `UniformTSDFVolume` 可以產出網格，0.19.0 也正常，所以判斷是 0.20.0 的問題。0.20.0 的兩次失敗 run 都保留了。
- **只保留信心度 2**：資料集說明只定義 0 為低、2 為高，1 的意思沒有寫，所以保守排除。
- **比對改用點到網格面距離**：同一個 ARKit 網格取樣兩次互相比對，點對點距離的中位數就有 0.87 cm（2 cm 內 97%），表示點對點距離混入了取樣誤差。改成點到網格面後，ours→ARKit 中位數從 1.73 cm 降到 1.30 cm；5 cm 門檻的數字幾乎不變。
- **GLB 顏色**：glTF 規定頂點色是線性色彩空間，原本直接寫入 sRGB；GLB 也沒有材質，viewer 會套預設的全金屬材質。實測 sRGB 128 的灰色平面，修正前在網頁顯示成 178，修正後為 128。
- **考慮過的替代方案**：
  - `UniformTSDFVolume`：0.20 可用，但 7 m 的房間在 2 cm 解析度下記憶體需求太高，沒有採用。
  - tensor 版 `VoxelBlockGrid`：未嘗試。
  - 把 ARKit 網格比較改成先做 ICP：沒有採用，因為不對齊才能同時驗證位姿慣例。
  - 讓 `export_glb.py` 讀設定檔的面數：沒有採用，改為只用 `--target-triangles`，因為這支程式也要用來轉 ARKit 網格，不應綁定 TSDF 設定。
- **已驗證的事實**：位姿慣例、上方軸、596 個位姿都配到影格而且沒有重複、網格和 ARKit 網格在 5 cm 內高度一致、GLB 在網頁的顏色和原始色值一致。
- **尚未驗證的推測**：
  - 相對雷射真值的實際精度。ARKit 網格同樣來自 LiDAR，不能當真值。
  - 調整 voxel、截斷距離或深度上限的效果（本階段沒有調參）。

## 5. 驗證與限制

- 已執行的檢查：
  - 下載大小與 `content-length` 一致，並記錄 SHA-256。
  - 抽查單張深度與信心度：深度範圍 550–595 mm，信心度 2 佔 99.95%。
  - 兩種位姿慣例的對照，以及全場景和 ARKit 網格的雙向比較。
  - 兩個 GLB 都在 `web/index.html` 載入成功，主控台沒有錯誤；指向不存在的檔案時，網頁會顯示「模型載入失敗」和路徑。
- agy review 與修正（agy 只提意見，每點都由 Claude 實際重現查證）：

  | # | 問題 | 查證 | 處理 |
  |---|---|---|---|
  | 1 | 先抽樣深度再配位姿，造成漏格 | 重現：`--max-frames 600` 只融合 114 張；`frame_stride: 2` 的 358 張完全沒涵蓋掃描最後 40% | 改成先配對再抽樣；`--max-frames 120` 現在涵蓋整個房間 |
  | 2 | 相對路徑的 `--config` 在寫完檔案後當掉 | 重現 `ValueError` | 路徑統一解析；專案外的路徑改記絕對路徑；用相對 `--config` 重跑成功 |
  | 3 | 照 README 做完，網頁是空白 | README 的 run 名稱和 `models.json` 不一致，且沒有匯出 ARKit 網格的步驟 | README 改成一致的名稱並補上指令；網頁加入錯誤提示 |
  | 4 | 讀不到檔案時不報錯 | 英文路徑會默默讀出空網格，空網格還能匯出成 172 bytes 的 GLB；中文路徑則跳出 `UnicodeDecodeError`。正常的中文路徑讀寫沒有問題 | 讀檔前先檢查檔案存在、拒絕空網格、檢查寫檔結果 |
  | 5 | GLB 頂點色是 sRGB 卻當線性色寫入 | glTF 規範；灰色 128 測試顯示成 178 | 轉成線性色並加 unlit 材質，修正後顯示 128 |
  | 6 | 匯出檔名取 `report.glb` 會覆寫 `report.json`；解壓中斷的殘檔會被跳過 | 讀程式碼確認 | 兩者都已修正，並實測拒絕覆寫與殘檔補齊 |
  | 7 | 設定檔的 GLB 面數沒人讀；`frames.json` 沒有檔案路徑 | 讀程式碼確認 | 刪除該設定；`frames.json` 加上 RGB／深度相對路徑 |
  | A | 點對點距離混入取樣誤差（Claude 另外發現） | 同一網格重取樣的中位數就有 0.87 cm | 改成點到網格面距離 |
  | B | README 建議沿用 SfM 的 `.venv`，會改動其鎖定版本（Claude 另外發現） | `requirements.lock.txt` 鎖定 `requests==2.28.1`；Open3D 會裝 dash、flask 等套件 | 改成另建 `.venv-tsdf` |

- 未驗證事項、已知問題：
  - 沒有做雷射真值評估。
  - 深度上限 4 m 外的區域沒有重建。
  - 低解析深度（256×192）會損失細部幾何。
  - GLB 減面後細節變少；線性色以 8 位元儲存，暗部可能有輕微色階斷層。
  - 網頁的 model-viewer 從 CDN 載入，離線時無法顯示。
  - 3DGS 還沒放進網頁。
- 重現方式：見上方指令。`data/`、`outputs/` 不在 Git 中，換一台電腦約需下載 380 MB，融合約 6–20 秒。

## 6. 知識交付

- **TSDF 是什麼**：把空間切成小方塊（voxel），每個方塊記錄「離最近表面多遠、在表面前面還是後面」的帶號距離，只在表面附近的截斷範圍內記錄，再用多張深度加權平均。最後用 marching cubes 找出距離為 0 的地方，就是表面。
- **優先閱讀的程式**：
  1. `configs/tsdf_baseline.yaml`：每個參數的意思。
  2. `scripts/run_tsdf.py`：先看 `load_traj`（軸角加平移組成 4×4）和 `pair_frames`（時間戳對齊、每個位姿只留一張），再看主迴圈：讀深度 → 用信心度過濾 → 建立 RGBD → `volume.integrate(rgbd, intrinsic, world_to_cam)`。
  3. `scripts/compare_to_arkit.py`：在網格上取樣點，量到另一個網格面的距離，precision、recall、F-score 都由這些距離算出來。
  4. `scripts/export_glb.py`：減面、座標軸轉換、色彩空間與材質。
- **可重用的方法**：
  - 遇到「不確定是 A 還是 A 的反矩陣」這類慣例問題，兩種都跑一次，用不經對齊的外部參考來判斷，比只讀文件更可靠。
  - 頻率不同的資料（60 Hz 深度、10 Hz 位姿）要先配對，再抽樣；反過來做，兩個頻率會互相干擾，讓樣本集中在某些時段。
- 理解檢查：
  1. `integrate()` 要的是 world→camera 還是 camera→world？如果傳錯，結果會怎樣？
  2. 為什麼 3,610 張深度只用了 596 張？如果先每隔 2 張取一張再配位姿，為什麼會整段漏掉？
  3. 和 ARKit 網格的 F@5cm 是 0.958，為什麼還不能說我們的網格精度是 5 cm？
  4. 為什麼「點對點」距離會比「點到網格面」距離大？哪一種適合拿來和雷射點雲比？
  5. 同樣的頂點色，為什麼寫進 GLB 前要從 sRGB 轉成線性？不轉會看到什麼？

## 7. 後續建議

| 優先順序 | 下一步 | 預期效益 | 成本與不確定性 |
|---|---|---|---|
| 1 | 下載 visit `467138` 的雷射點雲，先做 ICP 對齊，再計算 Chamfer、F-score 和誤差熱力圖，並同時評估自製網格與 ARKit 網格 | 完成報告的加分層，得到真正的精度數字 | 雷射點雲可能很大；雷射與 ARKit 座標系不同，需要 `_pose.txt` 加上 ICP |
| 2 | 提供 `frames.json` 的位姿與內參給 3DGS 組員 | 不必重寫前處理 | Nerfstudio 用 OpenGL 相機慣例（y、z 軸方向和 OpenCV 相反），轉換時要翻轉 |
| 3 | 在 `run_tsdf.py` 加入「深度來源」選項，接上 RGB 路線的 MVS 深度圖 | 自拍場景也能產出網格，兩條路線可以比較 | MVS 深度沒有公尺尺度，需另外校正；要等 MVS 完成 |
| 4 | 在網頁加入 3DGS 檢視，把網頁放到可分享的位置 | 完成報告中四種結果並排的展示 | 3DGS 需要另一種 viewer |
