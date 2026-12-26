# MVS-002 FINAL：可下載模型與簡報素材

這是PR #12實際完成的成果，資料來自ARKitScenes RGB（video47333462）與PR #2 SfM；COLMAP MVS→同一TSDF→新10000步3DGS。來源與逐檔SHA256見[manifest.json](manifest.json)。發布只是原檔複製，沒有重新訓練、補洞、縮放或壓縮品質。

## 要拿哪個檔案

| 檔案 | 用途 | 約略大小 |
|---|---|---:|
| [scene.glb](scene.glb) | 一般3D引擎／Blender等匯入：三角網格＋內嵌貼圖 | 6.73MiB |
| [mesh.ply](mesh.ply) | TSDF三角網格幾何檢查 | 3.63MiB |
| [scene.ply（由分卷還原）](packed/) | 支援3DGS的渲染器：Gaussian參數，不能當網格 | 164.45MiB，還原後 |
| [viewer.html（由分卷還原）](packed/) | 單檔自含互動展示：GS／網格切換、視角操作 | 96.68MiB，還原後 |
| [tour.mp4](tour.mp4) | 簡報用預覽影片，僅拍攝附近小位移 | 1.25MiB |
| [preview.jpg](preview.jpg) | 簡報預覽圖 | 0.06MiB |
| [cameras.json](cameras.json)、[metrics.json](metrics.json) | 相機與本次GS指標 | 小型JSON |

其他JSON記錄深度摘要、網格統計、GLB獨立驗收及正式接手結果。歷史比較圖在[docs/assets/mvs-comparison](../../docs/assets/mvs-comparison/)，實驗解釋見[七項交付](../../docs/mvs-comparison-stage.md)。

## 怎麼下載與使用

此目錄包含真正模型內容，不只截圖。GLB、網格PLY、影片、預覽及小型JSON直接存一般Git。較大的Gaussian與Viewer以**無損gzip分卷**保存在[packed/](packed/)，每卷最多32MiB；一個Python 3.9以上的標準庫命令即可還原，無需Git LFS或重建模型。全部分卷共約210.64MiB，還原的兩份原檔約261.13MiB，請預留約1GiB磁碟空間供下載／暫存／還原。

```bash
git clone https://github.com/xin-kai08/module.git
cd module
python artifacts/mvs-002-final/restore.py
```

這份發布PR尚未合併時，clone改成：

```bash
git clone --branch codex/model-delivery https://github.com/xin-kai08/module.git
```

`restore.py`會核對每卷、整份壓縮資料、還原大小及SHA256，確認與實驗輸出完全相同；已存在且正確的模型會略過，已有不同內容的檔案會拒絕覆寫。也可隨時執行：

```bash
python artifacts/mvs-002-final/verify.py
```

還原通過後從檔案管理員開啟`viewer.html`，或把`scene.ply`交給支援3DGS的工具。`scene.glb`可直接匯入一般3D工具，不需還原。做簡報直接使用`tour.mp4`、`preview.jpg`與文件比較圖即可。

如果只從GitHub逐檔下載，請保持本目錄與`packed/`的相對結構並下載所有分卷、manifest、`restore.py`與`verify.py`；優先使用clone一次取得全部。GitHub不會在網頁上預覽這些二進位模型，需下載後使用相應工具。

原先嘗試Git LFS，但GitHub回報儲存庫LFS預算已超限，0/2物件、0B上傳。本包已改為普通Git中的實際壓縮資料，**不依賴LFS，也不需要增加付費額度**；沒有留待付費才能下載的pointer。這種無損壓縮不是減面、降低解析度或重新訓練，還原後原檔內容完全不變。

## 限制與可交接範圍

- 單位是SfM相對尺度，不是公尺；固定白牆仍有大缺洞，網格非水密。GS清楚不等於幾何完整，碰撞也不能補回缺失牆面。
- 這是展示／模型匯入包，**不是完整resume工作區**：原始照片、去畸變RGB、SfM binary、`mvs.npz`、`params.pt`與完整workspace依賴仍在實驗室資產區另行保存。
- 完整分段接手見[使用說明](../../docs/staged-reconstruction.md)。不能只把這些展示檔案丟進重建輸出目錄，假裝上游階段完成。
- 輸出角色：`scene.glb`／`mesh.ply`是三角網格，`scene.ply`是Gaussian；相機／網格／GS共用相對座標。跨組要公尺或其他座標系時，必須另外有標定與一致變換。

[資料來源ARKitScenes](https://github.com/apple-aiml-research/ARKitScenes)；本包是研究重建輸出，不是新拍攝iPhone的驗收成果。
