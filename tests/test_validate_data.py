"""Tests for IR file preflight; fixtures are temporary and never training data."""

import tempfile
import unittest
from pathlib import Path

from src.validate_data import ValidationError, validate_ir_file


class ValidateDataTests(unittest.TestCase):
    def test_missing_file_stops_with_access_guidance(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValidationError, "Request access"):
                validate_ir_file(Path(directory) / "missing.dta")

    def test_refuses_zip_instead_of_mislabeling_it_as_stata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "IAIR7EDT.ZIP"
            path.write_bytes(b"temporary fixture")
            with self.assertRaisesRegex(ValidationError, "extracted .dta"):
                validate_ir_file(path, minimum_size_bytes=1)

    def test_refuses_suspiciously_small_stata_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "temporary.dta"
            path.write_bytes(b"temporary fixture")
            with self.assertRaisesRegex(ValidationError, "suspiciously small"):
                validate_ir_file(path, minimum_size_bytes=100)

    def test_validates_synthetic_stata_with_pandas_reader_lifecycle(self):
        try:
            import pandas as pd
        except ImportError as error:
            self.skipTest(f"This parser regression test needs the project environment: {error}")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic_fixture.dta"
            pd.DataFrame(
                {
                    "v000": ["IA7", "IA7"],
                    "v012": [24, 31],
                    "v190": [2, 4],
                    "v453": [121, None],
                    "v025": [1, 2],
                }
            ).to_stata(path, write_index=False, version=118)
            result = validate_ir_file(
                path,
                expected_v000_value="IA7",
                minimum_size_bytes=1,
            )
            self.assertEqual(result.record_count, 2)
            self.assertTrue(result.survey_identity_match)
            self.assertEqual(result.missing_value_counts["v453"], 1)
            self.assertEqual(len(result.sha256), 64)


if __name__ == "__main__":
    unittest.main()