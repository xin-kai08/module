# 從 RGB1805 接手 MVS 與 TSDF

請直接使用 [sparse/0](sparse/0) 的三個 COLMAP 二進位檔。這是場景 47333462 的 V3 3DGS 所用座標系。重新跑 SfM 可能改變原點、朝向和尺度。原始 RGB 可由 Apple 下載，無需 3DGS 權重。

## 1. 準備照片

在 Linux 或 WSL 的儲存庫根目錄操作。已有專案環境可直接啟用。新環境只需安裝以下套件來完成去畸變。

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install numpy==1.26.4 pycolmap==3.11.1 requests PyYAML Pillow
```

首次執行以下下載指令。若已有完整的 prepared 目錄，跳過下載，直接校驗。

```bash
python scripts/prepare_scene.py --config configs/sfm_rgb1805.yaml
sha256sum --quiet -c handoff/rgb1805/images.sha256
```

校驗成功時沒有輸出。若有錯誤，先核對檔名與內容。輸入為 1,805 張 640×480 的 vga_wide RGB 照片，只有定位成功的 1,730 張可直接用於 MVS。保留檔名前四位序號。

## 2. 建立去畸變工作區

原始相機模型為 SIMPLE_RADIAL。下面的指令會建立新目錄，若要重跑請換輸出名稱。

```bash
python - <<'PY'
from pathlib import Path
import pycolmap as pc

src = 'handoff/rgb1805/sparse/0'
images = Path('data/prepared/47333462_vga_wide_1805/images')
model = pc.Reconstruction(src)
assert model.num_reg_images() == 1730 and model.num_points3D() == 47812
names = [im.name for im in model.images.values()]
assert all((images / name).is_file() for name in names)
out = Path('outputs/mvs1805')
out.mkdir(parents=True, exist_ok=False)
pc.undistort_images(str(out), src, str(images))
assert all((out / 'images' / name).is_file() for name in names)
print(pc.Reconstruction(str(out / 'sparse')).summary())
PY
```

MVS 請搭配使用 `outputs/mvs1805/images/` 和 `outputs/mvs1805/sparse/` 更新後的內參。先用少量重疊視角驗證深度與點雲，再處理全場景。這一步只準備輸入，尚未計算深度或融合 TSDF。

## 3. 對齊與交付

- COLMAP 外參將世界座標轉成相機座標，公式為 `X_cam = R X_world + t`。若 TSDF 工具需要相機到世界的矩陣，請取逆。相機中心為 `-Rᵀt`。
- 單眼 SfM 尺度未校準。請保留原座標系，若有縮放或重設原點，請附上完整變換和方向。TSDF 體素大小也要使用一致的尺度。
- 請交回按影像檔名對應的深度圖、有效遮罩、去畸變內外參和網格。記錄解析度、深度單位、無效值，以及深度代表相機 Z 或射線距離。若有信心分數請一併保存。
- 合併前先將網格和原始稀疏點雲疊合，抽查床架與書桌邊緣。實驗只用 RGB 推算深度，不使用資料集提供的深度或軌跡。
