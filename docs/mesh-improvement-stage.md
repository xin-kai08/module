# 固定SfM網格改善交付（MESH-001／PR #11）

## 1. 工作摘要

基準main `0438d5c`（使用者合併PR #10），分支`codex/mesh-improvement`。完成5個舊worktree清理、共用資料／環境保存、新工作樹與開工登記、M0分層診斷、兩項受控MVS比較、正式分段接手及GLB／Viewer驗收。**兩項改善均未達事前門檻，因此保留R0原設定作正式分段驗收，沒有為了洞少而降低標準或宣布改善成功。**

正式成品在本工作樹`outputs/mesh/FINAL`，輸入來源為R0；`viewer.html`可切換網格／3DGS，`scene.glb`供匯入。同視角及固定牆面比較見[網格比較圖](assets/mesh/mesh-comparison.png)。真實iPhone、完整房間品質、多人／公開部署仍未驗收，沒有重算本輪SfM。同一初始視角可比較[網格](assets/mesh/final-mesh.png)與[3DGS](assets/mesh/final-gs.png)。

## 2. 修改紀錄

| 檔案／入口 | 具體修改與限制 |
|---|---|
| `recon/stereo.py:patchmatch` | 可選來源分數與patch_radius，原預設／幾何檢查排序保留；完整診斷需顯式開啟。來源為5張，成本門檻.45、幾何2個他視角／1.5%不變。 |
| `recon/pipeline.py` | 正式`--mvs-patch-radius`與新網站工作`RGB_MVS_PATCH_RADIUS`，預設4；設定寫入config／MVS參數。舊工作預設4；匯入已完成MVS則繼承實際參數，拒絕改標籤；resume改值在修改原狀態前拒絕。 |
| `scripts/mesh_sources.py` | 同固定來源數量，使用共同SfM點比例加權排序，權重2；只改估深度來源，不改幾何驗證鄰居。 |
| `scripts/mesh_diagnose.py`、`mesh_variance.py`、`mesh_wall_reference.py` | CPU分層遮罩、參考對比門檻、搜尋範圍與稀疏投影參考診斷；不將有效率或稀疏投影當深度真值。 |
| `scripts/run_mesh_case.py`、`run_mesh_suite.py` | R0／R1／R2固定案例、預算監督器與FINAL正式接手；不覆寫舊run，單GPU序列及終止餘裕。 |
| `scripts/mesh_analyze_results.py`、`mesh_compare.py` | 同一照片／相機／雷射protocol、固定ROI及事前門檻，保存完整指標、圖與選擇規則。 |
| `tests/test_mesh*.py` | 排序輸入／自身排除、選項拒絕、舊工作預設、續跑不可改值、匯入深度不能改標籤等必要回歸。 |
| `.gitignore`與文件 | 忽略環境連結、更新登記與串接說明，保存遷移／實驗證據；沒有提交大型模型與資料。 |

正式`workspace.json` schema1與`mvs.npz`格式、世界→相機、相機Z深度／0無效、SfM相對尺度保留。原`diagnostics=True`仍輸出候選schema1；顯式`diagnostics_full=True`輸出schema2，增加`unfiltered_depth`（成本過濾前估計Z）、來源分數與半徑；`raw_depth`仍代表成本過濾後。正式消費端繼續讀mvs.npz，診斷檔不在API下載白名單。

## 3. 實驗紀錄

### 凍結條件與結果

P1 47333462、PR2原SfM、A300相同300照片／262 MVS訓練視角、320×240深度、每8張保留1張、原搜尋範圍與逐照片seed；同voxel／origin／shape、原共同12視角、雷射矩陣／ROI／查詢點及2／5／10cm門檻。新結果前由RGB固定牆ROI與紋理對照。P1是開發資料，P2本輪未調參。精確資料與hash見[登記](results/mesh/registration.json)、[案例設定](results/mesh/execution-plan.json)。

| 版本 | 表面→雷射均值cm ↓ | 雷射→網格均值cm ↓ | 近似F@5cm ↑ | 雷射5cm召回 ↑ | 判定 |
|---|---:|---:|---:|---:|---|
| R0 原設定重現 | 4.73 | 43.05 | 0.323 | 21.46% | 對照 |
| R1 共同特徵來源 | 4.66 | 42.29 | 0.329 | 21.99% | 未達門檻 |
| R2 較大比對區塊 | 4.80 | 42.24 | 0.336 | 22.83% | 未達門檻 |

事前門檻是F@5cm增加≥.02、召回增加≥.03，且表面NN均值≤baseline×1.10；必要條件同時成立才列開發候選，不等於整房合格或顯著性證明。表面NN與反向三角面距離的取樣定義不同，F標為近似；兩站部分參考、可見性與約6cm相機校準中位殘差等限制沿用，不為各網格重新配準。

| 版本 | 共同12視角深度有效率 | 牆ROI成本通過 | 牆ROI幾何保留 | 牆ROI可見網格 |
|---|---:|---:|---:|---:|
| R0 | 44.14% | 17.46% | 0.103% | 2.94% |
| R1 | 45.42% | 17.46% | 0.103% | 2.59% |
| R2 | 45.81% | 17.79% | 0.017% | 2.42% |

可見網格比例只是固定相機投影，不保證那些表面正確，也不能單獨歸因TSDF。局部與全局結果一起報，不只挑一個有利比例。

### 已驗證的診斷與未證實原因

- 原牆ROI成本通過17.46%，幾何保留0.103%；紋理控制區為93.49%／63.56%。此牆在TSDF前就大量流失，單純細化體素不能補回原本沒有的可靠深度。[分層圖](assets/mesh/diagnosis.png)
- CPU參考端變異數門檻直接拒絕的牆像素僅約0.052%，不能把「白牆全被參考端低變異門檻砍掉」當成已確認原因；其他視角匹配／遮擋／估計歧義仍可能影響。
- 固定牆面有695個稀疏投影雷射支持，Z的5／50／95百分位約4.75／4.94／5.15 SfM單位，未超出far8.52；原估計卻分散到near／far附近。不支持只因far太小造成整片缺洞的說法。這是有配準／遮擋限制的投影診斷，不是稠密真值。
- R1中245列來源順序改變、159列真正換了來源集合；固定參考照片仍是同5張，成本與原候選深度逐項相同，控制區保留率因其他視角支持變動而增加，牆ROI未修復。共同特徵重疊平均增加不代表每個要補的位置都有更好深度。
- R2只改區塊半徑4→8，範圍9×9→17×17像素、取樣25→81；不改照片、解析度、過濾或融合。實際成效見表與固定牆圖，不將加大區塊視為必然補洞。
- 牆面695個稀疏投影參考像素中，R0成本過濾後僅121個有候選，近似Z均值偏差約82cm；R2為124個／約93cm。幾何過濾後兩者在這695個位置都沒有可評估有效深度，n=0表示無法評估，不是誤差為0。這些有限投影有配準／遮擋限制，但不支持放寬過濾就能得到可靠牆面的說法。

### 正式接手、環境與成本

依凍結規則選R0後，FINAL以正式`--import-workspace ... --from-stage train`接入10000步GS與完整匯出。MVS／網格hash與來源完全相同，繼承實際半徑；訓練262張、保留38張，Gaussian最終681002個，本切分PSNR 27.04dB。這是接口與外觀紀錄，不用PSNR代替幾何驗收。

V10032GB；重用Python3.10.20／Torch2.1.2+cu118／PyCOLMAP3.11.1／gsplat1.5.3／NumPy1.26，CPU評估NumPy2.2.6／Open3D0.19／trimesh5.2.5。CUDA子程序保守牆鐘總計 **1954.28秒（0.543小時）／3小時**，含CPU／IO；資料／依賴新下載 **0bytes／1GiB**，全數沿用既有資料與環境。監督器帳本與實際指令見[budget.json](results/mesh/budget.json)。

33項CPU回歸通過；新增測試fixture初次漏建目錄造成1個錯誤，修正後全過，兩份log保留，沒有修改模型來讓測試通過。R1或R2未達門檻的結果保留，未反覆搜尋權重或改評估門檻。

## 4. 自主決策紀錄

1. 先保留資料／環境再移除5個已完成的乾淨checkout；現存僅main與新worktree。資產原地rename，inode／size一致；舊路徑連結維持venv與歷史成果，沒有刪掉baseline。詳見[遷移紀錄](results/mesh/worktree-migration.json)。
2. 先M0與R0等值，再測兩項明確因素。參考對比門檻與far範圍診斷未支持簡單成因，保留反證，不宣稱已找到所有缺洞原因。
3. R1對固定牆未換來源、指標增幅小，未直接採用為預設，也沒有看到結果後不斷加大權重。R2保留原相機、門檻與volume隔離區塊影響。
4. 兩項改善均未達事前門檻，因此保留R0原設定作正式分段驗收，沒有為了洞少而降低標準或宣布改善成功。 不用完所有GPU額度，也不自動加入新的大模型／成熟MVS架構替換或假想平面補洞。

## 5. 驗證、重現與限制

- 33項CPU回歸、R0完整MVS等值／雷射數字一致；各案例的names/T/f/RGB相同、成本遮罩與schema2候選逐項對應。
- R0／R1／R2／FINAL的GLB由trimesh獨立讀取，內嵌貼圖成功、頂點對原網格最大距離0；拓樸非水密，缺洞／碎片照實保留。
- FINAL正式匯入、MVS／mesh hash與上游依賴驗證通過；Viewer的WebGL、網格／GS切換、鏡頭移動／縮放／重設及碰撞函式通過。碰撞程式正確也不能補上缺失的牆。
- 新CLI設定會持久化；resume不可改半徑，匯入已算MVS不可重新貼參數標籤。舊工作與預設半徑4保留；網站新工作可用環境設定，本輪沒有重新跑HTTP上傳排隊的端到端重建，真實手機網站驗收仍待P3，也沒有自動宣布新設定適用所有場景。
- 單一開發場景、部分雷射／非完整共同可見區域、校準不確定性，沒有跨seed重複／信賴區間，不做毫米級真實精度或顯著性主張。GLB仍為SfM相對單位，沒有把評估矩陣偷偷寫回去。

重現順序（既有資料與venv已備妥；既有run與帳本拒絕覆寫）：

```bash
export PYTHONPATH=.
.venv-eval/bin/python scripts/mesh_diagnose.py
.venv-recon/bin/python scripts/mesh_variance.py
.venv-recon/bin/python scripts/run_mesh_suite.py
.venv-eval/bin/python scripts/mesh_analyze_results.py --wait
.venv-eval/bin/python scripts/mesh_compare.py
.venv-recon/bin/python scripts/run_mesh_suite.py --append FINAL
.venv-eval/bin/python scripts/mesh_wall_reference.py R0 R1 R2
.venv-recon/bin/python -m unittest discover -s tests -q
.venv-eval/bin/python scripts/check_artifact_geometry.py outputs/mesh/FINAL --report outputs/mesh/FINAL/artifact-check.json
# 已備妥的本地Chromium／共享庫，無需重新下載。
PLAYWRIGHT_BROWSERS_PATH=data/browser-runtime LD_LIBRARY_PATH=data/browser-libs/runtime/usr/lib/x86_64-linux-gnu FONTCONFIG_FILE=data/browser-libs/fonts.conf .venv-eval/bin/python scripts/check_viewer.py outputs/mesh/FINAL
```

凍結登記、參考輸入連結、環境與共享資產路徑需先按本機記錄準備；CPU分析使用相同protocol／查詢點，不能重做配準。CLI／網站區塊選項見[API說明](reconstruction-api.md)。未執行或被停止的案例不得標成功。

## 6. 知識交付

優先讀`mesh_diagnose.py`的ROI流失 → `stereo.py`的source_rank／rank與兩層診斷 → `mesh_sources.py`的共同觀察比例 → `pipeline.py:effective_patch_radius`的設定繼承 → `run_mesh_case.py`與正式FINAL接手。搭配固定牆圖與gate-check，不只看好看的GS。

理解檢查：
1. 牆在成本過濾前後已流失，為何只細化TSDF體素不夠？
2. 來源順序改了，但仍同5張，是否等於取得新的觀察資訊？
3. 當前照片的候選深度不變，其他視角深度改變，幾何保留結果會變嗎？
4. 匯入patch_radius=8已算好的深度，為何不能把設定改標成4？
5. 稀疏參考位置的有效深度樣本數為0，能說誤差是0嗎？為何仍需真實iPhone網站驗收？

## 7. 後續建議

先人工審查本PR與固定牆圖，再決定採用設定；有界比較結果不等於完整房間已可用。若大面積缺洞仍在，優先另登記成熟MVS同SfM對照，判斷是否應替換目前估深度器；若引入牆面平面等先驗，須標為推估補全而非實測幾何。真實iPhone解碼／抽幀小檢查可提早，配置固定後仍必要網站小區域到整房驗收。下一輪預算另定，Agent不merge、不推main。


### 知識交付後確認的下一輪方向

使用者已確認執行[成熟MVS同SfM比較MVS-002](mvs-comparison-plan.md)，新授權最多3 GPU小時／新下載1 GiB。此為待執行計畫，不是本輪改善成績：PR #11合併確認後建立新分支／worktree與草稿PR，保存既有資產後移除舊worktree，再開始環境／適配及比較。以原R0為基準、原數字門檻不變；工具不相容或超出上限就交付阻擋，不自動改用大型模型。詳細接口、驗收、清理與停止條件以新計畫和工作登記為準。
