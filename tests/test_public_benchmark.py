"""Public-benchmark pipeline tests. All data here is SYNTHETIC (same columns as the UCI file, invented values)."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src import public_benchmark as pb


def synthetic_frame(n=360, seed=1):
    rng = np.random.default_rng(seed)
    age = rng.integers(15, 45, n)
    sbp = rng.normal(118, 18, n).round()
    dbp = (sbp * 0.65 + rng.normal(0, 6, n)).round()
    bs = rng.normal(7, 2.5, n).clip(3, 19).round(1)
    temp = rng.choice([98.0, 98.6, 99.0, 100.0, 101.0], n)
    hr = rng.integers(60, 95, n)
    risk_score = (sbp - 118) / 18 + (bs - 7) / 2.5 + rng.normal(0, 0.8, n)
    level = np.where(risk_score > 1.0, "high risk", np.where(risk_score > -0.3, "mid risk", "low risk"))
    return pd.DataFrame({"Age": age, "SystolicBP": sbp, "DiastolicBP": dbp, "BS": bs, "BodyTemp": temp,
                         "HeartRate": hr, "RiskLevel": level})


class PublicBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _csv(self, frame, name="Maternal Health Risk Data Set.csv", folder=None):
        folder = folder or self.root
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        frame.to_csv(path, index=False)
        return path

    # ---- validation ----------------------------------------------------------------------

    def test_schema_labels_and_numbers_are_checked_strictly(self):
        bad_cols = synthetic_frame().rename(columns={"BS": "BloodSugar"})
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "Unexpected columns"):
            pb.load_and_validate(self._csv(bad_cols, "a.csv"))
        bad_label = synthetic_frame()
        bad_label.loc[0, "RiskLevel"] = "very high"
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "Unknown RiskLevel"):
            pb.load_and_validate(self._csv(bad_label, "b.csv"))
        bad_num = synthetic_frame().astype({"HeartRate": object})
        bad_num.loc[3, "HeartRate"] = "n/a"
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "non-numeric"):
            pb.load_and_validate(self._csv(bad_num, "c.csv"))

    def test_exact_duplicates_are_removed_and_counted_before_splitting(self):
        frame = synthetic_frame(100)
        doubled = pd.concat([frame, frame.iloc[:7]], ignore_index=True)
        data, quality = pb.load_and_validate(self._csv(doubled))
        self.assertEqual(quality["rows_in_file"], len(frame) + 7)
        self.assertEqual(quality["exact_duplicate_rows_removed"], 7 + int(frame.duplicated().sum()))
        self.assertFalse(data.duplicated().any())

    def test_dataset_discovery_requires_exactly_one_matching_csv(self):
        folder = self.root / "public"
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "No UCI"):
            pb.find_dataset(folder)
        self._csv(pd.DataFrame({"x": [1]}), "other.csv", folder)
        path = self._csv(synthetic_frame(), folder=folder)
        self.assertEqual(pb.find_dataset(folder), path)
        self._csv(synthetic_frame(), "copy.csv", folder)
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "More than one"):
            pb.find_dataset(folder)

    def test_provenance_is_recorded_once_and_a_changed_file_is_refused(self):
        path = self._csv(synthetic_frame())
        record = pb.record_provenance(path)
        self.assertEqual(record["licence"], "CC BY 4.0")
        self.assertEqual(pb.record_provenance(path)["sha256"], record["sha256"])
        self._csv(synthetic_frame(seed=2))
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "changed since"):
            pb.record_provenance(path)

    # ---- end to end (synthetic) ------------------------------------------------------------

    def test_synthetic_run_is_isolated_labelled_and_complete(self):
        out = self.root / "out"
        report = pb.run_benchmark(self._csv(synthetic_frame()), output_root=out, allow_synthetic=True)
        self.assertEqual(report["status"], "synthetic_software_test")
        self.assertIn("SYNTHETIC", report["banner"])
        self.assertEqual(set(report["validation_model_selection"]), {"logistic_regression", "xgboost"})
        self.assertEqual(report["test_metrics"]["threshold"],
                         report["validation_model_selection"][report["selected_model"]]["threshold"])
        counts = report["split"]["counts"]
        self.assertEqual(sum(counts.values()), report["data_quality"]["rows_used"])
        self.assertEqual(set(report["shap_global_mean_abs"]), set(pb.FEATURES))
        self.assertEqual(set(report["fairness_by_age_band"]["groups"]), {"<20", "20-34", "35+"})
        run_dir = Path(report["run_directory"])
        preds = pd.read_csv(run_dir / "test_predictions_with_shap.csv")
        self.assertEqual(len(preds), counts["test"])
        self.assertTrue(((preds["score"] >= report["test_metrics"]["threshold"]).astype(int) == preds["prediction"]).all())
        # A synthetic run is never picked up as a benchmark result.
        self.assertEqual(pb.load_latest_benchmark(out), (None, None))

    def test_output_location_rules(self):
        path = self._csv(synthetic_frame())
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "must not be written under models/"):
            pb.run_benchmark(path, output_root=pb.OUTPUT_DIR / "x", allow_synthetic=True)
        with self.assertRaisesRegex(pb.BenchmarkBlocked, "under the ignored models/"):
            pb.run_benchmark(path, output_root=self.root / "elsewhere")

    def test_dashboard_loader_checks_status_and_checksums(self):
        out = self.root / "out"
        report = pb.run_benchmark(self._csv(synthetic_frame()), output_root=out, allow_synthetic=True)
        run_dir = Path(report["run_directory"])
        report_path = run_dir / "benchmark_report.json"
        saved = json.loads(report_path.read_text(encoding="utf-8"))
        # Relabel the synthetic run as a public run only to exercise the loader's gate logic.
        saved.update(status="completed_public_benchmark", data_origin=pb.PUBLIC_ORIGIN)
        report_path.write_text(json.dumps(saved), encoding="utf-8")
        loaded, where = pb.load_latest_benchmark(out)
        self.assertEqual(where, run_dir)
        (run_dir / saved["artifact_path"]).write_bytes(b"tampered")
        self.assertEqual(pb.load_latest_benchmark(out), (None, None))

    def test_xgboost_shap_values_add_up_to_the_model_margin(self):
        frame = synthetic_frame()
        x, y = frame[list(pb.FEATURES)], frame["RiskLevel"].eq("high risk").astype(int).to_numpy()
        model = pb._models(y, 7)["xgboost"].fit(x, y)
        values = pb._shap("xgboost", model, x, x.iloc[:20])
        self.assertEqual(values.shape, (20, len(pb.FEATURES)))
        import xgboost
        booster = model.get_booster()
        margin = booster.predict(xgboost.DMatrix(x.iloc[:20]), output_margin=True)
        bias = booster.predict(xgboost.DMatrix(x.iloc[:20]), pred_contribs=True)[:, -1]
        np.testing.assert_allclose(values.sum(axis=1) + bias, margin, rtol=1e-4, atol=1e-4)

    def test_summary_is_generated_from_the_report(self):
        report = pb.run_benchmark(self._csv(synthetic_frame()), output_root=self.root / "o", allow_synthetic=True)
        text = pb.summary_markdown(report)
        self.assertIn("SYNTHETIC", text)
        self.assertIn(f"{report['test_metrics']['recall']:.3f}", text)
        self.assertIn(f"{report['data_quality']['exact_duplicate_rows_removed']} exact duplicates removed", text)

    def test_age_bands(self):
        self.assertEqual([pb.age_band(a) for a in (15, 19.9, 20, 34, 35, 50)], ["<20", "<20", "20-34", "20-34", "35+", "35+"])


if __name__ == "__main__":
    unittest.main()
