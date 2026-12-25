# MVS-002獨立環境與資料接手

正式後端維持PyCOLMAP 3.11.1／Torch2.1.2+cu118；COLMAP CUDA只裝入`.venv-mvs`，不修改正式環境。本輪V10032GB／driver535.309.01，隔離工具PyCOLMAP CUDA4.2.1／CUDA runtime12.2.140／cuRAND10.3.3.141，版本與URL／hash見實際下載帳本。

官方[PyCOLMAP安裝說明](https://colmap.github.io/pycolmap/index.html)提供CUDA12輪檔；本輪固定[4.2.1](https://pypi.org/project/pycolmap-cuda12/4.2.1/)，沒有只因`has_cuda=True`就宣稱V100可執行，已另做6視角合成平面試跑。先核對預算再安裝，不直接下載整套CUDA toolkit或新的資料集。

```bash
# 新主機的標準隔離安裝；此命令會下載，不是本輪已執行指令。
python3.10 -m venv .venv-mvs
.venv-mvs/bin/python -m pip install -r requirements-mvs-comparison.txt
```

本機實際採記帳下載輪檔、`--no-index --no-deps`離線安裝，最初透過`.pth`重用既有CPU套件，CUDA執行完成後再縮小為只連結NumPy1.26.4及其庫／metadata，避免帶入正式環境的其他套件；最後補上小型cuda-toolkit12.2.2中繼套件後，`pip check`通過。沒有下載或安裝完整編譯工具鏈。首次import缺libSM.so.6，補上後缺libICE.so.6；兩個Ubuntu noble套件只解壓到`.venv-mvs/runtime`，不安裝系統套件。URL與內容hash列下載帳本。

執行CUDA工具時，由`scripts/mvs_budget.py`設定以下本地共享庫路徑與PYTHONPATH，不依賴修改shell啟動檔：

```text
.venv-mvs/runtime/usr/lib/x86_64-linux-gnu
.venv-mvs/lib/python3.10/site-packages/nvidia/cuda_runtime/lib
.venv-mvs/lib/python3.10/site-packages/nvidia/curand/lib
```

適配工具讀入相同R0的320×240 RGB與camera-Z相機。暫存PINHOLE模型只有262個訓練相機，不含保留視角，不含3D點；深度上下界與5個來源顯式指定，因此不需要重建SfM或三角化。上游完整SfM仍由正式workspace保存，不拿暫存空點模型取代。

COLMAP MVS的[光線計算](https://github.com/colmap/colmap/blob/4.2.1/src/colmap/mvs/patch_match_cuda.cu)使用整數col／row，正式TSDF使用x+0.5／y+0.5。因此只對暫存相機主點減0.5，令光線完全一致；正式cameras.json、NPZ的f／T／RGB保持原樣。此為像素座標慣例轉換，不是改相機物理位置或重配準。

正式深度由`mvs_colmap_finish.py`檢查全部262份幾何深度、尺寸與範圍，把負值／非有限值／超搜尋範圍設0，保持float32相對Z深度，不量化成毫米。保存每份原始深度hash與工具設定，再由`validate_depth`驗證，記錄`backend=colmap_patchmatch`後接回原TSDF。成熟工具內部過濾與自製方法不同，是整套MVS對照，不用相同成本門檻數字冒稱同一種可靠度。

`effective_patch_radius`對COLMAP已完成深度回傳None；該欄位只屬自製PyTorch方法。正式匯入下游保留工具來源與完整選項，拒絕用`--mvs-patch-radius`給外部深度改標籤。舊工作仍視為原自製方法，舊半徑4／8繼承規則不變。需要重算自製MVS時，另建立新工作與對應設定，不以COLMAP的window_radius5冒充自製半徑。
