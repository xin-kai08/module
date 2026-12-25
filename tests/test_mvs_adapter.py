import unittest, tempfile, sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mvs_colmap_adapter import read_array, clean_depth, write_model


class MVSAdapterTests(unittest.TestCase):
    def test_dense_layout_and_invalid_payload(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "depth.bin"
            a = np.arange(12, dtype="<f4").reshape(3, 4)
            p.write_bytes(b"4&3&1&" + a.T.tobytes(order="F"))
            np.testing.assert_array_equal(read_array(p), a)
            for value in [
                b"4&3&1&",
                b"4&3&1&" + bytes(49),
                b"0&3&1&",
                b"x&3&1&",
                b"incomplete",
            ]:
                p.write_bytes(value)
                with self.assertRaises(ValueError):
                    read_array(p)

    def test_depth_invalid_and_range(self):
        a = np.array([[np.nan, np.inf, -1, 0, 1, 2, 3]], dtype=np.float32)
        np.testing.assert_array_equal(
            clean_depth(a, a.shape, 1, 2), [[0, 0, 0, 0, 1, 2, 0]]
        )
        with self.assertRaises(ValueError):
            clean_depth(a, (2, 2), 1, 2)

    def test_model_pixel_origin_and_pose(self):
        with tempfile.TemporaryDirectory() as d:
            T = np.eye(4)[:3][None]
            T[0, 0, 3] = -3
            write_model(Path(d) / "model", ["a.png"], T, 100, 320, 240)
            cam = (Path(d) / "model/cameras.txt").read_text().split()
            cx, cy = map(float, cam[-2:])
            xy = np.array([[0, 0], [319, 239], [160, 120]])
            np.testing.assert_array_equal(
                (xy - [cx, cy]) / 100, (xy + 0.5 - [160, 120]) / 100
            )
            image = (Path(d) / "model/images.txt").read_text().split()
            self.assertEqual(float(image[5]), -3)
            for name in ["../escape.png", "a b.png"]:
                with self.assertRaises(ValueError):
                    write_model(
                        Path(d) / name.replace("/", "_"), [name], T, 100, 320, 240
                    )

    def test_model_rejects_rotation(self):
        with tempfile.TemporaryDirectory() as d:
            T = np.eye(4)[:3][None]
            T[0, 0, 0] = 2
            with self.assertRaises(ValueError):
                write_model(Path(d) / "bad", ["a.png"], T, 100, 320, 240)


class ExternalBackendTests(unittest.TestCase):
    def test_external_backend_has_no_custom_patch_radius(self):
        from recon.pipeline import effective_patch_radius
        from recon.workspace import Workspace

        with tempfile.TemporaryDirectory() as d:
            w = Workspace(Path(d), dict(mvs_patch_radius=None))
            w.data["stages"]["mvs"] = {
                "parameters": dict(
                    backend="colmap_patchmatch", tool_options=dict(window_radius=5)
                )
            }
            self.assertIsNone(effective_patch_radius(w))
            w.data["config"]["mvs_patch_radius"] = 4
            with self.assertRaisesRegex(ValueError, "External MVS"):
                effective_patch_radius(w)

    def test_external_import_rejects_custom_radius(self):
        from recon.pipeline import execute, parse_args
        from recon.workspace import Workspace

        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "src"
            src.mkdir()
            w = Workspace(
                src, dict(source=None, limit=300, steps=10000, mvs_patch_radius=None)
            )
            w.data["stages"]["mvs"] = {"parameters": dict(backend="colmap_patchmatch")}
            w.write()
            args = parse_args(
                [
                    "--output",
                    str(Path(d) / "dst"),
                    "--import-workspace",
                    str(src),
                    "--stages",
                    "train",
                    "--mvs-patch-radius",
                    "4",
                ]
            )
            with self.assertRaisesRegex(ValueError, "Cannot relabel external"):
                execute(args)

    def test_unknown_backend_rejected(self):
        from recon.pipeline import effective_patch_radius
        from recon.workspace import Workspace

        with tempfile.TemporaryDirectory() as d:
            w = Workspace(Path(d), dict())
            w.data["stages"]["mvs"] = {"parameters": dict(backend="unknown")}
            with self.assertRaisesRegex(ValueError, "Unsupported"):
                effective_patch_radius(w)
