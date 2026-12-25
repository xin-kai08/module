# 成熟MVS同SfM對照交付（MVS-002／PR #12）

## 1. 工作摘要

PR #11已由使用者合併，基準main `67c5870`；本輪分支`codex/mvs-comparison`，工作樹`/root/.codex/worktrees/mvs-comparison/module`。已完成新工作樹建立、舊工作樹資產保存／移除、V100 CUDA環境實測、合成尺度驗證、固定262視角成熟MVS、原TSDF融合、正式CLI網格接手及凍結雷射／局部比較。

**COLMAP版本通過三項整體開發候選門檻，但固定白牆仍無可靠深度，完整房間品質未通過；正式網站預設保留原方法。** 新深度的10000步3DGS／完整展示及正式接手已完成；成品在`outputs/mvs-comparison/FINAL`。保守CUDA子程序耗時837.78秒（0.233h／3h），新下載130432557bytes（124.39MiB／1GiB），輸出約2.2GiB／目標15GiB；沒有啟動網站服務或留下GPU工作。

## 2. 修改紀錄

| 檔案 | 修改／原因／限制 |
|---|---|
| `scripts/mvs_colmap_adapter.py`、`mvs_prepare.py` | 同R0 RGB／相機轉暫存PINHOLE，顯式同top5來源，不做SfM或三角化；處理COLMAP整數像素與正式半像素中心慣例，正式相機不改。 |
| `scripts/mvs_colmap_run.py` | 獨立CUDA工具入口，完整記錄實際選項與版本，不把`has_cuda`當實際GPU通過。 |
| `scripts/mvs_colmap_finish.py` | 全部262份幾何深度驗證後轉正式NPZ／workspace，保留上游與原深度hash，接原TSDF固定volume及GLB。 |
| `scripts/mvs_budget.py` | 單GPU序列帳本，試跑／失敗／正式／GS均計子程序牆鐘，總3h、每case45min及15秒終止餘裕，拒絕重名／覆寫。 |
| `scripts/mvs_compare.py` | 固定原雷射變換／ROI／查詢點與門檻，比較同視角深度、網格及局部稀疏參考，不重新配準。 |
| `recon/pipeline.py` | 已完成COLMAP深度的自製`patch_radius`為None；正式下游匯入保留backend來源，拒絕自製半徑改標籤。舊工作與新RGB工作仍使用原自製預設。 |
| `tests/test_mvs_adapter.py` | dense列序／截斷／非法深度、相機投影及外部backend拒絕／標籤回歸；累計40項CPU通過。 |
| `requirements-mvs-comparison.txt`、環境文件 | 獨立PyCOLMAP CUDA4.2.1，固定CUDA12.2 runtime／cuRAND；不改正式套件。`.gitignore`忽略data資產連結。 |

正式NPZ的names/T/f/RGB與R0逐項相同，仍是浮點相機Z、SfM相對單位、0無效；workspace schema1與NPZ欄位保留。本PR新增COLMAP來源metadata及`mvs_patch_radius=null`語意，**新外部工作區需本PR reader接手**；不宣稱舊PR #11 reader已支援該backend。舊自製工作仍可讀，不能把COLMAP的window_radius5視為自製半徑4／8。

## 3. 實驗紀錄

### 假設與固定條件

前輪兩項小改未補回白牆，因此比較成熟MVS整體實作，判斷目前估深度器是否為可改善瓶頸。P1 `47333462`／PR2同一SfM、A300相同300照片、262訓練／38保留、320×240、同RGB／相機／near／far及原TSDF voxel／origin／shape。5個來源與R0 PyTorch排序逐項完全相同，排除自身及保留視角；成熟工具內部估計／幾何過濾不同，並非只換一個算子。

V10032GB、driver535.309.01；正式環境Torch2.1.2+cu118／PyCOLMAP3.11.1，獨立工具PyCOLMAP CUDA4.2.1／runtime12.2.140／cuRAND10.3.3.141／NumPy1.26.4。選項：window_radius5／step1、3 iterations、10 samples、geom_consistency=true、filter=true、min_ncc.1、min_consistent2、min_angle3度、geom_cost1，其他選項完整保存。3迭代／10樣本依合成試跑成本在房間品質結果前決定，沒有看房間結果再搜尋參數；沒有跨seed重複。

6視角80×64合成平面Z=2，內部區域有效比例97%以上，中位Z絕對誤差<0.0005相對單位。成熟工具實際讀262相機，最大矩陣差2.36e-7；暫存主點減0.5後光線與正式中心完全一致。空點暫存模型不取代正式上游SfM；來源模型／稀疏點保留。詳見[環境與慣例](mvs-comparison-environment.md)。

### 整體結果

| 指標 | R0 | COLMAP | 意義 |
|---|---:|---:|---|
| 表面→雷射NN均值cm ↓ | 4.73 | 4.90 | 略退步，仍在原1.10倍容許界內 |
| 雷射→網格均值cm ↓ | 43.05 | 41.19 | 整體覆蓋改善，仍有大缺口 |
| 近似F@5cm ↑ | 0.323 | 0.365 | 增加約.0417，通過≥.02 |
| 雷射5cm召回 ↑ | 21.46% | 25.66% | 增加約4.20百分點，通過≥3百分點 |
| 表面5cm取樣精確率 ↑ | 65.26% | 62.99% | 略退步，不能宣稱各項精度全面提升 |
| 全部262視角有效深度 | 41.48% | 48.26% | 有效比例不是正確率 |
| 共同12視角有效深度 | 44.14% | 54.66% | 9個增加、3個下降；完整每張數字保留 |

三項事前門檻皆通過，未下修門檻或另做配準。近似F混用表面取樣NN精確率／反向三角面召回，仍標為近似；不做顯著性或全房通過主張。

### 固定局部與缺洞

| 區域／指標 | R0 | COLMAP |
|---|---:|---:|
| 白牆有效深度 | 0.103% | 0% |
| 白牆投影可見網格 | 2.94% | 3.28% |
| 鍵盤有效深度 | 63.56% | 98.70% |
| 鍵盤投影可見網格 | 73.66% | 96.51% |

白牆695個稀疏雷射投影參考位置，兩者均無有效深度，誤差為null，不是0。鍵盤支持數245→386，均值Z偏差約20.58→21.50cm，但支持樣本集合不同且有配準／遮擋限制，不能用該均值直接宣稱精度變好或變差。可見網格比例也不是正確率，白牆微小投影增加不能當補回整片牆。

同一參考視角見[RGB／深度／網格比較圖](assets/mvs-comparison/comparison.png)，成品同一初始視角見[網格](assets/mvs-comparison/final-mesh.png)與[3DGS](assets/mvs-comparison/final-gs.png)。兩套MVS仍在弱紋理牆面失敗，支持「只換這一套成熟方法仍不足以修好白牆」；尚未證實所有牆面缺洞的單一成因。

## 4. 自主決策紀錄

1. 確認PR #11合併後才從最新main建工作樹，先原地移出舊資產並核對inode／device／size，再移除乾淨checkout。現在只有main與新worktree；舊路徑是資產相容連結，不是另一個工作樹。沒有刪baseline或舊失敗結果。
2. 選不需新訓練模型的COLMAP CUDA作第一個成熟對照；初次缺libSM／ICE以專案本地庫補齊，pip metadata缺項也修正，失敗觀察／修正紀錄保留，不改系統／正式環境。
3. 使用相同top5來源隔離輸入選圖差異，但保留工具本身的成熟估計／過濾，因此結果只能歸於本輪整體配置；不宣稱特定算子造成改善。
4. 整體門檻通過且預算足夠，才接新深度的GS／匯出；白牆未改善仍明列，正式預設不自動替換。未為了用完GPU額度追加參數搜尋、增加解析度或訓練大模型。

## 5. 驗證、重現與限制

40項CPU回歸通過；合成CUDA、實際262相機／RGB、正式`validate_depth`、CLI外部工作區匯入均通過。匯入前後MVS／mesh／相機與三份SfM bin hash相同；兩份GLB由trimesh獨立讀取貼圖與頂點，最大座標差0。原網格有32個連通分量、30662條邊界邊、非水密，沒有用檔案可讀冒稱缺洞已修好。

FINAL實際重新訓練10000步，262訓練／38保留，最終695314個Gaussian，保留視角平均PSNR 27.70dB（R0前輪27.04dB）；固定相機／切分及train seed42，但初始化點因深度改變，沒有跨seed統計，不用PSNR判定幾何完整。FINAL第三份GLB獨立檢查、全部stage來源／相機／MVS／mesh hash、manifest完整及Viewer WebGL／切換／平移／縮放／重設／下一視角／碰撞函式皆通過，瀏覽器正常關閉。CPU準備重放與原合成輸入逐檔相同。詳細[比較](results/mvs-comparison/comparison.json)、[資源帳本](results/mvs-comparison/budget.json)、[下載](results/mvs-comparison/download-budget.json)、[Viewer log](results/mvs-comparison/viewer-check.log)。未重跑HTTP上傳影片端到端、真實iPhone、P2或完整房間／多人公開部署；不把流程接續驗證當這些項目已完成。部分兩站雷射、共同可見性、尺度校準約6cm中位殘差等限制沿用，不承諾5cm門檻就是5cm真實精度。模型仍是相對SfM單位，沒有把評估矩陣寫回模型。

重現先備妥R0／凍結雷射資產與三個隔離環境。以下需全新輸出／帳本，現有結果拒絕覆寫；準備工具是原先手動準備步驟的等價入口：

```bash
export PYTHONPATH=.
.venv-recon/bin/python scripts/mvs_prepare.py --case smoke
.venv-recon/bin/python scripts/mvs_budget.py E1-smoke .venv-mvs/bin/python scripts/mvs_colmap_run.py outputs/mvs-comparison/SMOKE --options outputs/mvs-comparison/smoke-options.json
.venv-recon/bin/python scripts/mvs_prepare.py --case full
.venv-recon/bin/python scripts/mvs_budget.py E2-full .venv-mvs/bin/python scripts/mvs_colmap_run.py outputs/mvs-comparison/COLMAP --options outputs/mvs-comparison/options.json
.venv-recon/bin/python scripts/mvs_budget.py E2-fuse-export .venv-recon/bin/python scripts/mvs_colmap_finish.py
.venv-eval/bin/python scripts/mvs_compare.py
.venv-recon/bin/python scripts/mvs_budget.py E3-formal-mesh-import .venv-recon/bin/python reconstruct.py --output outputs/mvs-comparison/IMPORTED --import-workspace outputs/mvs-comparison/RESULT --stages export --export-kind mesh
# 只有門檻通過且預算足夠，才執行下一行。
.venv-recon/bin/python scripts/mvs_budget.py E4-train-export .venv-recon/bin/python reconstruct.py --output outputs/mvs-comparison/FINAL --import-workspace outputs/mvs-comparison/RESULT --from-stage train
.venv-recon/bin/python -m unittest discover -s tests -q
```

實際指令／時間以預算帳本為準；新主機還需核對版本與凍結參考，不能自動重新配準。所有stage有完成且hash檢查通過後才記錄，不建立假的完成標記。

## 6. 知識交付

優先讀`mvs_colmap_adapter.py:write_model/prepare`的像素中心與來源清單 → `read_array/clean_depth`的列序／無效值 → `mvs_colmap_finish.py`的正式驗證／來源記錄 → `pipeline.py:effective_patch_radius`的外部backend → `mvs_compare.py`固定評估。懂得區分「同照片／相機」與「同一套估計器」，不要把來源、尺度與過濾差異藏起來。

理解檢查：
1. 為什麼暫存模型主點減0.5，不代表移動了原SfM相機？
2. 為什麼COLMAP輸出不能經官方毫米PNG流程直接接本輪TSDF？
3. 全局F／召回通過但白牆深度仍為0，可以說整房重建完成嗎？
4. 為什麼有新MVS深度後要重跑依賴它的GS，不能只替換Viewer裡的網格就宣稱完整驗證？
5. 外部MVS已完成後，為何不能用自製patch-radius參數改它的標籤？

## 7. 後續建議

先人工審查本輪整體改善與白牆失敗的取捨，候選不等於自動升正式預設。優先保留成熟深度可接手的接口與小型真實iPhone網站驗收，檢查拍攝重疊／紋理／影片解碼與定位，不再只在同一開發房間堆參數。若繼續針對白牆，另登記比較有明確約束的平面／多視角先驗或其他深度方法；推估補全必須和實際量測網格分開標示，不能為了看起來完整而隱藏錯面。新資源另定，Agent不合併／不推main。
