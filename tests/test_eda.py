"""EDA tests use synthetic Stata fixtures in temporary folders, never real data."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src import config
from src.eda import EDAError, analyze_ir_dataset


class EDATests(unittest.TestCase):
    def _write_synthetic_fixture(self, directory: Path, *, include_keys: bool = True):
        try:
            import pandas as pd
        except ImportError as error:
            self.skipTest(f"EDA tests require the project environment with pandas: {error}")
        import hashlib

        data = {
            "v000": ["IA7", "IA7", "IA7"],
            "v012": [22, None, 34],
            "v025": [1, 2, 1],
            "v190": [1, 3, 5],
            "v453": [112, 125, None],
            "v213": [0, 1, 0],
        }
        if include_keys:
            data.update({"v001": [101, 101, 102], "v002": [1, 1, 1], "v003": [1, 1, 1]})
        frame = pd.DataFrame(data)
        data_path = directory / "synthetic_fixture.dta"
        frame.to_stata(data_path, write_index=False, version=118)
        sidecar = data_path.with_suffix(".dta.provenance.json")
        sidecar.write_text(
            json.dumps(
                {
                    "file_path": str(data_path.resolve()),
                    "file_size_bytes": data_path.stat().st_size,
                    "sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
                    "survey_identity_match": True,
                    "expected_v000_value": "IA7",
                }
            ),
            encoding="utf-8",
        )
        return data_path, sidecar

    def test_missing_input_creates_no_report(self):
        with tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT) as directory:
            root = Path(directory)
            reports = root / "reports"
            figures = reports / "figures"
            with self.assertRaisesRegex(EDAError, "does not exist"):
                analyze_ir_dataset(
                    root / "missing.dta", reports_dir=reports, figures_dir=figures
                )
            self.assertFalse(reports.exists())

    def test_unverified_identity_blocks_all_reports(self):
        with tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT) as directory:
            root = Path(directory)
            data_path, sidecar = self._write_synthetic_fixture(root)
            provenance = json.loads(sidecar.read_text(encoding="utf-8"))
            provenance["survey_identity_match"] = None
            sidecar.write_text(json.dumps(provenance), encoding="utf-8")
            reports = root / "reports"
            with self.assertRaisesRegex(EDAError, "identity is not verified"):
                analyze_ir_dataset(
                    data_path,
                    provenance_path=sidecar,
                    reports_dir=reports,
                    figures_dir=reports / "figures",
                )
            self.assertFalse(reports.exists())

    def test_unsupported_extension_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT) as directory:
            root = Path(directory)
            bad_input = root / "not_stata.csv"
            bad_input.write_text("v000\nIA7\n", encoding="utf-8")
            with self.assertRaisesRegex(EDAError, "Stata .dta"):
                analyze_ir_dataset(bad_input)

    def test_missing_required_columns_is_reported_before_output(self):
        with tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT) as directory:
            root = Path(directory)
            data_path, sidecar = self._write_synthetic_fixture(root, include_keys=False)
            reports = root / "reports"
            with self.assertRaisesRegex(EDAError, "identity columns are missing"):
                analyze_ir_dataset(
                    data_path,
                    provenance_path=sidecar,
                    reports_dir=reports,
                    figures_dir=reports / "figures",
                )
            self.assertFalse(reports.exists())

    def test_missingness_duplicates_and_outputs_are_reported(self):
        with tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT) as directory:
            root = Path(directory)
            data_path, sidecar = self._write_synthetic_fixture(root)
            reports = root / "reports"
            result = analyze_ir_dataset(
                data_path,
                provenance_path=sidecar,
                reports_dir=reports,
                figures_dir=reports / "figures",
            )
            self.assertEqual(result.record_count, 3)
            self.assertEqual(result.duplicate_identifier_rows, 1)
            self.assertEqual(result.missing_values["v012"], 1)
            self.assertEqual(result.missing_values["v453"], 1)
            self.assertTrue(Path(result.output_directory, "eda_summary.json").is_file())
            self.assertTrue(Path(result.output_directory, "available_columns.csv").is_file())
            self.assertTrue(Path(result.output_directory, "missing_values.csv").is_file())
            self.assertTrue(Path(result.figures_directory).is_dir())
            self.assertTrue(Path(result.figures_directory, "v012_distribution.svg").is_file())
            self.assertIn("v000", result.available_columns)
            self.assertEqual(result.source_data_types["v012"], "double")
            self.assertTrue(
                any("Population was not restricted" in issue for issue in result.quality_issues)
            )

    def test_dataset_checksum_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT) as directory:
            root = Path(directory)
            data_path, sidecar = self._write_synthetic_fixture(root)
            with data_path.open("ab") as data_file:
                data_file.write(b"changed after validation")
            reports = root / "reports"
            with self.assertRaisesRegex(EDAError, "checksum does not match"):
                analyze_ir_dataset(
                    data_path,
                    provenance_path=sidecar,
                    reports_dir=reports,
                    figures_dir=reports / "figures",
                )
            self.assertFalse(reports.exists())

    def test_actual_survey_identifier_must_match_provenance(self):
        with tempfile.TemporaryDirectory(dir=config.PROJECT_ROOT) as directory:
            root = Path(directory)
            data_path, sidecar = self._write_synthetic_fixture(root)
            provenance = json.loads(sidecar.read_text(encoding="utf-8"))
            provenance["expected_v000_value"] = "ZZ7"
            sidecar.write_text(json.dumps(provenance), encoding="utf-8")
            reports = root / "reports"
            with self.assertRaisesRegex(EDAError, "do not contain the verified expected identifier"):
                analyze_ir_dataset(
                    data_path,
                    provenance_path=sidecar,
                    reports_dir=reports,
                    figures_dir=reports / "figures",
                )
            self.assertFalse(reports.exists())


if __name__ == "__main__":
    unittest.main()