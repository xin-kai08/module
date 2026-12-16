"""Synthetic RGB contract fixtures with the preserved PR2 model; no GPU/quality claim."""

import tempfile
import unittest
from pathlib import Path
import numpy as np
import pycolmap as pc
from PIL import Image
from recon.pipeline import import_sfm, main
from recon.workspace import Workspace, save, sha

MODEL = Path(__file__).resolve().parents[1] / "handoff/rgb1805/sparse/0"


class SfMImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.photos = self.root / "photos"
        self.photos.mkdir()
        self.rec = pc.Reconstruction(str(MODEL))
        all_names = sorted(i.name for i in self.rec.images.values())
        self.names = [
            all_names[i] for i in np.linspace(0, len(all_names) - 1, 12, dtype=int)
        ]
        for name in self.names:
            Image.new("RGB", (640, 480), (40, 60, 80)).save(self.photos / name)
        self.hashes = self.root / "images.sha256"
        self.hashes.write_text(
            "".join(f"{sha(self.photos/n)}  {n}\n" for n in self.names)
        )
        output = self.root / "job"
        output.mkdir()
        self.ws = Workspace(output, dict(source=None, limit=12, steps=100))

    def tearDown(self):
        self.tmp.cleanup()

    def test_model_bytes_preserved(self):
        import_sfm(self.ws, MODEL, self.photos, self.hashes, 12)
        for name in ["cameras.bin", "images.bin", "points3D.bin"]:
            self.assertEqual(sha(MODEL / name), sha(self.ws.root / "registered" / name))
        stats = self.ws.check("sfm")
        self.assertEqual(stats["source_registered"], 1730)
        self.assertEqual(stats["registered"], 12)

    def test_wrong_pixels_rejected(self):
        Image.new("RGB", (640, 480), (0, 0, 0)).save(self.photos / self.names[0])
        with self.assertRaisesRegex(ValueError, "Photo hash mismatch"):
            import_sfm(self.ws, MODEL, self.photos, self.hashes, 12)

    def test_wrong_dimensions_rejected(self):
        Image.new("RGB", (320, 240)).save(self.photos / self.names[0])
        self.hashes.write_text(
            "".join(f"{sha(self.photos/n)}  {n}\n" for n in self.names)
        )
        with self.assertRaisesRegex(ValueError, "dimensions"):
            import_sfm(self.ws, MODEL, self.photos, self.hashes, 12)

    def test_unsupported_camera_rejected(self):
        cam = next(iter(self.rec.cameras.values()))
        cam.model = pc.CameraModelId.PINHOLE
        model = self.root / "model"
        model.mkdir()
        self.rec.write_binary(str(model))
        with self.assertRaisesRegex(ValueError, "SIMPLE_RADIAL"):
            import_sfm(self.ws, model, self.photos, self.hashes, 12)

    def test_bad_resume_preserves_status(self):
        status = self.ws.root / "status.json"
        save(status, dict(state="stages_completed"))
        original = status.read_bytes()
        with self.assertRaisesRegex(ValueError, "original steps"):
            main(["--output", str(self.ws.root), "--resume", "--steps", "200"])
        self.assertEqual(status.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
