"""Fairness wiring tests: train.py saves test predictions, run_fairness.py audits them.

Every dataset and report here is SYNTHETIC and exists only to exercise the software. None of the
numbers is a fairness finding about any model, population or NFHS-5 data.
"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

try:  # run from the project root as `python -m unittest discover -s tests`
    import test_train as _train_tests
except ImportError:  # pragma: no cover - `python -m unittest tests.test_run_fairness`
    from tests import test_train as _train_tests

from src.run_fairness import (
    REPORT_NAME,
    SYNTHETIC_STAMP,
    FairnessBlocked,
    load_verified_fairness_report,
    run_fairness,
)
from src.train import TrainingBlocked, load_training_plan, train_baselines


class FairnessWiringTests(unittest.TestCase):
    # Reuse the synthetic fixture from test_train without re-running its tests.
    _fixture = _train_tests.TrainTests._fixture
    _plan_dict = staticmethod(_train_tests.TrainTests._plan_dict)

    def _train(self, audit=("residence_demo",)):
        temporary, root, data_path, _, approval_path, _ = self._fixture()
        self.addCleanup(temporary.cleanup)
        plan = self._plan_dict()
        if audit is not None:
            plan["audit_group_columns"] = list(audit)
        approval_path.write_text(json.dumps(plan), encoding="utf-8")
        report = train_baselines(
            data_path,
            approval_path,
            output_root=root / "synthetic_test_artifacts",
            project_root=root,
            allow_synthetic_test=True,
        )
        run_dir = (root / "synthetic_test_artifacts" / report["artifact_path"]).parent
        return report, run_dir

    def _manifest_error(self, **changes):
        plan = self._plan_dict()
        plan.update(changes)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaises(TrainingBlocked) as caught:
                load_training_plan(path)
        return str(caught.exception)

    # ---- train.py side -------------------------------------------------------------------

    def test_training_saves_hashed_test_predictions_with_audit_groups_only(self):
        report, run_dir = self._train()
        info = report["test_predictions"]
        path = run_dir / info["file"]
        self.assertTrue(path.is_file())
        self.assertEqual(info["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        frame = pd.read_csv(path)
        self.assertEqual(
            list(frame.columns), ["test_position", "y_true", "score", "prediction", "audit__residence_demo"]
        )
        self.assertEqual(len(frame), report["split_record_counts"]["test"])
        self.assertEqual(info["rows"], len(frame))
        self.assertTrue(set(frame["audit__residence_demo"]) <= {"urban", "rural"})
        # Predictions use the validation-selected threshold; no survey identifiers are written.
        threshold = report["test_metrics"]["threshold"]
        self.assertTrue(((frame["score"] >= threshold).astype(int) == frame["prediction"]).all())
        self.assertFalse({"v001", "v002", "v003", "state_code"} & set(frame.columns))
        # The audit field is not a predictor.
        self.assertFalse(any("residence" in c for c in report["feature_schema"]["transformed_columns"]))

    def test_audit_columns_must_not_be_predictors_or_target_and_must_be_a_list(self):
        self.assertIn("must not be predictors", self._manifest_error(audit_group_columns=["age_demo"]))
        self.assertIn("target must not be", self._manifest_error(audit_group_columns=["target_demo"]))
        self.assertIn("distinct", self._manifest_error(audit_group_columns=["x", "x"]))
        self.assertIn("must be a list", self._manifest_error(audit_group_columns="residence_demo"))

    def test_missing_audit_column_blocks_training(self):
        # Caught by the verified-data loader (or train.py's own check); either way training stops.
        with self.assertRaisesRegex(TrainingBlocked, "not_in_data"):
            self._train(audit=("not_in_data",))

    # ---- run_fairness.py side ------------------------------------------------------------

    def test_synthetic_run_is_refused_without_explicit_opt_in(self):
        _, run_dir = self._train()
        with self.assertRaisesRegex(FairnessBlocked, "synthetic software test"):
            run_fairness(run_dir)
        self.assertFalse((run_dir / REPORT_NAME).exists())

    def test_synthetic_audit_is_stamped_and_counts_add_up(self):
        report, run_dir = self._train()
        audit = run_fairness(run_dir, allow_synthetic=True, min_group_size=5, n_bootstrap=50)
        self.assertEqual(audit["status"], "synthetic_software_test")
        self.assertEqual(audit["synthetic_warning"], SYNTHETIC_STAMP)
        self.assertEqual(audit["model_artifact_sha256"], report["artifact_sha256"])
        self.assertEqual(audit["threshold"], report["test_metrics"]["threshold"])
        groups = audit["results"]["residence_demo"]["groups"]
        self.assertEqual(sum(g["n"] for g in groups.values()), report["split_record_counts"]["test"])
        saved = json.loads((run_dir / REPORT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "synthetic_software_test")
        # A synthetic report is never shown on the dashboard.
        self.assertIsNone(load_verified_fairness_report(run_dir, json.loads((run_dir / "evaluation.json").read_text())))

    def test_tampered_or_inconsistent_predictions_are_refused(self):
        _, run_dir = self._train()
        path = run_dir / "test_predictions.csv"
        frame = pd.read_csv(path)
        frame.loc[0, "prediction"] = 1 - int(frame.loc[0, "prediction"])
        frame.to_csv(path, index=False)
        with self.assertRaisesRegex(FairnessBlocked, "checksum"):
            run_fairness(run_dir, allow_synthetic=True)
        # Even with the checksum updated, predictions that disagree with the threshold are refused.
        evaluation_path = run_dir / "evaluation.json"
        evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
        evaluation["test_predictions"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        evaluation_path.write_text(json.dumps(evaluation), encoding="utf-8")
        with self.assertRaisesRegex(FairnessBlocked, "threshold"):
            run_fairness(run_dir, allow_synthetic=True)

    def test_run_without_audit_columns_or_predictions_is_blocked(self):
        _, run_dir = self._train(audit=None)
        with self.assertRaisesRegex(FairnessBlocked, "no audit group columns"):
            run_fairness(run_dir, allow_synthetic=True)
        evaluation_path = run_dir / "evaluation.json"
        evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
        del evaluation["test_predictions"]
        evaluation_path.write_text(json.dumps(evaluation), encoding="utf-8")
        with self.assertRaisesRegex(FairnessBlocked, "saved no test predictions"):
            run_fairness(run_dir, allow_synthetic=True)
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaisesRegex(FairnessBlocked, "No evaluation.json"):
                run_fairness(empty)

    def test_dashboard_loader_requires_real_report_tied_to_the_same_run(self):
        # Hand-made records with the real-run status fields, used only to test the gate logic.
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            evaluation = {
                "status": "completed_verified_training",
                "data_origin": "verified_cleaned_individual",
                "artifact_sha256": "a" * 64,
                "test_predictions": {"sha256": "b" * 64},
            }
            report = {
                "status": "completed_verified_fairness_audit",
                "data_origin": "verified_cleaned_individual",
                "model_artifact_sha256": "a" * 64,
                "test_predictions_sha256": "b" * 64,
            }
            self.assertIsNone(load_verified_fairness_report(run_dir, evaluation))  # no report file yet
            (run_dir / REPORT_NAME).write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(load_verified_fairness_report(run_dir, evaluation), report)
            self.assertIsNone(load_verified_fairness_report(run_dir, {**evaluation, "artifact_sha256": "c" * 64}))
            self.assertIsNone(load_verified_fairness_report(run_dir, {**evaluation, "status": "synthetic_software_test"}))
            self.assertIsNone(load_verified_fairness_report(None, evaluation))
            (run_dir / REPORT_NAME).write_text("{not json", encoding="utf-8")
            self.assertIsNone(load_verified_fairness_report(run_dir, evaluation))


if __name__ == "__main__":
    unittest.main()
