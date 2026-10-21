"""Feature and provisional-label tests use temporary synthetic Stata fixtures only."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.features import (
    DEFAULT_PREDICTOR_SPECS,
    FeatureError,
    FeatureSpec,
    VerifiedCleanedData,
    build_predictive_features,
    construct_provisional_high_risk,
    load_verified_cleaned_data,
)


class FeatureTests(unittest.TestCase):
    def _synthetic_project(self):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        processed = root / "data" / "processed"
        processed.mkdir(parents=True)
        frame = pd.DataFrame(
            {
                "v000": ["IA7", "IA7", "IA7", "IA7"],
                "v001": [1, 1, 1, 1],
                "v002": [1, 1, 1, 1],
                "v003": [1, 2, 3, 4],
                "v453": [109, 120, 110, None],
                "v438": [1500, 1400, 1450, None],
                "v012": [20, 31, 28, 40],
                "v025": [1, 2, 1, 2],
                "v190": [1, 3, 4, 5],
                "education_demo": [1, 2, None, 9],
            }
        )
        path = processed / "synthetic_fixture.dta"
        frame.to_stata(path, write_index=False, version=118)
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        report = path.with_suffix(".dta.quality.json")
        report.write_text(
            json.dumps(
                {
                    "status": "completed_without_mutating_data",
                    "test_fixture": True,
                    "data_origin": "synthetic_test_fixture",
                    "output_file": "data/processed/synthetic_fixture.dta",
                    "output_sha256": checksum,
                    "output_size_bytes": path.stat().st_size,
                    "expected_v000_value": "IA7",
                    "survey_identity_match": True,
                    "input_record_count": len(frame),
                    "output_record_count": len(frame),
                }
            ),
            encoding="utf-8",
        )
        return temporary, root, path, report

    def test_loader_requires_provenance_and_expected_columns(self):
        temporary, root, path, report = self._synthetic_project()
        self.addCleanup(temporary.cleanup)
        with self.assertRaisesRegex(FeatureError, "test-fixture opt-in"):
            load_verified_cleaned_data(path, columns=["v453"], project_root=root)
        verified = load_verified_cleaned_data(
            path,
            columns=["v000", "v453"],
            project_root=root,
            allow_test_fixtures=True,
        )
        self.assertEqual(verified.expected_v000_value, "IA7")
        self.assertEqual(verified.data_origin, "synthetic_test_fixture")
        with self.assertRaisesRegex(FeatureError, "Requested feature columns are absent"):
            load_verified_cleaned_data(
                path,
                columns=["unknown_variable"],
                project_root=root,
                allow_test_fixtures=True,
            )

    def test_missing_or_tampered_provenance_is_rejected(self):
        temporary, root, path, report_path = self._synthetic_project()
        self.addCleanup(temporary.cleanup)
        with self.assertRaisesRegex(FeatureError, "provenance report not found"):
            load_verified_cleaned_data(
                path,
                quality_report_path=root / "missing.json",
                columns=["v453"],
                project_root=root,
                allow_test_fixtures=True,
            )
        contents = bytearray(path.read_bytes())
        contents[-1] ^= 1
        path.write_bytes(contents)
        with self.assertRaisesRegex(FeatureError, "checksum does not match"):
            load_verified_cleaned_data(
                path,
                quality_report_path=report_path,
                columns=["v453"],
                project_root=root,
                allow_test_fixtures=True,
            )

    def test_no_default_predictors_and_sensitive_or_leaky_fields_are_blocked(self):
        temporary, root, path, _ = self._synthetic_project()
        self.addCleanup(temporary.cleanup)
        verified = load_verified_cleaned_data(
            path,
            columns=["v025", "v453", "education_demo"],
            project_root=root,
            allow_test_fixtures=True,
        )
        self.assertEqual(DEFAULT_PREDICTOR_SPECS, ())
        with self.assertRaisesRegex(FeatureError, "No non-sensitive predictive variables"):
            build_predictive_features(verified, allow_test_fixtures=True)
        for column in ("v025", "v453", "high_risk"):
            spec = FeatureSpec(
                source_column=column,
                kind="numeric",
                mapping_reference="synthetic fixture specification",
                provenance_status="synthetic_test_fixture",
            )
            with self.subTest(column=column), self.assertRaises(FeatureError):
                build_predictive_features(verified, [spec], allow_test_fixtures=True)

    def test_numeric_and_categorical_transformations_preserve_missingness(self):
        synthetic = VerifiedCleanedData(
            frame=pd.DataFrame({"education_demo": [1, None, 9], "continuous_demo": [3.0, None, 5.0]}),
            source_path=Path("synthetic_fixture.dta"),
            source_sha256="a" * 64,
            expected_v000_value="IA7",
            data_origin="synthetic_test_fixture",
        )
        specs = [
            FeatureSpec(
                source_column="education_demo",
                kind="categorical",
                categories=("1", "2"),
                mapping_reference="synthetic test fixture only",
                provenance_status="synthetic_test_fixture",
            ),
            FeatureSpec(
                source_column="continuous_demo",
                kind="numeric",
                mapping_reference="synthetic test fixture only",
                provenance_status="synthetic_test_fixture",
            ),
        ]
        features = build_predictive_features(synthetic, specs, allow_test_fixtures=True)
        self.assertEqual(features.loc[0, "education_demo__1"], 1.0)
        self.assertTrue(pd.isna(features.loc[1, "education_demo__1"]))
        self.assertTrue(pd.isna(features.loc[2, "education_demo__1"]))
        self.assertTrue(pd.isna(features.loc[1, "continuous_demo"]))
        self.assertEqual(features.attrs["imputation_applied"], False)
        self.assertEqual(features.attrs["data_origin"], "synthetic_test_fixture")

    def test_invalid_numeric_feature_is_not_silently_coerced(self):
        synthetic = VerifiedCleanedData(
            frame=pd.DataFrame({"numeric_demo": [1, "not-a-number"]}),
            source_path=Path("synthetic_fixture.dta"),
            source_sha256="b" * 64,
            expected_v000_value="IA7",
            data_origin="synthetic_test_fixture",
        )
        spec = FeatureSpec(
            source_column="numeric_demo",
            kind="numeric",
            mapping_reference="synthetic test fixture only",
            provenance_status="synthetic_test_fixture",
        )
        with self.assertRaisesRegex(FeatureError, "non-numeric values"):
            build_predictive_features(synthetic, [spec], allow_test_fixtures=True)

    def test_supported_individual_criteria_and_unknown_composite_behavior(self):
        temporary, root, path, _ = self._synthetic_project()
        self.addCleanup(temporary.cleanup)
        verified = load_verified_cleaned_data(
            path,
            columns=["v453", "v438"],
            project_root=root,
            allow_test_fixtures=True,
        )
        eligible = pd.Series([True, True, True, True], index=verified.frame.index, dtype="boolean")
        labels = construct_provisional_high_risk(
            verified,
            eligible_population=eligible,
            criterion_validity={
                "hemoglobin_below_11_g_dl": pd.Series([True, True, True, True], index=verified.frame.index, dtype="boolean"),
                "maternal_height_below_145_cm": pd.Series([True, True, True, True], index=verified.frame.index, dtype="boolean"),
            },
            allow_test_fixtures=True,
        )
        self.assertTrue(bool(labels.loc[0, "high_risk"]))
        self.assertEqual(labels.loc[0, "hemoglobin_below_11_g_dl_audit"], "TRIGGERED")
        self.assertTrue(bool(labels.loc[1, "high_risk"]))
        self.assertEqual(labels.loc[1, "maternal_height_below_145_cm_audit"], "TRIGGERED")
        self.assertTrue(pd.isna(labels.loc[2, "high_risk"]))
        self.assertEqual(labels.loc[2, "hemoglobin_below_11_g_dl_audit"], "OBSERVED_NOT_TRIGGERED")
        self.assertTrue(pd.isna(labels.loc[3, "high_risk"]))
        self.assertIn("birth_interval_under_24_months", labels.attrs["unresolved_criteria"])
        audit = json.loads(labels.loc[2, "criteria_audit"])
        self.assertEqual(audit["birth_interval_under_24_months"]["status"], "UNRESOLVED")
        self.assertIn("not a medical diagnosis", labels.attrs["clinical_warning"])

    def test_missing_required_label_columns_and_unknown_eligibility_are_safe(self):
        synthetic = VerifiedCleanedData(
            frame=pd.DataFrame({"v453": [100]}),
            source_path=Path("synthetic_fixture.dta"),
            source_sha256="c" * 64,
            expected_v000_value="IA7",
            data_origin="synthetic_test_fixture",
        )
        with self.assertRaisesRegex(FeatureError, "require columns: v438"):
            construct_provisional_high_risk(
                synthetic,
                eligible_population=pd.Series([True]),
                criterion_validity={},
                allow_test_fixtures=True,
            )

        complete = VerifiedCleanedData(
            frame=pd.DataFrame({"v453": [100], "v438": [1400]}),
            source_path=Path("synthetic_fixture.dta"),
            source_sha256="d" * 64,
            expected_v000_value="IA7",
            data_origin="synthetic_test_fixture",
        )
        labels = construct_provisional_high_risk(
            complete,
            eligible_population=pd.Series([pd.NA], dtype="boolean"),
            criterion_validity={
                "hemoglobin_below_11_g_dl": pd.Series([pd.NA], dtype="boolean"),
                "maternal_height_below_145_cm": pd.Series([pd.NA], dtype="boolean"),
            },
            allow_test_fixtures=True,
        )
        self.assertTrue(pd.isna(labels.loc[0, "high_risk"]))
        self.assertEqual(labels.loc[0, "hemoglobin_below_11_g_dl_audit"], "ELIGIBILITY_UNKNOWN")

    def test_unknown_measurement_validity_keeps_criterion_unknown(self):
        synthetic = VerifiedCleanedData(
            frame=pd.DataFrame({"v453": [120], "v438": [1500]}),
            source_path=Path("synthetic_fixture.dta"),
            source_sha256="f" * 64,
            expected_v000_value="IA7",
            data_origin="synthetic_test_fixture",
        )
        validity = {
            "hemoglobin_below_11_g_dl": pd.Series([pd.NA], dtype="boolean"),
            "maternal_height_below_145_cm": pd.Series([True], dtype="boolean"),
        }
        labels = construct_provisional_high_risk(
            synthetic,
            eligible_population=pd.Series([True], dtype="boolean"),
            criterion_validity=validity,
            allow_test_fixtures=True,
        )
        self.assertTrue(pd.isna(labels.loc[0, "high_risk"]))
        self.assertEqual(labels.loc[0, "hemoglobin_below_11_g_dl_audit"], "MEASUREMENT_VALIDITY_UNKNOWN")


if __name__ == "__main__":
    unittest.main()
