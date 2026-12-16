# 分段執行與成果接手

適用 PR #8 的正式 RGB 後端，使用 `.venv-recon`（PyCOLMAP 3.11.1、V100／CUDA 11.8）。完整網頁上傳仍自動跑全部階段；以下為開發者 CLI。官方位姿／毫米深度的研究線另用原工具，不能直接混入此格式。

## 階段與完成條件

| 名稱 | 需要 | 自己產出的主要檔案 |
|---|---|---|
| prepare | RGB 照片或影片 | images/、列表型 frames.json |
| sfm | prepare | registered/ 三個 COLMAP binary、registration.json |
| mvs | sfm | rgb/、cameras.json、mvs.npz、depth.json |
| tsdf | mvs | mesh.npz、mesh.ply、geometry.json |
| train | mvs（包括上游 SfM） | params.pt、metrics.json、before.png、after.png |
| export --export-kind mesh | tsdf | scene.glb（含貼圖） |
| export --export-kind gaussians | train | scene.ply、viewer.html、preview.jpg、tour.mp4 |
| export --export-kind all | tsdf＋train | GLB＋Gaussian／Viewer／預覽 |

完整流程為 `prepare sfm mvs tsdf train export`，預設 limit=300、steps=10000。只完成部分階段時 status.state 為 `stages_completed`；只有六段齊全且 all 匯出才是 `completed`。沒有把單獨網格誤判為完整網頁成果；Gaussian-only Viewer 的網格與避障控制會停用。

```bash
source .venv-recon/bin/activate
# 完整流程（新 output，不覆蓋舊實驗）
python reconstruct.py --input /path/to/photos --output outputs/new-full

# 自己的工作停在 SfM，再以原設定續跑
python reconstruct.py --input /path/to/photos --output outputs/new-split --to-stage sfm
python reconstruct.py --output outputs/new-split --resume --from-stage mvs
```

`--stages` 可列出依序執行的單段／數段，或用 `--from-stage`／`--to-stage` 指定範圍，兩種寫法不能混用。缺少依賴會明確失敗。resume 僅重用內容及設定未改變的已驗證階段；舊版只有 JSON marker、沒有 workspace.json 的工作不冒認成新契約，需新 run。

## 正式匯入 PR #2 的 SfM

先依 [PR #2 交付](../handoff/rgb1805/README.md) 取得原照片。照片需與 images.sha256 的名稱／內容一致，保留像素及 640×480 尺寸，不能先重新 JPEG 壓縮或改名。此匯入路徑跳過一般 prepare 的重新命名／縮放。

```bash
python reconstruct.py \
  --input data/prepared/47333462_vga_wide_1805/images \
  --sfm-model handoff/rgb1805/sparse/0 \
  --image-hashes handoff/rgb1805/images.sha256 \
  --limit 300 --steps 10000 --output outputs/pr2-new --to-stage sfm
python reconstruct.py --output outputs/pr2-new --resume --from-stage mvs
```

目前支援**單相機 SIMPLE_RADIAL、COLMAP binary**。相機／點雲三個 binary 原樣複製，不重估位姿或重設尺度。PR #2 原模型有1,730定位視角；limit=300 時按定位影像檔名排序均勻選300張作後續視角，模型仍保留全部47,812個稀疏點與原相機解。registration.json 同時記錄 source_registered 與本次 registered／image_names；不可把300張訓練視角宣稱為模型只看過300張。這條與從300張重算SfM的結果不是公平演算法提升比較。

## 把同一份深度交給兩條路線

先產出至少到 MVS 的工作目錄，將**完整工作目錄**交給下一位。可刪去不需要的其他支線檔案之前，先依 workspace.json 保留所需階段與祖先的全部 files；最安全是完整複製。環境與原始資料另依文件取得。

```bash
# 新目錄匯入上游，只重建網格並匯出 GLB；不要求 params.pt
python reconstruct.py --import-workspace /path/to/mvs-workspace \
  --output outputs/mesh-new --stages tsdf export --export-kind mesh

# 同一深度獨立訓練／匯出 Gaussian；不要求 mesh.npz
python reconstruct.py --import-workspace /path/to/mvs-workspace \
  --output outputs/gs-new --stages train export --export-kind gaussians

# 要完整兩種成果
python reconstruct.py --import-workspace /path/to/mvs-workspace \
  --output outputs/both-new --from-stage tsdf
```

import 與 resume 不同：import 建立新 output，依本次所需複製及驗證上游，不需原 raw 路徑；resume 使用原 output，原輸入若有紀錄就必須仍存在且 hash 相同。匯入時不能改上游的 limit；尚未訓練的支線可指定自己的 steps，已匯入的訓練不能改標籤冒稱不同步數。

## 工作目錄契約 schema_version=1

workspace.json 記 conventions、config、stages 與 imported_from。每段記 files SHA256、parameters、result、dependencies 的簽章、來源及完成時間。簽章是內容雜湊，用來偵測變動；**不是加密身分驗證**，只接收可信同組來源。不能只複製外部 NPZ 或建立假的完成 marker。

- 世界尺度：SfM 相對單位；相機為 OpenCV 世界→相機 `X_cam = R X_world + t`，中心 `-Rᵀt`。不保證公尺或直立。
- 原始相機 SIMPLE_RADIAL `[f,cx,cy,k]`。MVS 先去畸變至置中主點、單一 f；縮放同步調整內參。
- cameras.json 按檔名排序；每第8張（index%8==0）為 held_out。這些視角參與 SfM，只是固定相機解下的渲染保留視角。
- mvs.npz 僅列訓練視角：names[N]、T[N,3,4]、f、rgb[N,H,W,3] uint8、depth[N,H,W] float；深度代表相機 Z，0無效，不能有負值／NaN。
- 讀取前核對檔案內容、影像清單、相機模型／尺寸、原位姿、去畸變內參、NPZ排序與切分。以相同檔名但不同像素替換照片會被拒絕。

不支援任意 PLY 作 SfM、其他相機模型、多相機／多鏡頭、未知尺度深度、官方位姿深度跨座標匯入、任意第三方訓練 checkpoint。需要額外適配時另登記，不自動猜方向或單位。

```bash
python -m unittest discover -s tests -v
PYTHONPATH=. python scripts/check_staged_workspace.py outputs/your-full \
  --report outputs/your-contract-report.json
```

實際驗證、失敗紀錄與成果位置見 [本階段交付](staged-reconstruction-stage.md)。Agent 只更新 PR，由組員審查合併。

## 資料與驗收工具重現

本輪兩個 RGB-only 資料集可用下列工具取得，照片與 archive hash 會記入 dataset.json。這是本次有界下載工具，未改動舊 SfM baseline 的 prepare_scene.py。下載需要既有 `.venv` 的 requests／Pillow；不需官方深度或位姿。兩份合計約2.6GB；本輪P1已有archive，只有P2是新下載。

```bash
.venv/bin/python scripts/prepare_staged_data.py --root . --scene 47333462 --split Training
.venv/bin/python scripts/prepare_staged_data.py --root . --scene 41069021 --split Validation
```

工具拒絕覆蓋既有 prepared 目錄。輸出為 `data/prepared/<scene>_vga_wide_all/images`；PR #2 原交付的 `_1805/images` 與本工具 `_all/images` 在照片名稱／像素一致時都可用。官方來源與hash見 [資料紀錄](results/staged/datasets.json)。

小型48張案例的像素與原名固定於 [p0-input.json](results/staged/p0-input.json)。下載P1後可從相同archive還原：

```bash
python - <<'PY'
import hashlib, json, shutil
from pathlib import Path
source = Path('data/prepared/47333462_vga_wide_all/images')
index = {p.name.split('_', 1)[1]: p for p in source.iterdir()}
out = Path('data/prepared/p0-48/images')
out.mkdir(parents=True, exist_ok=False)
for frame in json.loads(Path('docs/results/staged/p0-input.json').read_text())['frames']:
    p = index[frame['archive_basename']]
    assert hashlib.sha256(p.read_bytes()).hexdigest() == frame['sha256']
    shutil.copy2(p, out / frame['name'])
PY
python reconstruct.py --input data/prepared/p0-48/images --output outputs/repro-small --limit 48 --steps 100
```

GLB與瀏覽器檢查用可選環境，與CUDA隔離；本機實際沿用兩個已有檢查環境，版本見environment.json，沒有宣稱重新建立這個新環境已驗收：

```bash
python3.10 -m venv .venv-validation
.venv-validation/bin/pip install -r requirements-validation.txt
.venv-validation/bin/python -m playwright install --with-deps chromium
.venv-validation/bin/python scripts/check_artifact_geometry.py outputs/your-full --report outputs/your-glb-report.json
.venv-validation/bin/python scripts/check_viewer.py outputs/your-full
.venv-validation/bin/python scripts/check_gs_viewer.py outputs/your-gs-only
```

本地展示入口不代替原上傳API：

```bash
python scripts/build_showcase.py --runs outputs/p1-rgb300-v1 outputs/p1-pr2-300-v1 outputs/p2-rgb300-v1 --output outputs/showcase/index.html
python -m http.server 8765 --bind 127.0.0.1 --directory outputs
```

VS Code轉送8765，開啟 `http://localhost:8765/showcase/`。模型／RGB不在Git，只有pull程式不會得到展示檔；在本次遠端worktree的outputs可直接使用。換機可用SFTP複製整個完成工作目錄，再以 `--import-workspace` 接手，不用原raw路徑；不必複製虛擬環境。
