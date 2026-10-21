"""train.py and evaluate_threshold.py must break threshold ties the same way.

All data here is SYNTHETIC and exists only to exercise tie-breaking.
"""

import unittest

import numpy as np

from src.evaluate_threshold import sweep_thresholds
from src.train import _select_threshold

# Synthetic: predicting everything positive is optimal, and thresholds 0.0 and 0.3
# (the lowest score) produce identical predictions, so only the tie-break decides.
Y = np.array([1, 1, 1, 0])
P = np.array([0.3, 0.4, 0.5, 0.9])


def _sweep(**kwargs):
    return sweep_thresholds(
        Y, P, minimum_precision=0.0, data_origin="synthetic_test_fixture", allow_synthetic=True, **kwargs
    ).selected.threshold


class ThresholdConsistencyTests(unittest.TestCase):
    def test_f2_tie_picks_higher_threshold_in_both_modules(self):
        train_pick = _select_threshold(Y, P, minimum_precision=0.0)["threshold"]
        self.assertEqual(train_pick, _sweep())
        self.assertEqual(train_pick, 0.3)

    def test_recall_target_tie_picks_higher_threshold_in_both_modules(self):
        train_pick = _select_threshold(Y, P, minimum_precision=0.0, minimum_recall=0.9)["threshold"]
        self.assertEqual(train_pick, _sweep(min_recall=0.9))
        self.assertEqual(train_pick, 0.3)


if __name__ == "__main__":
    unittest.main()
