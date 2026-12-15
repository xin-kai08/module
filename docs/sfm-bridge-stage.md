# SfM 分塊診斷與補配對階段（2026-12-15）

## 1. 工作摘要

已完成現有配對診斷、一次有預算上限的補配對實驗、原始資料保全驗證與幾何一致性檢查。
最大分塊從 179/360 增為 189/360；兩塊由沒有共同照片，變為共用 20 張照片。
仍然輸出兩個模型，沒有執行模型合併，也沒有證明完整房間幾何正確。
新增配對存在重複花紋誤配疑慮，BA 線性求解警告增加，因此保留 baseline，候選設定尚未取代預設。
MVS、GLB、3DGS 與上傳網站均未在本階段執行。

## 2. 修改紀錄

| 程式／文件 | 修改前後與原因 | 限制或副作用 |
|---|---|---|
| `scripts/diagnose_sfm.py` | 新增固定參考分塊的配對圖、跨塊配對及最短連接路徑診斷 | 使用本場景的命名及交界索引；連通性不是幾何正確性的證明 |
| `scripts/sfm_pairs.py` | 新增受限子集合的全配對，將新配對補回完整資料庫；原有資料列不覆寫 | 增加 CPU 成本；更多比較也可能增加重複紋理誤配 |
| `scripts/run_sfm.py` | 原本只有 sequential，現在可選 `sequential_plus_subset_exhaustive`；快取允許只有補配對策略不同 | 嚴格檢查輸入、基礎設定及工具版本；原 baseline 路線保留 |
| `scripts/run_sfm.py` | 將快取檢查移到 try 區塊、來源資料庫改用唯讀開啟 | 一般 Python 錯誤能寫入 failed 報告；不宣稱能捕捉所有外部終止訊號 |
| `configs/sfm_bridge_matching.yaml` | 新增候選設定，360 張輸入不變，額外比較時間窗 150–230 與 32 張全程抽樣影格 | 106 張只用於補配對，並未把重建輸入縮成 106 張 |
| `scripts/verify_sfm_extension.py` | 新增實際資料庫保全、設定及預算檢查 | 檢查資料保存與可比性，不是重建精度真值 |
| `scripts/view_pair_matches.py` | 新增幾何驗證後對應的視覺檢查 | 原始 RGB 配對圖只保留在本地 outputs |
| `scripts/compare_sfm_geometry.py` | 新增共享相機的相似變換與朝向比較 | 僅內部一致性、無真值；未合併模型 |
| `docs/sfm-bridge-*.json`、本文件 | 新增診斷、檢查、結果證據 | 只有一個開發場景，不能推論到所有照片 |
| `README.md`、`docs/team-guide.md`、`docs/learning-notes.md` | 更新入口與知識紀錄 | 保留原階段報告，不改寫既有數值 |

套件與模型版本未變，沒有重新下載資料或更換 GPU 環境。

## 3. 實驗紀錄

### 診斷依據

固定參考為 `sfm_dense_003`，資料仍為 ARKitScenes `47333462` 的同一批 360 張 RGB。

- 原資料庫共有 2,729 組曾處理配對，其中 1,306 組至少有 15 個幾何 inlier。
- 原兩塊間嘗試過 288 組直接配對，沒有直接通過上述統計門檻的配對。
- 整體配對圖仍有一個 346 張的大連通分量，包含兩塊與 19 張未註冊照片。
- 最短橋接路徑是 188→196→198，兩段分別有 30、18 個 inlier，均為 `PLANAR_OR_PANORAMIC`。
- 所以「配對圖可連通」不等於「有足夠、可靠的三維幾何可註冊全部相機」。

完整診斷見 [補配對前](sfm-bridge-before.json)、[補配對後](sfm-bridge-after.json)。
資料庫某列有 0 個 stored matches，不足以推論過濾前完全沒有描述子候選對應。

### 假設與設定

假設：附近影格的平面／旋轉連接不夠，補比較較遠視角可能提供新的跨區域幾何。

保留 PyCOLMAP 3.11.1 CPU、8 threads、seed 0、同一批影像／SIFT 描述子／相機先驗、同一匹配與幾何門檻、同一 mapper 與 BA options。
只增加比較的照片組合，不放寬驗證條件。

從原 360 張 manifest 選交界時間窗 index 150–230，以及全程均勻 32 張，去重後共 106 張。
對此子集合做全配對，可能組合 5,565 組；實際補入 5,086 組新配對。
預先上限為 128 張／8,000 組。完整 mapping 仍使用全部 360 張。

### 實際結果

| 指標 | 原 360 張 `sfm_dense_003` | 補配對 `sfm_bridge_004` |
|---|---:|---:|
| 完整輸入照片 | 360 | 360 |
| 最大分塊註冊照片 | 179 | 189 |
| 最大分塊比例 | 49.72% | 52.50% |
| 最大分塊點數 | 11,400 | 12,170 |
| 最大分塊重投影誤差 | 0.472834 px | 0.472458 px |
| 最大分塊 track length | 8.079 | 8.180 |
| 分塊數 | 2 | 2 |
| 兩塊註冊照片數 | 179、148 | 189、167 |
| 兩塊共同照片 | 0 | 20 |
| 各塊聯集的獨立註冊照片 | 327 | 336 |
| >=15 inlier 的配對數 | 1,306 | 1,680 |
| 直接跨越原分塊的通過配對 | 0 | 69 |
| BA linear solver failure 日誌次數 | 9 | 57 |
| Matrix not positive definite 日誌次數 | 0 | 34 |

336 是各分塊照片聯集，不是同一完整模型的註冊數。候選分塊 0 保留原塊 0 的全部 179 張，另增加 10 張；候選分塊 1 含原塊 0 的 20 張、原塊 1 的 147 張。
新增 374 組達統計門檻的配對，並不代表 374 組都是真實正確的對應。

候選程序約 254.32 秒，其中補配對 80.78 秒、mapping 171.60 秒；SIFT 與原配對均用快取。
原 139.58 秒本身也是中斷續跑時間，不是公平的冷啟動速度比較。

### 幾何與視覺檢查

最高 inlier 的跨塊例子為 frame 175 ↔ 218，有 33 個 inlier。配對圖顯示很多落在重複地毯花紋，部分對應可疑。
這是抽查一組的結果，不足以認定所有 69 組都誤配，也不能單憑幾何驗證就認定全部正確。
本地圖：`outputs/sfm_bridge_004/cross_pair_matches.png`。

先以共享相機中心估計相似變換（旋轉、平移、尺度），再比較相機朝向：

| 比較 | 共同照片 | 中心 RMSE／目標相機 RMS 分布尺度 | 朝向差中位數 |
|---|---:|---:|---:|
| 原塊 0 → 候選塊 0 | 179 | 0.01339 | 0.574° |
| 原塊 1 → 候選塊 1 | 147 | 0.05652 | 3.628° |
| 候選塊 0 → 候選塊 1 | 20 | 0.04262 | 1.260° |

共同相機存在一定內部一致性，提供後續受控合併的線索；目前沒有設定合併通過門檻，也沒有執行合併。
這不是公尺精度或全場景正確率；20 張共同照片集中在 index 169–188，不能驗證各自遠端區域的誤差。
BA 警告增加代表部分求解步驟有數值困難，程序完成不表示每次求解步驟都成功。不能把它直接歸因於某一組錯誤配對。

最大分塊預覽與原來外觀大致相近，仍只代表局部場景：

![補配對後最大分塊的 PCA 投影](assets/sfm_bridge_004.png)

### 實際指令與重現

```bash
source .venv/bin/activate
python scripts/diagnose_sfm.py --output docs/sfm-bridge-before.json

OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 python -u scripts/run_sfm.py \
  --config configs/sfm_bridge_matching.yaml \
  --run-name sfm_bridge_004 \
  --reuse-database outputs/sfm_dense_003/database.db \
  > outputs/logs/sfm_bridge_004.log 2>&1

python scripts/diagnose_sfm.py --database outputs/sfm_bridge_004/database.db --output docs/sfm-bridge-after.json
python scripts/verify_sfm_extension.py --output docs/sfm-bridge-verification.json
python scripts/view_sfm.py outputs/sfm_bridge_004
python scripts/compare_sfm_geometry.py --output docs/sfm-bridge-geometry.json

python scripts/view_pair_matches.py \
  --database outputs/sfm_bridge_004/database.db \
  --images data/prepared/47333462_vga_wide_360/images \
  --a 0175_47333462_57381.576.png --b 0218_47333462_57388.773.png \
  --output outputs/sfm_bridge_004/cross_pair_matches.png
```

上述為實際 run 名稱與路徑。重跑請使用新 run／輸出檔名，並在驗證與檢視指令指定對應 candidate 路徑；程式拒絕覆寫既有 run 或診斷檔。
完整原始資料與資料庫未放進 GitHub，需先依第一階段建立 baseline，再使用快取。

## 4. 自主決策紀錄

- 先追蹤配對圖與幾何分類，再選一次有依據的補配對實驗，沒有先放寬門檻。
- 使用交界窗加少量全程影格，避免直接將 360 張全部兩兩比較（64,620 組）。
- PyCOLMAP 3.11.1 目前使用的 Python 介面沒有直接的任意照片對 matcher；因此在獨立子資料庫使用原生 exhaustive，再只補新資料列回完整資料庫。
- 特徵、相機先驗與原配對保留；唯讀複製原始 baseline 並檢查完整性，不在原資料庫上操作。
- 新增共享相機一致性檢查，因為候選兩塊現在有 20 張共同照片，不能只用分塊數判斷全部沒有改善。
- 仍保留候選而不取代 baseline，也未把點雲直接拼起來宣稱完整，因為未做合併與合併後驗證，且警告增加。
- 沒有執行第二次參數搜尋、全場景全配對、模型合併或 GPU 訓練。

已驗證：漏掉的跨區域比較確實能增加通過配對、局部註冊與共同照片。
尚未驗證：這些配對是否足以產生正確完整房間，以及原斷裂由哪個因素主導。

## 5. 驗證與限制

[保全檢查](sfm-bridge-verification.json) 全數通過：原資料庫 SHA-256 不變、input manifest 完全相同、原 COLMAP options 文字一致；相機、影像、keypoint、descriptor 的資料列與數量不變；所有原 matches／two-view geometry 資料列完整保留；沒有超預算。

已執行腳本語法、快取接受／拒絕檢查；相似變換計算以已知旋轉、平移及尺度案例驗證通過。原生 SfM 完成、模型可重新讀取、互動 HTML 與 PNG 匯出成功。
模型覆蓋與數值警告保存於 [run checks](sfm-bridge-run-checks.json)，共享位姿保存於 [geometry](sfm-bridge-geometry.json)。

只使用同一開發場景，未用驗收資料調參；沒有真實尺度或雷射對照，不能宣稱幾何精度提升。
seed 固定但多執行緒與額外匹配的隨機過程仍可能造成差異，單次結果不是統計顯著性的證明。
候選主分塊只增加 2.78 個百分點，仍需區分覆蓋、內部一致性與真實精度。

## 6. 知識交付

建議依序閱讀：

1. `diagnose_sfm.py`：配對圖中的節點是照片，邊是通過統計門檻的配對；平面／旋轉邊也可能連通，但未必有可靠三維約束。
2. `sfm_bridge_matching.yaml`：360 張是重建輸入，106 張是補比較的子集合，兩者用途不同。
3. `sfm_pairs.py`：複製子資料庫 → 原生配對 → `INSERT OR IGNORE` 只加入新資料列 → 完整 360 張 mapping。
4. `verify_sfm_extension.py`：用真實資料庫與來源雜湊驗證沒有覆寫 baseline，而不是只相信程式註解。
5. `compare_sfm_geometry.py`：兩塊的原點、方向、尺度不同，先對齊才能比較共同相機，不能直接把座標相減。

理解檢查：

1. 為什麼這次只選 106 張做補配對，報告仍然寫輸入 360 張？
2. 通過幾何驗證的配對增加，為什麼仍不能保證房間接合正確？
3. 兩塊有 20 張共同照片，和已完成單一模型合併，有什麼差別？
4. 為什麼比較前要確認照片、描述子、原配對與門檻不變？

## 7. 後續建議

| 優先 | 方向 | 預期效益 | 成本與限制 |
|---|---|---|---|
| 1 | 用原 baseline 的固定成功局部區域，安裝並驗證 MVS 與 3DGS 的最小雙輸出 | 優先確認產品核心後半段可行，避免一直停在單場景調參 | 需 CUDA／重建工具相容性工作；只代表局部驗證 |
| 2 | 以這 20 張共同相機做受控模型合併，再 BA 與重投影／覆蓋／警告檢查 | 可能把候選兩塊變成單一場景 | 目前尚無合併工具；需處理誤配與數值穩定性，未保證成功 |
| 3 | 固定流程後測另一場景及自拍資料，再接網站 | 驗證一般使用情境 | 額外資料與整合時間；驗收場景不反覆調參 |

兩週專案下，建議先讓固定局部場景走完雙輸出，再回來驗證完整房間的接合；兩者完成程度分開報告。
