# 專案共同流程、進度與下一階段

本頁是三位組員與各自 Agent 的共同基準。固定的是目標、階段接口與驗收方式，不固定誰負責哪個部分。開工流程與登記見 [Agent 接手規範](agent-handoff.md)、[工作登記入口](work-register.md)。

## 1. 確定的目標與主流程

一般 iPhone 的 RGB 照片／影片上傳後，提供可匯入的網格與供觀看的 3DGS。手機主流程由自己的照片估計相機資料，不依賴資料集的 LiDAR 或官方位姿。

```text
照片／影片 → 上傳與排隊 → 整理影像／抽幀／取樣
                                  ↓
                     SfM：相機內參、位姿、稀疏點雲
                                  ↓
                         去畸變 → MVS 深度
                                  ├→ TSDF 融合 → Mesh → 貼圖 GLB
                                  └→ 稀疏＋稠密點初始化、深度監督 → 3DGS
                                  ↓
                       Viewer、下載、預覽圖片與影片
```

這是資料依賴圖；目前程式為節省 GPU 記憶體依序執行 TSDF、3DGS 與匯出。3DGS 同時使用照片、相機與點雲，不是只讀深度；它不需要先把網格轉成 Gaussian。

| 交付檔案 | 內容與主要用途 |
|---|---|
| `scene.glb` | 三角網格＋貼圖；主要供其他組匯入，也可在網頁展示 |
| `mesh.ply` | TSDF 三角網格；幾何檢查與後續處理 |
| `scene.ply` | Gaussian 參數；需支援 3DGS 的渲染器，不能當一般網格 PLY 使用 |
| `viewer.html` | 自含成果的展示頁，可觀看 3DGS、切換網格與操作視角 |
| `preview.jpg`、`tour.mp4` | 預覽圖片與影片 |
| `manifest.json` 等紀錄 | 定位、深度、網格與訓練統計；不能把 completed 當成品質合格 |

## 2. 官方資料驗證線的定位

保留 PR #3 的兩條研究／保底流程：

1. 官方 RGB＋LiDAR 深度＋位姿 → Open3D TSDF → 網格／GLB。
2. 官方 RGB＋位姿 → COLMAP CUDA PatchMatch → 深度 manifest → 同一套 Open3D TSDF。

這兩條用於隔離問題、比較深度或提供保底成果。正式 RGB 後端使用 `recon/stereo.py` 的 PyTorch PatchMatch 與 `recon/train.py` 的 gsplat 訓練；未使用 Splatfacto。各線可以共存，不假設輸出可直接互換。

## 3. 目前進度與證據（2026-12-16）

| 項目 | 已做到／已驗證 | 尚未驗收或限制 |
|---|---|---|
| 第一階段 SfM | 原 180／360 張 baseline、兩分塊與補配對紀錄保留 | 舊分塊實驗不因新交付而自動變成已合併 |
| PR #2 模型交付 | 1,805 張 RGB hash 符合；1,730 張定位、47,812 點的模型可讀，索引檢查通過 | 無完整原始建模 log；未量測真實幾何精度，也未接成正式入口 |
| PR #3 官方資料線 | 作者提供完整 TSDF／MVS 紀錄；本地小型 CPU prepare、合成深度匯出、TSDF、GLB 交接通過 | 作者完整 CUDA MVS 數字未由整合階段獨立重跑；不是手機位姿估計驗收 |
| PR #4 RGB 原型 | 上傳、排隊、SfM、MVS、TSDF、3DGS、GLB、Viewer 已實作 | 完整房間、真實 iPhone 與實機效能待驗收 |
| PR #5 整合修正 | 六項已知問題、環境與 manifest 契約已修正；保留原 baseline 與模型 | 跨線深度轉換、既有模型入口、尺度標定與跨模型對齊尚未實作 |
| 整合端到端檢查 | 48 張 RGB、25 張定位、21 張深度，10 種成果下載及 Viewer 操作通過 | 僅 100 步、保留視角 PSNR 14.27 dB；證明接口流程可執行，不宣稱完整品質合格 |

程式驗證基準為 PR #5 的 `a3b8c93`；本輪新增的是共同流程與協作文件，未重跑實驗。詳見 [整合交付](integration-stage.md)、[驗證證據](integration-checks.json) 與 [修正前審查](reviews/pr-4-eeef559.md)。歷史紀錄保留當時的 PR 狀態；是否合併以 [PR #5 頁面](https://github.com/xin-kai08/module/pull/5) 為準。

## 4. 分段接口契約

以下描述目前程式，接手任一段都要確認上下游能讀取。改動接口時需在 PR 列出新舊版本、影響範圍與適配方式，並驗證消費端；不能只改檔名或宣告單位。

| 階段／實作 | 輸入 | 必須交付及接口重點 |
|---|---|---|
| 上傳／`server.py` | 12–600 張支援照片或單一可解碼影片，最多 2 GiB；詳細格式見 API 文件 | job ID、狀態與完成後 artifacts；單服務一個 worker。HEIC 未支援，手機第一輪需準備支援格式 |
| 準備／`recon/inputs.py` | 按拍攝順序命名、同鏡頭／方向／比例的影像 | `images/*.jpg`；工作根目錄 `frames.json` 是 name/source/sharpness 的列表。全部成功才發布完成清單，原始照片不覆寫 |
| SfM／`recon/sfm.py` | 正規化影像 | `registered/{cameras,images,points3D}.bin`、`registration.json`；目前單一 SIMPLE_RADIAL 相機 `[f,cx,cy,k]`，選最大分塊，保留輸入與定位數 |
| 去畸變／`recon/geometry.py` | 上述模型與影像 | `rgb/`、`cameras.json` 列表；name、T_camera_world_3x4、f、width、height、held_out。世界→相機：X_cam=R X_world+t；OpenCV 相機 x右、y下、z前 |
| MVS／`recon/stereo.py` | 去畸變影像與訓練相機 | `mvs.npz` 的 names/T/rgb/f/depth、`depth.json`。depth 為 N×H×W 的相機 Z 深度、浮點 SfM 單位、0無效；rgb 是同解析度的 RGB；f 對應深度解析度；names 與 cameras 中非 held_out 的順序一致 |
| TSDF／`recon/geometry.py:fuse` | 上述 NPZ | `mesh.npz` 的 vertices/faces/colors、`mesh.ply`、`geometry.json`；頂點、相機與深度維持同一 SfM 座標／尺度 |
| 3DGS／`recon/train.py` | 相機、照片、SfM 點、MVS 深度與紀錄 | `params.pt`、`metrics.json`、訓練前後預覽；共用原座標。params 是內部中間資料，不在 API 白名單 |
| 匯出／`recon/export.py` | 網格、Gaussian、相機與紀錄 | 上表的 GLB／PLY／Viewer／預覽影片，以及最終 manifest；確認可讀、方向、畫質與使用限制 |

共同假設：去畸變後正式流程使用單一像素焦距 f、置中主點 `(width/2,height/2)`。縮放影像必須同步處理內參；不能將 PINHOLE 的 `[fx,fy,cx,cy]` 當成 SIMPLE_RADIAL 的四個參數。

官方 MVS／TSDF 使用另一種 **dictionary 型 frames.json**：包含 frames、path_base、depth_unit、world_units 與 4×4 cam_to_world；深度為 uint16 毫米 PNG、世界位姿為公尺。它與正式工作根目錄的列表型 frames.json 不可互換。新格式版本為 schema_version=1；舊格式依現有 reader 的兼容規則處理。

SfM 距離是相對尺度，不保證直立。若要公尺或跨模型對齊，需取得尺度／相似變換的證據，並對點、深度、相機、網格與 Gaussian 一致處理及保存變換。官方 GLB 的 Z→Y 轉軸也要明確記錄。

## 5. 接下來的順序與階段交付

這是已討論的路線，不是已認領或已開始的工作。合併基準後，由使用者再決定本組員／Agent 從哪個任務開始；不固定三人的職責。

| 順序／候選工作 | 要做與留下的成果 | 驗收重點與依賴 |
|---|---|---|
| P1 完整場景基準 | 固定一組涵蓋完整場景的資料與版本，使用現有正常設定（預設 limit=300、steps=10000）跑正式重建，保存設定／輸入 hash／資源／結果 | 建立定位、深度、網格、GS 與耗時的基準；標出漏掉的區域，不能只檢查 completed。資料、預算與輸出 run 在登記後確定 |
| P2 額外場景 | 再用一個固定場景檢查是否只對原案例有效 | 先固定評估方式；若看過結果後拿來改設定，需標為開發資料，不能繼續稱獨立測試 |
| P3 iPhone 小場景 | 同一鏡頭、重疊且有位移的支援格式照片，從網頁實際上傳到下載 | 確認拍攝、取樣、定位、深度、外觀與操作問題；小案例後再擴大 |
| P4 完整房間與跨組交付 | 完整房間成果、GLB 第三方載入、Viewer；明確約定方向與是否需要公尺尺度 | 檢查覆蓋、破洞、移動視角、模型匯入與整合。必要時實測標定，不以改標籤取代換算 |
| 選用：既有模型入口／跨線適配 | 若實際需要共用 PR #2 模型或交換深度，再新增入口／轉換器 | 依第4節契約驗證；不是開始手機純RGB測試的必要前置條件 |

## 6. 驗收與研究紀錄規則

- 每次區分流程通過、品質通過、部分通過、失敗／中斷；未測寫未測。
- SfM 記輸入／定位數、分塊及缺失位置；MVS 記有效率與抽查；網格記缺口與錯面；GS 記拍攝視角及移動視角；交付記第三方載入、尺度與座標。
- 數字門檻需在該任務的資料與用途確定後預先登記，不事後降低標準讓結果通過。第一個完整場景先建立基準，不捏造已達到的品質指標。
- 預設 held_out 視角參與過 SfM，應稱固定相機解下的渲染保留視角；不能冒稱整套系統完全獨立的測試。
- 不同資料、相機解、取樣、步數或快取不可直接當公平提升比較。改參數或影響輸出的程式需新 run，保留原結果及失敗紀錄。
- 依 [AGENTS.md](../AGENTS.md) 七項交付，並以 [階段範本](stage-template.md) 保存可重現指令、版本與3–5個理解檢查。原始資料／大型模型放可存取位置，文件附路徑、hash與取得方法，勿只留會消失的 /tmp。

Agent 的交付止於 PR；審查與 main 合併由組員本人操作，詳見接手規範。
