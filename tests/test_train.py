"""Training tests use temporary synthetic Stata fixtures, never real survey findings."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.features import FeatureSpec
from src.explain import ExplanationBlocked, load_verified_model_bundle
from src.train import (
    TrainingBlocked,
    TrainingPlan,
    _label_target,
    _select_threshold,
    _split_by_group,
    load_training_plan,
    train_baselines,
)


class TrainTests(unittest.TestCase):
    def _fixture(self):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        processed = root / "data" / "processed"
        processed.mkdir(parents=True)
        rows = []
        for group_number in range(24):
            group = f"STATE_{group_number:02d}"
            for within_group in range(10):
                index = group_number * 10 + within_group
                rows.append(
                    {
                        "v000": "IA7",
                        "v001": group_number + 1,
                        "v002": 1,
                        "v003": within_group + 1,
                        "target_demo": int(within_group % 2 == 0),
                        "state_code": group,
                        "age_demo": float(18 + (index % 23)),
                        "education_demo": None if index % 17 == 0 else str(index % 3),
                        "post_outcome_demo": 1000 + index,
                        # Synthetic audit-only field for the fairness wiring tests.
                        "residence_demo": "urban" if within_group % 3 == 0 else "rural",
                    }
                )
        # Include some unknown labels; training must exclude and report them, not recode them.
        for index in (4, 25, 66, 127):
            rows[index]["target_demo"] = None
        frame = pd.DataFrame(rows)
        data_path = processed / "synthetic_fixture.dta"
        frame.to_stata(data_path, write_index=False, version=118)
        checksum = hashlib.sha256(data_path.read_bytes()).hexdigest()
        quality_path = data_path.with_suffix(".dta.quality.json")
        quality_path.write_text(
            json.dumps(
                {
                    "status": "completed_without_mutating_data",
                    "test_fixture": True,
                    "data_origin": "synthetic_test_fixture",
                    "output_file": "data/processed/synthetic_fixture.dta",
                    "output_sha256": checksum,
                    "output_size_bytes": data_path.stat().st_size,
                    "source_file": "synthetic_fixture.dta",
                    "source_sha256": checksum,
                    "expected_v000_value": "IA7",
                    "survey_identity_match": True,
                    "input_record_count": len(frame),
                    "output_record_count": len(frame),
                }
            ),
            encoding="utf-8",
        )
        approval_path = root / "synthetic_training_approval.json"
        approval_path.write_text(json.dumps(self._plan_dict()), encoding="utf-8")
        return temporary, root, data_path, quality_path, approval_path, frame

    @staticmethod
    def _plan_dict():
        return {
            "approval_status": "approved",
            "approval_reference": "synthetic software-test fixture only",
            "approved_by": "unit-test fixture",
            "prediction_time": "synthetic test only",
            "target_column": "target_demo",
            "positive_label": "1",
            "negative_label": "0",
            "label_definition_reference": "synthetic test only; not a clinical label",
            "label_is_complete": True,
            "label_is_clinically_reviewed": True,
            "group_column": "state_code",
            "group_type": "state",
            "group_definition_reference": "synthetic groups for split test only",
            "features": [
                {
                    "source_column": "age_demo",
                    "kind": "numeric",
                    "mapping_reference": "synthetic test-only field",
                    "provenance_status": "synthetic_test_fixture",
                },
                {
                    "source_column": "education_demo",
                    "kind": "categorical",
                    "categories": ["0", "1", "2"],
                    "mapping_reference": "synthetic test-only field",
                    "provenance_status": "synthetic_test_fixture",
                },
            ],
            "min_precision_for_threshold": 0.25,
            "random_seed": 73,
            "test_fraction": 0.2,
            "validation_fraction_of_remaining": 0.25,
            "allow_synthetic_test": True,
        }

    def test_missing_dataset_and_manifest_block_cleanly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(TrainingBlocked, "manifest not found"):
                train_baselines(root / "missing.dta", root / "missing_approval.json", project_root=root)

    def test_missing_approved_target_column_is_blocked(self):
        temporary, root, data_path, _, approval_path, _ = self._fixture()
        self.addCleanup(temporary.cleanup)
        plan = self._plan_dict()
        plan["target_column"] = "unavailable_target"
        approval_path.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaisesRegex(TrainingBlocked, "Requested feature columns are absent"):
            train_baselines(
                data_path,
                approval_path,
                output_root=root / "test_artifacts",
                project_root=root,
                allow_synthetic_test=True,
            )

    def test_unapproved_or_incomplete_plan_is_blocked(self):
        raw = self._plan_dict()
        raw["approval_status"] = "draft"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approval.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(TrainingBlocked, "not explicitly approved"):
                load_training_plan(path)
        raw["approval_status"] = "approved"
        raw["label_is_complete"] = False
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approval.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(TrainingBlocked, "complete, clinically reviewed"):
                load_training_plan(path)

    def test_invalid_target_values_are_not_coerced(self):
        plan = TrainingPlan(**{**self._plan_dict(), "features": tuple(FeatureSpec(**item) for item in self._plan_dict()["features"])})
        with self.assertRaisesRegex(TrainingBlocked, "undocumented values"):
            _label_target(pd.Series([0, 1, 2]), plan)

    def test_group_split_is_reproducible_and_disjoint(self):
        labels = pd.Series([index % 2 for index in range(240)])
        groups = pd.Series([f"state_{index // 10}" for index in range(240)])
        split_one = _split_by_group(
            labels,
            groups,
            random_seed=73,
            test_fraction=0.2,
            validation_fraction_of_remaining=0.25,
        )
        split_two = _split_by_group(
            labels,
            groups,
            random_seed=73,
            test_fraction=0.2,
            validation_fraction_of_remaining=0.25,
        )
        for first, second in zip(split_one[:3], split_two[:3]):
            np.testing.assert_array_equal(first, second)
        memberships = [set(groups.iloc[indices]) for indices in split_one[:3]]
        self.assertFalse(memberships[0] & memberships[1])
        self.assertFalse(memberships[0] & memberships[2])
        self.assertFalse(memberships[1] & memberships[2])

    def test_threshold_uses_validation_metrics_and_recall_precision_floor(self):
        selection = _select_threshold(
            np.array([0, 0, 1, 1]),
            np.array([0.1, 0.4, 0.6, 0.9]),
            minimum_precision=0.5,
        )
        self.assertGreaterEqual(selection["validation_precision"], 0.5)
        self.assertIn("threshold", selection)
        with self.assertRaisesRegex(TrainingBlocked, "No validation threshold"):
            _select_threshold(
                np.array([0, 0, 1, 1]),
                np.array([0.1, 0.4, 0.6, 0.9]),
                minimum_precision=1.01,
            )

    def test_recall_target_selection_and_unreachable_target(self):
        y = np.array([0, 0, 0, 0, 1, 1, 1, 1])
        p = np.array([0.1, 0.2, 0.3, 0.6, 0.4, 0.7, 0.8, 0.9])
        selection = _select_threshold(y, p, minimum_precision=0.0, minimum_recall=0.75)
        self.assertGreaterEqual(selection["validation_recall"], 0.75)
        with self.assertRaisesRegex(TrainingBlocked, "recall target"):
            _select_threshold(y, p, minimum_precision=0.9, minimum_recall=1.0)

    def test_end_to_end_synthetic_training_is_isolated_and_labelled(self):
        temporary, root, data_path, _, approval_path, source_frame = self._fixture()
        self.addCleanup(temporary.cleanup)
        test_artifacts = root / "synthetic_test_artifacts"
        import src.train as train_module

        original_evaluate = train_module._evaluate_test
        original_select_threshold = train_module._select_threshold
        evaluated_thresholds = []
        threshold_selection_lengths = []

        def capture_test_evaluation(y_test, probabilities, threshold):
            evaluated_thresholds.append(threshold)
            return original_evaluate(y_test, probabilities, threshold)

        def capture_threshold_selection(y_validation, probabilities, *, minimum_precision):
            threshold_selection_lengths.append(len(y_validation))
            return original_select_threshold(
                y_validation,
                probabilities,
                minimum_precision=minimum_precision,
            )

        with (
            patch("src.train._evaluate_test", side_effect=capture_test_evaluation),
            patch("src.train._select_threshold", side_effect=capture_threshold_selection),
        ):
            report = train_baselines(
                data_path,
                approval_path,
                output_root=test_artifacts,
                project_root=root,
                allow_synthetic_test=True,
            )
        self.assertEqual(report["status"], "synthetic_software_test")
        self.assertIn("not SakhiSetu/NFHS findings", report["synthetic_warning"])
        self.assertEqual(report["unknown_label_exclusions"], 4)
        self.assertEqual(len(evaluated_thresholds), 1)
        self.assertEqual(report["test_metrics"]["threshold"], evaluated_thresholds[0])
        self.assertEqual(len(threshold_selection_lengths), 2)
        self.assertTrue(
            all(length == report["split_record_counts"]["validation"] for length in threshold_selection_lengths)
        )
        self.assertEqual(report["test_metrics"]["test_has_both_classes"], True)
        self.assertEqual(report["selected_threshold_source"].split(";")[0], "validation data only")
        self.assertNotIn("post_outcome_demo", report["feature_schema"]["transformed_columns"])
        artifact_path = test_artifacts / Path(report["artifact_path"])
        self.assertTrue(artifact_path.is_file())
        self.assertTrue((artifact_path.parent / "evaluation.json").is_file())
        threshold_record = json.loads((artifact_path.parent / "threshold_provenance.json").read_text())
        self.assertEqual(threshold_record["threshold_sweep"]["partition"], "validation")
        self.assertEqual(threshold_record["threshold_sweep"]["data_origin"], "synthetic_test_fixture")
        self.assertEqual(threshold_record["model_identity"]["artifact_sha256"], report["artifact_sha256"])
        self.assertEqual(
            threshold_record["threshold_sweep"]["selected"]["threshold"], report["test_metrics"]["threshold"]
        )
        calibration_record = json.loads((artifact_path.parent / "calibration_provenance.json").read_text())
        self.assertFalse(calibration_record["is_clinically_calibrated_probability"])
        self.assertIsNone(calibration_record["posthoc_calibrator"])
        self.assertEqual(report["split_record_counts"]["train"] + report["split_record_counts"]["validation"] + report["split_record_counts"]["test"], len(source_frame) - 4)
        import joblib

        fitted_model = joblib.load(artifact_path)
        numeric_imputer = fitted_model.named_steps["preprocess"].named_transformers_["numeric"].named_steps["imputer"]
        train_groups = set(report["split_method"]["train_groups"])
        known_train = source_frame[
            source_frame["state_code"].isin(train_groups) & source_frame["target_demo"].notna()
        ]
        self.assertEqual(numeric_imputer.statistics_[0], known_train["age_demo"].median())

    def test_real_training_rejects_synthetic_fixture_and_no_data_is_blocked(self):
        temporary, root, data_path, _, approval_path, _ = self._fixture()
        self.addCleanup(temporary.cleanup)
        with self.assertRaisesRegex(TrainingBlocked, "explicit test opt-in"):
            train_baselines(data_path, approval_path, project_root=root)
        with tempfile.TemporaryDirectory() as directory:
            missing_root = Path(directory)
            (missing_root / "data" / "processed").mkdir(parents=True)
            approval = missing_root / "approval.json"
            approval.write_text(json.dumps(self._plan_dict()), encoding="utf-8")
            with self.assertRaisesRegex(TrainingBlocked, "Verified training input unavailable"):
                train_baselines(
                    missing_root / "data" / "processed" / "missing.dta",
                    approval,
                    project_root=missing_root,
                    allow_synthetic_test=True,
                )

    def test_sensitive_and_post_outcome_predictors_are_blocked(self):
        plan = self._plan_dict()
        plan["features"] = [
            {
                "source_column": "v453",
                "kind": "numeric",
                "mapping_reference": "documented test mapping",
                "provenance_status": "verified",
            }
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approval.json"
            path.write_text(json.dumps(plan), encoding="utf-8")
            loaded = load_training_plan(path)
            self.assertEqual(loaded.features[0].source_column, "v453")
        # Feature eligibility is enforced by the existing feature builder before fitting.
        from src.features import FeatureError, VerifiedCleanedData, build_predictive_features

        data = VerifiedCleanedData(
            frame=pd.DataFrame({"v453": [100]}),
            source_path=Path("synthetic.dta"),
            source_sha256="e" * 64,
            expected_v000_value="IA7",
            data_origin="verified_cleaned_individual",
        )
        spec = FeatureSpec("v453", "numeric", "test mapping", "verified")
        with self.assertRaises(FeatureError):
            build_predictive_features(data, [spec])

    def test_shap_bundle_loader_rejects_synthetic_model_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / "synthetic.joblib"
            artifact.write_bytes(b"synthetic fixture artifact")
            report = root / "evaluation.json"
            report.write_text(
                json.dumps(
                    {
                        "status": "synthetic_software_test",
                        "data_origin": "synthetic_test_fixture",
                        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ExplanationBlocked, "verified real-data model"):
                load_verified_model_bundle(artifact, report)


if __name__ == "__main__":
    unittest.main()
