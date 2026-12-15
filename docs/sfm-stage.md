# SfM 第一階段交付（2026-12-15）

## 1. 工作摘要

已完成環境檢查、安裝 PyCOLMAP 3.11.1、下載一個 ARKitScenes RGB 場景、執行 baseline 與一次增加抽樣密度實驗、輸出相機及稀疏點雲、產生離線互動預覽。
流程可執行，但目前仍是分塊的局部重建，不能宣稱整個房間重建完成。
MVS、表面網格、GLB、3DGS、上傳網站尚未實作／驗證。

## 2. 修改紀錄

| 檔案 | 修改與原因 | 限制／副作用 |
|---|---|---|
| `AGENTS.md` | 將使用者先前提供的規範原文存入專案，供後續階段遵循 | 未加入額外授權或修改規範 |
| `requirements.txt`、`requirements.lock.txt` | 新增 PyCOLMAP 3.11.1、Plotly 5.24.1 及其依賴，全部安裝在 `.venv` | CPU build；沒有獨立 COLMAP CLI |
| `configs/sfm_baseline.yaml` | 固定 180 張、SIMPLE_RADIAL、單一共享相機、CPU 8 threads、sequential overlap 10、seed 0 | 共用相機是同一影像串流的假設 |
| `configs/sfm_dense_sampling.yaml` | 只將抽樣數由 180 改成 360，保留 baseline | 運算、儲存成本提高；均勻抽樣影格集合也隨之改變 |
| `scripts/prepare_scene.py` | RGB 選擇性下載、SHA-256、時間排序抽樣、manifest、預覽 | 原始 640×480，未提高畫質；拒絕覆寫既有 prepared 目錄 |
| `scripts/run_sfm.py` | 特徵提取、配對、incremental mapping、模型與統計輸出、可驗證的資料庫快取重用 | 每次用新 run 名稱；多執行緒仍可能造成細小數值差異 |
| `scripts/view_sfm.py` | standalone Plotly HTML、PCA 投影 PNG | HTML 最多顯示 25,000 點；PNG 隱藏最遠 2% 點以利閱讀，原 PLY 未刪點 |
| `scripts/inspect_sfm_gap.py` | 匯出分塊交界照片與 Laplacian variance，供診斷 | 此數值受影像紋理影響，不能單獨當模糊真值 |
| `README.md`、本文件、`sfm-results.json` | 更新操作方式、實測結果、限制與決策 | 數值僅代表此開發場景 |

## 3. 實驗紀錄

### 輸入與環境

- ARKitScenes raw / Training / `47333462` / `vga_wide`。
- 官方資產 URL：`https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/raw/Training/47333462/vga_wide.zip`。
- ZIP 670,242,432 bytes，1,805 張 RGB，640×480；完整 SHA-256 與逐張來源見各 run 的 `input_manifest.json`。
- 未下載或讀取官方深度、信心度、內參、軌跡、網格或雷射真值。
- Python 3.10.20、NumPy 1.26.4、PyCOLMAP 3.11.1（`has_cuda=False`），最多 8 CPU threads。
- V100 32GB 已在前一階段通過 PyTorch GPU 運算測試，本階段 SfM 未使用 GPU。
- 初始焦距由工具預設估計，未使用已知內參；Bundle Adjustment 會最佳化焦距與徑向畸變，主點維持影像中心。
- 設定及 COLMAP 完整預設值保留於每個 run 的 `config.yaml`、`resolved_options.txt`。

### 實驗動機與結果

Baseline 先驗證 180 張影像能否形成一個房間的重建。觀察到 3 個分塊後，假設更密的時間抽樣能改善相鄰視角連接；只把數量改成 360，不變更相機或匹配設定。

| 指標 | baseline 180 張 | 增加密度 360 張 |
|---|---:|---:|
| Run | `sfm_baseline_001` | `sfm_dense_003` |
| 重建分塊數 | 3 | 2 |
| 最大分塊註冊照片數 | 62 | 179 |
| 最大分塊占全部輸入 | 34.44% | 49.72% |
| 最大分塊 3D 點數 | 5,222 | 11,400 |
| 最大分塊平均 track length | 5.13 | 8.08 |
| 最大分塊平均重投影誤差 | 0.47065 px | 0.47283 px |
| 至少 15 個 inlier 的照片配對 | 481 | 1,306 |
| 本次程序耗時 | 84.98 s | 139.58 s，使用中斷執行的快取 |

360 張的兩塊分別註冊 179、148 張，共 327 張，兩塊沒有共同照片，因此 327/360 不能當作同一完整模型的註冊率。
180 張的另外兩塊為 46、19 張。所有分塊均保留，預覽只依註冊照片數選最大分塊。
不同分塊有各自座標與尺度，不能直接合併檔案來宣稱已連接。

`sfm_dense_002` 在配對期間收到 SIGTERM（exit 143），沒有完成結果；當時 cgroup 的 OOM/oom_kill 計數為 0，終止原因未確認。
已保留其日誌、資料庫與中斷狀態。`sfm_dense_003` 對來源資料庫做 integrity check、確認設定與 manifest 相同，再複製到新 run 續跑。
因此 139.58 秒不是 360 張冷啟動時間，不能直接作等條件速度比較。

### 實際指令

```bash
source .venv/bin/activate
python -m pip install pycolmap==3.11.1 -c constraints.txt
python -m pip install plotly==5.24.1 -c constraints.txt

python scripts/prepare_scene.py
OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 python -u scripts/run_sfm.py --run-name sfm_baseline_001 > outputs/logs/sfm_baseline_001.log 2>&1
python scripts/view_sfm.py outputs/sfm_baseline_001

python scripts/prepare_scene.py --config configs/sfm_dense_sampling.yaml
OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 python -u scripts/run_sfm.py --config configs/sfm_dense_sampling.yaml --run-name sfm_dense_002 > outputs/logs/sfm_dense_002.log 2>&1

# 上一個程序已停止後，保留原始目錄並以新 run 續跑。
OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 python -u scripts/run_sfm.py --config configs/sfm_dense_sampling.yaml --run-name sfm_dense_003 --reuse-database outputs/sfm_dense_002/database.db > outputs/logs/sfm_dense_003.log 2>&1
python scripts/view_sfm.py outputs/sfm_dense_003
python scripts/inspect_sfm_gap.py outputs/sfm_dense_003
```

資料已準備完成時略過 `prepare_scene.py`。重跑請更換 run 名稱，不覆寫原結果。
若要比較冷啟動耗時，使用新 run 且不指定 `--reuse-database`。

## 4. 自主決策紀錄

- 使用 PyCOLMAP 而非安裝系統 COLMAP：滿足套件放在 `.venv` 的要求，快速驗證核心 SfM；代價是目前無 CUDA MVS／獨立 CLI。
- 選官方範例場景且只取 VGA RGB：控制初期資料量，未使用官方位姿繞過照片重建問題。
- 採 sequential matching：來源是按時間排序的單一影像串流，比全照片兩兩配對成本低；可能漏掉較遠時間的重疊視角。
- 先增加抽樣密度，未同時更換相機模型或放寬幾何門檻，保留可解釋的比較。
- 中斷後保留原 run，驗證快取後續跑，避免覆寫失敗紀錄。
- 未繼續無目的搜尋參數；目前交付 SfM baseline 與已確認的分塊限制，下一階段應針對斷裂原因處理。

已驗證：增加抽樣密度後最大分塊比例、點數、track length 提升，但分塊仍存在，且重投影誤差沒有明顯改善。
尚未證實：造成斷裂的主要因素究竟是模糊、低紋理、視差不足、匹配範圍或相機模型。

## 5. 驗證與限制

已完成：兩次 SfM 完整執行；套件 `pip check`；腳本語法檢查；輸出模型可重新載入；HTML 與 PNG 匯出；檢視 RGB 與點雲預覽；確認兩塊沒有共用照片。

360 張的分塊 0 註冊影格範圍為 index 0–193，分塊 1 為 198–345。交界約為時間戳 57384–57386 秒。
`gap_contact_sheet.jpg` 顯示該區域從窗邊轉向白牆及桌面；細節量與 Laplacian variance 明顯變化，可能造成幾何約束變弱，但未由單一影像指標證實因果。
Baseline 的幾何驗證配對圖中，171/180 張屬同一連通分量，表示「有配對路徑」也不保證能共同註冊成一致的 3D 模型。

重投影誤差是照片平面的像素差，不是房間的公分誤差。未對照雷射真值，未驗證實際尺度、完整度、外觀渲染品質或新場景泛化。
資料目前僅作開發使用，沒有用獨立驗收場景反覆調參。

## 6. 知識交付

優先閱讀 `configs/sfm_baseline.yaml`，再看 `scripts/run_sfm.py` 中的三個呼叫：

1. `extract_features`：每張圖找出可辨識的 SIFT 特徵。
2. `match_sequential`：在不同照片中找同一物理位置，並驗證幾何關係。
3. `incremental_mapping`：三角化 3D 點、註冊相機、透過 Bundle Adjustment 降低重投影誤差。

接著閱讀 `report.json` 和 `cameras.json`：後者的 `T_camera_world_3x4` 是世界座標到相機座標，`center_world` 是相機在世界中的位置。
`sparse/<id>/points.ply` 是幾何稀疏點雲，沒有三角形表面，也不是 3DGS 的高斯 PLY。

本次問題解決方式是先保留可重現 baseline，再用單一可解釋的輸入改動檢驗假設，同時檢查覆蓋率與誤差，避免只挑好看的指標。

理解檢查：

1. 為什麼 0.47 px 的重投影誤差不能解讀成房間尺寸很準？
2. 為什麼 179 + 148 張照片，不能宣稱得到一個包含 327 張照片的模型？
3. 相機位姿與稀疏點雲，後續分別如何供 MVS 和 3DGS 使用？
4. 為什麼改成 360 張後，即使誤差幾乎不變，結果仍有部分改善？

## 7. 後續建議

| 優先順序 | 工作 | 效益 | 成本與限制 |
|---|---|---|---|
| 1 | 針對窗邊交界檢查幾何配對與重訪視角，再設計一次受控的匹配策略實驗 | 優先解決完整場景斷裂 | 額外 CPU 運算；未保證能跨越弱視差區域 |
| 2 | 固定一個已成功註冊的局部範圍，接 MVS 與 Splatfacto | 驗證雙輸出介面及工具相容性 | 需要 CUDA 工具及其他套件；局部成功不代表全房間成功 |
| 3 | 固定流程後跑獨立場景與自拍資料，再接網頁 | 驗證目標使用情境 | 需要額外拍攝與整合時間 |

目前不把局部稀疏點雲當作其他組的正式模型，也不以漂亮預覽取代完整度驗證。
