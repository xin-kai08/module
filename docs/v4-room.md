# RGB 室內漫遊 V4

從 outputs/v4 開啟 viewer.html。檔案自含 3DGS、TSDF 和相機，請下載到本機用支援 WebGL2 與硬體加速的瀏覽器開啟。拖曳原地轉頭，滾輪調整視野，WASD 沿相機方向移動，Q/E 沿起始相機的上下方向移動，R 回到選定相機。拍攝路徑滑桿可跨越缺少定位的影像。網格避障只檢查相機中心與頂點的距離，半徑 0.1 SfM 單位，缺口及快速位移可能穿透。無重力與地面吸附。

## 結果與限制

使用原有 V3 的相機、RGB 與參數。345 張非保留影像作為 MVS 參考，深度解析度 160×120。每張挑選五個相鄰相機，掃描 128 個逆深度平面，保留至少三個其他視角深度相符的像素。有效率 35.40%。mvs.npz 的 depth 是光軸 Z，0 表無效，T 從世界轉至相機，主點 (80,60)，f 為焦距。TSDF 體素 0.045、截斷 0.135，均為 SfM 單位。mesh.ply 為彩色三角網格，148,930 頂點與 258,463 面。深度範圍、融合邊界與過濾會排除部分表面，沒有公尺標定。

3DGS 使用 254,132 顆零階 Gaussian。在 V100 以 640×480 微調 7,000 步，每四步加入一次相對深度誤差，權重 0.035。metrics.json 依序列出原生解析度與半解析度的九張保留影像 PSNR。640×480 平均由 27.75 到 29.99 dB，320×240 由 29.33 到 30.05 dB。保留影像參與過 SfM，未參與微調或 MVS 配對。沒有純 RGB 等步數對照，無法分離解析度、訓練步數及深度的貢獻。compare.jpg 左 V3 右 V4，向相機左側移動 0.18 單位。tour.mp4 為六個局部運鏡，無這些新視角的實拍真值。床邊地板仍見漂浮亮斑。

## 在已有 V3 的環境重現

保留 outputs/gs1805_0、outputs/rgb1805 及 data/prepared 的 1805 張 RGB。以下從 final 根目錄在新的工作副本執行，避免覆蓋。沿用 /tmp/module-gs310 的 torch 2.1.2+cu118 和 gsplat，另需 scikit-image 0.24、ffmpeg。測試使用另一個含 Playwright 和 Chromium 的環境。

```bash
source /tmp/module-gs310/bin/activate
mkdir outputs/v4 || exit 1
python scripts/v4_mvs.py
python scripts/v4_mesh.py
python scripts/v4_train.py
python scripts/gs_export.py outputs/v4 --ply-only
python scripts/v4_preview.py
python scripts/v4_viewer.py
```

## 檢查問題

1. 為何相機原地轉頭與側移看到的遮擋不同？
2. 為何深度圖中 0 值不能視為表面？
3. 為何保留照片 PSNR 提高仍無法保證任意視角品質？
