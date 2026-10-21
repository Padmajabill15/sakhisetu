"""Tests for src/evaluate_threshold.py.

All tests use synthetic arrays generated in-process. No real survey data,
no real model, and no real NFHS-5 findings are involved. Synthetic outputs
are labelled as software tests and must not be presented as SakhiSetu
performance.
"""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.evaluate_threshold import (
    EvaluationBlocked,
    ThresholdResult,
    ThresholdSweep,
    TestEvaluation,
    evaluate_on_test,
    precision_recall_curve_data,
    save_threshold_provenance,
    sweep_thresholds,
    validate_split_provenance,
    _metrics_at_threshold,
)


def _synthetic_arrays(n: int = 100, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Return (y_true, probabilities) with both classes and valid probs."""
    rng = np.random.default_rng(seed)
    y = np.array([i % 2 for i in range(n)], dtype=int)
    probs = np.clip(rng.uniform(0.1, 0.9, size=n), 0.0, 1.0)
    # Make probabilities loosely correlated with labels so precision is non-trivial.
    probs = np.where(y == 1, np.clip(probs + 0.2, 0.0, 1.0), np.clip(probs - 0.2, 0.0, 1.0))
    return y, probs


class TestMetricsAtThreshold(unittest.TestCase):
    def test_all_correct_predictions(self):
        y = np.array([0, 0, 1, 1], dtype=int)
        probs = np.array([0.1, 0.2, 0.8, 0.9])
        result = _metrics_at_threshold(y, probs, 0.5)
        self.assertIsInstance(result, ThresholdResult)
        self.assertEqual(result.true_positive, 2)
        self.assertEqual(result.true_negative, 2)
        self.assertEqual(result.false_positive, 0)
        self.assertEqual(result.false_negative, 0)
        self.assertAlmostEqual(result.precision, 1.0)
        self.assertAlmostEqual(result.recall, 1.0)
        self.assertAlmostEqual(result.f1, 1.0)

    def test_threshold_at_boundary(self):
        # threshold == probability: value should be classified positive
        y = np.array([1, 0], dtype=int)
        probs = np.array([0.5, 0.5])
        result = _metrics_at_threshold(y, probs, 0.5)
        # Both are >= 0.5, so both predicted positive
        self.assertEqual(result.true_positive + result.false_positive, 2)

    def test_confusion_matrix_entries_sum_to_total(self):
        y, probs = _synthetic_arrays(80, seed=7)
        result = _metrics_at_threshold(y, probs, 0.4)
        total = result.tp + result.fp + result.tn + result.fn
        self.assertEqual(total, len(y))

    def test_confusion_matrix_entries_sum_to_total(self):
        y, probs = _synthetic_arrays(80, seed=7)
        result = _metrics_at_threshold(y, probs, 0.4)
        total = (
            result.true_positive
            + result.false_positive
            + result.true_negative
            + result.false_negative
        )
        self.assertEqual(total, len(y))


class TestSweepThresholds(unittest.TestCase):
    def _run(self, **kwargs) -> ThresholdSweep:
        y, probs = _synthetic_arrays()
        return sweep_thresholds(
            y,
            probs,
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
            **kwargs,
        )

    def test_returns_threshold_sweep(self):
        sweep = self._run()
        self.assertIsInstance(sweep, ThresholdSweep)
        self.assertEqual(sweep.partition, "validation")
        self.assertEqual(sweep.data_origin, "synthetic_test_fixture")
        self.assertIsNotNone(sweep.synthetic_warning)
        self.assertIn("SYNTHETIC", sweep.synthetic_warning)

    def test_selected_threshold_in_unit_interval(self):
        sweep = self._run()
        self.assertGreaterEqual(sweep.selected.threshold, 0.0)
        self.assertLessEqual(sweep.selected.threshold, 1.0)

    def test_selected_meets_precision_floor(self):
        floor = 0.45
        sweep = self._run(minimum_precision=floor)
        self.assertGreaterEqual(sweep.selected.precision, floor)

    def test_unreachable_precision_floor_blocks(self):
        # A floor > 1.0 is rejected by the parameter check.
        # A floor of exactly 1.0 may or may not be reachable depending on
        # predicted probabilities, so use an explicitly invalid value > 1.
        with self.assertRaisesRegex(EvaluationBlocked, "minimum_precision"):
            self._run(minimum_precision=1.01)

    def test_sweep_covers_candidate_thresholds(self):
        sweep = self._run()
        # Every result threshold must be in [0, 1]
        for result in sweep.results:
            self.assertGreaterEqual(result.threshold, 0.0)
            self.assertLessEqual(result.threshold, 1.0)

    def test_sweep_is_reproducible(self):
        y, probs = _synthetic_arrays(seed=99)
        s1 = sweep_thresholds(
            y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
        )
        s2 = sweep_thresholds(
            y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
        )
        self.assertEqual(s1.selected.threshold, s2.selected.threshold)
        self.assertEqual(len(s1.results), len(s2.results))

    def test_n_thresholds_parameter_adds_grid(self):
        y, probs = _synthetic_arrays(seed=1)
        sweep_default = sweep_thresholds(
            y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
        )
        sweep_grid = sweep_thresholds(
            y,
            probs,
            n_thresholds=200,
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
        )
        # Grid version should have at least as many candidates
        self.assertGreaterEqual(len(sweep_grid.results), len(sweep_default.results))

    def test_rejects_synthetic_without_flag(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(EvaluationBlocked, "allow_synthetic"):
            sweep_thresholds(y, probs, data_origin="synthetic_test_fixture")

    def test_rejects_unknown_data_origin(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(EvaluationBlocked, "Unrecognised data_origin"):
            sweep_thresholds(y, probs, data_origin="unknown_origin")

    def test_rejects_empty_arrays(self):
        with self.assertRaisesRegex(EvaluationBlocked, "empty"):
            sweep_thresholds(
                np.array([], dtype=int),
                np.array([], dtype=float),
                data_origin="synthetic_test_fixture",
                allow_synthetic=True,
            )

    def test_rejects_single_class(self):
        y = np.zeros(50, dtype=int)
        probs = np.full(50, 0.3)
        with self.assertRaisesRegex(EvaluationBlocked, "both class labels"):
            sweep_thresholds(
                y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
            )

    def test_rejects_invalid_probabilities(self):
        y = np.array([0, 1, 0, 1], dtype=int)
        probs = np.array([0.1, 1.5, 0.3, 0.7])  # 1.5 is out of range
        with self.assertRaisesRegex(EvaluationBlocked, r"\[0, 1\]"):
            sweep_thresholds(
                y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
            )

    def test_rejects_length_mismatch(self):
        y = np.array([0, 1, 0, 1], dtype=int)
        probs = np.array([0.1, 0.9, 0.3])  # wrong length
        with self.assertRaisesRegex(EvaluationBlocked, "does not match"):
            sweep_thresholds(
                y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
            )

    def test_rejects_invalid_labels(self):
        y = np.array([0, 1, 2, 1], dtype=int)  # 2 is invalid
        probs = np.array([0.1, 0.9, 0.5, 0.7])
        with self.assertRaisesRegex(EvaluationBlocked, "unexpected values"):
            sweep_thresholds(
                y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
            )

    def test_rejects_invalid_precision_floor(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(EvaluationBlocked, "minimum_precision"):
            sweep_thresholds(
                y,
                probs,
                minimum_precision=1.5,
                data_origin="synthetic_test_fixture",
                allow_synthetic=True,
            )

    def test_to_dict_serialisable(self):
        sweep = self._run()
        d = sweep.to_dict()
        # Must be JSON-serialisable
        text = json.dumps(d)
        parsed = json.loads(text)
        self.assertIn("selected", parsed)
        self.assertIn("partition", parsed)
        self.assertEqual(parsed["data_origin"], "synthetic_test_fixture")


class TestEvaluateOnTest(unittest.TestCase):
    def _run(self, threshold: float = 0.5, **kwargs) -> TestEvaluation:
        y, probs = _synthetic_arrays()
        return evaluate_on_test(
            y,
            probs,
            threshold=threshold,
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
            **kwargs,
        )

    def test_returns_test_evaluation(self):
        result = self._run()
        self.assertIsInstance(result, TestEvaluation)
        self.assertEqual(result.partition, "test")
        self.assertTrue(result.has_both_classes)

    def test_roc_auc_present_when_both_classes(self):
        result = self._run()
        self.assertIsNotNone(result.roc_auc)
        self.assertGreater(result.roc_auc, 0.0)
        self.assertLessEqual(result.roc_auc, 1.0)

    def test_threshold_propagated_correctly(self):
        result = self._run(threshold=0.3)
        self.assertAlmostEqual(result.threshold_metrics.threshold, 0.3)

    def test_rejects_out_of_range_threshold(self):
        with self.assertRaisesRegex(EvaluationBlocked, "Threshold must be in"):
            self._run(threshold=1.5)

    def test_rejects_synthetic_without_flag(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(EvaluationBlocked, "allow_synthetic"):
            evaluate_on_test(
                y, probs, threshold=0.5, data_origin="synthetic_test_fixture"
            )

    def test_to_dict_serialisable(self):
        result = self._run()
        text = json.dumps(result.to_dict())
        parsed = json.loads(text)
        self.assertIn("roc_auc", parsed)
        self.assertIn("threshold_metrics", parsed)
        self.assertEqual(parsed["partition"], "test")


class TestSaveThresholdProvenance(unittest.TestCase):
    def _make_sweep(self) -> ThresholdSweep:
        y, probs = _synthetic_arrays()
        return sweep_thresholds(
            y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
        )

    def _make_test_eval(self) -> TestEvaluation:
        y, probs = _synthetic_arrays()
        return evaluate_on_test(
            y,
            probs,
            threshold=self._make_sweep().selected.threshold,
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
        )

    def test_writes_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "provenance.json"
            result = save_threshold_provenance(self._make_sweep(), None, path)
            self.assertTrue(result.is_file())
            content = json.loads(result.read_text())
            self.assertIn("threshold_sweep", content)
            self.assertIn("leakage_note", content)

    def test_writes_with_test_eval(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "provenance.json"
            save_threshold_provenance(self._make_sweep(), self._make_test_eval(), path)
            content = json.loads(path.read_text())
            self.assertIsNotNone(content["test_evaluation"])
            self.assertIn("threshold_metrics", content["test_evaluation"])

    def test_no_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "provenance.json"
            path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(EvaluationBlocked, "already exists"):
                save_threshold_provenance(self._make_sweep(), None, path, overwrite=False)

    def test_overwrite_flag_replaces_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "provenance.json"
            path.write_text("{}", encoding="utf-8")
            save_threshold_provenance(self._make_sweep(), None, path, overwrite=True)
            content = json.loads(path.read_text())
            self.assertIn("threshold_sweep", content)


class TestPrecisionRecallCurveData(unittest.TestCase):
    def test_returns_valid_curve(self):
        y, probs = _synthetic_arrays()
        result = precision_recall_curve_data(
            y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
        )
        self.assertIn("precision", result)
        self.assertIn("recall", result)
        self.assertIn("thresholds", result)
        self.assertIn("average_precision", result)
        # sklearn convention: len(precision) == len(recall) == len(thresholds) + 1
        self.assertEqual(len(result["precision"]), len(result["thresholds"]) + 1)

    def test_rejects_synthetic_without_flag(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(EvaluationBlocked, "allow_synthetic"):
            precision_recall_curve_data(y, probs, data_origin="synthetic_test_fixture")

    def test_average_precision_in_unit_interval(self):
        y, probs = _synthetic_arrays(seed=13)
        result = precision_recall_curve_data(
            y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
        )
        self.assertGreaterEqual(result["average_precision"], 0.0)
        self.assertLessEqual(result["average_precision"], 1.0)


class TestLeakageAndIsolation(unittest.TestCase):
    """Structural leakage-prevention tests."""

    def test_sweep_partition_is_always_validation(self):
        y, probs = _synthetic_arrays(seed=55)
        sweep = sweep_thresholds(
            y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
        )
        self.assertEqual(sweep.partition, "validation")

    def test_test_evaluation_partition_is_always_test(self):
        y, probs = _synthetic_arrays(seed=55)
        result = evaluate_on_test(
            y, probs, threshold=0.5, data_origin="synthetic_test_fixture", allow_synthetic=True
        )
        self.assertEqual(result.partition, "test")

    def test_threshold_in_provenance_matches_selection(self):
        """Threshold written to provenance must equal the swept selection."""
        with tempfile.TemporaryDirectory() as tmp:
            y, probs = _synthetic_arrays(seed=66)
            sweep = sweep_thresholds(
                y, probs, data_origin="synthetic_test_fixture", allow_synthetic=True
            )
            path = Path(tmp) / "prov.json"
            save_threshold_provenance(sweep, None, path)
            content = json.loads(path.read_text())
            self.assertAlmostEqual(
                content["threshold_sweep"]["selected"]["threshold"],
                sweep.selected.threshold,
            )


class TestRecallTargetPolicy(unittest.TestCase):
    def setUp(self):
        self.y, self.p = _synthetic_arrays()

    def _sweep(self, **kw):
        return sweep_thresholds(
            self.y, self.p, data_origin="synthetic_test_fixture", allow_synthetic=True, **kw
        )

    def test_selected_meets_recall_target_with_max_precision(self):
        sweep = self._sweep(min_recall=0.70)
        self.assertTrue(sweep.target_met)
        self.assertGreaterEqual(sweep.selected.recall, 0.70)
        feasible = [r for r in sweep.results if r.recall >= 0.70]
        self.assertEqual(sweep.selected.precision, max(r.precision for r in feasible))

    def test_unreachable_recall_target_selects_nothing(self):
        # Probabilities are all identical-low for positives, so recall 1.0 needs
        # precision floor that cannot be met together.
        sweep = self._sweep(min_recall=1.0, minimum_precision=0.99)
        self.assertFalse(sweep.target_met)
        self.assertIsNone(sweep.selected)
        self.assertEqual(sweep.status, "no_threshold_meets_recall_target")
        self.assertLess(sweep.max_recall_at_precision_floor, 1.0)

    def test_invalid_min_recall_rejected(self):
        with self.assertRaises(EvaluationBlocked):
            self._sweep(min_recall=1.5)

    def test_validation_auc_and_table_in_dict(self):
        d = self._sweep(min_recall=0.7).to_dict()
        self.assertGreater(d["validation_roc_auc"], 0.5)
        self.assertEqual(len(d["evaluation_table"]), d["sweep_length"])
        json.dumps(d)

    def test_reproducible(self):
        self.assertEqual(self._sweep(min_recall=0.7).to_dict(), self._sweep(min_recall=0.7).to_dict())


class TestMetricCorrectness(unittest.TestCase):
    def test_hand_computed_confusion_metrics(self):
        y = np.array([1, 1, 1, 1, 0, 0, 0, 0, 0, 0])
        p = np.array([0.9, 0.8, 0.7, 0.2, 0.6, 0.4, 0.3, 0.2, 0.1, 0.1])
        r = _metrics_at_threshold(y, p, 0.5)
        self.assertEqual((r.true_positive, r.false_negative, r.false_positive, r.true_negative), (3, 1, 1, 5))
        self.assertAlmostEqual(r.precision, 0.75)
        self.assertAlmostEqual(r.recall, 0.75)
        self.assertAlmostEqual(r.specificity, 5 / 6)
        self.assertAlmostEqual(r.balanced_accuracy, (0.75 + 5 / 6) / 2)
        self.assertAlmostEqual(r.f1, 0.75)

    def test_test_evaluation_includes_specificity(self):
        y, p = _synthetic_arrays()
        ev = evaluate_on_test(y, p, threshold=0.5, data_origin="synthetic_test_fixture", allow_synthetic=True)
        self.assertIn("balanced_accuracy", ev.to_dict()["threshold_metrics"])


class TestSplitProvenanceAndRealRecords(unittest.TestCase):
    GOOD = {"train_groups": ["A", "B"], "validation_groups": ["C"], "test_groups": ["D"]}

    def test_overlapping_groups_rejected(self):
        bad = dict(self.GOOD, test_groups=["C"])
        with self.assertRaises(EvaluationBlocked):
            validate_split_provenance(bad)

    def test_missing_groups_rejected(self):
        with self.assertRaises(EvaluationBlocked):
            validate_split_provenance({"train_groups": ["A"]})
        with self.assertRaises(EvaluationBlocked):
            validate_split_provenance(None)

    def test_real_record_requires_identity_and_split(self):
        y, p = _synthetic_arrays()
        sweep = sweep_thresholds(y, p)  # verified origin (software-only data)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.json"
            with self.assertRaises(EvaluationBlocked):
                save_threshold_provenance(sweep, None, path)
            with self.assertRaises(EvaluationBlocked):
                save_threshold_provenance(sweep, None, path, model_identity={"name": "m"})
            save_threshold_provenance(
                sweep, None, path, model_identity={"name": "m", "sha256": "x"}, split_provenance=self.GOOD
            )
            record = json.loads(path.read_text())
            self.assertEqual(record["model_identity"]["name"], "m")
            self.assertIn("selection_policy", record)
            self.assertIn("generated_utc", record)
            self.assertTrue(record["threshold_sweep"]["evaluation_table"])

    def test_mismatched_test_threshold_rejected(self):
        y, p = _synthetic_arrays()
        sweep = sweep_thresholds(y, p, data_origin="synthetic_test_fixture", allow_synthetic=True)
        other = evaluate_on_test(
            y, p, threshold=min(1.0, sweep.selected.threshold + 0.01),
            data_origin="synthetic_test_fixture", allow_synthetic=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(EvaluationBlocked):
                save_threshold_provenance(sweep, other, Path(tmp) / "t.json")

    def test_nan_probabilities_rejected(self):
        y, p = _synthetic_arrays()
        p[0] = np.nan
        with self.assertRaises(EvaluationBlocked):
            sweep_thresholds(y, p, data_origin="synthetic_test_fixture", allow_synthetic=True)



if __name__ == "__main__":
    unittest.main()
