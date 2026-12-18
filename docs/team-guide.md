# 組員快速導覽

## 開工先讀

1. [共同流程與計畫](project-plan.md)：固定流程、現況、各段接口、下一階段與驗收。
2. [Agent 接手規範](agent-handoff.md)：Agent 填工作登記、保護既有成果、提出可審查 PR；合併由人操作。
3. [工作登記入口](work-register.md)：查開啟 PR 的活動登記與候選工作；PIPE-001 的狀態見 PR #8。

本頁是技術導覽；協作與未來計畫以以上文件為入口，歷史實驗仍以各階段報告為準。

## 目標與目前狀態

一般 iPhone 的多視角 RGB 照片／影片上傳後，產生可匯入的網格 GLB 與供觀看的 3DGS。先以 ARKitScenes RGB 開發，再用真實手機資料驗收。

```text
RGB → 整理影像 → SfM → 自製 PatchMatch 深度 ┬→ TSDF → 貼圖 GLB
                                           └→ 3DGS（稠密初始化＋深度監督）
POST /jobs → 排隊 → 進度 → 離線 Viewer／下載

官方 RGB＋官方位姿 → COLMAP CUDA PatchMatch → 毫米深度 manifest → Open3D TSDF
官方 LiDAR＋官方位姿 ────────────────────────────────────────→ Open3D TSDF
```

後兩條是獨立研究／保底線，不代表產品已能從自己的手機取得官方位姿或深度。正式 3DGS 使用 gsplat 自寫訓練，沒有採用 Splatfacto。

| 交付 | 狀態與證據 |
|---|---|
| 第一階段 180／360 張 SfM | 保留 baseline、補配對與兩分塊紀錄；見 sfm-stage.md、sfm-bridge-stage.md，這些是歷史實驗 |
| PR #2 RGB1805 模型 | handoff/rgb1805：1,730 張定位、47,812 點；照片 hash 與模型索引驗證通過，未做真實幾何精度驗收 |
| PR #4 RGB 原型 | 上傳、SfM、MVS、TSDF、3DGS、GLB、Viewer 已實作並有小型流程驗證；真實手機與完整房間品質尚未驗收 |
| PR #3 官方資料線 | LiDAR TSDF 與官方位姿 MVS 已有作者紀錄；官方 MVS 的完整 CUDA 實驗未由整合階段重跑 |
| PR #8 分段接手與驗證 | 本分支P0接口通過；兩個RGB場景流程及本地展示通過，整房／網格品質部分通過；見 [實作交付](staged-reconstruction-stage.md) |
| 整合修正 | 排除 MVS 自己計票、修正 prepare 中斷恢復、固定 setuptools、檢查 MVS 續跑設定、共用 notebook RUN；見 integration-stage.md |

**completed 表示程式產物齊全，不表示房間完整、尺度正確或任意位置都能清楚觀看。** 先看定位比例、分塊與網格缺口；不同 SfM 解的原點／尺度也不同。

## 環境與啟動

在自己的 checkout 根目錄依 README 建立環境，不要因為兩者都有 COLMAP 就合併安裝：

| 環境 | 用途 |
|---|---|
| `.venv` | 第一階段 SfM，PyCOLMAP 3.11.1 |
| `.venv-recon` | requirements-reconstruction.txt，正式 RGB 後端，V100／CUDA 11.8 |
| `.venv-tsdf` | requirements-tsdf.txt，Open3D CPU 融合與評估 |
| Colab／`.venv-mvs` | PyCOLMAP 4.2.1 CUDA，官方位姿 MVS；與正式後端分開 |

```bash
source .venv-recon/bin/activate
python -m uvicorn server:app --host 127.0.0.1 --port 8000 --workers 1
# 或命令列；每次使用新的輸出名稱
python reconstruct.py --input /path/to/photos --output outputs/my_scene
```

VS Code 遠端轉送 8000 後開啟首頁。API／輸入格式及限制見 [串接說明](reconstruction-api.md)。資料、環境與模型輸出不會隨 clone 自動取得。

PR #8 加入正式單相機 SIMPLE_RADIAL 模型匯入與同座標 MVS 工作區交接；詳見 [分段使用說明](staged-reconstruction.md)。正式 RGB 深度可分別供 TSDF／3DGS 使用；官方毫米深度／另一份位姿仍需額外座標適配，不能只換路徑。

## 建議閱讀順序與交付

1. README 與 [整合交付](integration-stage.md)：確認各條流程與這次測過的範圍。
2. [技術筆記](learning-notes.md)：SfM、位姿、深度、TSDF、3DGS 的差別。
3. reconstruct.py、recon/pipeline.py、recon/workspace.py：prepare → sfm → mvs → tsdf／train → export；分段、依賴與驗證。
4. recon/stereo.py、recon/train.py：深度一致性與外觀訓練。
5. server.py 與 [API 說明](reconstruction-api.md)：上傳、排隊、查詢與下載。
6. handoff/rgb1805/README.md、docs/tsdf-stage.md、docs/mvs-stage.md：模型交付與官方資料研究線。

每階段按 [範本](stage-template.md) 保存修改、設定、成功／失敗、實際結果及限制；不需保存逐句聊天。舊實驗保持歷史狀態，最新結論另寫新紀錄，不以新設定覆蓋舊結果。
