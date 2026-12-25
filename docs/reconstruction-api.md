# RGB 重建後端與網頁串接

本機已有環境可從 final 執行。單 GPU 用一個服務程序。首頁 / 是可上傳檔案、追蹤進度與操作 Viewer 的測試頁，/docs 有 API 規格。

```bash
cd /root/module/final
source .venv-recon/bin/activate
python -m uvicorn server:app --host 127.0.0.1 --port 8000 --workers 1
```

換環境時用 Linux x86_64、Python 3.10、支援 CUDA 11.8 的 NVIDIA GPU 與有 libx264 的 ffmpeg。建立獨立 `.venv-recon` 後執行 `python -m pip install -r requirements-reconstruction.txt`；不要在此環境安裝官方位姿 MVS 的 PyCOLMAP 4.2.1。套件清單含 setuptools 75.8.0，供舊版 PyTorch 載入 gsplat。既有環境實測 V100 32 GB。若透過 VS Code 遠端開發，轉送 8000 到本機。

## 網頁串接

1. POST /jobs，multipart/form-data。欄位 files 可重複，用於 12 到 600 張 JPG、PNG、WebP，或單一 MP4、MOV、M4V、AVI、MKV、WebM。整個請求含分隔符上限 2 GiB，需 Content-Length。實際影片需可由 OpenCV 解碼。使用同一鏡頭、相同比例與方向，照片以檔名自然排序。
2. 取 HTTP 202 回應的 id 與 status_url。GET /jobs/{id} 每 2 到 5 秒查一次。state 為 queued、running、completed 或 failed。percent 是階段估算，stage 依序為 prepare、features、matching、mapping、mvs、tsdf、training、export、done。失敗請顯示 error，停止輪詢。檔案格式錯誤回 422，過大回 413，空間不足回 507。
3. completed 時使用 artifacts 內的相對網址。viewer.html 可以單獨下載或嵌入 iframe。preview.jpg 作縮圖，tour.mp4 是五段局部側移。manifest.json 包含已定位張數、有效深度率、網格與訓練統計。請顯示已定位比例，並提示視角不足的區域可能缺失。

```js
async function reconstruct(files, iframe, showProgress) {
  const body = new FormData()
  for (const file of files) body.append("files", file)
  const post = await fetch("/jobs", {method: "POST", body})
  const job = await post.json()
  if (!post.ok) throw new Error(JSON.stringify(job.detail))
  for (;;) {
    const response = await fetch(job.status_url, {cache: "no-store"})
    if (!response.ok) throw new Error("讀取工作失敗")
    const status = await response.json()
    showProgress(status)
    if (status.state === "failed") throw new Error(status.error)
    if (status.state === "completed") {
      iframe.src = status.artifacts["viewer.html"]
      return status.artifacts
    }
    await new Promise(done => setTimeout(done, 2500))
  }
}
```

開發時將前端的 /jobs 與子路徑反向代理至 127.0.0.1:8000，保留原路徑並允許大檔上傳。此版本供可信任的本機環境使用，沒有登入和使用者隔離。上線前由網站後端加入身分驗證、工作所有權檢查、流量與容量限制，以及檔案保留期限。不可直接公開 outputs。預設資料保存於 outputs/jobs/{id}，可設 RGB_JOBS 更換。服務單執行緒排隊，重新啟動時會接續等待中的工作，執行中被中斷的工作標為失敗。未自動刪除原始上傳和結果。

## 命令列

在 final 根目錄中選用其中一條，每次指定新的輸出目錄。

```bash
python reconstruct.py --input data/room/images --output outputs/new_room
python reconstruct.py --input /path/to/video.mp4 --output outputs/new_video
```

可用 --limit 調整取樣上限，預設 300，超過的照片會均勻抽樣。影片約每秒三個時間區間，每區間選較清楚的候選影格，並剔除相鄰近重複。--steps 預設 10000。失敗後在原命令附加 --resume 可重用已完成階段，請只用自己產生且輸入內容與設定未改變的工作目錄。訓練中斷會從該階段開頭重跑。檢查 status.json 及服務工作目錄的 pipeline.log。

## 座標、檔案及限制

最大定位分塊另存 registered/，保留 frames.json 原檔對照。影像經 SIMPLE_RADIAL 去畸變。cameras.json 的 T_camera_world_3x4 將世界座標轉至相機，主點在 (width/2,height/2)，f 單位為像素。mvs.npz 包含 names、T、rgb、f、depth。深度是相機 Z，0 代表缺值。MVS 使用 1/2 長寬的傾斜平面 PatchMatch，五個鄰近觀測，至少兩個其他視角在 1.5% 內相符。mesh.ply 是 TSDF 三角網格，scene.ply 是 3 階球諧色彩的 3DGS。兩者尺度均為 SfM 相對單位。

每八張保留一張，這些照片參與 SfM，但不進入 MVS 和訓練損失。初始點為 SfM 點加上 MVS 稠密點。損失為 0.8 L1 + 0.2 D-SSIM，深度損失從 10% 步數之後隔步加入，權重由 0.035 逐步降到 0.00035。網格與 3DGS 依序運算，共用同一批深度以節省 GPU 記憶體。Viewer 使用 WebGL2，WASD 移動、Q/E 升降、拖曳轉頭、滾輪改變視野、R 重設。依螢幕實際解析度渲染，最高 1920 像素寬，可改選中或省電。預設限制在拍攝位置附近活動，可取消勾選。碰撞使用移動球體對三角面的分段距離檢查，無重力或步行地面約束。缺口仍能穿越。

驗證問題包括相機位姿如何共用、零深度為何不加入損失、保留照片 PSNR 為何不代表整個自由漫遊空間的畫質。

## 2026-12-16 舊版測試紀錄

- 在 V100 32GB 執行 `python reconstruct.py --input data/room/images --output outputs/indoor_demo`。首次試跑 outputs/room_full 在定位分塊後，因 COLMAP 模型編號與目錄順序不一致而讀入兩張照片的小分塊。修正為直接儲存最大模型，並依可靠配對的圖連通性選擇額外配對。
- 完整重跑共定位 311/311 張，42,000 個稀疏點，平均重投影誤差 0.558 px。272 張深度圖的有效像素比例 56.66%。網格有 81,524 個頂點與 143,850 個面。10,000 步得到 95,855 個 Gaussian，39 張保留照片平均 PSNR 27.00 dB。舊版 29.64 dB 的相機解、解析度、影像處理和訓練方式不同，需固定這些條件做消融才能判斷深度監督的效果。
- `python scripts/check_rgb_upload.py` 使用本地 room 中 48 張照片組成測試影片，經 multipart 和單 GPU 佇列跑完。第一次定位不足，加入小基線重試後定位 40 張、取得 35 張深度圖及 76,658 面網格。驗證已發布檔案皆可讀且不提供原始權重下載。未測真實手機手持影片。
- `python scripts/check_viewer.py outputs/indoor_demo` 需額外安裝 Playwright 和 Chromium。照片及影片產物皆通過 WebGL、網格切換、縮放、按鍵移動、重設與三角面碰撞函式檢查。另以 PLY 位元組長度和 FFprobe 驗證匯出。尚未完成公開網站部署、長時間多使用者負載測試及碰撞缺口修復。

## 給其他組的 GLB

完成後從 status.artifacts["scene.glb"] 取回單一 glTF 2.0 二進位檔，或按上傳測試頁的「下載 GLB」。檔案包含 TSDF 三角網格、UV 與內嵌的 4096 JPEG 貼圖，無外部依賴。與 mesh.ply 共用相對尺度、原點和方向，不保證直立或公尺尺度。若調整朝向或尺度，請對相機和其他場景資產套用相同變換。網格保留未重建區域的缺口。原始 3DGS 外觀請開 viewer.html。

```js
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
const gltf = await new GLTFLoader().loadAsync(status.artifacts['scene.glb'])
scene.add(gltf.scene)
```

現有任務若有 mesh.npz，可在 final 執行 `python -m recon.glb outputs/indoor_demo` 補匯出並更新 manifest。實測客廳模型在 Chromium 的 Three.js GLTFLoader 載入 81,524 個頂點色及 143,850 個三角形，WebGL 無錯誤。影片任務的 GLB 經 API 下載與磁碟檔案逐位元組一致。

## 2026-12-16 更新版（C3）

API 路徑、欄位和檔名不變。實驗依據見 docs/ablation-room.md。

前端請注意：

- 失敗是正常情況之一。state 為 failed 時顯示 error，並提示使用者增加重疊、橫向移動後重拍。
- viewer.html 約 45 到 110 MB，請顯示載入提示，手機建議預設選「省電」。實機效能尚未測試。
- 同一時間只處理一個工作，其餘排隊。300 張照片在 V100 上約需 12 分鐘。
- 超過 300 張會抽樣，manifest.json 的 registration.images 是實際使用張數。

測試結果（V100 32 GB）：

| 輸入 | 結果 |
|---|---|
| 客廳 311 張照片，命令列 | 抽樣 300 張，全部定位，保留影像 28.18 dB |
| 48 張照片合成的影片，上傳 | 定位 40 張，完成，24.45 dB |
| 60 張照片，上傳 | 定位 37 張，完成，28.15 dB |
| 13 張幾乎不重疊的照片，上傳 | 正確回報 failed 與原因 |

Viewer 在 1484 像素寬時與訓練渲染器相差 42 dB，幾乎一致。移動限制、按鍵、碰撞與網格切換通過無頭瀏覽器檢查。

照片配對時 COLMAP 3.11.1 偶爾會在原生程式中崩潰（unordered_map::at）。此步驟已移到子程序並自動重試，最後一次限制為單核心。

尚未測試：真實手機影片、實機瀏覽器、多人同時使用。尚無登入、使用者隔離與流量限制，不可直接公開到網際網路。

## 整合修正（2026-12-16）

- 小場景 MVS 的一致性計數現在明確排除參考影像自己，要求至少兩個其他視角。新的 depth.json 記錄此契約；12 個以下視角的舊快取沒有標記時，續跑會要求使用新輸出目錄，避免沿用舊過濾結果。
- prepare 先寫 images.preparing／frames.preparing.json，完成後才發布 images／frames.json。若尚未完成可用原設定 --resume 重建該任務的半成品；已完成的資料與其他任務不會被清理。
- 這次是環境、恢復與正確性修正，未以保留影像調參，也不宣稱房間覆蓋或 PSNR 改善。驗證與限制見 [整合交付](integration-stage.md)。
- PR #2 的 handoff/rgb1805 是另一份可用 SfM 交付；目前正式入口仍由自己的照片重算 SfM。若要共用既有模型，需要額外入口及照片／內參適配，不能只把 PINHOLE 去畸變模型覆蓋 registered。


## 可重現的MVS比對區塊設定（MESH-001）

`--mvs-patch-radius`可明確指定比對區塊半徑，支援2～16的偶數，預設4；較大區塊需要更多運算，也不保證品質較好。它只改MVS影像比對，不等於改TSDF體素或直接補洞。

```bash
python reconstruct.py --input /path/to/video.mp4 --output outputs/window-study --mvs-patch-radius 8
# 網站後端的全新工作也可讀取此預設；未設定時仍為4。
RGB_MVS_PATCH_RADIUS=8 python -m uvicorn server:app --host 127.0.0.1 --port 8000 --workers 1
```

新工作把半徑記入config與MVS階段參數；resume沿用原值，顯式指定不同值會在變更既有狀態前拒絕。匯入已完成MVS時繼承來源實際參數，不能改標籤；若要比較另一半徑，需新run並重算MVS。舊版未記半徑的工作預設視為原設定4，workspace schema1保留。此入口提供可重現操作，哪個設定值得採用仍以本輪開發評估與圖為準，未自動改正式預設。

本輪radius8未達事前開發改善門檻，固定牆面仍缺失；上述8只是操作範例，原預設維持4。完整結果見[網格改善交付](mesh-improvement-stage.md)。
