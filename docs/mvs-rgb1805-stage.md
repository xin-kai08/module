# MVS 第二階段：只用照片（薪愷 SfM 位姿＋MVS 深度）→ TSDF（2026-12-16）

## 1. 工作摘要

- 本階段目標：MVS 改用薪愷交接的 RGB-only SfM 模型 `handoff/rgb1805`，位姿和內參都來自 SfM，完全不讀資料集的深度、內參或軌跡，並涵蓋整段掃描。
  另外把網格誤差拆成「SfM 位姿」和「MVS 深度」兩部分，找出主要失敗的地方。
- 完成事項與證據：
  - Colab L4 完成 `mvs_rgb1805_001`：從 1,730 張已定位照片每 3 張取 1 張，共 577 張，577 張深度圖全部產出、沒有缺漏；PatchMatch 6,636 秒（1 小時 51 分）。
  - 評估用的尺度對齊：1 單位 = 0.3372 m，相機中心殘差中位數 5.9 cm。
  - MVS 深度 vs LiDAR：中位數誤差 4.0 cm，61.5% 的像素在 5 cm 內，涵蓋 56.5% 的 LiDAR 像素。
  - 只用照片的網格 `tsdf_rgb1805_001`：和 ARKit 網格比 F-score@5cm 0.457、@10cm 0.696。
  - 對照組「LiDAR 深度＋同一組 SfM 位姿」：F-score@5cm 0.654、@10cm 0.932。
  - 找出兩個主要失敗區：**窗戶**（31.4–33.0 秒）的 MVS 深度太近，大約 0.6 m，LiDAR 是 1.4 m；**電視的黑色螢幕**反光，MVS 把倒影重建成牆後 1–2 m 的「鏡中房間」。
  - 網頁加入只用照片的網格。
- 目前狀態／尚未完成：
  - 還沒做任何修正，例如更嚴格的過濾或遮罩。拿掉窗戶和電視兩段照片的 what-if，F-score@5cm 也只到 0.470。
  - 尺度和所有評估都靠官方軌跡；手機自拍場景還沒有定尺度的方法。
  - 交接說明要求的「網格疊原始稀疏點雲，檢查床架和桌緣」還沒做。

## 2. 修改紀錄

| 檔案或程式位置 | 修改前後差異 | 原因與可能副作用 |
|---|---|---|
| `scripts/run_mvs.py` | 新增 `pose_source: sfm_model`（`prepare_sfm_model`）：讀 COLMAP 模型、檢查已定位張數、等間隔抽樣、把沒選到的影格取消定位（deregister）、去畸變。匯出時深度改用 SfM 單位，PNG 刻度依每個 run 的深度範圍決定，`frames.json` 記錄 `depth_unit`、`metres_per_unit`、`world_frame`。stereo 階段每 60 秒印一次進度 | 接上薪愷的模型。官方位姿的流程不變：用改過的程式重跑，網格逐點相同 |
| `configs/mvs_rgb1805.yaml`（新增） | 交接模型、照片資料夾、預期 1,730 張已定位、`frame_stride: 3`、PatchMatch 預設值 | 只跑過這一組設定 |
| `scripts/align_to_arkit.py`（新增） | 用官方軌跡的相機中心（插值到每張照片的時間）求 SfM → ARKit 的相似轉換（Umeyama），寫 `alignment.json` | **只用於評估和顯示**，重建本身沒用到軌跡 |
| `scripts/tsdf_common.py` | 新增 `umeyama`、`load_alignment` | — |
| `scripts/compare_depth.py`、`run_tsdf.py`、`compare_to_arkit.py`、`export_glb.py` | 新增 `--alignment`：SfM 單位的輸入必須提供，公尺單位的輸入會拒絕。`run_tsdf.py` 會把 2 cm 體素等公尺設定換算成 SfM 單位，網格仍留在 SfM 座標系 | 尺度只換算設定和評估，不改動重建結果 |
| `scripts/make_lidar_control.py`（新增） | 把同一時刻的 LiDAR 深度重新取樣到 MVS 影格，寫成 `run_tsdf.py` 能讀的 `frames.json`：影格和位姿相同，只有深度不同 | 對照實驗用來分開位姿誤差和深度誤差；會讀 LiDAR，只能用於評估 |
| `scripts/subset_manifest.py`（新增） | 依影像編號拿掉一段影格，另存一份 `frames.json`，並記錄原因 | 只用於 what-if |
| `scripts/analyze_mvs_errors.py`（新增） | 把每張 MVS 深度投影回 ARKit 座標，量到 ARKit 網格的距離；找出連續出錯的影格段；把網格切成相連的碎塊來分析 | 用到 ARKit 網格和 LiDAR，**只能解釋誤差，不能拿來調這個場景的參數** |
| `scripts/build_mvs_notebook.py`、`notebooks/mvs_rgb1805_colab.ipynb`（新增）、`notebooks/mvs_known_pose_colab.ipynb` | 新筆記本固定在交接 commit `a5f814b`，逐張核對照片雜湊；舊筆記本只更新時間說明 | 改了內嵌的檔案就要重建筆記本 |
| `web/models.json`、`docs/assets/tsdf_rgb1805_001.jpg`、`docs/mvs-rgb1805-results.json`、本文件、README、`team-guide.md`、`learning-notes.md` | 網頁加入只用照片的網格；結果證據、預覽圖和說明 | 只代表這一個開發場景 |

## 3. 實驗紀錄

- 動機與待驗證假設：
  1. 薪愷的 SfM 位姿夠不夠準，能不能讓 MVS 算出可用的深度？
  2. 網格誤差主要來自位姿，還是來自 MVS 深度？
- 資料：
  - SfM 模型：`handoff/rgb1805/sparse/0`（commit `a5f814b`）。1,805 張中有 1,730 張已定位，47,812 個 3D 點，重投影誤差 0.627 px；只有一個 SIMPLE_RADIAL 相機，f = 530.87、cx = 320、cy = 240。
  - 照片：Colab 上用 `prepare_scene.py --config configs/sfm_rgb1805.yaml` 下載，逐張和 `handoff/rgb1805/images.sha256` 核對，全部相同。
  - 抽樣：每 3 張取 1 張，共 577 張。取消定位其他影格後，剩 38,074 個點，平均追蹤長度 8.83，重投影誤差 0.625 px。去畸變後是 PINHOLE 638×478。
- 環境：
  - Colab：NVIDIA L4（23 GB），Python 3.13.18，`pycolmap-cuda12` 4.2.1，NumPy 2.4.6。
  - 本機：Windows 11，Python 3.10.9，Open3D 0.19.0。
- Run 與結果：

  **`mvs_rgb1805_001`（Colab，三個階段都成功）**

  | 階段 | 結果 | 耗時 |
  |---|---|---:|
  | prepare | 577 張；去畸變 577 張 | 11 秒 |
  | stereo | 577 張 geometric 深度圖 | 6,636 秒 |
  | export | 577 張，缺漏 0；有效深度比例平均 55.8%；PNG 刻度 1,607／單位，沒有像素超出範圍 | 51 秒 |

  **尺度對齊（`alignment.json`，評估用）**：571 張照片的時間落在軌跡範圍內。

  | 項目 | 數值 |
  |---|---:|
  | 尺度 | 0.33721 m／單位 |
  | 相機中心殘差中位數／p90／最大 | 5.9／11.1／34.4 cm |
  | 依時間：開頭 0–7 秒、結尾 52–60 秒 | 10.8 cm、10.4 cm（中段 3.3–7.7 cm） |
  | 旋轉誤差中位數／p90（240 張和位姿同時刻的照片） | 2.8°／6.1° |

  **MVS 深度 vs LiDAR 深度（`compare_lidar.json`）**：參考是信心度 2、0.1–4.0 m 的 LiDAR 像素；577 張中有 562 張有比較到。

  | 項目 | 第一階段（官方位姿，前 60%） | 本階段（SfM 位姿，全程） |
  |---|---:|---:|
  | 影格 | 358 | 577 |
  | 涵蓋率 | 50.0% | 56.5% |
  | 絕對誤差中位數 | 2.5 cm | 4.0 cm |
  | 2／5／10 cm 內 | 41.9%／70.9%／86.1% | 17.9%／61.5%／81.4% |
  | 帶號誤差中位數 | −0.3 cm | −2.1 cm |
  | 相對誤差中位數 | 2.3% | 3.6% |

  **TSDF 網格 vs ARKit 網格**（點到網格面距離；SfM 座標系的網格先用 `alignment.json` 轉到 ARKit 座標）：

  | Run | 深度 | 位姿 | 影格 | P@5cm | R@5cm | F@2／5／10cm | 我們→ARKit p90 |
  |---|---|---|---:|---:|---:|---|---:|
  | `tsdf_baseline_002` | LiDAR | 官方 | 596 | 99.0% | 92.9% | 0.692／0.958／0.979 | 2.8 cm |
  | `tsdf_lidar_same_frames_rgb1805_001` | LiDAR | 官方 | 240 | 98.5% | 35.6% | 0.322／0.523／0.554 | 3.4 cm |
  | `tsdf_control_lidar_sfmpose_001` | LiDAR | **SfM** | 577 | 68.1% | 62.9% | 0.284／0.654／0.932 | 7.8 cm |
  | **`tsdf_rgb1805_001`** | **MVS** | **SfM** | 577 | **47.4%** | **44.1%** | 0.207／**0.457**／0.696 | **152 cm** |
  | `tsdf_ablation_no_window_tv_001`（what-if） | MVS | SfM | 537 | 50.6% | 43.9% | 0.214／0.470／0.715 | 29.1 cm |

  - 第 2 列只有 240 張：官方位姿約 10 Hz，577 張裡只有這 240 張在 5 ms 內有位姿，而且都在掃描前 60%，所以 recall 很低，不能當完整對照。
  - 第 1 列到第 3 列：深度一樣是 LiDAR，只是把位姿換成 SfM，F@5cm 從 0.958 掉到 0.654；但 F@10cm 還有 0.932。所以 SfM 位姿大約帶來 5–10 cm 等級的誤差。
  - 第 3 列到第 4 列：位姿相同，只是把深度換成 MVS，F@5cm 從 0.654 再掉到 0.457，F@10cm 從 0.932 掉到 0.696；p90 從 7.8 cm 變成 152 cm。所以大的離群表面來自 MVS 深度。

  **誤差位置分析（`analyze_mvs_errors.py`）**：MVS 深度點中只有 1.87% 離 ARKit 網格超過 30 cm，但它們形成了大片的錯誤表面：網格有 14.7% 的面積離 ARKit 超過 30 cm，12.2% 超過 1 m。

  | 影像編號（時間） | 占所有離群點 | 在房間外 | MVS／LiDAR 深度中位數 | 原因（看過照片） |
  |---|---:|---:|---|---|
  | 943–991（31.4–33.0 秒） | 53.3% | 0% | 0.57 m／1.42 m | 對著窗外拍：窗簾、過曝的戶外建築 |
  | 1414–1480（47.1–49.3 秒） | 15.6% | 85.8% | 1.49 m／1.47 m | 電視黑色螢幕上的倒影 |
  | 420–459（14.0–15.3 秒） | 6.4% | 3.4% | 1.51 m／1.55 m | 未確認 |
  | 1510–1525（50.3–50.8 秒） | 3.2% | 80.1% | 1.74 m／1.67 m | 同一台電視，換了角度 |
  | 1210–1219、732–805 | 1.3% | 45–51% | — | 未確認 |

  - 窗戶那段整張深度圖都太近，所以錯誤表面是飄在窗前、房間裡面的。
  - 電視那段的離群點中位數位置在 ARKit 座標 (2.3, 4.1, 0.2) m，在電視牆（房間 y 最大 2.88 m）後方 1–2 m、高度接近地板。這和「垂直鏡面映出的地板」位置相符。網格裡最大的兩塊錯誤碎塊（2.7 m² 和 1.5 m²）也在 y ≈ 4.2 m。
  - 刪掉小碎塊幫助有限：只保留 1 萬面以上的碎塊時，錯誤面積從 14.7% 降到 10.3%，但也刪掉了 18% 的面積。
  - 拿掉窗戶和電視兩段照片（what-if）後，錯誤面積還有 9.9%，因為其他角度也看得到電視倒影。

- 實際指令：

  ```powershell
  # Colab：notebooks/mvs_rgb1805_colab.ipynb（L4 GPU），內容等同
  #   python scripts/prepare_scene.py --config configs/sfm_rgb1805.yaml
  #   python scripts/run_mvs.py --config configs/mvs_rgb1805.yaml --run-name mvs_rgb1805_001
  # 下載 mvs_rgb1805_001.zip，解壓到專案根目錄後在本機：
  $al = "outputs/mvs_rgb1805_001/alignment.json"
  .venv\Scripts\python.exe scripts\align_to_arkit.py --mvs-run outputs/mvs_rgb1805_001
  .venv\Scripts\python.exe scripts\compare_depth.py --mvs-run outputs/mvs_rgb1805_001 --alignment $al
  .venv\Scripts\python.exe scripts\run_tsdf.py --frames-manifest outputs/mvs_rgb1805_001/export/frames.json --alignment $al --run-name tsdf_rgb1805_001
  # 對照組：LiDAR 深度＋同一組 SfM 位姿；以及 LiDAR＋官方位姿的相同時刻
  .venv\Scripts\python.exe scripts\make_lidar_control.py --mvs-run outputs/mvs_rgb1805_001 --alignment $al --output outputs/control_lidar_sfmpose_001
  .venv\Scripts\python.exe scripts\run_tsdf.py --frames-manifest outputs/control_lidar_sfmpose_001/frames.json --alignment $al --run-name tsdf_control_lidar_sfmpose_001
  .venv\Scripts\python.exe scripts\run_tsdf.py --same-frames-as outputs/mvs_rgb1805_001/export/frames.json --run-name tsdf_lidar_same_frames_rgb1805_001
  # what-if：拿掉窗戶和電視兩段（範圍是用 ARKit 網格找出來的，只是診斷）
  .venv\Scripts\python.exe scripts\subset_manifest.py --manifest outputs/mvs_rgb1805_001/export/frames.json --drop 943-991 --drop 1414-1480 --reason "<原因>" --output outputs/ablation_no_window_tv_001
  .venv\Scripts\python.exe scripts\run_tsdf.py --frames-manifest outputs/ablation_no_window_tv_001/frames.json --alignment $al --run-name tsdf_ablation_no_window_tv_001
  # 每個 SfM 座標系的網格都加 --alignment $al；tsdf_lidar_same_frames_rgb1805_001 是公尺座標，不加
  .venv\Scripts\python.exe scripts\compare_to_arkit.py --run outputs/tsdf_rgb1805_001 --alignment $al
  .venv\Scripts\python.exe scripts\analyze_mvs_errors.py --mvs-run outputs/mvs_rgb1805_001 --control outputs/control_lidar_sfmpose_001 --alignment $al --mesh outputs/tsdf_rgb1805_001/mesh.ply --mesh outputs/tsdf_control_lidar_sfmpose_001/mesh.ply --mesh outputs/tsdf_ablation_no_window_tv_001/mesh.ply --output outputs/mvs_rgb1805_001/error_analysis.json
  .venv\Scripts\python.exe scripts\export_glb.py --input outputs/tsdf_rgb1805_001/mesh.ply --output outputs/tsdf_rgb1805_001/mesh_web.glb --up-axis z --alignment $al
  ```

- 與 baseline 的可比性：
  - ARKit 網格和 LiDAR 同源，所以這些數字是一致性指標，不是精度。
  - SfM 網格的評估多了一層對齊誤差：相似轉換只用相機中心求出，殘差約 6 cm。
  - 各列的影格數不同，公平比較要看「同 577 張、同 SfM 位姿」的第 3、4 列。
- 完整輸出位置：
  - Colab 結果：`outputs/mvs_rgb1805_001/`（深度 PNG、RGB、sparse 模型、report、`alignment.json`、`compare_lidar.json`、`error_analysis.json`）。
  - 網格：`outputs/tsdf_rgb1805_001/`、`outputs/tsdf_control_lidar_sfmpose_001/`、`outputs/tsdf_ablation_no_window_tv_001/`、`outputs/tsdf_lidar_same_frames_rgb1805_001/`。
  - 彙整在 `docs/mvs-rgb1805-results.json`。

![俯視：左 LiDAR TSDF（官方位姿），中 只用照片（SfM 位姿＋MVS 深度），右 ARKit 網格](assets/tsdf_rgb1805_001.jpg)

中間的網格上方（電視牆後）那一片深色表面，就是電視倒影被重建出來的「鏡中房間」。

## 4. 自主決策紀錄

- 做了什麼選擇及原因：
  - **每 3 張取 1 張（577 張）**：涵蓋整段掃描，Colab 大約 2 小時跑得完；全部 1,730 張大約要 3 倍時間。
  - **PatchMatch 維持預設值**：和第一階段相同，兩次結果才能比較。
  - **取消定位沒選到的影格，而不是只去畸變選到的照片**：只去畸變部分照片時，`patch-match.cfg` 可能指到沒有去畸變的照片。
  - **網格留在 SfM 座標系**：和芊綺的 3DGS 一致。只有網頁用的 GLB 轉到 ARKit 座標，這樣四個模型在網頁上的方向和位置才一致。
  - **加做「LiDAR 深度＋SfM 位姿」對照**：只換一個變因，才能把位姿誤差和深度誤差分開。
  - **what-if 明確標成診斷**：拿掉的影格範圍是用 ARKit 網格找出來的，不能當成方法，也不拿來調參（AGENTS.md 第 7 條）。
- 考慮的替代方案與取捨：
  - 用全部 1,730 張：涵蓋更密，但 PatchMatch 時間約 3 倍，這次沒做。
  - 用 LiDAR 深度來求尺度：手機場景沒有 LiDAR，所以沒採用，仍然用相機軌跡。
  - 用 COLMAP `stereo_fusion` 代替 TSDF：這次沒做；它的一致性檢查可能擋掉部分倒影，但還沒有證據。
- 已驗證事實：
  - SfM 位姿本身會讓網格掉到 F@5cm 0.654（LiDAR 深度不變），但大多數誤差在 10 cm 內（F@10cm 0.932）。
  - 大的離群表面來自 MVS 深度：在位姿相同的對照組裡，沒有任何面積離 ARKit 超過 30 cm。
  - 窗戶那段（943–991）的 MVS 深度中位數 0.57 m，LiDAR 是 1.42 m；電視那段的離群點落在電視牆後方。這兩點都看過照片確認。
  - 一次性檢查（沒有寫成程式）：把 MVS 深度整體乘上 1.0182，讓中位數比例變成 1，誤差反而從 4.0 cm 變成 4.3 cm。所以 −2.1 cm 的帶號誤差不是單純的尺度偏差。
- 尚未驗證的推測：
  - 窗戶：可能因為戶外過曝、窗簾半透明、戶外景物遠超過稀疏點決定的深度範圍。還沒有實驗確認。
  - 電視：倒影在不同視角下會一致地移動，所以 geometric 一致性檢查擋不掉。只從位置和照片判斷，沒有做遮罩實驗。
  - SfM 的主點固定在 (320, 240)，官方內參中位數是 (316.7, 232.0)；焦距也固定，官方每張在 522.5–541.5 之間變動。這可能是 SfM 位姿誤差的一部分原因，但沒有驗證。
  - L4 每張 11.5 秒，第一階段 T4 每張 14.0 秒。但照片數和鄰近照片不同，不能直接說 L4 快多少；之前估計的「快 2–3 倍」並不成立。

## 5. 驗證與限制

- 已執行的檢查及實際結果：
  - Colab zip 完整（zip 測試通過），所有路徑都在 `outputs/mvs_rgb1805_001/` 底下。
  - 官方位姿的流程用改過的程式重跑，LiDAR 網格和第一階段的 MVS 網格都逐點相同。
  - 本機 30 張的完整測試（用 LiDAR 代替 PatchMatch）：尺度誤差 0.1%，網格位置正確（之前的測試）。
  - 對照組和 what-if 先用暫存程式做一次，再用正式程式重做：577 張深度 PNG 和兩個網格完全相同。
  - SfM 單位的輸入不給 `--alignment` 會清楚報錯，公尺單位的輸入給了會被拒絕。
  - 網頁的四個模型都載入成功，主控台沒有錯誤。
- 未驗證事項、已知問題：
  - 沒有調任何 PatchMatch 或 TSDF 參數。
  - 窗戶和電視只能靠事後分析找出來，重建流程還沒有辦法自動排除。
  - 手機場景的尺度、和雷射真值的比較都還沒做。
  - 交接說明要求的「網格疊稀疏點雲」檢查還沒做。
- 重現方式：照第 3 節指令。Colab 端在 L4 上約 2 小時，本機端約 5 分鐘。

## 6. 知識交付

- **一次只換一個變因**：深度相同、只換位姿，或位姿相同、只換深度，才能說清楚誤差來自哪裡。`make_lidar_control.py` 就是做這件事。
- **MVS 怕鏡面和窗戶**：倒影看起來就像「鏡子後面還有一個房間」，而且各視角互相一致，所以 MVS 會把它當成真的表面。窗外的景物太遠、太亮，深度也容易估錯。
- **相似轉換（Sim(3)）**：SfM 沒有公尺單位，原點和方向也是任意的。用 7 個參數（1 個尺度、3 個旋轉、3 個平移）把它對到 ARKit 座標。這只是評估工具，手機場景要另外定尺度。
- **少量錯誤點可以造成大片錯誤表面**：只有 1.87% 的深度點離群，但它們在 TSDF 裡連成整片，占了網格 14.7% 的面積。所以要同時看點的比例和網格面積。
- 優先閱讀程式：`scripts/run_mvs.py` 的 `prepare_sfm_model`、`scripts/align_to_arkit.py`、`scripts/make_lidar_control.py`、`scripts/analyze_mvs_errors.py` 的 `depth_level`。
- 理解檢查：
  1. 為什麼「LiDAR 深度＋SfM 位姿」的 F@5cm 是 0.654，F@10cm 卻有 0.932？這代表 SfM 位姿誤差大概有多大？
  2. 電視倒影為什麼會出現在牆後、而且高度接近地板？
  3. 只有 1.87% 的深度點離群，為什麼網格有 14.7% 的面積是錯的？
  4. 為什麼拿掉窗戶和電視影格的 what-if 不能當成正式方法？
  5. `run_tsdf.py` 遇到 SfM 單位的深度時，為什麼要把 2 cm 體素換算成 SfM 單位？

## 7. 後續建議

| 優先順序 | 下一步 | 預期效益 | 成本與不確定性 |
|---|---|---|---|
| 1 | 照交接說明，把網格和原始稀疏點雲疊在一起，檢查床架和桌緣 | 回應薪愷的交付要求，也能看出位姿誤差在哪裡 | 本機做，成本低 |
| 2 | 更嚴格的 PatchMatch 過濾（例如提高 `filter_min_num_consistent`、`filter_min_triangulation_angle`），或改用 `stereo_fusion` 的一致性點雲 | 減少倒影和窗外的錯誤表面 | 每次要在 Colab 重跑約 2 小時，涵蓋率可能下降；應該在另一個場景驗證，避免只對這個場景調參 |
| 3 | 遮罩鏡面和窗戶（例如用語意分割找出電視和窗戶） | 直接處理這次找到的兩個失敗區 | 要引入新模型，工作量較大 |
| 4 | 請薪愷評估 SfM 是否要調整主點或每張的焦距 | 可能降低 5–10 cm 等級的位姿誤差 | 只是推測，需要重跑 SfM 才知道 |
| 5 | 手機自拍場景的尺度：量一個已知長度的物體 | 打通手機照片到公尺網格的流程 | 需要拍攝和量測 |
