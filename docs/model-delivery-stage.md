# 實際模型與簡報素材發布交付（MODEL-001／PR #13）

## 1. 工作摘要

使用者要求模型也上傳GitHub，讓組員不用進實驗室主機即可做簡報、觀看及匯入。基準main `7b28cc8`（PR #12使用者已合併），新分支`codex/model-delivery`，沿用現有乾淨worktree。本輪只發布既有MVS-002 FINAL，不跑新實驗或改正式預設。

**GLB、網格、Gaussian、互動Viewer、影片／預覽及相機／指標的實際內容已推送本PR。** 大檔以普通Git無損gzip分卷保存，沒有依賴付費或超額LFS。已從GitHub全新clone、還原並核對12個原始成果檔案，全部與來源相同。待使用者合併，不由Agent merge或推main。

## 2. 修改紀錄與交付入口

[模型包／下載說明](../artifacts/mvs-002-final/README.md)位於`artifacts/mvs-002-final`：

| 內容 | 保存方式／用途 |
|---|---|
| `scene.glb`（6.73MiB） | 一般Git直接取得，內嵌貼圖網格，供一般3D工具匯入 |
| `mesh.ply`（3.63MiB） | 一般Git，原TSDF三角網格 |
| `scene.ply`（還原164.45MiB） | 真正Gaussian內容以gzip分卷保存，供支援3DGS的工具 |
| `viewer.html`（還原96.68MiB） | 自含互動展示，同樣無損分卷；還原後本機開啟 |
| `tour.mp4`／`preview.jpg` | 一般Git，簡報影片／預覽圖 |
| 相機／深度摘要／幾何／訓練指標／原驗收紀錄 | 一般Git JSON，模型使用與品質解釋 |
| `manifest.json`／`SHA256SUMS`／`restore.py`／`verify.py` | 來源、逐檔hash及標準庫還原／核對，不需GPU或重建 |

原始12份資料總計約272.93MiB；兩份大檔無損壓縮共210.64MiB，切成8卷、每卷最多32MiB。加上直接保存的小型模型／素材，模型payload約222.44MiB（不含Git歷史及少量說明）。還原保留原始位元組，不做減面、量化或降低解析度。

根README與階段總結新增模型包入口，改正先前「所有大型模型都只在主機」的說明；`.gitignore`僅忽略本包還原後的大型原檔與暫存，避免重複加入，不忽略已提交的分卷。`restore.py`核對各卷／合併資料／原始大小與SHA後才原子發布，已有不同內容的檔案會拒絕覆寫。

## 3. 執行／實驗紀錄

這次不是模型改善實驗：GPU=0、新重建run=0，所有來源檔案取自既有`outputs/mvs-comparison/FINAL`。先逐檔複製／hash核對，再無損打包、推送普通Git。精確檔名、大小、來源commit與hash見[manifest](../artifacts/mvs-002-final/manifest.json)。

實際驗證路徑：

1. 本機`restore.py`由已保存分卷完整還原兩份大檔，`verify.py`核對12個原成果，全部通過。
2. 分支推至GitHub後，於全新暫存目錄執行HTTPS shallow clone（不是本地clone或共用工作樹）。
3. 只使用下載到的新目錄與標準Python還原，再將每個檔案hash對照原始來源manifest，12個全部一致；暫存clone驗完移除。
4. 檢查下載說明、連結與git diff --check，不為發布重跑先前40項模型程式回歸／GPU／Viewer。

[遠端下載驗證](results/model-delivery/remote-verification.json)、[實際clone／還原log](results/model-delivery/remote-download.log)、[本機還原log](results/model-delivery/local-restore.log)均保存。原模型的GLB／Viewer驗收仍見PR #12，因本包內容逐位元組相同，未重新計算品質數字。

## 4. 自主決策與失敗紀錄

原先依大小選Git LFS，官方工具只下載到專案快取、校驗checksum，沒有系統安裝。但GitHub LFS batch明確回覆`This repository exceeded its LFS budget`，0/2物件、0B上傳；未調整帳戶費用／額度，未把pointer當完成交付。

改採普通Git中的無損gzip分卷，每個檔案低於GitHub大檔限制，附自動還原；本輪未推送的LFS提交已撤回並改寫，沒有將那份pointer提交推到分支。亦撤回本輪新增的LFS filter／hook，不影響後續正常Git操作。專案本地工具快取仍保留，無需為下載本模型包安裝LFS。

本輪新增工具下載為Git LFS官方archive 5917265bytes＋checksum 2621bytes（另有小型release metadata），見[工具下載紀錄](results/model-delivery/tool-download.json)。實際模型下載／傳輸曾完整驗證，未逐封包量測總流量，不能把payload大小冒稱精確網路用量。普通Git已可完成交付，因此沒有另開付費、修改保護規則或發布Release。

## 5. 驗證、使用與限制

12個來源檔案、8個分卷、完整壓縮資料與兩份還原大檔均以大小／SHA核對；全新GitHub下載驗證成功。大模型不是空檔、截圖或只指向尚未上傳的外部物件。

```bash
# 本PR尚未合併時
git clone --branch codex/model-delivery https://github.com/xin-kai08/module.git
cd module
python artifacts/mvs-002-final/restore.py
# 再次檢查，不需重新還原
python artifacts/mvs-002-final/verify.py
```

合併後正常clone main即可。需要Python3.9以上標準庫，無額外套件／GPU；請預留約1GiB磁碟空間供clone、暫存與還原。GLB／影片／預覽不需還原；Viewer與Gaussian在`restore.py`通過後使用。

限制完全沿用原模型：SfM相對尺度、白牆缺洞、非水密，GS清楚不是完整幾何。這是展示／匯入包，**不包含**原始照片、完整SfM、MVS深度、訓練權重／venv與resume依賴；它們仍在實驗室資產區保存。完整接續要另取得對應工作區，不能只把此包當所有階段已完成。

本次只發布最新MVS-002 FINAL；其他歷史run的圖表與數據仍在docs，並未將全部歷史大型模型都複製進Git。真實iPhone、手機效能、其他組實際匯入與整房品質沒有因此新增驗收。

## 6. 知識交付

先看包內README的「拿哪個檔案」→manifest的來源與`bundles`→`restore.py`的分卷／解壓／原子發布→`verify.py`的原成果核對。無損壓縮和模型簡化不同，前者還原後必須與來源完全一致。

理解檢查：
1. 為何只上傳LFS pointer、但LFS物件沒成功上傳，不算模型交付？
2. 還原後SHA相同，能否證明模型內容未改？是否同時證明房間完整？
3. 為什麼這個展示模型包仍不足以直接resume MVS／GS訓練？
4. GLB、網格PLY與Gaussian PLY分別應給什麼工具使用？

## 7. 後續建議

使用者審查合併PR #13，組員即可按README取得同一份模型與簡報素材；有需要時實際在組員的電腦／簡報環境開啟確認。維持本階段研究結束，不自動啟動重建改善。日後若大量更新模型，再另決定資產分發方式，避免重複增加Git歷史；目前不需要新增付費額度。
