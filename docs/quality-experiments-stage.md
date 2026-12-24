# 四組品質實驗交付（QUALITY-001／PR #10）

## 1. 工作摘要

基準 main `15afd2b`（PR #9），分支 `codex/quality-experiments`。本輪完成四組有界開發實驗、候選深度與過濾重放、兩站FARO參考評估、新SfM後續重建與中間流程展示。**有改善，也有負結果；仍未通過完整房間品質驗收。** Agent只更新PR，合併由使用者操作。

| 實驗 | 實際完成／結論 |
|---|---|
| A：固定SfM，300→600視角 | 使用同一PR #2模型，新增300張且包含原300張；主要比較固定同一TSDF體素、原點及範圍。雷射→網格平均距離43.05→37.61cm、近似F@5cm .323→.364；表面→雷射4.73→5.03cm略退步，屬完整度改善與表面精度取捨。 |
| B：RGB取樣／定位 | 整理295→586張，最大定位塊131→310，占整理照片44.4%→52.9%；仍分兩塊。固定586張加配對後為[5,250,310]，最大塊未增加，重投影誤差變大，未採用。 |
| C：幾何一致性消融 | 相同候選、成本過濾與TSDF空間，只切換跨視角幾何檢查；保留下來表面更接近雷射，缺洞增加，沒有全面勝出。 |
| D：同雷射參考 | 自建與ARKit各自對兩站FARO、同一ROI／查詢點評估；PR2尺度校準與ARKit配準通過預先數值門檻及疊圖檢查，但有標定不確定性與ARKit配準優勢。新B的尺度校準P95未通過，不產出它的公尺誤差。 |

共同展示：`outputs/quality/showcase/index.html`，包含同一B600 workspace的RGB→SfM→深度／遮罩→網格→3DGS及模型連結。新Viewer已通過CPU WebGL、GS／網格切換、鏡頭移動／縮放／重設與碰撞驗收。 大型產物保留於本機，Git只包含程式、小型數據與圖。真實iPhone照片／影片、完整房間、多場景泛化與一般公尺校準服務**尚未驗收**。

## 2. 修改紀錄

| 檔案／入口 | 原本→本輪；原因與限制 |
|---|---|
| `recon/stereo.py:patchmatch`、`geometric_consistency` | 抽出現有幾何過濾；可選保存候選schema1與逐照片固定seed。預設不保存、維持原seed及過濾。以真實候選對舊版原碼驗證等值，避免消融比較了不同估深度結果。候選會增加磁碟使用。 |
| `recon/pipeline.py:import_sfm` | 增加僅供程式呼叫的明確選圖清單，驗證重複／未知／超額，保留原COLMAP二進位；未改CLI預設取樣。 |
| `recon/sfm.py:pair_images/reconstruct` | 配對window/retrieval/bridges可選覆寫；預設6/8/5維持。實驗用12/16/10，代價是更多配對，沒有證明普遍較好。 |
| `recon/geometry.py:fuse/volume_from_depth` | 可選固定voxel/origin/shape並檢查容量；未提供時維持自適應。固定空間可能裁掉新範圍，故報ROI外比例，另保留A600自適應前導。 |
| `scripts/run_quality.py`、`run_quality_suite.py` | 可重現選圖、A/C/B配對與GPU子程序預算；拒絕覆蓋現有帳本，附加案例須等既有工作結束。 |
| `scripts/download_quality_reference.py`、`quality_reference.py` | 下載大小／hash檢查、有界memmap取樣、相機Sim(3)、ARKit→雷射配準；不是手機主流程深度來源。 |
| `scripts/quality_evaluate.py`、`quality_visualize.py` | 凍結參考與ROI，雙向距離／門檻、共同視角、局部遮罩／網格與熱力圖；未通過新模型校準就拒絕評估。 |
| `scripts/quality_showcase.py`、`quality_verify_legacy.py` | 既有產物的流程頁；從可信main原碼抽出舊過濾，在12張真實候選CPU重放比對。 |
| `tests/test_quality.py`、`test_quality_reference.py` | 必要的過濾、自身視角排除、輸入拒絕、固定volume容量與Sim(3)回歸。 |
| `requirements-quality-evaluation.txt`／`requirements-quality-viewer.txt` | 獨立CPU評估／可選瀏覽器環境；NumPy2不可混裝到NumPy1.26/Torch的重建環境。 |

正式`workspace.json` schema1、世界→相機、SfM相對單位、相機Z深度／0無效均沿用。候選`depth_candidates.npz` schema1含names/T/f/rgb/raw_depth/photometric_cost/rank、成本門檻及搜尋範圍；raw_depth**已經過成本<0.45**。C-off為`experimental_only`，不偽造正式MVS驗收或workspace完成標記。

## 3. 實驗紀錄

### 環境、資料與凍結設定

- V100 32GB；Python3.10.20、Torch2.1.2+cu118、PyCOLMAP3.11.1、gsplat1.5.3、NumPy1.26.4。CPU評估Open3D0.19.0／NumPy2.2.6／trimesh5.2.5，瀏覽器Playwright1.66.0。精確依賴見requirements及結果JSON。
- 開發場景ARKitScenes video47333462／visit467138，RGB1805張；原始SfM定位1730、稀疏點47812。模型hash、原300／新增300／共同視角清單見[selection.json](results/quality/selection.json)。P2未用於本輪調參，沒有把P1稱獨立測試。
- A300／A600分別262／525張MVS訓練視角，其他每8張保留；MVS320×240，成本<0.45、最多12個他視角中至少2個深度相差<1.5%。沿用舊300深度範圍near=.747786、far=8.518756、median=3.458244（SfM單位）。每張照片固定seed，兩臂相同；因此A300是本輪受控基準，與PR8原global RNG結果分開。
- A／C共同TSDF：voxel=.05851506348相對單位、shape=[256,176,230]，原點與來源hash見[frozen-tsdf-volume.json](results/quality/frozen-tsdf-volume.json)。A600-fixed重用A600完全相同MVS，不重估深度；自適應A600只作前導，不能充當單一視角變因的主要比較。
- 共同12張參考均屬兩臂訓練交集，RGB與相機矩陣逐項相同；局部在新深度前固定為`1026_47333462_57386.474.png`中央[.25,.25,.75,.75]。這是開發診斷，沒有直接比較不同held-out切分的3DGS PSNR。

### A／C：準確與完整度同時看

| 版本 | 表面→雷射平均cm ↓ | 雷射→網格平均cm ↓ | 近似F@5cm ↑ |
|---|---:|---:|---:|
| PR8-baseline | 4.71 | 43.19 | 0.321 |
| A300 | 4.73 | 43.05 | 0.323 |
| A600-fixed | 5.03 | 37.61 | 0.364 |
| A600-adaptive | 5.04 | 37.72 | 0.361 |
| C-off | 5.68 | 38.05 | 0.348 |
| ARKit | 4.44 | 11.80 | 0.727 |

表面→雷射是200000個面積均勻表面取樣到有限雷射點的NN，雷射→網格是291262個固定雷射點到三角面的距離。兩方向量測方法不同，所以F標為「近似」，不是嚴格同分布F-score。門檻2／5／10cm均保留在各metrics；以5cm只是方便表格閱讀。ARKit與PR8歷史基準也完整保留。本輪沒有跨seed重複或信賴區間；尤其毫米級的表面均值差異小於校準殘差量級，不宣稱統計顯著或真實精度必然較優／較差。

A共同12視角有效深度A300=44.14%、A600=43.63%，**略降**；全體平均41.48%→42.08%的比較涵蓋不同照片，不能拿它掩蓋共同視角的負結果。增加照片主要幫助融合覆蓋，不代表每張深度都更準。固定volume網格面數143555→208525、連通分量51→39，但邊界邊26479→37043，兩者都非水密。面數／連通分量不能單獨當作完整度證明。

C在固定局部，候選有效17777像素→保留2786、移除14991。保留處的深度數值**完全沒有修改**。稀疏雷射投影可支持2007個原像素／299個保留像素，近似Z平均誤差27.08→14.15cm；受取樣、可見性與配準影響，不當作稠密深度真值。開啟時表面距離4.73cm、關閉5.68cm，開啟較接近參考；但開啟的雷射→網格43.05cm、關閉38.05cm，開啟的缺失較多；近似F@5cm分別.323／.348，也沒有支持開啟全面較好。見[固定局部網格](assets/quality/filter-local-mesh.png)與[深度遮罩](assets/quality/filter-depth-full.png)。

### B：定位增加，但分塊未解決

| 版本 | 整理照片 | 各分塊定位數 | 最大塊占整理照片 | 最大塊重投影px |
|---|---:|---|---:|---:|
| PR8原300上限 | 295 | [6,83,131] | 44.4% | .622 |
| 本輪600上限、預設配對 | 586 | [248,310] | 52.9% | .652 |
| 同586張、加大配對 | 586 | [5,250,310] | 52.9% | .680 |

照片上限不是實際保留數，去重／選圖後586。表格定位數是各模型，不直接加總冒稱唯一已定位照片。最大塊較大仍不等於兩塊已對齊；重投影誤差也未改善。以預先約定最大塊／較低誤差選B600作後續功能驗證，並非外部測試選最優模型。

B600從自己的SfM接MVS→TSDF→10000步3DGS→完整匯出，使用271張訓練、39張保留，最後543294個Gaussian，這一切分平均PSNR29.15dB；與舊300或PR2切分不同，不作跨模型品質排名。GLB貼圖／座標與Viewer操作均通過。所有支線共用它自己的相機，不套PR2位姿。這輪未另做清晰度策略、學習式匹配器或影片抽幀消融；不宣稱所有B候選方向均已完成。

### D：校準、參考範圍與失敗

- 官方資料列出三站，三份點雲本身已超過5GiB。預先取ID最前兩站190170／190171（原約4289萬／4179萬點），未依效果挑站；第三站不下載。小型第三站pose檔曾在最初資產準備下載，已計入bytes，不用於結果。
- 各站固定seed分層索引取樣上限300000點，raw座標原本相互重疊（中位NN1.32cm），不重複套scanner pose。避免把約8470萬點全部載入記憶體。
- PR2相機時間戳與官方軌跡中心1713組對應，4/5擬合、1/5檢查。Sim(3)尺度.3355665；檢查中位6.03cm、P95=13.12cm，通過預先中位<10cm／P95<20cm。這些官方資料只幫評估對齊，不提供RGB重建深度。
- ARKit幾何→FARO：5cm下採樣、FPFH/RANSAC≤100000／ICP≤80；inlier RMSE4.07cm，未參與配準的雷射點檢查中位2.90cm、P95=12.24cm；三方向疊圖人工查看可見對齊。ARKit參與配準而自建網格未最佳化貼合，**比較有ARKit優勢，非完全獨立的精度排行榜**。
- 新B600相機檢查中位4.25cm，但P95=22.37cm>20cm，校準失敗。保留[B600校準](results/quality/D/B600_to_arkit.json)，不事後放寬門檻、不用自建網格ICP補到看似準確、不產出其公尺誤差。
- 評估前固定兩站參考1/99百分位包圍範圍加5cm；配準用偶數點，誤差查詢用奇數點，輸出hash。包圍盒不等於逐像素共同可見區域，遮擋與缺站都會影響完整度。固定變換／ROI／取樣，A/C不各自最佳化。2cm門檻是描述性統計，**不是2cm精度保證**。

### 成本與失敗保留

GPU子程序保守牆鐘累計 **2172.72秒（0.604小時）／3小時**，包含CPU／IO等待及失敗驗證器CUDA初始化4秒，比實際GPU活躍時間更保守；主要重建／訓練序列執行；另計驗證器短暫CUDA初始化4秒。新下載含參考資料、依賴wheel、瀏覽器與本地共享庫／字型，保守 **4,759,420,706 bytes（4.433GiB）／5GiB**；瀏覽器以解壓後大小計，未下載第三站點雲。詳見[下載帳本](results/quality/download-budget-final.json)。所有GPU工作已停止，不留預覽服務。

沒有用滿預算：負結果已足以否定「更多照片／更廣配對一定變好」，不做無目的搜尋。另保留原版過濾CPU驗證器初次混用CUDA device的失敗（未修改模型產物，保守加計4秒）及修正後完全相同結果；最初瀏覽器缺共享庫的失敗已以本地解壓依賴解決，沒有安裝系統套件。A600自適應融合被發現混入voxel變因，保留前導並增加固定空間比較，沒有覆蓋原結果。

## 4. 自主決策紀錄

1. 先核對FARO大小與座標，避免三站下載超預算；選兩站後所有結果標為部分參考。
2. A固定相機，B重算相機，分離深度與定位因素；C重用候選，而不是各跑一次MVS。
3. 發現自適應TSDF解析度隨深度範圍改變，將A600自適應降為前導，固定volume才作主比較；門檻與雷射protocol沒有事後調整。
4. B增加配對未改善最大塊且誤差升高，保留預設版下游；新B尺度檢查失敗，就停止其公尺評估。可視化不等於已證明幾何精度。
5. 本輪不換大型學習式模型、不擴到1730下游視角、不重做所有GS比較。這些成本與公平切分仍需另登記；現有證據只支持本場景的取捨，不支持泛化結論。

## 5. 驗證、重現與限制

- 26項CPU回歸通過（含原17項）；輸入錯誤訊息屬拒絕測試預期結果，見[測試log](results/quality/unit-tests.log)。後續只有輔助腳本與文件調整，已做語法與實際功能驗證。
- 舊main原始幾何過濾與抽出函式，在真實12視角320×240候選上CPU float32完全一致，710659個非零像素；A300全量CUDA候選重放也完全一致。
- A300／A600／A600-fixed／B600正式export的上游簽章、檔案hash與依賴檢查通過；A三份PR2模型bytes未改、A600-fixed與A600的MVS hash相同，C的names/T/f/RGB不變，C-off沒有正式workspace。
- 5份GLB以trimesh獨立重新載入，內嵌貼圖成功、GLB到原mesh頂點最大距離0；均非水密，不宣稱適合直接作封閉碰撞／量體計算。
- 新B600 Viewer WebGL無錯誤，GS／網格、縮放、相機移動、重設、上一／下一視角、碰撞檢查通過；本機showcase的圖片及下載／Viewer連結存在，瀏覽器無page error。沒有另重跑上傳HTTP排隊驗收，本輪新B從CLI接完整後端。
- 新B公尺校準失敗的評估入口已實際拒絕；凍結protocol若未明確確認疊圖也拒絕；預算執行器重複附加已完成案例會在開GPU前拒絕，保留既有log。停止時計入15秒終止餘裕。沒有把失敗變成成功標記。

可重現操作（先備妥既有PR8 baseline、RGB與PR2原始模型，不重新下載RGB）：

```bash
# 正式重建環境及獨立CPU評估環境，版本見requirements。
export QUALITY_BASELINE_ROOT=/path/to/staged-reconstruction/module
export PYTHONPATH=.
.venv-recon/bin/python scripts/run_quality.py select
# fresh outputs/quality；既有帳本會拒絕覆寫。GPU序列有3小時總界線。
.venv-recon/bin/python scripts/run_quality_suite.py
# 本次原監督器已開始後才補固定volume，實際最後另接這個case；fresh suite已內含。
# .venv-recon/bin/python scripts/run_quality_suite.py --append-case A600-fixed

.venv-eval/bin/python scripts/download_quality_reference.py
.venv-eval/bin/python scripts/quality_reference.py prepare
.venv-recon/bin/python scripts/quality_reference.py camera
.venv-eval/bin/python scripts/quality_reference.py laser
.venv-eval/bin/python scripts/quality_visualize.py alignment
# 先檢查校準數值與雷射疊圖，再freeze；不可跳過檢查宣稱精度。
.venv-eval/bin/python scripts/quality_evaluate.py freeze --accept-overlay
.venv-eval/bin/python scripts/quality_evaluate.py evaluate --mesh outputs/quality/A300/mesh.ply --label A300
.venv-eval/bin/python scripts/quality_evaluate.py evaluate --mesh outputs/quality/A600-fixed/mesh.ply --label A600-fixed
.venv-eval/bin/python scripts/quality_evaluate.py evaluate --mesh outputs/quality/C-off/mesh.ply --label C-off
.venv-eval/bin/python scripts/quality_evaluate.py evaluate --mesh data/reference/47333462_3dod_mesh.ply --kind arkit --label ARKit
.venv-eval/bin/python scripts/quality_visualize.py summary
.venv-eval/bin/python scripts/quality_visualize.py heatmaps
.venv-eval/bin/python scripts/quality_showcase.py

# CPU回歸、舊版等值與獨立GLB驗收；每份GLB用不同report路徑。
.venv-recon/bin/python -m unittest discover -s tests -q
.venv-recon/bin/python scripts/quality_verify_legacy.py outputs/quality/A300/depth_candidates.npz --output outputs/quality/legacy-filter-check.json
.venv-eval/bin/python scripts/check_artifact_geometry.py outputs/quality/A600-fixed --report outputs/quality/A600-fixed/artifact-check.json
# 備妥瀏覽器與主機共享庫後，沿用下文環境變數。
.venv-eval/bin/python scripts/check_viewer.py outputs/quality/B600
.venv-eval/bin/python scripts/check_quality_showcase.py
```

本次實際子程序命令／耗時見[GPU帳本](results/quality/budget.json)，驗證見results/quality/；本地依賴需對應主機。瀏覽器需`requirements-quality-viewer.txt`及Playwright Chromium headless；本機另以`PLAYWRIGHT_BROWSERS_PATH=data/browser-runtime`、`LD_LIBRARY_PATH=data/browser-libs/runtime/usr/lib/x86_64-linux-gnu`、`FONTCONFIG_FILE=data/browser-libs/fonts.conf`執行`check_viewer.py`。下載清單／SHA／實際bytes已保存；新機器的依賴下載需重新登記預算。

本輪限制：單一開發場景、部分雷射參考、標定不確定性、非共同可見性遮罩、網格非水密且有碎片；沒有真實iPhone、其他場景泛化或跨組系統驗收。GLB仍是SfM相對單位，D的評估變換沒有偷偷寫回網格。Viewer清楚與PSNR高都不能保證完整房間或公尺精度。

## 6. 知識交付

建議依序讀：`scripts/run_quality.py:setup_selection/mvs/replay/fixed_dense_mesh` → `recon/stereo.py:geometric_consistency` → `recon/geometry.py:fuse/volume_from_depth` → `scripts/quality_reference.py:camera_alignment` → `scripts/quality_evaluate.py:evaluate`，搭配本報告表格與固定局部圖。

- **控制變因**：固定SfM隔離深度問題；同一候選隔離過濾問題；固定volume隔離TSDF解析度。照片相同不代表所有變因都相同。
- **過濾**：用其他視角支持當前深度；這次只決定保留或丟掉，不把錯深度修成正確數字。因此可能表面較準、牆面卻更破。
- **準確／完整**：模型→參考看保留表面偏離多少；參考→模型看真實位置附近有沒有重建表面，缺洞也會被看見。只報單向容易隱藏失敗。
- **Sim(3)**：旋轉＋平移＋尺度，讓SfM相對單位進入雷射公尺座標；檢查集殘差過大時，不能靠網頁看起來對就宣稱校準完成。

理解檢查：
1. 為什麼A600自適應版要保留為前導，主要比較改用A600-fixed？
2. 共同12張深度有效率下降、雷射完整度卻改善，可以同時發生嗎？各量什麼？
3. C過濾後誤差較小、缺洞較多，為什麼不能說過濾讓每個像素的深度都變準？
4. B最大塊310張且有Viewer，為什麼仍不能說整間房間已重建成功？
5. 新B尺度校準P95超過預先門檻，為什麼要保留失敗而不再對自建網格做ICP直到數字好看？

## 7. 後續建議

| 優先 | 下一步 | 效益／成本 |
|---|---|---|
| 1 | 人工審查本PR與局部／全局圖，保留現有正式預設 | 低成本；本輪不是所有參數自動升級成新預設 |
| 2 | 固定相機與深度候選，研究來源視角選擇或可靠度支持分布 | 針對同視角深度未改善及過濾缺洞，先有原因的小比較；另登記算力，不用雷射反覆挑門檻冒稱獨立測試 |
| 3 | 定位跨區域缺少什麼連接畫面，先看相機路徑再改選圖／匹配 | 中成本；本輪只加廣配對沒有解分塊，不建議盲目再加量 |
| 必要 | 用真實iPhone小區域照片／影片，固定配置端到端驗收，再擴整房 | 驗收解碼、上傳排隊、SfM、網格缺洞、GS視角與GLB下載；現有影片容器支援不等於手機畫質／編碼已驗收 |

第三站雷射、不同場景、學習式MVS／匹配器與更高解析度另行估算預算；本輪到此停止GPU，不自動開新探索。原始baseline與本輪失敗／成功產物均保留。
