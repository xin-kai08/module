import importlib.util
from pathlib import Path
import unittest
import numpy as np

spec = importlib.util.spec_from_file_location(
    "reference", Path(__file__).resolve().parents[1] / "scripts/quality_reference.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SimilarityTest(unittest.TestCase):
    def test_known_rotation_scale_translation(self):
        x = np.random.default_rng(5).normal(size=(80, 3))
        r = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.0]])
        y = 2.5 * (x @ r.T) + [1, 2, -3]
        m, s = module.similarity(x, y)
        self.assertAlmostEqual(s, 2.5, places=10)
        np.testing.assert_allclose(module.transform(x, m), y, atol=1e-12)
        np.testing.assert_allclose(module.transform(y, np.linalg.inv(m)), x, atol=1e-12)

    def test_collinear_camera_motion_rejected(self):
        x = np.column_stack([np.arange(5), np.zeros((5, 2))])
        with self.assertRaises(ValueError):
            module.similarity(x, x)

    def test_shape_rejected(self):
        with self.assertRaises(ValueError):
            module.similarity(np.zeros((5, 2)), np.zeros((5, 2)))


if __name__ == "__main__":
    unittest.main()
