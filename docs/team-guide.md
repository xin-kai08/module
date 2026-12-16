# 組員快速導覽

## 我們要做什麼

使用者用一般 iPhone 拍攝多視角照片，上傳網頁後，自動取得兩種成果：

- 網格 GLB：供其他組匯入 Blender／Unity 等軟體；需另外驗證幾何、方向、尺度及整合用途。
- 3DGS：供網頁互動觀看場景外觀。

目前以 ARKitScenes RGB 開發，再以自拍資料驗收。一般照片沒有 LiDAR 深度和已知位姿，需要自己估計。

## 架構與現在的位置

```text
RGB 照片 → 前處理 → SfM：相機參數＋稀疏點雲
                        ├→ MVS → 表面重建 → GLB
                        └→ Splatfacto → 3DGS
成果與任務狀態 → 網頁展示／下載
```

| 項目 | 狀態與證據 |
|---|---|
| 專案虛擬環境 | 完成，Python 3.10、PyTorch 2.1.2/cu118；V100 基礎運算測試通過 |
| RGB 準備 | 完成，一個場景 1,805 張，保留 180／360 張兩組抽樣 |
| SfM | 已實際執行，但完整房間連接尚未成功 |
| 增加抽樣密度實驗 | 最大分塊從 62/180 變成 179/360；仍有兩個獨立分塊 |
| 補配對實驗 | 同一批 360 張，最大分塊增至 189，兩塊有 20 張共同照片；未執行合併，數值警告增加 |
| MVS／GLB／3DGS | 尚未實作或驗證 |
| 上傳網站 | 尚未實作 |
| RGB-D TSDF 保底線 | `tsdf-baseline` 分支：官方深度＋位姿 → 網格 → GLB → `web/` 檢視頁已完成；雷射真值評估未做。見 [TSDF 階段報告](tsdf-stage.md)。MVS 深度（vga 照片＋官方位姿，Colab GPU）→ TSDF 也已跑通，F-score@5cm 0.536，見 [MVS 階段報告](mvs-stage.md) |

目前問題仍是完整房間尚未接成單一模型。補配對找到新的共同照片，也看到重複地毯紋理的疑似誤配與數值警告；原因未完全證實。見 [補配對階段報告](sfm-bridge-stage.md)。
下一階段建議先用固定的成功局部範圍驗證 MVS／3DGS 雙輸出；共同相機的受控合併另行驗證，不以此候選直接取代 baseline。

## 建議閱讀順序

1. 本頁：先了解目標與完成程度。
2. [技術理解筆記](learning-notes.md)：認識 SfM、MVS、相機位姿等名詞。
3. [SfM 階段報告](sfm-stage.md)：看做過哪些實驗及為何如此決策。
4. `configs/sfm_baseline.yaml`：先讀可控制的參數。
5. `scripts/run_sfm.py`：讀取設定 → 特徵 → 配對 → mapping → 保存成果。
6. `scripts/view_sfm.py`：理解預覽只是顯示已算好的點。

## 組員如何重跑

先依 [README](../README.md) 建立自己的 `.venv`。本機不會因為 clone repo 而自動取得資料集或虛擬環境。
目前實驗室路徑為 `/root/module/final`；其他電腦請使用自己的 checkout 路徑。

```bash
source .venv/bin/activate
# 第一次才需要準備照片；已存在時跳過。
python scripts/prepare_scene.py
# 每次使用新名稱，避免覆蓋舊結果。
OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 python scripts/run_sfm.py --run-name team_sfm_001
python scripts/view_sfm.py outputs/team_sfm_001
```

PyCOLMAP 是 CPU build，本次 SfM 不需要 V100；後續 GPU MVS／3DGS 的工具尚未裝好。
`overview.html` 可下載後用瀏覽器開啟，不需要 CDN。大型原始資料、完整模型與中間資料庫保留在產出機器。

## 之後每一階段留下什麼

每階段新增或更新一份依 [範本](stage-template.md) 填寫的報告，包括目標、變更、參數、實際指令、結果、限制、決策與下一步。
可重用的概念整理進技術筆記；研究數據留在階段報告與 JSON；程式差異留在 Git commit。
不記逐句聊天、不把假設當結果，也不把中斷執行刪掉。
