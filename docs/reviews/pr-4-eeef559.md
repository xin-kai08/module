# PR #4 驗收報告（含 PR #2／#3 交付與相容性檢查）

審查日期：2026-12-16。這是 PR #4 的驗收文件，按後續要求補查 PR #2、#3；未另產出合併報告，也未修改、推送或合併任何 PR。

## 1. 工作摘要

**結論：PR #4 已有可執行的純 RGB 重建原型；環境補件後，小型命令列與真實上傳流程均完成。但仍有三項應修正的問題，完整房間與真實手機資料尚未驗收通過。**

| 交付 | 固定版本與狀態 | 本次結論 |
|---|---|---|
| [PR #2](https://github.com/xin-kai08/module/pull/2) | `ebc0c8352c5b14052c548401adf1706f00fd4e70`；已合併 | 交付既有 RGB1805 的 COLMAP 模型、照片雜湊與接手說明。格式、照片一致性及少量去畸變通過；不等於真實幾何精度通過 |
| [PR #3](https://github.com/xin-kai08/module/pull/3) | `d5653b9eba9bc9446a3dd1d79d8753dbe058cea1`；未合併 | 官方位姿的 RGB-D 保底線與 RGB MVS 驗證線；先前確認的三項問題仍在，見第 2 節 |
| [PR #4](https://github.com/xin-kai08/module/pull/4) | `eeef5595bb7d5548b0d300c86e83bd2ae40efb34`；已合併 | 上傳、排隊、RGB SfM、自製 PatchMatch、TSDF、3DGS、GLB 與離線 Viewer 均有實作；本次發現環境重建、一致性過濾及中斷續跑問題 |
| 遠端 main | `cd0e0ba0bdad71eec04c7786e8fab6a524697b74` | 已包含 #1、#2、#4；#4 合併提交與 #4 head 內容相同，無額外檔案差異 |

PR #4 的實際流程：

```text
照片／影片 → 取樣與去近重複 → SfM → 去畸變 → 自製 PatchMatch 深度
                                               ├→ TSDF → Mesh → 貼圖 GLB
                                               └→ 稀疏＋稠密點初始化 → 3DGS 訓練
                                                    （含衰減的深度損失）
                               → PLY、離線 Viewer、縮圖、影片 → API 發布
```

它使用 `gsplat` 自行撰寫訓練流程，**不是 Splatfacto**；MVS 也是 `recon/stereo.py` 的 PyTorch 實作，**不是 PR #3 的 COLMAP CUDA PatchMatch**。PR #4 原始深度由照片與 SfM 推得，主流程不讀官方 LiDAR 或官方位姿。

## 2. 修改紀錄與審查發現

### PR #4 實際新增什麼

共 25 個檔案、+2,843／−11 行。新增 `server.py`、`reconstruct.py`、`recon/`、`requirements-reconstruction.txt`、四個消融腳本、兩個檢查腳本與四份文件；修改 README。沒有修改既有 SfM 核心腳本或第一階段套件清單。

| 程式位置 | 責任與限制 |
|---|---|
| `server.py:104` | 接收 12–600 張照片或一段影片；單程序內以單 worker 排隊，查詢狀態與白名單下載 |
| `reconstruct.py:58` | 由原始影像重新執行 SfM，保存階段完成標記；沒有直接匯入 PR #2 模型的選項 |
| `recon/sfm.py:112` | 配對、mapping、失敗時較小基線重試，只保留最大分塊作後續輸入 |
| `recon/geometry.py:15`、`recon/stereo.py:11` | SIMPLE_RADIAL 去畸變、保留視角切分、傾斜平面 PatchMatch 與深度過濾 |
| `recon/geometry.py:156` | 相對尺度的 TSDF、marching cubes、碎片過濾、彩色網格 |
| `recon/train.py:57` | 每場景最佳化 Gaussian；L1、D-SSIM、SH、增密與衰減深度監督 |
| `recon/texture.py:171`、`recon/export.py:14` | 貼圖 GLB、標準 3DGS PLY、自含 Viewer、FFmpeg 影片 |

### F1 · P2：套件清單未限制舊版 PyTorch 所需的 setuptools

- 位置：[requirements-reconstruction.txt:2–3](https://github.com/xin-kai08/module/blob/eeef5595bb7d5548b0d300c86e83bd2ae40efb34/requirements-reconstruction.txt#L2)。
- 觸發：以 `uv venv --seed` 建立乾淨 Python 3.10 環境，得到 setuptools 84.2.1，再安裝 PR 指定依賴。
- 實測：安裝成功，`pip check` 也通過，但 3DGS 第一次 rasterization 在 `torch.utils.cpp_extension` 因 `ModuleNotFoundError: No module named 'pkg_resources'` 失敗。
- 影響：新環境不一定能照套件清單重現。這是特定新 setuptools 組合的實測失敗，不代表所有 `venv` 都會失敗。
- 最小修正：補上已驗證的相容 setuptools 版本，例如 `setuptools==75.8.0`，並把這組安裝與一次 CUDA 前反向測試寫入環境說明。此次僅修改暫存環境；加入 75.8.0 後原任務可續跑完成。

### F2 · P2：照片少時，MVS 把自己算成其他一致視角

- 位置：[recon/stereo.py:113–118](https://github.com/xin-kai08/module/blob/eeef5595bb7d5548b0d300c86e83bd2ae40efb34/recon/stereo.py#L113)。
- 原因：雖將對角 rank 設為無限大，`argsort()[:12]` 在訓練相機數 ≤12 時仍會取到自己；`ok>=2` 因而可能只需要一個真正的其他視角。
- 實測：以本次的 10 個訓練視角縮至 32×24 深度解析度，觀察真正的 `patchmatch()` 呼叫。10/10 參考視角都包含自己；共有 **1,201 個被保留像素只有一個其他視角支持**。此數字屬縮小案例，不能套用到整個原解析度場景。
- 影響：小型上傳任務可能保留不夠可靠的深度，傳到 TSDF 與 3DGS 初始化／損失。
- 最小修正：明確排除 `j == i`，再取至多 `min(12, n-1)` 個其他相機；確認沒有足夠其他支持時會剔除像素，並重查小型場景有效率與網格。

### F3 · P2：影像準備中斷後，文件承諾的 --resume 仍會失敗

- 位置：[reconstruct.py:58–62](https://github.com/xin-kai08/module/blob/eeef5595bb7d5548b0d300c86e83bd2ae40efb34/reconstruct.py#L58)、[recon/inputs.py:57–59](https://github.com/xin-kai08/module/blob/eeef5595bb7d5548b0d300c86e83bd2ae40efb34/recon/inputs.py#L57)。
- 觸發：prepare 已建立 `images/`，但還沒有寫完 `frames.json` 時中斷，使用原輸入與原設定加 `--resume`。
- 實測：命令列再次於 prepare 失敗，`FileExistsError: .../images`。相對地，本次訓練環境錯誤發生在較後階段，該情況的續跑成功。
- 最小修正：為未完成的 prepare 設計可重建的暫存目錄及原子完成標記；恢復時只清理該任務未提交完成的影像資料，再重做。不能只改 `mkdir(exist_ok=True)` 留下未核對的半成品。

### PR #2 的檢查結果

沒有發現本次可證實的阻擋性格式問題：

- 6 個新增檔案，不改動既有執行程式。
- 來源 ZIP 有 1,805 張 RGB；依既有 prepare 規則按時間排序和命名，**1,805/1,805 SHA-256 全部符合**。
- 模型可由 PyCOLMAP 3.11.1 讀取：1,730 張已定位影像、47,812 個點、一組 SIMPLE_RADIAL 相機，640×480。
- 逐一檢查 1,032,326 個 track→image→point 索引，未發現無效引用；位姿與點資料有限值，旋轉正交最大誤差約 1.78e−15。
- 已存於模型的 point error 平均 0.627 px、中位 0.474 px；這是記錄中的重投影誤差，**不是重新量測的真實空間精度**。
- 實跑三張照片去畸變，輸出照片存在，更新為 PINHOLE 內參，模型位姿最大變動 0。
- `undistort_images(image_list=...)` 的輸出模型仍列出所有 1,730 張影像；本次只實際處理三張，不宣稱全部影像去畸變已重跑。

PR #2 是可接手的成果模型，但沒有附原始 SfM 完整 log／report，不能由這份交付獨立重演「當時如何得到同一個模型」。其 README 已提醒重跑 SfM 會改變座標；目前也未獨立核對它與未提供的 V3 3DGS 權重是否對齊。

### PR #3 的既有問題仍需修正

固定 head 未變；沿用[先前詳細審查](pr-3-d5653b9.md)，本次重新核對相關程式／文件仍在：

1. `scripts/run_mvs.py:308–332`：續跑讀入新 config，卻保留舊 report.config；先前已重現成功輸出新 scene_id，但報告仍是舊 scene_id。應驗證輸入一致並記錄各階段設定。
2. `README.md` 的 MVS 指令：缺少 `mesh.ply → mesh_web.glb` 匯出，固定網頁模型路徑因此不存在。應補匯出步驟。
3. `scripts/build_mvs_notebook.py:44–45,78–91`：CPU 備援範例改用 run 002，後續打包／下載仍是 run 001。應統一 run 變數並重新產生 notebook。

另外，TSDF 自行輸出的 frames 路徑以專案根目錄為基準，MVS manifest reader 則以 manifest 目錄為基準。讀取器目前只承諾吃 MVS manifest，故不把 TSDF 自我 round-trip 失敗當作既有契約違約；若要提供通用交換介面，就必須先統一規格。

## 3. 實驗紀錄與重現

### 環境與資料

- Linux、Python 3.10.20、V100 32 GB、PyTorch 2.1.2+cu118、gsplat 1.5.3+pt21cu118、PyCOLMAP 3.11.1、NumPy 1.26.4。實際套件與證據見 `pr-4-eeef559-checks.json`。
- PR 快照：`/tmp/module-pr4-review-eeef559`；隔離環境：`/tmp/module-pr4-env`。沒有使用文件提及但此主機不存在的 `/tmp/module-gs310`。
- 原有 `.venv`、data、outputs 與 baseline 保留。只讀取既有 ARKitScenes RGB：360 張 prepared 按檔名排序，取 `[:96:3]` 共 32 張，複製到 `/tmp/module-pr4-input`。
- 審查實驗固定此小資料與設定；沒有根據 PSNR 調參或反覆選資料尋找較好結果。

### 實際執行與結果

| 檢查 | 結果與解讀 |
|---|---|
| 依賴解析／安裝、18 個 Python 檔語法 | 通過；pip check 未能偵測 F1 的執行期問題 |
| 原套件清單的 CLI | 於 training 失敗，錯誤為缺少 pkg_resources；SfM、MVS、TSDF 已完成 |
| 加 setuptools 75.8.0 後，同任務 --resume | 完成；32 張取樣影像，模型分塊 12／10 張，選 12 張最大分塊，483 點、重投影誤差 0.428 px |
| 該任務深度與網格 | 10 張 320×240 深度，宣告有效率 69.11%；70,428 頂點、106,481 三角面。因 F2 不將此有效率視為嚴格兩其他視角支持的比例 |
| 該任務 100 步 GS | 56,038 顆，2 張保留影像平均 PSNR 27.89 dB；僅供有限值與流程檢查，未用來比較算法品質 |
| 真實 API 端到端 | 32 張 RGB 經 multipart→排隊→真正子程序→重建→發布，completed；10 張定位、338 點。僅在審查 harness 將子程序訓練減至 100 步，沒有替換重建演算法 |
| 真實 API 下載 | 10 個已發布檔案均 HTTP 200、有內容且逐位元組等於磁碟檔案；params.pt 不可由成果路由下載 |
| 預設 10,000 步訓練 | 在 API 那份固定相機／深度上，另目錄直接呼叫正式 `train(out,10000,...)`，完成約 115 秒；Gaussian 9,335→61,325，包含增密與 SH3。兩張保留影像平均 PSNR 12.56 dB，畫質尚不足；沒有因分數低而另選資料或調參 |
| API 契約與錯誤狀態 | 首頁、非法格式 422、不存在任務 404、宣告超過 2 GiB 的請求 413 通過；此項以 worker 替身隔離 HTTP 邏輯，與上一項真實 pipeline 分開 |
| gsplat V100 前向／反向 | 一顆 Gaussian 的 CUDA rendering 與有限梯度通過 |
| CLI 與 API 的離線 Viewer | 兩份都通過作者 WebGL、相機切換、網格切換、拖曳／縮放、移動、重設及碰撞函式檢查；無 pageerror |
| GLB／影片 | GLB 長度／JSON／內嵌 JPEG 結構有效，第三方 trimesh 可載入貼圖及 106,481 面；FFprobe 確認 H.264、640×480、360 影格 |
| F2／F3 重現 | 分別重現自己參與一致性計票及 prepare 中斷後續跑失敗，見第 2 節 |

CLI 主指令：

```bash
UV_CACHE_DIR=/root/module/final/.cache/uv uv venv --seed \
  --python /root/module/final/.venv/bin/python /tmp/module-pr4-env
UV_CACHE_DIR=/root/module/final/.cache/uv uv pip install \
  --python /tmp/module-pr4-env/bin/python -r requirements-reconstruction.txt playwright

OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 /tmp/module-pr4-env/bin/python reconstruct.py \
  --input /tmp/module-pr4-input --output /tmp/module-pr4-e2e --limit 32 --steps 100
# 上面在 training 失敗後，只對隔離環境補件：
uv pip install --python /tmp/module-pr4-env/bin/python setuptools==75.8.0
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 /tmp/module-pr4-env/bin/python reconstruct.py \
  --input /tmp/module-pr4-input --output /tmp/module-pr4-e2e --limit 32 --steps 100 --resume
```

上述命令於 PR #4 快照根目錄執行。重跑請改新的暫存輸出名稱；`--resume` 僅對自己未改輸入的原任務使用。審查 harness 分別是 `/tmp/module-pr4-checks.py`、`/tmp/module-pr4-real-api.py`、`/tmp/module-pr4-neighbors.py`、`/tmp/module-pr2-checks.py`，不加入正式測試程式或 CI。其原文及雜湊封存在 `pr-4-eeef559-checks.json`，避免只依賴會消失的 /tmp。10,000 步另存 `/tmp/module-pr4-10000steps`，僅將既有 rgb、registered、mvs.npz、cameras.json、registration.json、depth.json 連入新目錄，再呼叫正式 train，未替換演算法。

瀏覽器需額外 Playwright／Chromium；本主機缺少 libnspr4 等函式庫，已只下載 deb 解壓到 `/tmp/module-pr4-browser-libs`，透過 LD_LIBRARY_PATH 使用，未安裝系統套件。

```bash
LD_LIBRARY_PATH=/tmp/module-pr4-browser-libs/usr/lib/x86_64-linux-gnu \
PLAYWRIGHT_BROWSERS_PATH=/tmp/module-pr4-browsers \
/tmp/module-pr4-env/bin/python scripts/check_viewer.py /tmp/module-pr4-e2e
```

### 畫面與比較界線

這次小資料最大分塊主要看到地板與書本。以下同一相機的 GS 外觀可辨識，但網格有大量缺口：

![100 步局部 3DGS 的離線 Viewer](pr-4-eeef559-splat.png)

![同相機的 TSDF 網格，有明顯缺口](pr-4-eeef559-tsdf.png)

本次 32 張局部資料與原 baseline 的 360 張、作者的 room 311 張都不同，**不能直接比較註冊率、面數或 PSNR 判定哪個方法較好**。CLI 與 API 也得到不同的最大分塊；未固定或完整記錄 SfM 隨機狀態，因此不保證逐次得到相同數字。流程成功不等於完整房間重建成功。

## 4. 自主決策與三份交付的相容性

本次選擇隔離快照、小型實跑，再檢查資料接口；沒有為了取得漂亮結果改參數，也沒有重新執行官方完整場景數小時 MVS。發現 F1 後只在暫存環境補依賴，以確認其後功能，保留首次失敗與成功續跑紀錄。未要求任一組員停止工作或重寫整個架構。

### 共同存在於 main 需要什麼

- #2、#4 已在 main，不需再次合併。未發現它們直接覆寫第一階段 SfM 程式。
- 以真正共同祖先 `0579c3c46c525ce27481dd8626e4aceb145ca1ea` 對 `main` 與 #3 執行只讀 `git merge-tree`：**README 有一處衝突區塊**，位於第一階段環境標題與官方 TSDF／MVS 成果摘要附近；其他新增核心程式沒有同名衝突。
- 解 README 衝突時應保留 #4 的正式 RGB 流程、#3 的官方位姿驗證線，以及第一階段環境標示。`docs/team-guide.md` 與 `docs/learning-notes.md` 雖可自動合併，仍有「MVS／3DGS 尚未實作」等舊狀態，應一併更新。
- 各自的環境必須寫清楚：原 SfM 與 #4 的 PyCOLMAP 為 3.11.1；#3 的 COLMAP MVS 為 4.2.1；#3 的 Open3D TSDF 可獨立 CPU 執行。不要把 4.2.1 直接裝入 #4 環境取代 3.11.1。
- 修正 F1–F3 與 #3 的既有問題即可改善各自運作；**共同存放不要求立即把兩套 MVS／TSDF 改成同一演算法**。

### 若要交換成果或接成同一條流程，才需要以下接口修改

| 接法 | 目前不直接相容的地方 | 應修改的位置與方向 |
|---|---|---|
| #2 模型 → #4 | `reconstruct.py` 一律從原圖重跑 SfM，沒有模型入口；重跑會改變原點、尺度與方向 | 在入口新增明確的 existing-model 路徑，校驗照片清單與 hash，直接準備 registration，不偽造先前階段完成標記 |
| #2 去畸變工作區 → #4 | #2 的工作區是 PINHOLE；`geometry.py:17–25` 固定把四個參數當 SIMPLE_RADIAL `[f,cx,cy,k]`。PINHOLE 雖也有四參數，意義不同 | 分辨 camera model；對已去畸變影像使用相應 K，避免重複或錯誤去畸變；或從 #2 原始 SIMPLE_RADIAL 模型＋原始對應 RGB 接入 |
| #2 → #3 的 MVS | #3 prepare 固定讀官方 traj／官方內參，沒有 COLMAP 模型入口 | 在 `scripts/run_mvs.py` 增加 SfM workspace 輸入，沿用模型相機與照片，不再以官方 pose 替代 |
| #4 深度 → #3 TSDF | #4 是浮點 NPZ、任意 SfM 單位、3×4 world→camera；#3 是 manifest＋毫米 uint16 PNG、公尺截斷與 4×4 camera→world | 加明確轉換器或通用深度介面：記錄單位／scale、Z 深度、0 無效值、K、解析度、檔名與位姿方向。不能直接改副檔名或無條件乘 1000 |
| #3 深度 → #4 | #4 訓練還需要 registered 模型、訓練／保留視角順序、depth.json；NPZ 只表達單一 f 與置中主點 | 先定義共同 K／位姿／分割契約，必要時整流到 #4 所需相機，而不是只拼出 NPZ 檔 |
| 兩邊 GLB／GS 疊合 | #3 官方世界是公尺且 GLB 預設 Z→Y 轉軸；#4 保存任意 SfM 座標，#2 宣稱與特定 V3 相同 | 共用同一 SfM 解，或用可驗證的相似變換對齊；對網格、Gaussian、相機一致套用並保存變換，不單獨旋轉某個 GLB |

具體單位風險：本次 #4 深度中位值約 **129.83 個 SfM 單位**；#3 預設深度最大 4 公尺。直接套原 TSDF 設定會錯誤剔除，盲目換成毫米 PNG 也可能超過 uint16 可表達範圍。未量測尺度時，不得把任意 SfM 數值標成公尺。

#3 的 `web/` 是固定成果展示，#4 的 `/` 是任務上傳及結果展示。可以暫時分開保留；若整成一個網站，要共用成果索引與動態路徑，不能讓固定的 `web/models.json` 假設每次輸出都是同一 run 名稱。

## 5. 驗證與限制

已驗證的事實為上列實跑、API、檔案結構、索引與瀏覽器檢查。下列尚未通過本次驗收：

- 真實 iPhone 拍照／影片輸入、完整房間覆蓋、真實相機標定品質、公尺尺度與跨組資產對齊。預設不支援 HEIC；測試應事先確認 iPhone 匯出為支援格式。
- 作者 room／臥室的完整訓練與精度數字沒有重跑；`outputs/` 不在 Git，本主機也沒有作者的既有模型、完整指標檔及舊 source_snapshot。
- `docs/room-rgb.md`、`docs/v4-room.md` 引用多個未隨 PR 提供的舊腳本；`scripts/ablation_export.py:44` 讀取未交付的 snapshot Viewer。文件有揭露此限制，因此將這些列為歷史紀錄，不能當成 clone 後可直接重現的驗收指令。
- `docs/ablation-room.md` 明確承認客廳 C3 是看過測試結果後才選定；其客廳測試數字屬探索結果，不宜當嚴格獨立測試。臥室作者稱未用於選參數，但本次未取得原始證據獨立核對。
- 目前相機保留視角仍參與 SfM；PSNR 應解讀為固定相機解下未進訓練損失的視角，不是整套系統對完全未見影像的獨立測試。
- 沒有公開部署、實機手機瀏覽器效能、長時間多人負載的驗證；現有本機原型的這些限制已由作者文件說明。
- 沒有執行 #3＋#4 的真實合併、格式轉換器或對齊；相容性章節是有程式依據的待辦，不是整合已完成的宣稱。

## 6. 知識交付

建議閱讀順序：`reconstruct.py:58` → `recon/geometry.py:15` → `recon/stereo.py:109` → `recon/train.py:57` → `server.py:104`。

- SfM 模型是相機、稀疏點與觀測的資料，不是 Mesh 或 Gaussian；格式能讀取，不代表任意下游都會使用它。
- MVS 深度、TSDF 網格、3DGS 外觀是不同成果。#4 用同一組深度與位姿產生幾何，並輔助外觀訓練，所以一個深度過濾錯誤可以影響兩者。
- 續跑需要判斷「階段確實完成」，不能只看檔案或目錄存在。安裝成功與 `pip check` 通過，也不能替代實際 CUDA rendering。
- 檔案的內參、座標方向、深度定義、單位和索引順序都是接口的一部分；單純 Git 無衝突不足以證明整合成功。

理解檢查：

1. PR #2 的模型已經有相機位置，為什麼 PR #4 目前仍會重跑 SfM？要改哪個入口？
2. 「自己＋一個其他視角」符合「兩個其他視角支持」嗎？這會影響哪些後續結果？
3. 為什麼不能把 129.83 個 SfM 單位直接當 129.83 公尺丟進另一套 TSDF？
4. 本次得到 completed 和保留視角 27.89 dB，為什麼還不能說整個房間或 iPhone 應用已完成驗收？

## 7. 後續建議

| 優先 | 工作 | 效益／成本 |
|---|---|---|
| 1 | 先修 #4 的 F1–F3，並修 #3 三項已知問題 | 小成本，避免新環境失敗、深度檢查失真與中斷續跑失敗；以固定小型案例驗證，不重新調參 |
| 2 | 更新三條流程的 README／team-guide，解 README 文字衝突，保留獨立環境 | 小成本，明確區分官方資料驗證與產品純 RGB 路線 |
| 3 | 決定是否以 #2 既有模型作共同座標；若是，新增模型入口與接口轉換 | 中成本，避免大家各自重跑 SfM 形成不同座標；不必先合併兩套演算法 |
| 4 | 提供作者完整實驗指標、固定版本與可取得的重現資料 | 中成本，使研究數字與舊交付可以驗收；保留成功／失敗紀錄 |
| 5 | 用一段真實 iPhone 資料做端到端驗收 | 拍攝＋重建成本；確認支援格式、定位比例、房間覆蓋、GLB 匯入與瀏覽器體驗 |

本次僅新增此報告、機器可讀證據與兩張截圖；保留使用者原有 README 未提交變更。沒有新增正式測試程式、CI、GitHub 留言、修正提交或合併操作。
