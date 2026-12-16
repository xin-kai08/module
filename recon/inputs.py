"""Normalize one camera stream. Sample the sharpest available frame per time bin."""

import cv2, re, json, shutil
import numpy as np
from PIL import Image, ImageOps

PHOTOS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEOS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}


def natural(path):
    return [
        int(s) if i % 2 else s.lower()
        for i, s in enumerate(re.split(r"(\d+)", path.name))
    ]


def candidates(source, limit):
    if source.is_dir():
        paths = sorted(
            (p for p in source.iterdir() if p.suffix.lower() in PHOTOS and p.is_file()),
            key=natural,
        )
        for i, path in enumerate(paths):
            with Image.open(path) as im:
                if im.width * im.height > 50000000:
                    raise ValueError("Image exceeds 50MP")
                bgr = cv2.cvtColor(
                    np.asarray(ImageOps.exif_transpose(im).convert("RGB")),
                    cv2.COLOR_RGB2BGR,
                )
            yield i * limit // len(paths), path.name, bgr
    elif source.is_file() and source.suffix.lower() in VIDEOS:
        cap = cv2.VideoCapture(str(source))
        try:
            frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fps = cap.get(cv2.CAP_PROP_FPS)
            if frames < 1 or fps <= 0:
                raise ValueError(
                    "Video must have a readable frame count and frame rate"
                )
            bins = min(limit, max(12, round(3 * frames / fps)))
            for i in range(frames):
                if not cap.grab():
                    break
                if i % max(1, frames // (bins * 3)):
                    continue
                ok, im = cap.retrieve()
                if ok:
                    yield i * bins // frames, str(i), im
        finally:
            cap.release()
    else:
        raise ValueError("Expected a photo directory or a video file")


def prepare(source, out, limit, resume=False):
    # Publish the frame list only after all selected images are ready. A failed
    # prepare owns only these temporary paths, so a retry can rebuild safely.
    folder = out / "images.preparing"
    images = out / "images"
    frames = out / "frames.json"
    pending = out / "frames.preparing.json"
    owner = out / "prepare-incomplete.json"
    identity = dict(source=str(source.resolve()), limit=limit)
    if frames.exists():
        raise FileExistsError("Prepared frames already exist; do not overwrite them")
    if owner.exists() and json.loads(owner.read_text()) != identity:
        raise ValueError("Interrupted preparation belongs to different input or settings")
    if not resume and any(p.exists() for p in (folder, images, pending, owner)):
        raise FileExistsError("Partial preparation exists; retry the original job with --resume")
    # This includes old jobs interrupted after creating images/ but before frames.json.
    for p in (folder, images):
        if p.is_symlink():
            raise ValueError(f"Refusing to replace a symlink during preparation: {p}")
    owner_tmp = out / "prepare-incomplete.tmp"
    owner_tmp.write_text(json.dumps(identity))
    owner_tmp.replace(owner)
    for p in (folder, images):
        if p.exists():
            shutil.rmtree(p)
    pending.unlink(missing_ok=True)
    folder.mkdir()
    records = []
    last = None

    def save(entry):
        nonlocal last
        score, name, img, thumb = entry
        if last is not None and cv2.absdiff(last, thumb).mean() < 1.8:
            return
        filename = f"{len(records):04d}.jpg"
        if not cv2.imwrite(str(folder / filename), img, [cv2.IMWRITE_JPEG_QUALITY, 97]):
            raise IOError("Could not save normalized image")
        records.append(dict(name=filename, source=name, sharpness=score))
        last = thumb

    best = None
    size = None
    previous = None
    for group, name, bgr in candidates(source, limit):
        h, w = bgr.shape[:2]
        if min(h, w) < 128:
            raise ValueError("Image too small")
        if size is None:
            aspect = w / h
            size = tuple(
                max(8, round(d * min(1, 960 / max(w, h)) / 8) * 8) for d in (w, h)
            )
        if abs(w / h / aspect - 1) > 0.01:
            raise ValueError("Use one camera, orientation and aspect ratio")
        if group != previous and best:
            save(best)
            best = None
        thumb = cv2.resize(
            cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY),
            (240, 160),
            interpolation=cv2.INTER_AREA,
        )
        score = float(cv2.Laplacian(thumb, cv2.CV_32F).var())
        if best is None or score > best[0]:
            best = (
                score,
                name,
                cv2.resize(bgr, size, interpolation=cv2.INTER_AREA),
                thumb,
            )
        previous = group
    if best:
        save(best)
    if len(records) < 12:
        raise ValueError("Need at least 12 distinct overlapping views after sampling")
    pending.write_text(json.dumps(records, ensure_ascii=False, indent=2))
    folder.replace(images)
    pending.replace(frames)
    owner.unlink(missing_ok=True)
    return len(records)
