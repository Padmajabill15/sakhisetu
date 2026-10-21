"""SOFTWARE TEST, NOT MODEL EVIDENCE.

Every array here is synthetic and built by hand to check arithmetic and edge cases in
src/fairness.py. None of it describes a real model, dataset or population.
"""

import unittest

import numpy as np

from src.fairness import DEFAULT_MIN_GROUP_SIZE, FairnessInputError, compute_group_metrics


def _synthetic():
    # Group A (n=40): 20 positives; 15 true positives, 5 missed; 4 false positives among 20 negatives.
    y_a = [1] * 20 + [0] * 20
    p_a = [1] * 15 + [0] * 5 + [1] * 4 + [0] * 16
    # Group B (n=50): 10 positives; 5 true positives; 10 false positives among 40 negatives.
    y_b = [1] * 10 + [0] * 40
    p_b = [1] * 5 + [0] * 5 + [1] * 10 + [0] * 30
    y = y_a + y_b
    p = p_a + p_b
    g = ["A"] * 40 + ["B"] * 50
    return np.array(y), np.array(p), np.array(g)


class FairnessTests(unittest.TestCase):
    def test_default_min_group_size_is_30(self):
        self.assertEqual(DEFAULT_MIN_GROUP_SIZE, 30)

    def test_hand_computed_metrics_and_gaps(self):
        y, p, g = _synthetic()
        r = compute_group_metrics(y, p, g, n_bootstrap=0)
        a, b = r["groups"]["A"], r["groups"]["B"]
        self.assertEqual((a["n"], a["positives"]), (40, 20))
        self.assertAlmostEqual(a["tpr"], 15 / 20)
        self.assertAlmostEqual(a["fpr"], 4 / 20)
        self.assertAlmostEqual(a["precision"], 15 / 19)
        self.assertAlmostEqual(a["selection_rate"], 19 / 40)
        self.assertEqual((b["n"], b["positives"]), (50, 10))
        self.assertAlmostEqual(b["tpr"], 5 / 10)
        self.assertAlmostEqual(b["fpr"], 10 / 40)
        self.assertAlmostEqual(r["absolute_gaps"]["tpr"], abs(0.75 - 0.5))
        self.assertAlmostEqual(r["absolute_gaps"]["fpr"], abs(0.2 - 0.25))
        self.assertEqual(r["suppressed_groups"], [])

    def test_small_group_is_suppressed_and_excluded_from_gaps(self):
        y, p, g = _synthetic()
        y = np.concatenate([y, [1, 0, 1]])
        p = np.concatenate([p, [1, 0, 0]])
        g = np.concatenate([g, ["C", "C", "C"]])
        r = compute_group_metrics(y, p, g, n_bootstrap=0)
        c = r["groups"]["C"]
        self.assertTrue(c["suppressed"])
        self.assertEqual(c["n"], 3)
        for key in ("positives", "tpr", "fpr", "precision", "selection_rate"):
            self.assertIsNone(c[key])
        self.assertIn("C", r["suppressed_groups"])
        self.assertAlmostEqual(r["absolute_gaps"]["tpr"], 0.25)  # unchanged by C

    def test_threshold_is_configurable(self):
        y, p, g = _synthetic()
        r = compute_group_metrics(y, p, g, min_group_size=45, n_bootstrap=0)
        self.assertTrue(r["groups"]["A"]["suppressed"])  # n=40 < 45
        self.assertFalse(r["groups"]["B"]["suppressed"])
        self.assertIsNone(r["absolute_gaps"]["tpr"])  # only one reportable group

    def test_absent_expected_group_is_reported_not_dropped(self):
        y, p, g = _synthetic()
        r = compute_group_metrics(y, p, g, n_bootstrap=0, expected_groups=["A", "B", "Z"])
        z = r["groups"]["Z"]
        self.assertTrue(z["absent"])
        self.assertTrue(z["suppressed"])
        self.assertEqual(z["n"], 0)
        self.assertIsNone(z["tpr"])

    def test_zero_denominators_give_none_not_zero(self):
        n = 40
        y = np.zeros(n, dtype=int)  # no positives: TPR undefined
        p = np.zeros(n, dtype=int)  # nothing selected: precision undefined
        r = compute_group_metrics(y, p, ["A"] * n, n_bootstrap=0)
        a = r["groups"]["A"]
        self.assertIsNone(a["tpr"])
        self.assertIsNone(a["precision"])
        self.assertEqual(a["fpr"], 0.0)
        self.assertEqual(a["selection_rate"], 0.0)

    def test_bootstrap_ci_brackets_estimate_and_is_reproducible(self):
        y, p, g = _synthetic()
        r1 = compute_group_metrics(y, p, g, n_bootstrap=300, seed=7)
        r2 = compute_group_metrics(y, p, g, n_bootstrap=300, seed=7)
        self.assertEqual(r1["groups"]["A"]["ci"], r2["groups"]["A"]["ci"])
        lo, hi = r1["groups"]["A"]["ci"]["tpr"]
        self.assertLessEqual(lo, r1["groups"]["A"]["tpr"])
        self.assertGreaterEqual(hi, r1["groups"]["A"]["tpr"])
        self.assertLess(lo, hi)

    def test_suppressed_groups_have_no_ci(self):
        y, p, g = _synthetic()
        r = compute_group_metrics(y[:5], p[:5], g[:5], n_bootstrap=50)
        self.assertTrue(all(v is None for v in r["groups"]["A"]["ci"].values()))

    def test_missing_group_labels_are_kept_as_their_own_group(self):
        y, p, g = _synthetic()
        g = g.astype(object)
        g[:3] = None
        r = compute_group_metrics(y, p, g, n_bootstrap=0)
        self.assertEqual(r["groups"]["(missing)"]["n"], 3)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(FairnessInputError):
            compute_group_metrics([1, 0], [1], ["A", "A"])
        with self.assertRaises(FairnessInputError):
            compute_group_metrics([1, 2], [1, 0], ["A", "A"])
        with self.assertRaises(FairnessInputError):
            compute_group_metrics([1, 0], [0.7, 0.2], ["A", "A"])  # probabilities, not decisions
        with self.assertRaises(FairnessInputError):
            compute_group_metrics([1, 0], [1, 0], ["A", "A"], min_group_size=0)

    def test_empty_input_returns_no_groups(self):
        r = compute_group_metrics([], [], [], n_bootstrap=0)
        self.assertEqual(r["groups"], {})
        self.assertTrue(all(v is None for v in r["absolute_gaps"].values()))


if __name__ == "__main__":
    unittest.main()
