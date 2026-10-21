"""Cleaning tests use temporary synthetic Stata files, never real survey data."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src import config
from src.clean_data import CleaningError, clean_ir_dataset
from src.validate_data import save_validation_provenance, validate_ir_file


class CleanDataTests(unittest.TestCase):
    def _temporary_project(self):
        return tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT)

    def _write_synthetic_ir(
        self,
        project_root: Path,
        *,
        v000: str = "IA7",
        include_required: bool = True,
        residence_codes: list[int] | None = None,
        ages: list[int] | None = None,
    ):
        try:
            import pandas as pd
        except ImportError as error:
            self.skipTest(f"Cleaning tests need pandas from the project environment: {error}")

        raw_dir = project_root / "data" / "raw" / "individual"
        raw_dir.mkdir(parents=True, exist_ok=True)
        data = {
            "v000": [v000, v000, v000, v000],
            "v001": [101, 101, 102, 101],
            "v002": [1, 1, 1, 1],
            "v003": [1, 1, 1, 1],
            "v012": ages if ages is not None else [24, 31, 35, 24],
            "v025": residence_codes if residence_codes is not None else [1, 2, 1, 1],
            "v190": [1, 3, 5, 1],
            "v453": [120, None, 9999, 120],
            "v208": [1, 0, 2, 1],
            "m19": [9996, 2500, 3000, 9996],
        }
        if not include_required:
            data.pop("v208")
        frame = pd.DataFrame(data)
        input_path = raw_dir / "synthetic_fixture.dta"
        frame.to_stata(
            input_path,
            write_index=False,
            version=118,
            value_labels={
                "v025": {1: "Urban", 2: "Rural"},
                "v190": {1: "Poorest", 3: "Middle", 5: "Richest"},
            },
        )
        sidecar = input_path.with_suffix(".dta.provenance.json")
        validation = validate_ir_file(
            input_path,
            expected_v000_value="IA7",
            minimum_size_bytes=1,
        )
        save_validation_provenance(validation, sidecar)
        return input_path, sidecar

    def test_missing_input_fails_without_creating_processed_output(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path = root / "data/raw/individual/missing.dta"
            output_path = root / "data/processed/cleaned.dta"
            with self.assertRaisesRegex(CleaningError, "does not exist"):
                clean_ir_dataset(input_path, output_path, project_root=root)
            self.assertFalse(output_path.exists())
            self.assertFalse(output_path.parent.exists())

    def test_invalid_survey_identifier_is_rejected(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path, _ = self._write_synthetic_ir(root, v000="ZZ7")
            output_path = root / "data/processed/cleaned.dta"
            with self.assertRaisesRegex(CleaningError, "not verified"):
                clean_ir_dataset(
                    input_path,
                    output_path,
                    provenance_path=input_path.with_suffix(".dta.provenance.json"),
                    project_root=root,
                    minimum_size_bytes=1,
                )
            self.assertFalse(output_path.exists())

    def test_missing_required_column_stops_before_output(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path, sidecar = self._write_synthetic_ir(root, include_required=False)
            output_path = root / "data/processed/cleaned.dta"
            with self.assertRaisesRegex(CleaningError, "Required mapped columns are missing: v208"):
                clean_ir_dataset(
                    input_path,
                    output_path,
                    provenance_path=sidecar,
                    project_root=root,
                    minimum_size_bytes=1,
                )
            self.assertFalse(output_path.exists())

    def test_reports_duplicates_missingness_and_recent_births_without_filtering(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path, sidecar = self._write_synthetic_ir(root)
            original_bytes = input_path.read_bytes()
            original_hash = hashlib.sha256(original_bytes).hexdigest()
            output_path = root / "data/processed/cleaned.dta"
            report = clean_ir_dataset(
                input_path,
                output_path,
                provenance_path=sidecar,
                expected_v000_value="IA7",
                project_root=root,
                minimum_size_bytes=1,
                chunk_size=2,
            )
            quality_path = output_path.with_suffix(".dta.quality.json")
            self.assertTrue(output_path.is_file())
            self.assertTrue(quality_path.is_file())
            self.assertEqual(report["input_record_count"], 4)
            self.assertEqual(report["output_record_count"], 4)
            self.assertEqual(report["duplicate_respondent_key_rows"], 2)
            self.assertEqual(report["duplicate_full_row_hashes"], 1)
            self.assertEqual(report["missing_value_counts"]["v453"], 1)
            self.assertEqual(report["recent_birth_candidate_records_v208_gt_zero"], 3)
            self.assertFalse(report["recent_birth_filter_applied"])
            self.assertEqual(output_path.read_bytes(), original_bytes)
            self.assertEqual(hashlib.sha256(input_path.read_bytes()).hexdigest(), original_hash)
            self.assertEqual(report["source_sha256"], report["output_sha256"])
            import pyreadstat

            cleaned, _ = pyreadstat.read_dta(output_path, usecols=["m19"])
            self.assertEqual(cleaned["m19"].tolist(), [9996, 2500, 3000, 9996])
            self.assertEqual(
                report["categorical_code_review"]["v025"]["status"],
                "checked against embedded Stata value labels",
            )

    def test_output_must_be_inside_processed_and_existing_output_is_not_overwritten(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path, sidecar = self._write_synthetic_ir(root)
            outside_path = root / "elsewhere" / "cleaned.dta"
            with self.assertRaisesRegex(CleaningError, "must be inside"):
                clean_ir_dataset(
                    input_path,
                    outside_path,
                    provenance_path=sidecar,
                    project_root=root,
                    minimum_size_bytes=1,
                )
            output_path = root / "data/processed/cleaned.dta"
            output_path.parent.mkdir(parents=True)
            output_path.write_bytes(b"existing user output")
            with self.assertRaisesRegex(CleaningError, "Refusing to overwrite"):
                clean_ir_dataset(
                    input_path,
                    output_path,
                    provenance_path=sidecar,
                    project_root=root,
                    minimum_size_bytes=1,
                )
            self.assertEqual(output_path.read_bytes(), b"existing user output")

    def test_missing_or_modified_provenance_is_rejected(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path, sidecar = self._write_synthetic_ir(root)
            output_path = root / "data/processed/cleaned.dta"
            sidecar.unlink()
            with self.assertRaisesRegex(CleaningError, "provenance not found"):
                clean_ir_dataset(input_path, output_path, project_root=root, minimum_size_bytes=1)
            input_path.with_suffix(".dta.provenance.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(CleaningError, "different input path"):
                clean_ir_dataset(input_path, output_path, project_root=root, minimum_size_bytes=1)
            self.assertFalse(output_path.exists())

    def test_stale_source_checksum_is_rejected(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path, sidecar = self._write_synthetic_ir(root)
            provenance = json.loads(sidecar.read_text(encoding="utf-8"))
            provenance["sha256"] = "0" * 64
            sidecar.write_text(json.dumps(provenance), encoding="utf-8")
            output_path = root / "data/processed/cleaned.dta"
            with self.assertRaisesRegex(CleaningError, "does not match"):
                clean_ir_dataset(
                    input_path,
                    output_path,
                    provenance_path=sidecar,
                    project_root=root,
                    minimum_size_bytes=1,
                )
            self.assertFalse(output_path.exists())

    def test_undocumented_codes_and_ranges_are_reported_but_retained(self):
        with self._temporary_project() as directory:
            root = Path(directory)
            input_path, sidecar = self._write_synthetic_ir(
                root,
                residence_codes=[1, 9, 1, 1],
                ages=[24, 60, 35, 24],
            )
            output_path = root / "data/processed/cleaned.dta"
            report = clean_ir_dataset(
                input_path,
                output_path,
                provenance_path=sidecar,
                project_root=root,
                minimum_size_bytes=1,
            )
            self.assertEqual(report["categorical_code_review"]["v025"]["undocumented_code_counts"], {"9": 1})
            self.assertEqual(report["range_checks"]["v012_documented_15_to_49_out_of_range_count"], 1)
            import pyreadstat

            cleaned, _ = pyreadstat.read_dta(output_path, usecols=["v025", "v012"])
            self.assertEqual(cleaned["v025"].tolist(), [1, 9, 1, 1])
            self.assertEqual(cleaned["v012"].tolist(), [24, 60, 35, 24])


if __name__ == "__main__":
    unittest.main()
