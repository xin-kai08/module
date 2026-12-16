# Mip-NeRF 360 room 與 ARKitScenes 47333462 的 RGB 實驗

開啟 outputs/compare_room/viewer.html 可離線操作。WASD 移動、拖曳轉頭、滾輪調整視野、R 重設。沒有網格避障。side_by_side.mp4 左邊是 ARKitScenes，右邊是 room。兩者各取六個保留相機，每個相機左右平移四秒。lateral.jpg 由左至右為實拍、原位渲染、右移 5% 與右移 10%。

## 資料與診斷

[官方資料](https://jonbarron.info/mipnerf360/) 第一包只提取 room/images_4 的 311 張 779×519 RGB。無官方位姿、深度、點雲或相機參數。只用相鄰照片配對時，匹配圖分成 5 組，初次 SfM 重建 111 張。以 GPU 比對 SIFT 描述子再經 COLMAP 幾何驗證。補配對後自動初始化僅 2 張，改由先前成功的 DSCF4908、DSCF4914 起始，311 張全數定位。原先順序配對曾中斷，沿用 SQLite 快取接續執行。保留輸出於 outputs/room、room_linked、room_seeded。

以兩個場景各自的 RGB SfM 結果訓練。依已定位照片檔名排序，每八張保留一張，均參與過 SfM。兩組從各自稀疏點初始化，零階色彩，10,000 步，同一組細化及學習率設定，寬度 640，依比例調整高度。此比較隔離 3DGS 階段，不含 V4 的 MVS 深度監督或 TSDF。既有臥室 SfM 與 room 的配對設定、影像數量及拍攝條件不同，結果無法單獨歸因於資料集。

以各保留相機觀測到的 SfM 點之中位 Z 深度為單位。左右各移動 5%、10%，檢查半徑 2.5% 內有無光軸夾角不超過 15° 的訓練相機。這項指標受拍攝密度影響，未檢查遮擋。PSNR 與 SSIM 僅計算有實拍對照的原位視角。各組的 summary.json 含結果，support.csv 依保留相機順序列出最近距離比例，inf 表示無相近朝向。

## 重跑

在 final 的新工作副本中執行，保留既有臥室 RGB 與 outputs/rgb1805。沿用 Python 3.10、PyCOLMAP 3.11.1、CUDA PyTorch 2.1.2、gsplat、OpenCV 和 FFmpeg。不要覆蓋先前的輸出。

```bash
source /tmp/module-gs310/bin/activate
export OPENBLAS_NUM_THREADS=4 OMP_NUM_THREADS=4
mkdir -p outputs/room data/room/images
python scripts/room_download.py
python scripts/room_sfm.py
python scripts/room_bridge.py
python scripts/room_map.py
python scripts/room_train.py --run rgb1805 --out compare_arkit --steps 10000
python scripts/room_compare.py arkit
bash scripts/room_finish.sh
```

檢查重點包括為何需依深度換算側移量、為何保留照片的 PSNR 不能表示所有位置的畫質、為何配對圖連通仍需驗證相機定位。
