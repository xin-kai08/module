# 分段重建、兩場景驗證與本地展示交付

## 1. 工作摘要

PIPE-001／PR #8，承接已由使用者合併的 PR #7 計畫提交（7a78790）。實驗程式基準 main 3c12c57，分支 codex/staged-reconstruction；最後核對最新main dd687b5只包含上述計畫，重建程式沒有其他變動。本輪實作與成果尚未合入main。本輪在使用者指定的台灣時間 2026-12-17 08:00 期限前交付。**P0 功能與接口驗證通過；P1、P2 均完成正式流程，但完整房間／網格品質僅部分通過；P4 本地格式、座標及操作驗收通過，品質不足如實保留。** Agent 未 merge、未更新 main、未改 ruleset／新增 CI。

現在可以從頭重建、只做一段、停在 SfM 後接續、匯入 PR #2 的單相機模型，或把同一份 MVS 分交 TSDF／3DGS。保留現有網頁上傳完整模式。三份正式成果均有 viewer.html、scene.glb、Gaussian scene.ply、mesh.ply、tour.mp4 與預覽。

尚未完成：穩定的整房定位／封閉網格、真實 iPhone 上傳案例、HEIC 適配、其他組實際載入、公尺校準與官方深度跨座標適配。網格能解析不等於完整可量測房間。

## 2. 修改紀錄

| 位置 | 修改前 → 修改後／原因 |
|---|---|
| reconstruct.py、recon/pipeline.py | 單一固定全流程 → 六階段共用入口、指定範圍、resume 與正式匯入；完整網頁 CLI 預設仍 limit300／steps10000 |
| recon/workspace.py | 只有 JSON marker → schema_version=1、檔案 hash、依賴簽章、來源、設定與相機／深度語意檢查；空檔不能提交完成狀態 |
| recon/geometry.py | 只遍歷全模型影像 → 可使用明確 image_names 子集，原相機及點雲 binary 不變；空點觀測 reshape 防護 |
| recon/export.py、recon/viewer.html | 匯出一律要求兩條線 → mesh／gaussians／all；GS-only Viewer 停用網格／避障，顯示相對尺度 |
| scripts/check_staged_workspace.py、check_artifact_geometry.py、check_gs_viewer.py | 補語意拒絕、獨立 GLB 解析與 GS-only 瀏覽器驗收；沿用原 check_viewer.py 驗收完整模式 |
| scripts/prepare_staged_data.py、build_showcase.py | 有界 RGB-only 資料準備；從實際完成產物建立本地展示入口 |
| tests/、requirements-validation.txt | 17項必要 CPU 回歸；可選獨立瀏覽器／GLB 檢查環境，不改 CUDA 套件 |
| README、共同計畫／接手／登記文件 | 更新已實作範圍、使用方式、版本、結果與下一步；歷史 baseline 保留 |

相容性：server.py 與原上傳頁未修改。完整工作仍 completed；部分工作為 stages_completed，不會被 API 當完整下載工作。manifest.version 升為2，保留 registration／depth／mesh／metrics／files 等公開欄位；files 只列原 API 可下載產物，內部 params.pt 仍不可下載。若外部程式硬性只接受 version=1，需更新 reader；workspace.json 是另一路開發者交接契約。舊版已完成下載仍可使用；只有 marker 的舊工作不能冒認成新 workspace 續跑。

副作用：匯入會複製必要上游檔案，增加磁碟用量；hash 與相機檢查增加讀取成本。不是任意模型格式轉換器。

## 3. 實驗紀錄

假設：保留同一套階段函式與座標，可以讓整條執行、分段接續及換人接手得到一致的上游幾何；正常設定再檢查兩個 RGB 場景是否可產出展示。

環境為 V100 32GB、Python3.10.20、PyTorch2.1.2+cu118、PyCOLMAP3.11.1、gsplat1.5.3，原 C3 訓練與 PatchMatch／TSDF 演算法未調參。完整環境與資料 URL／SHA256 見 [environment.json](results/staged/environment.json)、[datasets.json](results/staged/datasets.json)。本機沿用既有環境的 symlink；新機仍依 requirements 建立各自環境，不提交套件目錄。

P1：Training 47333462／visit467138 的1805張RGB；P2：Validation 41069021／visit381658 的5656張RGB，依官方清單第一個不同visit且在預算內可用場景預先固定。split CSV Git blob 為2b347453aff47f4bb1dc79c71a8ed9e25e2bb5f3。不讀官方位姿、深度或 LiDAR。P2 未用來選參數；沒有看結果後改設定重跑。

| 正式 run | 整理／選用影像 | SfM 分塊與本次使用 | MVS視角 | 有效深度比例 | 保留視角 PSNR dB | 全程分鐘 |
|---|---:|---|---:|---:|---:|---:|
| P1 原始 RGB | 295 | [6, 83, 131]，用131 | 114 | 36.90% | 25.02 | 7.00 |
| P1 接手 PR #2 | 300 | 既有1730，選300 | 262 | 41.49% | 27.33 | 10.82 |
| P2 額外場景 | 299 | [103, 44]，用103 | 90 | 28.15% | 26.92 | 7.20 |

三次均 limit=300、steps=10000，各只有一次主要跑法。P1／P2 的295／299來自正常整理時去近似重複，並非事後挑圖。PR #2 路線是在原1730定位視角中均勻選300個後續視角，模型47,812稀疏點保留；**不能把兩條P1當公平的演算法改善比較**。保留視角參與過 SfM，只是固定相機解下的渲染保留，不是全系統獨立測試。

三次主要流程合計 25.03 分鐘牆鐘；P0含初次完整、小型接手及收尾約 4.72 分鐘，保守合計 29.75 分鐘，低於3 GPU小時。這包括CPU／IO，不是精確GPU活躍時間；未量測峰值顯存。新下載僅P2 RGB約1.92GiB，低於5GiB；沒有達到45分鐘MVS停止線。既有baseline／成果未覆蓋。

P0 驗證：

1. 固定48張／100步完整流程成功，定位27、MVS23；不是完整房間品質案例。
2. 原始RGB停在SfM再resume，三個原模型binary的hash前後相同；不用重算SfM。
3. 同一SfM另行匯入、停下再續跑，T／f／RGB／depth最大差皆0；避免拿另一個重算SfM解硬比。
4. 同一MVS分別完成TSDF→GLB及3DGS→Viewer，互不要求另一支線；兩種Viewer檢查通過。
5. PR #2原模型24視角匯入及正式300視角接續通過；17項CPU回歸與6項真實深度語意拒絕通過。
6. 正式PR #2工作目錄另匯入到新目錄，只做匯出：相機、深度、權重、三個SfM binary及Gaussian PLY hash完全相同，不依賴原raw路徑。

命令、結果與hash見 [P0](results/staged/p0-validation.json)、[收尾／大型交接](results/staged/final-handoff-check.json)、[正式跑法](results/staged/principal-runs.json)、[彙整](results/staged/results.json)。完整日誌、模型與影像留在遠端 outputs/，不隨 Git clone／pull 下載。小型原始照片另保存 data/prepared/p0-48/images，其名稱與hash見 [清單](results/staged/p0-input.json)。

失敗／中斷也保留：主要監控程序曾收到SIGTERM（原因未證實），PR #2子程序仍持續，接回監控後完成，沒有重跑；因此該次原程序exit code未觀測，以實際產物及terminal status另驗收。初版GLB檢查資源開銷過大而主動停止，後改用原TSDF網格的稀疏連通分析通過，避免將UV貼圖接縫當房間裂縫。公開manifest曾列入內部檔案，已修正並只刷新描述，未重算模型。

## 4. 自主決策紀錄

- 選共用pipeline／workspace而非複製第二套重建程式，避免整條與分段演算法漂移；P0同相機深度差0提供實證。
- PR #2原模型直接複製，不刪除未選影像或重設原點；以明確視角清單供消費端使用，降低意外改座標風險。
- 沒有以假marker或只放NPZ冒充完成；匯入要通過依賴hash及相機／深度核對。
- 保留兩個RGB場景的分塊與網格破洞；沒有為漂亮結果放寬標準、另選P2或調參重跑。
- 已驗證：流程、交接一致、GLB貼圖解析及Viewer控制。推測：缺紋理、反射或視差／配對不足可能造成幾何缺失；未做消融，不能指認唯一原因。PR #2已有較完整SfM仍有網格缺口，不能假設只修SfM就會解決全部幾何問題。

## 5. 驗證與限制

三份GLB由獨立 trimesh5.2.5 載入幾何與內嵌貼圖；重載頂點到原mesh最近距離最大皆0，沒有意外轉軸／縮放。三份完整Viewer與GS-only Viewer均以Chromium／WebGL實測；包含切視角、網格切換、移動／重設與控制狀態。預覽影片只是拍攝附近的小位移，不代表任意自由視角都清楚。未用Blender或其他組系統實際對接。

| 網格 | 三角面 | 連通塊 | 邊界邊 | 封閉網格 | GLB最大座標差 |
|---|---:|---:|---:|---|---:|
| P1 原始 RGB | 93,645 | 39 | 17,155 | 否 | 0.0 |
| P1 接手 PR #2 | 143,125 | 50 | 26,275 | 否 | 0.0 |
| P2 額外場景 | 93,816 | 23 | 21,286 | 否 | 0.0 |

邊界／連通統計使用貼圖展開前的TSDF網格，避免UV接縫干擾。有效深度比例不是房間表面覆蓋率，PSNR也不是幾何精度。沒有公尺標定或真實幾何精度驗收。以下為同視角GS與網格，明顯破洞保留，不能只挑清楚照片宣稱品質通過。

| 成果 | 3DGS | TSDF網格 |
|---|---|---|
| P1原始RGB | ![GS](assets/staged-p1-rgb300-v1-splat.jpg) | ![Mesh](assets/staged-p1-rgb300-v1-tsdf.jpg) |
| P1既有SfM | ![GS](assets/staged-p1-pr2-300-v1-splat.jpg) | ![Mesh](assets/staged-p1-pr2-300-v1-tsdf.jpg) |
| P2額外場景 | ![GS](assets/staged-p2-rgb300-v1-splat.jpg) | ![Mesh](assets/staged-p2-rgb300-v1-tsdf.jpg) |

重現入口（每次換新output，不覆蓋本輪成果）：

```bash
source .venv-recon/bin/activate
python -m unittest discover -s tests -v
python reconstruct.py --input data/prepared/47333462_vga_wide_all/images --output outputs/repro-p1 --limit 300 --steps 10000
python reconstruct.py --input data/prepared/41069021_vga_wide_all/images --output outputs/repro-p2 --limit 300 --steps 10000
```

資料取得、SfM匯入、獨立支線、驗收環境及展示操作見 [分段使用說明](staged-reconstruction.md)。SfM重跑可能因原生多執行緒等因素變動；要比較交接等價性，固定同一模型而非要求另一輪SfM座標相同。

遠端成果根目錄：`/root/.codex/worktrees/staged-reconstruction/module/outputs/`。本地展示入口 `outputs/showcase/index.html`；已驗證三張成果卡、12個連結HTTP200及預覽載入，見 [展示檢查](results/staged/showcase-check.json)。本次遠端已啟動127.0.0.1:8765；需要重新啟動時可用 `python -m http.server 8765 --bind 127.0.0.1 --directory outputs`，VS Code轉送8765後開啟 `http://localhost:8765/showcase/`。

## 6. 知識交付

優先讀 `reconstruct.py → recon/pipeline.py:parse_args/execute → recon/workspace.py:check/import_for/validate_depth → recon/export.py:bundle`；研究演算法接著讀原 `recon/stereo.py`、`recon/train.py`。pipeline決定要跑哪段；workspace證明可接手哪些產物；演算法函式保持共用。具體行號以目前檔案為準。

SfM是從照片估相機／點雲；本次MVS仍是GPU上的PatchMatch技術，不是另訓練通用深度網路；TSDF融合深度成網格；3DGS對每個場景另行最佳化Gaussian。多一個資料集場景不是直接共用上一個房間的Gaussian權重。

理解檢查：

1. resume與import-workspace差在哪？把工作目錄交給另一個人，哪個入口比較適合？
2. PR #2原模型有1730個定位視角，本次選300張，為什麼不應把模型寫成只用300張照片估出的？
3. GS畫面清楚、狀態completed，是否代表網格完整？41.5%有效深度是否等於重建41.5%房間？
4. 為什麼相機、MVS及Gaussian權重交接前後hash一致，比只看到同名PLY更能確認接對成果？
5. 保留視角參與過SfM，為什麼PSNR不能稱作整套系統完全獨立的測試成績？

## 7. 後續建議

| 優先 | 建議 | 效益／成本 |
|---|---|---|
| 1 | 先由組員看展示／缺口與PR，確認接受接口後人工merge | 小成本；先固定可接手基準，不等於品質宣告合格 |
| 2 | 另登記SfM分塊與RGB幾何覆蓋改善，在開發場景做有原因的比較 | 中成本；目前最直接品質瓶頸，不先承諾調一個參數能解決 |
| 3 | P3真實iPhone小案例：JPEG／同鏡頭／重疊位移，從網頁上傳到下載 | 需拍攝與驗收；確認真實使用流程後再擴完整房間 |
| 4 | 依需求做其他組實際GLB匯入及公尺／跨座標適配 | 本輪未認領；先確認消費端與尺度需求再實作 |

本輪交付止於PR；以上是候選方向，沒有替其他兩人分配工作，也沒有自行開始下一階段。
