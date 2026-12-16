# 工作登記入口與下一步

規則見 [Agent 接手規範](agent-handoff.md)，流程與接口見 [共同計畫](project-plan.md)。

## 活動工作怎麼找

請先查看 [所有開啟 PR](https://github.com/xin-kai08/module/pulls)，讀各 PR 描述的「工作登記」。這是活動工作的狀態來源；本頁只是文件索引與階段快照，不是即時鎖或自動排程器。

- 登記由各自 Agent 填寫／更新，發起組員提供任務目標。
- 同任務沿用同一 PR；開工前公開計畫、修改範圍、依賴與預算，完成後補結果及交付。
- 文件記錄與 GitHub 的 merged／closed 狀態分開；已合併的 PR 留作歷史證據。
- 不固定三個人的工作分配；變更接口或共享算力時先確認目前登記。
- Agent 只能提出／更新 PR；main 合併由組員本人操作。

## 已有交付索引

| PR | 交付／範圍 | 文件 |
|---|---|---|
| [#2](https://github.com/xin-kai08/module/pull/2) | RGB1805 模型、照片校驗與後續輸入說明 | [handoff](../handoff/rgb1805/README.md) |
| [#3](https://github.com/xin-kai08/module/pull/3) | 官方深度／位姿的 TSDF 與 MVS 驗證線；其提交已包含於 #5 | [審查](reviews/pr-3-d5653b9.md) |
| [#4](https://github.com/xin-kai08/module/pull/4) | RGB 上傳、重建、GS、GLB、Viewer 原型 | [審查](reviews/pr-4-eeef559.md) |
| [#5](https://github.com/xin-kai08/module/pull/5) | 整合 #3、修六項問題、固定流程與協作規範；合併狀態看 PR 頁面 | [整合交付](integration-stage.md)、[本次文件交付](collaboration-stage.md) |

## 歷史登記快照：DOC-001

以下保留當時提交的登記；PR #5 已合併至 main 71594bb，後續 DOC-002 也已合併；目前活動登記見 PIPE-001／PR #8。

- 工作ID：DOC-001。
- 發起組員／Agent：xin-kai08／Codex。
- 目標：整理確定流程、目前進度、下一階段、Agent 接手與工作登記規範，更新既有 PR #5。
- 分支／程式基準：codex/integrate-tsdf-rgb／a3b8c93；文件更新前 main 為 cd0e0ba。
- 範圍：AGENTS.md、README、導覽與交接文件；不更動重建程式、模型、baseline 或評估標準。
- 驗收：文件與程式接口一致、相對連結存在、清楚標記已測／未測、可讓另一位 Agent 按規範接手。
- 算力／執行：只做文件檢查，不啟動 GPU／新實驗。
- 狀態／結果：文件與接口核對已完成，7份文件的52個相對連結及差異格式檢查通過；待組員審查。
- 階段交付：見 collaboration-stage.md；即時狀態與最後更新以 PR #5 的工作登記為準。
- 合併：依最新使用者指示由本人操作，Agent 不執行。

## 歷史登記快照：DOC-002

- 發起組員／Agent：xin-kai08／Codex。
- 目標：將分段執行與產物接手提升為 P0，更新工作順序與完成條件；只做文件，交由使用者合併。
- 分支／基準：codex/plan-staged-pipeline／main 71594bb。
- 範圍：project-plan.md、agent-handoff.md、本頁與 [本階段交付](staged-plan-stage.md)；不修改程式、模型、baseline、套件或評估標準。
- 預算／執行：CPU 文件核對，GPU=0、新實驗=0；不開始 P0 實作。
- 驗收：P0 範圍與驗收清楚、P1／P2 依賴一致、P4 本地／跨組部分分開、沒有把計畫寫成已實作。
- 狀態／實際結果：文件更新及差異格式檢查完成，4份文件21個相對連結通過；待人工審查。即時狀態見本分支 PR 的工作登記。
- PR #6 已由使用者合併至 main 3c12c57；Agent 只建立／更新 PR。

## 本組員接下來準備做什麼

PIPE-001 已完成本輪 P0／P1／P2／P4 工作，**等待組員驗收 PR #8**；main 是否更新以 PR 合併狀態為準。成果與限制見 [本階段交付](staged-reconstruction-stage.md)，接手操作見 [分段使用說明](staged-reconstruction.md)。

P0 接口與交接通過；兩場景正式流程跑完，GS可展示，SfM分塊與網格破洞仍待改善。下一個實作任務尚未認領，優先候選是定位／幾何覆蓋改善，再做P3真實iPhone小案例。跨組系統與公尺標定依需求另定，不固定人員職責。

## 活動登記快照：PIPE-001

- 發起組員／Agent：xin-kai08／Codex。
- 目標：連續完成 P0、P1、P2 與 P4 本地驗收，交付可接手的階段接口及展示成果。
- 狀態：待驗收；即時更新見 PR #8。
- 分支／基準：codex/staged-reconstruction／實驗main 3c12c57；PR #7僅計畫已合併，實作交付改由PR #8，最新main dd687b5沒有演算法變動。
- 範圍：pipeline、workspace/import、匯出、必要回歸、固定資料實驗及文件；不修改原SfM baseline／官方資料線演算法。
- 資料：P1 47333462 原始RGB與PR #2模型；P2 以官方清單第一個不同visit且在預算內可用的RGB場景選定並凍結。
- 接口：保留世界→相機與SfM相對單位，檢查來源hash／照片／相機／深度／切分及階段產物；支援範圍先限單相機SIMPLE_RADIAL。
- 預算：3 GPU小時，新下載5 GiB；小型回歸30分鐘、主要MVS各45分鐘；到界線停止並留紀錄。
- 交付／驗收：[階段報告](staged-reconstruction-stage.md)，P0六情境、兩場景結果與限制、GLB／Viewer本地驗收。
- 實際結果：P0接手／17項回歸通過，P1／P2正式流程與P4格式／操作通過；整房定位與網格完整度僅部分通過。
- 下一步：組員驗收／人工merge後，再認領品質改善或真實iPhone案例；尚未啟動下一任務。
- 合併由使用者本人操作，Agent不merge。
