import importlib.util
from pathlib import Path
import tempfile
import unittest
import numpy as np
import torch
from recon.stereo import geometric_consistency
from recon.pipeline import import_sfm
from recon.workspace import Workspace


class FilterTest(unittest.TestCase):
    def fixture(self, n=4):
        raw = torch.ones(n, 8, 8)
        T = torch.zeros(n, 3, 4)
        T[:, :, :3] = torch.eye(3)
        rank = torch.zeros(n, n)
        rank.fill_diagonal_(float("inf"))
        return raw, T, rank

    def test_outlier_and_no_geometry_arm(self):
        raw, T, rank = self.fixture()
        raw[-1] *= 2
        filtered = geometric_consistency(raw, T, 10.0, rank)
        self.assertTrue(torch.equal(filtered[:3], raw[:3]))
        self.assertEqual(int(filtered[-1].count_nonzero()), 0)
        self.assertTrue(torch.equal(geometric_consistency(raw, T, 10.0, rank, 0), raw))

    def test_self_cannot_count(self):
        raw, T, rank = self.fixture(2)
        self.assertEqual(
            int(geometric_consistency(raw, T, 10.0, rank).count_nonzero()), 0
        )

    def test_invalid_candidates_rejected(self):
        raw, T, rank = self.fixture()
        raw[0, 0, 0] = -1
        with self.assertRaises(ValueError):
            geometric_consistency(raw, T, 10.0, rank, 0)
        raw[0, 0, 0] = float("nan")
        with self.assertRaises(ValueError):
            geometric_consistency(raw, T, 10.0, rank)

    def test_volume_validation_is_bounded(self):
        from recon.geometry import validate_volume

        good = dict(voxel=0.05, origin=[0, 0, 0], shape=[16, 16, 16])
        self.assertEqual(validate_volume(good)[2], (16, 16, 16))
        for bad in [
            dict(good, voxel=0),
            dict(good, shape=[2000, 2000, 2000]),
            dict(good, shape=[2.5, 3, 4]),
        ]:
            with self.assertRaises(ValueError):
                validate_volume(bad)

    def test_shape_rejected(self):
        raw, T, rank = self.fixture()
        with self.assertRaises(ValueError):
            geometric_consistency(raw, T[:2], 10.0, rank)

    def test_explicit_selection_rejects_unknown_views_before_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ws = Workspace(root, dict(source=None, limit=12, steps=100))
            with self.assertRaisesRegex(ValueError, "Explicit selection"):
                import_sfm(
                    ws,
                    Path("handoff/rgb1805/sparse/0"),
                    root,
                    Path("handoff/rgb1805/images.sha256"),
                    12,
                    selected_names=["unknown"] * 12,
                )


if __name__ == "__main__":
    unittest.main()
