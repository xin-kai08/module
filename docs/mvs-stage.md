# MVS 深度圖第一階段：只用 RGB 算深度，再做 TSDF（2026-12-16）

## 1. 工作摘要

- 本階段目標：手機照片沒有 LiDAR 深度，所以改用 MVS（COLMAP PatchMatch）從多張 RGB 照片算出深度圖，再丟進 TSDF 保底線同一套融合程式。
  先在 dataset 場景 `47333462` 上用**官方位姿**驗證，這樣深度有公尺尺度，也能逐像素和同一時刻的 LiDAR 深度比較。
- 完成事項與證據：
  - 新增 `scripts/run_mvs.py`，分成 prepare／stereo／export 三個階段，以及會在 Colab GPU 上跑完全程的 `notebooks/mvs_known_pose_colab.ipynb`。
  - 在 Colab T4 上完成 `mvs_known_pose_001`：358 張 vga 照片、358 張深度圖，PatchMatch 耗時 5,012 秒。
  - 新增 `scripts/compare_depth.py`，結果：MVS 深度和 LiDAR 的中位數誤差 2.5 cm，71% 的像素在 5 cm 內，但只有 50% 的 LiDAR 像素有 MVS 深度。
  - `run_tsdf.py --frames-manifest` 把 MVS 深度融合成 `tsdf_mvs_001` 網格：和 ARKit 網格比 F-score@5cm 0.536；相同 358 個時刻的 LiDAR 網格是 0.764。
  - 網頁並排顯示 LiDAR TSDF、MVS TSDF 和 ARKit 網格。
- 目前狀態／尚未完成：
  - 只用到掃描的前 36 秒（約 60%）：從第 35.5 秒起，vga 照片和位姿的時間錯開約 16 ms，超過 5 ms 的容許值（見第 3 節）。
  - 沒有調任何 MVS 或 TSDF 參數（全部是 COLMAP 預設值與 TSDF 保底線設定）。
  - 尚未接上 SfM 位姿與手機自拍照片；SfM 位姿沒有公尺尺度，還需要校正。

## 2. 修改紀錄

| 檔案或程式位置 | 修改前後差異 | 原因與可能副作用 |
|---|---|---|
| `scripts/run_mvs.py`（新增） | prepare：照片和位姿配對、SIFT、sequential 配對、**位姿固定**的三角化、去畸變；stereo：PatchMatch（需 CUDA）；export：uint16 mm 深度 PNG、RGB JPEG、`frames.json` | 深度只由 RGB 算出，LiDAR 完全不讀；三個階段分開，GPU 只用在 stereo |
| `configs/mvs_known_pose.yaml`（新增） | vga_wide 資產、5 ms 容許值、特徵與配對設定（同 `sfm_baseline.yaml`）、PatchMatch 預設值 | 只跑過這一組設定 |
| `scripts/compare_depth.py`（新增） | 每張 MVS 深度和同一時刻的 LiDAR 深度逐像素比較（信心度與深度範圍同 TSDF 設定） | 兩者來自同一顆 wide 相機，只靠內參對應像素，不經過位姿 |
| `scripts/build_mvs_notebook.py`、`notebooks/mvs_known_pose_colab.ipynb`（新增） | 筆記本內嵌 `tsdf_common.py`、`download_rgbd.py`、`run_mvs.py` 與設定檔的副本 | 分支尚未推上 GitHub，Colab 不能 clone；改了這些檔案要重新產生筆記本 |
| `scripts/run_tsdf.py` | 新增 `--frames-manifest`（融合其他來源的深度）與 `--same-frames-as`（只用相同時刻的影格）；讀圖改用 Pillow | 原本的 LiDAR 路徑結果不變：重跑全部 596 張，頂點座標與顏色差異都是 0 |
| `scripts/tsdf_common.py` | 移入 `find_dir`、`timestamp_of`、`nearest`、`load_traj`；旋轉改用 numpy Rodrigues；新增 `read_image`；Open3D 改成讀網格時才載入 | Colab 不用安裝 Open3D；Open3D 0.19 在 Windows 讀不了路徑含中文的 JPG |
| `scripts/download_rgbd.py` | 下載紀錄改成依資產名稱合併，不再整份覆寫 | 用 MVS 設定下載時不會洗掉 LiDAR 資產的紀錄 |
| `requirements-tsdf.txt` | 加入 `pillow==12.3.0` | 讀圖需要 |
| `web/models.json`、`docs/assets/tsdf_mvs_001.jpg`、`docs/mvs-results.json`、本文件 | 網頁加入 MVS 網格；結果證據與預覽圖 | 只代表這一個開發場景 |

## 3. 實驗紀錄

- 動機與待驗證假設：位姿已知（而且是公尺尺度）時，PatchMatch 從 640x480 RGB 算出的深度是否接近 LiDAR，夠不夠拿來做 TSDF。
- 資料：ARKitScenes raw / Training / `47333462`。`vga_wide.zip`（1,805 張 640x480，約 30 Hz）、`vga_wide_intrinsics.zip`（每張一個內參，fx 在 522.5–541.5 之間變動）、`lowres_wide.traj`（596 個位姿，約 10 Hz）。vga 和 lowres 是同一顆 wide 相機，內參剛好差 2.5 倍。
- 照片和位姿的配對：

  | 掃描時間 | 位姿數 | 5 ms 內有 vga 照片 | 時間差中位數 |
  |---|---:|---:|---:|
  | 0–30 秒 | 301 | 301 | 0.2–0.3 ms |
  | 30–36 秒 | 59 | 57 | 0.3 ms |
  | 36–59.5 秒 | 236 | **0** | 16.4 ms |

  從約 35.5 秒開始，每個位姿都落在兩張 vga 照片中間（30 Hz 的半個影格）。容許值放寬到 20 ms 時，596 個位姿都配得到照片，但照片和位姿會差 16 ms。
- 環境：
  - prepare／stereo／export：Colab，Tesla T4（15 GB），Python 3.13.18，`pycolmap-cuda12` 4.2.1，NumPy 2.4.6。
  - 比較與 TSDF：Windows 11，Python 3.10.9，Open3D 0.19.0，NumPy 1.26.4。
- Run 與結果：

  **`mvs_known_pose_001`（Colab，三個階段都成功）**

  | 階段 | 結果 | 耗時 |
  |---|---|---:|
  | prepare | 358 張；每張 SIFT 平均 778 點（最少 45）；2,711 個驗證過的配對；20,081 個 3D 點，平均追蹤長度 8.8，平均重投影誤差 0.93 px；三角化後位姿變動 1e-10 | 43 秒 |
  | stereo | 358 張 geometric 深度圖 | 5,012 秒 |
  | export | 358 張；每張有效深度比例平均 49.7%、中位數 50.8%；39 張低於 10%（集中在掃描開頭 0–1.6 秒和 2.6–4.7 秒） | 30 秒 |

  **MVS 深度 vs LiDAR 深度（`compare_lidar.json`）**：參考是信心度 2、0.1–4.0 m 的 LiDAR 像素。

  | 項目 | 數值 |
  |---|---:|
  | 有比較到的影格 | 348／358（10 張在 LiDAR 像素上完全沒有 MVS 深度） |
  | 涵蓋率（LiDAR 有深度的像素中，MVS 也有深度的比例） | 50.0% |
  | 絕對誤差中位數／平均／p90 | 2.5 cm／5.3 cm／12.4 cm |
  | 2／5／10 cm 內 | 41.9%／70.9%／86.1% |
  | 帶號誤差中位數（整體偏差） | −0.3 cm |
  | 相對誤差中位數 | 2.3% |

  **TSDF 網格 vs ARKit 網格**（點到網格面距離，不做對齊）：

  | Run | 深度 | 影格 | 三角形 | 外框 (m) | P@5cm | R@5cm | F@2／5／10cm | Chamfer |
  |---|---|---:|---:|---|---:|---:|---|---:|
  | `tsdf_baseline_002` | LiDAR，全部時刻 | 596 | 359,520 | 7.31×3.69×2.80 | 99.0% | 92.9% | 0.692／0.958／0.979 | 4.0 cm |
  | `tsdf_lidar_same_frames_001` | LiDAR，和 MVS 相同時刻 | 358 | 227,945 | 6.44×3.69×2.80 | 98.3% | 62.5% | 0.495／0.764／0.800 | 18.6 cm |
  | **`tsdf_mvs_001`** | **MVS** | 358 | 308,162 | 7.35×5.96×4.12 | **70.2%** | **43.3%** | 0.289／0.536／0.681 | 21.7 cm |

  - 和公平對照（相同時刻的 LiDAR）相比，MVS 的 precision 低 28 個百分點，recall 是 LiDAR 的 69%。
  - 誤差位置分析（`docs/mvs-results.json` 的 `error_location_analysis`）：MVS 網格有 7,706 個不相連的碎塊，500 面以下的小碎塊占 16.4% 的三角形；離 ARKit 超過 10 cm 的三角形占 12.1%，其中只有 2.4% 在 LiDAR 房間範圍外。刪掉 500 面以下的碎塊，5 cm 內的比例也只從 68.5% 升到 74.2%。所以誤差主要是房間內部的深度雜訊，不是少數飄在外面的碎塊。
- 實際指令：

  ```powershell
  # Colab：notebooks/mvs_known_pose_colab.ipynb（T4 GPU），內容等同
  #   python scripts/download_rgbd.py --config configs/mvs_known_pose.yaml
  #   python scripts/run_mvs.py --config configs/mvs_known_pose.yaml --run-name mvs_known_pose_001
  # 下載 mvs_known_pose_001.zip，解壓到專案根目錄後在本機：
  .venv\Scripts\python.exe scripts\compare_depth.py --mvs-run outputs\mvs_known_pose_001
  .venv\Scripts\python.exe scripts\run_tsdf.py --frames-manifest outputs\mvs_known_pose_001\export\frames.json --run-name tsdf_mvs_001
  .venv\Scripts\python.exe scripts\run_tsdf.py --run-name tsdf_lidar_same_frames_001 --same-frames-as outputs\mvs_known_pose_001\export\frames.json
  .venv\Scripts\python.exe scripts\compare_to_arkit.py --run outputs\tsdf_mvs_001
  .venv\Scripts\python.exe scripts\compare_to_arkit.py --run outputs\tsdf_lidar_same_frames_001
  .venv\Scripts\python.exe scripts\export_glb.py --input outputs\tsdf_mvs_001\mesh.ply --output outputs\tsdf_mvs_001\mesh_web.glb --up-axis z
  ```

- 與 baseline 的可比性：所有網格都和同一個 ARKit 網格比較，而 ARKit 網格和 LiDAR 同源，對 LiDAR 網格有利，所以這些數字是一致性指標，不是精度。MVS 和 LiDAR 公平比較時，要看「相同時刻」那一列。
- 完整輸出位置：`outputs/mvs_known_pose_001/`（深度 PNG、RGB、sparse 模型、report）、`outputs/tsdf_mvs_001/`、`outputs/tsdf_lidar_same_frames_001/`；彙整在 `docs/mvs-results.json`。

![左：LiDAR TSDF；中：MVS TSDF；右：ARKit 網格](assets/tsdf_mvs_001.jpg)

## 4. 自主決策紀錄

- 做了什麼選擇及原因：
  - **用 vga_wide（640x480），不用 lowres_wide（256x192）**：MVS 靠紋理比對，解析度太低會很差；而且薪愷的 SfM 也用 vga_wide，之後換成 SfM 位姿時照片相同。
  - **每張照片各用一個 PINHOLE 相機**：vga 內參的 fx 在 522.5–541.5 之間變動（約 3.6%），共用一組會引入誤差。
  - **用 SIFT 特徵在固定位姿下三角化，不用 LiDAR 點**：PatchMatch 需要稀疏點來決定每張圖的深度範圍和挑選鄰近照片；用 LiDAR 點會讓 MVS 間接用到 LiDAR，比較就不公平。
  - **PatchMatch 全部用 COLMAP 預設值**：先建立 baseline，之後調參才有比較基準。
  - **深度匯出成 uint16 mm PNG**：和 ARKitScenes 的 LiDAR 深度同格式，TSDF 只要換輸入清單就能用。
  - **用 Colab，不用實驗室伺服器**：伺服器上的 PyCOLMAP 3.11.1 是 CPU build，跑不了 PatchMatch；PyPI 上有 `pycolmap-cuda12`。
  - **讀圖改用 Pillow**：Open3D 0.19 在 Windows 讀路徑含中文的 JPG 會失敗（PNG 正常）。
- 考慮的替代方案與取捨：
  - 放寬時間容許值到 20 ms、用滿 596 個位姿：沒有採用，因為照片和位姿會差 16 ms，手持移動時會引入位姿誤差；應改成把位姿插值到照片時間（見第 7 節）。
  - COLMAP `stereo_fusion` 融合點雲：本階段沒做，先讓 MVS 深度走和 LiDAR 相同的 TSDF，才能比較。
  - 刪除小碎塊：分析顯示只能把 5 cm 內的比例從 68.5% 提高到 74.2%，所以沒有當成主要改進。
- 已驗證事實：
  - 官方位姿可以直接當成 COLMAP 的 `cam_from_world`：本機 40 張和 Colab 358 張的重投影誤差都約 0.9 px，三角化後位姿沒有變動。
  - MVS 深度沒有尺度偏差（帶號誤差中位數 −0.3 cm）。
  - 從約 35.5 秒開始，vga 照片和位姿時間錯開約 16 ms。
- 尚未驗證的推測：
  - 掃描開頭幾秒涵蓋率很低，可能是對著缺乏紋理的牆面或移動模糊；還沒有看照片確認。
  - 更嚴格的深度過濾、插值位姿、或改變 TSDF 截斷距離能改善多少，都還沒實驗。

## 5. 驗證與限制

- 已執行的檢查及實際結果：
  - 本機 CPU 先用 40 張 vga 照片（以 HTTP range 從官方 zip 取出）跑 prepare：3,588 個 3D 點，重投影誤差 0.91 px。
  - 用 LiDAR 深度假裝成 PatchMatch 輸出，走完 export → `compare_depth.py` → `run_tsdf.py --frames-manifest`：比較誤差為 0、涵蓋率 100%，融合網格 98.5% 落在 ARKit 網格 5 cm 內。這證明匯出格式、內參與位姿的對應都正確。
  - 重構後的 `run_tsdf.py` 跑全部 596 張 LiDAR，網格和 `tsdf_baseline_002` 逐點相同。
  - 在 CPU 版 pycolmap 上執行 stereo 階段，會出現清楚的錯誤訊息，並記錄在 `report.json`；重跑已完成的階段或已存在的 run 都會拒絕覆寫。
  - 網頁的三個模型都載入成功，主控台沒有錯誤。
- 未驗證事項、已知問題：
  - 只用到掃描的前 60%。
  - MVS 深度只涵蓋一半的 LiDAR 像素；39 張照片低於 10%。
  - PatchMatch 在 T4 上要 84 分鐘，比預估的 10–30 分鐘久很多。
  - 筆記本會在全部執行時一併執行選用的 Google Drive 那一格；若沒授權會出現 `mount failed`，不影響結果。
  - ARKit 網格不是真值；精度評估仍需雷射點雲。
- 重現方式：照第 3 節指令。Colab 端約 90 分鐘，本機端約 3 分鐘。

## 6. 知識交付

- **MVS（PatchMatch）**：已知每張照片的位置後，對每個像素猜很多個深度和表面方向，把它投影到鄰近照片，看周圍一小塊的顏色是否吻合（NCC）；吻合度最高的深度就是答案。
  「geometric」版本再要求鄰近照片的深度互相一致，所以比較乾淨，但會留下空洞。
- **為什麼需要稀疏點**：PatchMatch 用稀疏點決定每張照片的深度搜尋範圍，也用「共同看到多少點」挑鄰近照片。沒有點就跑不起來。
- **涵蓋率和準確度要一起看**：MVS 在牆面、天花板這類缺乏紋理的地方很難比對，會直接留空；所以只看誤差會高估品質。
- 優先閱讀程式：`scripts/run_mvs.py` 的 `select_frames`、`build_reconstruction`（位姿怎麼放進 COLMAP）、`stage_export`；`scripts/compare_depth.py`（LiDAR 像素怎麼對應到 vga 像素）。
- 理解檢查：
  1. 為什麼官方位姿可以讓 MVS 深度直接是公尺？換成 SfM 位姿時會發生什麼事？
  2. 為什麼三角化時不能用 LiDAR 點，即使那樣比較快？
  3. MVS 的誤差中位數是 2.5 cm，為什麼網格的 F-score@5cm 只有 0.536？
  4. 為什麼要另外跑「相同時刻」的 LiDAR TSDF 當對照？
  5. 為什麼掃描後段的位姿配不到 vga 照片？怎麼做才能用到它們？

## 7. 後續建議

| 優先順序 | 下一步 | 預期效益 | 成本與不確定性 |
|---|---|---|---|
| 1 | 把位姿插值到 vga 照片的時間（平移線性、旋轉 slerp），用滿 596 張 | 涵蓋整段掃描，recall 應接近相同時刻 LiDAR 的提升幅度 | Colab 要再跑約 2.5 小時；插值誤差需要驗證（例如用 0–35 秒已配對的照片檢查） |
| 2 | 更嚴格的深度過濾（例如提高 `filter_min_num_consistent`），或用 COLMAP `stereo_fusion` 的一致性點雲 | 提高 precision | 涵蓋率可能更低；每改一次都要重跑 PatchMatch |
| 3 | 接上薪愷的 SfM 位姿與照片，並用已知長度校正尺度 | 打通手機照片 → 網格的完整流程 | SfM 目前分成兩塊；尺度校正需要量測物 |
| 4 | 加快 PatchMatch：設定 `max_image_size`、減少鄰近照片數，或改用 L4 | 縮短每次實驗時間 | 可能降低品質，需要和本次結果比較 |
