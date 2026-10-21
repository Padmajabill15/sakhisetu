"""Tests for src/calibration.py.

All tests use synthetic in-process arrays. No real survey data, real models,
or real NFHS-5 findings are involved. Any metrics produced here are software
validation only and must not be reported as SakhiSetu performance.
"""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.calibration import (
    CalibrationBlocked,
    CalibrationMetrics,
    CalibratorBundle,
    ReliabilityDiagram,
    apply_calibrator,
    assess_calibration,
    check_partition_separation,
    fit_calibrator,
    save_calibration_provenance,
)


def _synthetic_arrays(n: int = 120, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Return (y_true, probabilities) with both classes and valid probs."""
    rng = np.random.default_rng(seed)
    y = np.array([i % 2 for i in range(n)], dtype=int)
    probs = np.clip(rng.uniform(0.1, 0.9, size=n), 0.0, 1.0)
    probs = np.where(y == 1, np.clip(probs + 0.15, 0.0, 1.0), np.clip(probs - 0.15, 0.0, 1.0))
    return y, probs


class TestAssessCalibration(unittest.TestCase):
    def _run(self, **kwargs) -> CalibrationMetrics:
        y, probs = _synthetic_arrays()
        return assess_calibration(
            y,
            probs,
            partition="test",
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
            **kwargs,
        )

    def test_returns_calibration_metrics(self):
        result = self._run()
        self.assertIsInstance(result, CalibrationMetrics)
        self.assertEqual(result.partition, "test")
        self.assertEqual(result.data_origin, "synthetic_test_fixture")
        self.assertIsNotNone(result.synthetic_warning)
        self.assertIn("SYNTHETIC", result.synthetic_warning)

    def test_brier_score_in_valid_range(self):
        result = self._run()
        self.assertGreaterEqual(result.brier_score, 0.0)
        self.assertLessEqual(result.brier_score, 1.0)

    def test_diagram_generated_with_enough_samples(self):
        result = self._run(min_samples_for_diagram=20)
        self.assertTrue(result.diagram_generated)
        self.assertIsNotNone(result.reliability_diagram)

    def test_diagram_not_generated_with_few_samples(self):
        y, probs = _synthetic_arrays(n=10)
        result = assess_calibration(
            y,
            probs,
            partition="validation",
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
            min_samples_for_diagram=50,
        )
        self.assertFalse(result.diagram_generated)
        self.assertIsNone(result.reliability_diagram)
        # Brier score still reported
        self.assertGreaterEqual(result.brier_score, 0.0)

    def test_reliability_diagram_structure(self):
        result = self._run(min_samples_for_diagram=20, n_bins=5)
        self.assertIsInstance(result.reliability_diagram, ReliabilityDiagram)
        diag = result.reliability_diagram
        self.assertEqual(len(diag.fraction_of_positives), len(diag.mean_predicted_probability))
        # All fraction_of_positives must be in [0, 1]
        for fop in diag.fraction_of_positives:
            self.assertGreaterEqual(fop, 0.0)
            self.assertLessEqual(fop, 1.0)
        # All mean predicted probs must be in [0, 1]
        for mpp in diag.mean_predicted_probability:
            self.assertGreaterEqual(mpp, 0.0)
            self.assertLessEqual(mpp, 1.0)

    def test_bin_counts_sum_to_total(self):
        y, probs = _synthetic_arrays(n=100, seed=5)
        result = assess_calibration(
            y,
            probs,
            partition="test",
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
            n_bins=5,
            min_samples_for_diagram=10,
        )
        if result.diagram_generated:
            self.assertEqual(sum(result.reliability_diagram.bin_counts), len(y))

    def test_uniform_strategy(self):
        result = self._run(strategy="uniform", min_samples_for_diagram=20)
        if result.diagram_generated:
            self.assertEqual(result.reliability_diagram.strategy, "uniform")

    def test_rejects_invalid_strategy(self):
        with self.assertRaisesRegex(CalibrationBlocked, "strategy must be"):
            self._run(strategy="kmeans")

    def test_rejects_synthetic_without_flag(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(CalibrationBlocked, "allow_synthetic"):
            assess_calibration(y, probs, partition="test", data_origin="synthetic_test_fixture")

    def test_rejects_unknown_data_origin(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(CalibrationBlocked, "Unrecognised data_origin"):
            assess_calibration(y, probs, partition="test", data_origin="fabricated")

    def test_rejects_empty_arrays(self):
        with self.assertRaisesRegex(CalibrationBlocked, "empty"):
            assess_calibration(
                np.array([], dtype=int),
                np.array([], dtype=float),
                partition="test",
                data_origin="synthetic_test_fixture",
                allow_synthetic=True,
            )

    def test_rejects_single_class(self):
        y = np.zeros(60, dtype=int)
        probs = np.full(60, 0.4)
        with self.assertRaisesRegex(CalibrationBlocked, "both class labels"):
            assess_calibration(
                y, probs, partition="test",
                data_origin="synthetic_test_fixture", allow_synthetic=True,
            )

    def test_rejects_out_of_range_probabilities(self):
        y = np.array([0, 1, 0, 1], dtype=int)
        probs = np.array([0.1, 1.2, 0.3, 0.8])
        with self.assertRaisesRegex(CalibrationBlocked, "outside \\[0, 1\\]"):
            assess_calibration(
                y, probs, partition="test",
                data_origin="synthetic_test_fixture", allow_synthetic=True,
            )

    def test_rejects_length_mismatch(self):
        y = np.array([0, 1, 0, 1], dtype=int)
        probs = np.array([0.1, 0.9, 0.4])
        with self.assertRaisesRegex(CalibrationBlocked, "length mismatch"):
            assess_calibration(
                y, probs, partition="test",
                data_origin="synthetic_test_fixture", allow_synthetic=True,
            )

    def test_to_dict_serialisable(self):
        result = self._run(min_samples_for_diagram=20)
        text = json.dumps(result.to_dict())
        parsed = json.loads(text)
        self.assertIn("brier_score", parsed)
        self.assertIn("partition", parsed)
        self.assertEqual(parsed["data_origin"], "synthetic_test_fixture")


class TestFitCalibrator(unittest.TestCase):
    def _make_bundle(self, method: str = "platt") -> CalibratorBundle:
        y, probs = _synthetic_arrays()
        return fit_calibrator(
            y,
            probs,
            method=method,
            fit_partition="validation",
            data_origin="synthetic_test_fixture",
            allow_synthetic=True,
        )

    def test_platt_calibrator_returns_bundle(self):
        bundle = self._make_bundle("platt")
        self.assertIsInstance(bundle, CalibratorBundle)
        self.assertEqual(bundle.method, "platt")
        self.assertEqual(bundle.fit_partition, "validation")

    def test_isotonic_calibrator_returns_bundle(self):
        bundle = self._make_bundle("isotonic")
        self.assertEqual(bundle.method, "isotonic")

    def test_rejects_invalid_method(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(CalibrationBlocked, "method must be"):
            fit_calibrator(
                y, probs, method="sigmoid",
                fit_partition="validation",
                data_origin="synthetic_test_fixture", allow_synthetic=True,
            )

    def test_rejects_test_as_fit_partition(self):
        """Fitting on the test set must be blocked."""
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(CalibrationBlocked, "fit_partition"):
            fit_calibrator(
                y, probs, method="platt",
                fit_partition="test",  # must be rejected
                data_origin="synthetic_test_fixture", allow_synthetic=True,
            )

    def test_rejects_synthetic_without_flag(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(CalibrationBlocked, "allow_synthetic"):
            fit_calibrator(
                y, probs, method="platt",
                fit_partition="validation",
                data_origin="synthetic_test_fixture",
            )


class TestApplyCalibrator(unittest.TestCase):
    def _bundle(self, method: str = "platt") -> CalibratorBundle:
        y, probs = _synthetic_arrays(seed=10)
        return fit_calibrator(
            y, probs, method=method,
            fit_partition="validation",
            data_origin="synthetic_test_fixture", allow_synthetic=True,
        )

    def test_apply_platt_returns_array_in_range(self):
        bundle = self._bundle("platt")
        new_probs = np.array([0.1, 0.4, 0.6, 0.9])
        calibrated = apply_calibrator(bundle, new_probs)
        self.assertEqual(calibrated.shape, new_probs.shape)
        self.assertTrue(np.all(calibrated >= 0.0))
        self.assertTrue(np.all(calibrated <= 1.0))

    def test_apply_isotonic_returns_array_in_range(self):
        bundle = self._bundle("isotonic")
        new_probs = np.array([0.2, 0.5, 0.8])
        calibrated = apply_calibrator(bundle, new_probs)
        self.assertTrue(np.all(calibrated >= 0.0))
        self.assertTrue(np.all(calibrated <= 1.0))

    def test_rejects_out_of_range_input(self):
        bundle = self._bundle()
        with self.assertRaisesRegex(CalibrationBlocked, "outside \\[0, 1\\]"):
            apply_calibrator(bundle, np.array([0.5, 1.5]))

    def test_rejects_non_1d_input(self):
        bundle = self._bundle()
        with self.assertRaisesRegex(CalibrationBlocked, "1-D"):
            apply_calibrator(bundle, np.array([[0.1, 0.9], [0.3, 0.7]]))

    def test_calibrated_probs_differ_from_raw(self):
        """Calibration should change at least some values."""
        bundle = self._bundle("platt")
        raw = np.linspace(0.1, 0.9, 20)
        calibrated = apply_calibrator(bundle, raw)
        # Not all values should be identical to raw
        self.assertFalse(np.allclose(raw, calibrated))


class TestSaveCalibrationProvenance(unittest.TestCase):
    def _make_metrics(self) -> CalibrationMetrics:
        y, probs = _synthetic_arrays()
        return assess_calibration(
            y, probs, partition="test",
            data_origin="synthetic_test_fixture", allow_synthetic=True,
            min_samples_for_diagram=20,
        )

    def test_writes_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calibration.json"
            result = save_calibration_provenance(self._make_metrics(), path)
            self.assertTrue(result.is_file())
            content = json.loads(result.read_text())
            self.assertIn("calibration_metrics", content)
            self.assertIn("clinical_warning", content)
            self.assertIn("leakage_note", content)

    def test_clinical_warning_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calibration.json"
            save_calibration_provenance(self._make_metrics(), path)
            content = json.loads(path.read_text())
            self.assertIn("not a clinically validated probability", content["clinical_warning"])

    def test_no_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calibration.json"
            path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(CalibrationBlocked, "already exists"):
                save_calibration_provenance(self._make_metrics(), path, overwrite=False)

    def test_overwrite_flag_replaces_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calibration.json"
            path.write_text("{}", encoding="utf-8")
            save_calibration_provenance(self._make_metrics(), path, overwrite=True)
            content = json.loads(path.read_text())
            self.assertIn("calibration_metrics", content)


class TestLeakagePrevention(unittest.TestCase):
    """Structural leakage-prevention tests for calibration module."""

    def test_calibrator_cannot_be_fitted_on_test(self):
        y, probs = _synthetic_arrays()
        with self.assertRaisesRegex(CalibrationBlocked, "fit_partition"):
            fit_calibrator(
                y, probs, method="platt",
                fit_partition="test",
                data_origin="synthetic_test_fixture", allow_synthetic=True,
            )

    def test_calibration_metrics_preserve_partition_label(self):
        """The partition label must pass through to the result unchanged."""
        y, probs = _synthetic_arrays()
        for partition in ("test", "validation"):
            result = assess_calibration(
                y, probs, partition=partition,
                data_origin="synthetic_test_fixture", allow_synthetic=True,
            )
            self.assertEqual(result.partition, partition)

    def test_provenance_contains_clinical_warning(self):
        y, probs = _synthetic_arrays()
        metrics = assess_calibration(
            y, probs, partition="test",
            data_origin="synthetic_test_fixture", allow_synthetic=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cal.json"
            save_calibration_provenance(metrics, path)
            content = json.loads(path.read_text())
            self.assertIn("clinical_warning", content)


class TestExtendedCalibrationMetrics(unittest.TestCase):
    def test_perfect_forecast_has_zero_ece_and_ideal_slope(self):
        rng = np.random.default_rng(0)
        p = rng.uniform(0.05, 0.95, size=4000)
        y = (rng.uniform(size=4000) < p).astype(int)
        m = assess_calibration(y, p, partition="validation",
                               data_origin="synthetic_test_fixture", allow_synthetic=True)
        self.assertLess(m.expected_calibration_error, 0.05)
        self.assertAlmostEqual(m.calibration_slope, 1.0, delta=0.15)
        self.assertAlmostEqual(m.calibration_intercept, 0.0, delta=0.15)
        self.assertGreater(m.brier_skill_score, 0.0)

    def test_overconfident_scores_have_slope_below_one(self):
        rng = np.random.default_rng(1)
        true_p = rng.uniform(0.2, 0.8, size=4000)
        y = (rng.uniform(size=4000) < true_p).astype(int)
        overconfident = np.clip((true_p - 0.5) * 2.0 + 0.5, 0.01, 0.99)
        m = assess_calibration(y, overconfident, partition="validation",
                               data_origin="synthetic_test_fixture", allow_synthetic=True)
        self.assertLess(m.calibration_slope, 0.8)

    def test_brier_matches_hand_computation(self):
        y = np.array([1, 0, 1, 0])
        p = np.array([0.8, 0.2, 0.6, 0.4])
        m = assess_calibration(y, p, partition="validation",
                               data_origin="synthetic_test_fixture", allow_synthetic=True)
        self.assertAlmostEqual(m.brier_score, np.mean([0.04, 0.04, 0.16, 0.16]))
        self.assertFalse(m.diagram_generated)  # sparse: no diagram
        self.assertIsNone(m.expected_calibration_error)

    def test_nan_and_single_class_blocked(self):
        with self.assertRaises(CalibrationBlocked):
            assess_calibration(np.array([0, 1]), np.array([np.nan, 0.5]), partition="v",
                               data_origin="synthetic_test_fixture", allow_synthetic=True)
        with self.assertRaises(CalibrationBlocked):
            assess_calibration(np.zeros(50, dtype=int), np.full(50, 0.3), partition="v",
                               data_origin="synthetic_test_fixture", allow_synthetic=True)

    def test_constant_scores_give_no_slope(self):
        y = np.array([0, 1] * 20)
        m = assess_calibration(y, np.full(40, 0.5), partition="v",
                               data_origin="synthetic_test_fixture", allow_synthetic=True)
        self.assertIsNone(m.calibration_slope)


class TestPartitionSeparation(unittest.TestCase):
    def test_no_calibrator_ok(self):
        check_partition_separation(calibrator_fit=None, threshold_selection="validation")

    def test_dedicated_calibration_partition_ok(self):
        check_partition_separation(calibrator_fit="calibration", threshold_selection="validation")

    def test_same_partition_for_calibrator_and_threshold_blocked(self):
        with self.assertRaises(CalibrationBlocked):
            check_partition_separation(calibrator_fit="validation", threshold_selection="validation")

    def test_test_partition_never_allowed(self):
        with self.assertRaises(CalibrationBlocked):
            check_partition_separation(calibrator_fit="test", threshold_selection="validation")
        with self.assertRaises(CalibrationBlocked):
            check_partition_separation(calibrator_fit=None, threshold_selection="test")

    def test_fit_calibrator_rejects_test_and_accepts_calibration(self):
        y, p = _synthetic_arrays()
        kw = dict(data_origin="synthetic_test_fixture", allow_synthetic=True)
        with self.assertRaises(CalibrationBlocked):
            fit_calibrator(y, p, fit_partition="test", **kw)
        bundle = fit_calibrator(y, p, fit_partition="calibration", **kw)
        out = apply_calibrator(bundle, p)
        self.assertTrue(((out >= 0) & (out <= 1)).all())


class TestProvenanceExtras(unittest.TestCase):
    def test_real_record_needs_model_identity_and_flags_not_clinical(self):
        y, p = _synthetic_arrays()
        m = assess_calibration(y, p, partition="test")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            with self.assertRaises(CalibrationBlocked):
                save_calibration_provenance(m, path)
            save_calibration_provenance(m, path, model_identity={"name": "m"})
            rec = json.loads(path.read_text())
            self.assertFalse(rec["is_clinically_calibrated_probability"])
            self.assertIsNone(rec["posthoc_calibrator"])


if __name__ == "__main__":
    unittest.main()
