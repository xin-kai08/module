import unittest
import numpy as np
from recon.stereo import validate_source_scores, patchmatch


class SourceScoresTest(unittest.TestCase):
    def test_diagonal_excluded_and_input_not_mutated(self):
        a = np.zeros((6, 6))
        b = validate_source_scores(a, 6)
        self.assertTrue(np.isinf(b.diagonal()).all())
        self.assertTrue((a == 0).all())
        self.assertEqual(b.dtype, np.float32)

    def test_bad_source_scores(self):
        for a, n in [
            (np.zeros((5, 5)), 5),
            (np.zeros((6, 5)), 6),
            (np.full((6, 6), np.nan), 6),
        ]:
            with self.assertRaises(ValueError):
                validate_source_scores(a, n)

    def test_invalid_patch_options_fail_before_gpu(self):
        for radius in [True, 3, 0, 18, 4.5]:
            with self.assertRaises(ValueError):
                patchmatch(None, [], 1, 1, 2, None, patch_radius=radius)
        with self.assertRaises(ValueError):
            patchmatch(None, [], 1, 1, 2, None, diagnostics_full=True)


if __name__ == "__main__":
    unittest.main()
