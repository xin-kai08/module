# PR #3／#4 整合與修正交付｜2026-12-16

## 1. 工作摘要

從遠端 main `cd0e0ba0bdad71eec04c7786e8fab6a524697b74` 建立 `codex/integrate-tsdf-rgb`，以真正 merge 合入 PR #3 的 `d5653b9eba9bc9446a3dd1d79d8753dbe058cea1`，保留雙親歷史。遠端合併提交為 `d7e2524`（本機原提交 `75afbe5`，兩者內容樹相同）；README 的一處衝突已手動整合，兩邊成果與第一階段環境說明均保留。

修正先前審查確認的六項問題，補齊官方深度 manifest 的路徑／單位契約，並更新過時的組員文件。**整合分支已可跑小型端到端流程；沒有自動合回 main，也沒有宣稱完整房間或真實手機品質通過。**

- 已在 main 的 PR #2／#4 都保留，#2 的模型二進位檔未修改。
- 第一階段 SfM 程式、baseline 設定、constraints 與既有實驗結果未更動。
- 原工作目錄 `/root/module/final` 的 README 未提交修改、原 `.venv`、data、outputs 均保留。
- 整合副本：`/root/.codex/worktrees/integrate-tsdf-rgb/module`。正式後端新環境在該副本的 `.venv-recon`。
- 待完成：真實 iPhone 輸入、全場景覆蓋／幾何精度、公尺標定、既有 SfM 模型入口、跨流程深度轉換及空間對齊。

## 2. 修改紀錄

| 位置 | 修改前 → 修改後 | 原因與可能副作用 |
|---|---|---|
| `requirements-reconstruction.txt` | 無 setuptools 約束 → 固定 75.8.0 | 修正 torch 2.1.2 載入 gsplat 時缺 pkg_resources；只約束新後端環境 |
| `recon/stereo.py:patchmatch` | 短候選列表可能含自己 → 明確排除自己，仍要求兩個其他視角 | 深度可能更少，但不再把自我一致當其他觀測；不降低門檻補回覆蓋 |
| `recon/inputs.py:prepare` | 直接建立 images，半成品阻擋恢復 → staging 影像、暫存清單、原子完成標記與重試 | prepare 中斷可重建本任務半成品；已完成清單不可覆寫，來源與其他檔案保留 |
| `reconstruct.py` | 恢復未傳遞 prepare 模式 → 傳遞 resume；舊的小場景深度快取缺少新契約時拒絕使用 | 避免把舊錯誤結果誤認成修正後結果；舊小場景需新輸出名稱重新跑 |
| `scripts/run_mvs.py:main` | 新 config 與舊報告混用 → 嚴格比較 config，差異在寫檔前拒絕；每階段存實際 config／device | 合法改參數也要新 run，不覆蓋舊比較紀錄；誤用 3.11 環境提供清楚提示 |
| `scripts/build_mvs_notebook.py`、notebook | 備援命令與打包名稱分離 → 執行期共用 RUN／DEVICE，成功檢查後打包 | CPU 備援與 zip 同步；失敗不提供不完整下載；Drive 明確 opt-in，預設不要求授權 |
| README 的 MVS 指令 | TSDF 後缺 GLB → 補 mesh.ply→mesh_web.glb | 對上既有 web/models.json，無須改模型檔名 |
| `scripts/run_mvs.py:stage_export`、`scripts/run_tsdf.py:manifest_items` | 路徑／單位靠默契 → schema_version、path_base、depth_unit、world_units | 支援舊 MVS manifest-relative 與舊 TSDF project-relative，明確標示非公尺輸入時拒絕混用 |
| README、team-guide、learning-notes、API 文件 | 舊「尚未實作」狀態、Splatfacto 假設與環境混用 → 現況及各自環境 | 歷史實驗報告仍保留原結果，不改寫舊實驗結論 |
| `.gitignore` | 只列原環境 → 加 `.venv-recon`、`.venv-mvs` | 避免把新環境放進 Git |

先前的 [PR #3 審查](reviews/pr-3-d5653b9.md)、[PR #4 審查](reviews/pr-4-eeef559.md) 與證據一併保留，描述的是修正前固定版本；目前狀態以本文件為準。

## 3. 實驗紀錄

### 動機、環境與限制

用最小回歸案例證明六項問題有修正，再以一個小型真實 RGB 上傳任務檢查兩組程式可共存。未改模型架構、未調參、未用保留影像決定參數。

- V100-PCIE-32GB、Python 3.10.20、PyTorch 2.1.2+cu118、gsplat 1.5.3、PyCOLMAP 3.11.1：正式 RGB 後端。
- 官方資料線測試使用另一環境 `/tmp/module-pr3-env`：PyCOLMAP 4.2.1 CPU、Open3D 0.19.0。
- Viewer 使用獨立 Playwright／Chromium；未把瀏覽器依賴加入正式後端。
- 設定、套件清單、來源 hash、harness 原文與結果封存在 [integration-checks.json](integration-checks.json)，不只留在會消失的 /tmp。

### 實測結果

| 驗證 | 實際結果 |
|---|---|
| 乾淨環境建立 | 先產生 setuptools 84.2.1，再依新 requirements 自動降至 75.8.0；pip check 通過，後續真正的 CUDA 訓練也通過 |
| 中斷恢復 | 注入影像寫到一半的中斷，以及 images 已發布、frames 尚未發布的中斷，兩者均能恢復至 16 張；舊版 images 半成品也能恢復 |
| 資料保護 | 已完成清單拒絕覆寫、改來源身份拒絕恢復；來源 hash 與不相關檔案不變；近重複不足 12 張時重試仍拒絕，不留下假的完成清單 |
| MVS 自己計票回歸 | 相同 10 個相機、32×24 深度，控制僅一個其他視角支持：舊版誤收且 10/10 列表含自己；新版 0/10 含自己，正確拒絕全部深度 |
| 正常 MVS 小案例 | 同一組相機正常計算，新版成功、有效率 6.81%，且每張列表排除自己；有效率下降不等於精度已量測改善 |
| 舊深度快取 | CLI --resume 遇到舊的 ≤12 視角 depth.json，在 TSDF／訓練前明確拒絕，要求新輸出名稱 |
| 官方位姿 CPU prepare | 4 張合成平移照片，4 相機、29 點、5 組通過配對；三角化後位姿變動為 0 |
| MVS 設定防護 | 更換 scene_id 或 patch_match.window_radius 均拒絕；report 位元組不變，沒有產生 export；原 config 可完成 export，階段紀錄含 config |
| 官方 MVS→TSDF→GLB | 合成 1 公尺平面的四張深度成功交接，網格 3,408 頂點、6,580 面，GLB 134,684 bytes；深度是測試合成值，不是重跑 CUDA PatchMatch |
| manifest 相容性 | 新 TSDF frames 可自我讀回；舊 MVS、舊 TSDF 格式亦可讀；明確宣告 SfM 世界單位的輸入被拒絕當作公尺 |
| notebook CPU 備援 | 模擬 RUN=002、DEVICE=cpu，命令、GPU 紀錄、zip 內容及下載名稱一致；失敗的 report 不會被打包下載；4 個內嵌檔與原始碼一致 |
| 誤用環境 | 從正式 3.11 環境執行官方 MVS，於建立任務前提示應使用獨立 4.2.1 環境 |
| 真實上傳至下載 | 48 張既有 ARKitScenes RGB 經 multipart→單工作佇列→真正子程序→重建→發布完成，約 57 秒；10 個成果均 HTTP 200、有內容且與磁碟逐位元組相同 |
| Viewer | 上述任務的 WebGL、相機切換、網格切換、移動、重設與碰撞函式檢查通過，沒有 pageerror |

真實上傳資料由既有 360 張 prepared PNG 按檔名排序，取 `[:96:2]` 共 48 張。這是為驗證重疊照片的接口流程而選的小場景，不是準確率 benchmark。只在審查 harness 的子程序命令加 `--steps 100`；真實的工作佇列、SfM、MVS、TSDF、訓練與下載均未用替身取代。

該任務實際定位 **25/48** 張，1,553 個點，平均重投影誤差 0.603 px。21 張 320×240 深度有效率 17.28%；網格 26,493 頂點、42,478 面。100 步有 31,254 顆 Gaussian，四張保留影像平均 PSNR **14.27 dB**，**畫質未通過完整應用驗收**。這些數字不與先前 32 張案例或作者的 room／臥室完整實驗作公平比較。

### 主要實際指令

在整合 checkout 根目錄執行，新的重跑請更換輸出名稱：

```bash
UV_CACHE_DIR=/root/module/final/.cache/uv uv venv --seed \
  --python /root/module/final/.venv/bin/python .venv-recon
UV_CACHE_DIR=/root/module/final/.cache/uv uv pip install \
  --index-strategy unsafe-best-match --python .venv-recon/bin/python \
  -r requirements-reconstruction.txt
.venv-recon/bin/python -m pip check

OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 \
  .venv-recon/bin/python /tmp/module-integration-cpu-checks.py
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 \
  .venv-recon/bin/python /tmp/module-integration-stereo-checks.py
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 \
  /tmp/module-pr3-env/bin/python /tmp/module-integration-official-checks.py
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 \
  .venv-recon/bin/python /tmp/module-integration-real-api.py
```

uv 預設 first-index 曾只查到 PyTorch 索引的 setuptools，找不到 75.8.0；改用與文件 pip 相同的多索引選版方式後成功。這是安裝工具選版差異，不是 PyTorch CUDA 不相容。harness 與原始環境的絕對路徑保存在 JSON，換機時需改成自己的 checkout／輸入路徑。正式使用者可依 README 的 python -m pip 安裝與 server 啟動，不依賴上述 /tmp 檢查程式。

恢復與新深度契約的副作用：舊小場景的 depth.json 沒有 `consistency_excludes_reference`，不會被自動覆寫或當作已修正，需以新 run 重建；設定不同的官方 MVS 實驗同樣需新 run。

## 4. 自主決策紀錄

1. **採用獨立 worktree 與真正 merge。** 避免動到原工作目錄的 README 修改，且讓 #3 的 commit 真正成為分支祖先；沒有複製程式冒充合併。
2. **先修正正確性，不降低門檻追求成功率。** 要求兩個其他觀測是原本承諾，排除自己後即使有效深度變少，也不改成一個支持視角。
3. **用階段發布與身份標記恢復 prepare。** 考慮過只將 mkdir 改 exist_ok=True，但會混用半成品；改為僅重建自己任務未完成的準備資料。
4. **MVS 續跑採嚴格相同 config。** 不允許同一 run 的 patch_match 中途變更；這使結果可追溯，改參數的替代方案是新 run。
5. **保留兩套 MVS／TSDF 的用途。** #3 用官方位姿做研究與保底，#4 是從手機 RGB 估位姿的原型。本次不選出哪個 MVS 更好，也不把兩者改成同一模型架構。
6. **只補 manifest 契約，不假造尺度轉換。** 新增欄位、相容舊格式並拒絕明確非公尺輸入；尚未有量測尺度時不把任意 SfM 數字標成公尺。

## 5. 驗證與限制

已驗證六項修正的最小案例、乾淨後端環境、官方資料線的 CPU／合成交接，以及真實 RGB 上傳至下載、Viewer。第一階段 baseline 檔案與 PR #2 模型均與原 main 一致，原工作目錄未提交變更也保持不動。

尚未驗證或完成：

- 真實 iPhone 照片／影片、整間房間覆蓋、外部幾何真值、公尺尺度與實機瀏覽器效能。
- 完整 Colab CUDA PatchMatch 沒有重跑；使用四張合成平面的已知深度檢查 export／TSDF。CPU 備援打包也以本地模擬檢查，沒有代替使用者啟動 Colab／Drive。
- 本階段沒有重跑預設 10,000 步訓練；那項較長測試保存在修正前 PR #4 報告。此階段未改訓練架構，100 步只驗證整合流程。
- #2 模型尚未加入 reconstruct.py 的直接輸入選項；正式流程仍由上傳照片重算 SfM。已去畸變 PINHOLE 模型不能直接覆蓋原 SIMPLE_RADIAL 輸入。
- #4 的浮點 NPZ／任意 SfM 單位與 #3 的毫米 PNG／公尺位姿仍不是自動互換；需要另做帶 K、位姿、尺度與影像對照的適配器。
- #3 GLB 的 Z→Y 轉軸與 #4 保存 SfM 世界各有用途；Git 合併不等於資產已做空間對齊。
- 沒有新增 CI 或正式測試套件。臨時驗證腳本原文保存在 integration-checks.json，供追溯與另機重建。

## 6. 知識交付

優先讀 `recon/inputs.py:prepare` 的 staging／publish，再讀 `recon/stereo.py:patchmatch` 的一致性迴圈，以及 `scripts/run_mvs.py:main` 的 config 比較。Notebook 的共用設定則在 `scripts/build_mvs_notebook.py`。

- 分支整合處理程式歷史，輸入契約處理實際資料是否能接通；兩者都要驗證。
- 配對或深度的「不同觀測」必須排除自己；自己投影回自己，不提供額外幾何證據。
- 先寫半成品、成功後發布完成清單，使中斷不會被誤認成成功。恢復只針對原輸入、原設定的自己任務。
- 固定環境、保留失敗紀錄與新舊快取區別，才能知道成功是來自修正還是沿用舊結果。

理解檢查：

1. 為什麼 PR #3 現在出現在整合分支，還不代表 main 已更新？
2. 為什麼排除自己後深度變少，仍然是應該保留的修正？
3. 影像資料夾存在但 frames.json 尚未發布時，程式應判斷成成功還是半成品？
4. 兩邊都產出 Mesh，為什麼仍不能把 SfM 單位的深度直接當毫米／公尺使用？

## 7. 後續建議

| 優先 | 下一步 | 效益與成本 |
|---|---|---|
| 1 | 審查本整合 PR，確認修正與各組流程入口 | 小成本；通過後再由使用者決定合回 main |
| 2 | 用真實 iPhone 的重疊照片做固定驗收案例 | 需拍攝與重跑；驗證整間覆蓋與實際操作，不只看 completed |
| 3 | 若需共用 #2 模型，新增明確 existing-model 入口 | 中成本；保留共同座標，減少各自重算 SfM 的差異 |
| 4 | 決定是否要讓兩套深度互接，再做單位／K／位姿適配 | 中成本；不必為了共同存在就先重寫兩套演算法 |
| 5 | 取得作者完整實驗模型、指標與 snapshot | 使研究報告的重現與品質比較可被驗收；保留原始探索與失敗紀錄 |

本階段交付的是可審查的整合分支與修正。原 PR #3 不另行直接合入 main，也未替使用者做最終合併決定。

發布方式：終端機缺少 HTTPS push 憑證，因此改由已連結的 GitHub Git 物件 API 發布。保留 main 與 PR #3 的兩個 parent，並逐一比對樹與 blob SHA；未讀取或複製任何憑證。
