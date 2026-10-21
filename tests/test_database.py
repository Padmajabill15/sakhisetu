"""DuckDB tests use labelled synthetic Stata fixtures and temporary databases."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.database import (
    DatabaseError,
    SCHEMA_VERSION,
    database_connection,
    initialize_database,
    inspect_table_schema,
    inspect_tables,
    load_verified_cleaned_data,
)


class DatabaseTests(unittest.TestCase):
    def _fixture_project(self, *, include_required=True):
        try:
            import pandas as pd
        except ImportError as error:
            self.skipTest(f"Database import fixture needs project pandas: {error}")
        project_temp = tempfile.TemporaryDirectory()
        root = Path(project_temp.name)
        processed = root / "data" / "processed"
        processed.mkdir(parents=True)
        columns = {
            "v000": ["IA7", "IA7", "IA7"],
            "v001": [10, 10, 11],
            "v002": [1, 1, 1],
            "v003": [1, 1, 1],
            "v012": [24, 30, 35],
            "v025": [1, 2, 1],
            "v190": [1, 3, 5],
            "v208": [1, 0, 2],
            "v453": [120, None, 130],
            "m13": [2, 3, None],
        }
        if not include_required:
            columns.pop("v453")
        data_path = processed / "synthetic_test_fixture.dta"
        pd.DataFrame(columns).to_stata(data_path, write_index=False, version=118)
        sha256 = hashlib.sha256(data_path.read_bytes()).hexdigest()
        sidecar = data_path.with_suffix(".dta.quality.json")
        sidecar.write_text(
            json.dumps(
                {
                    "status": "completed_without_mutating_data",
                    "test_fixture": True,
                    "data_origin": "synthetic_test_fixture",
                    "source_file": "synthetic_test_fixture.dta",
                    "source_sha256": sha256,
                    "output_file": "data/processed/synthetic_test_fixture.dta",
                    "output_sha256": sha256,
                    "output_size_bytes": data_path.stat().st_size,
                    "expected_v000_value": "IA7",
                    "survey_identity_match": True,
                    "input_record_count": 3,
                    "output_record_count": 3,
                    "column_schema": [],
                    "analysis_capabilities": {},
                }
            ),
            encoding="utf-8",
        )
        return project_temp, root, data_path, sidecar

    def test_initialization_creates_versioned_schema_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "database.duckdb"
            with database_connection(path) as connection:
                tables = set(inspect_tables(connection))
                self.assertTrue(
                    {
                        "database_schema",
                        "import_metadata",
                        "district_aggregates",
                        "risk_indicator_observations",
                        "analytics_capabilities",
                    }.issubset(tables)
                )
                self.assertNotIn("woman_records", tables)
                version = connection.execute("SELECT schema_version FROM database_schema").fetchone()[0]
                self.assertEqual(version, SCHEMA_VERSION)
                columns = {item["column"] for item in inspect_table_schema(connection, "import_metadata")}
                self.assertIn("source_sha256", columns)
                self.assertIn("raw_source_sha256", columns)
                self.assertIn("row_count", columns)

    def test_import_validates_schema_records_provenance_and_is_idempotent(self):
        project_temp, root, data_path, sidecar = self._fixture_project()
        self.addCleanup(project_temp.cleanup)
        db_path = root / "data" / "processed" / "test.duckdb"
        with database_connection(db_path) as connection:
            result = load_verified_cleaned_data(
                connection,
                data_path,
                quality_report_path=sidecar,
                table_name="test_fixture_woman_records",
                allow_test_fixtures=True,
                project_root=root,
                chunk_size=2,
            )
            self.assertEqual(result["status"], "imported")
            self.assertEqual(result["data_origin"], "synthetic_test_fixture")
            self.assertEqual(result["row_count"], 3)
            self.assertIn("v453", {item["column"] for item in inspect_table_schema(connection, "test_fixture_woman_records")})
            repeated = load_verified_cleaned_data(
                connection,
                data_path,
                quality_report_path=sidecar,
                table_name="test_fixture_woman_records",
                allow_test_fixtures=True,
                project_root=root,
            )
            self.assertEqual(repeated["status"], "already_imported")
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM test_fixture_woman_records").fetchone()[0], 3)
            imports = connection.execute("SELECT COUNT(*) FROM import_metadata").fetchone()[0]
            self.assertEqual(imports, 1)
            lineage = connection.execute(
                "SELECT source_filename, raw_source_filename, source_sha256, raw_source_sha256 "
                "FROM import_metadata"
            ).fetchone()
            self.assertEqual(lineage[1], "synthetic_test_fixture.dta")
            self.assertEqual(lineage[2], lineage[3])

    def test_missing_required_columns_reject_import(self):
        project_temp, root, data_path, sidecar = self._fixture_project(include_required=False)
        self.addCleanup(project_temp.cleanup)
        with database_connection(root / "data" / "processed" / "test.duckdb") as connection:
            with self.assertRaisesRegex(DatabaseError, "missing required schema columns: v453"):
                load_verified_cleaned_data(
                    connection,
                    data_path,
                    quality_report_path=sidecar,
                    table_name="test_fixture_woman_records",
                    allow_test_fixtures=True,
                    project_root=root,
                )
            self.assertNotIn("test_fixture_woman_records", inspect_tables(connection))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM import_metadata").fetchone()[0], 0)

    def test_import_failure_rolls_back_table_and_metadata(self):
        project_temp, root, data_path, sidecar = self._fixture_project()
        self.addCleanup(project_temp.cleanup)
        with database_connection(root / "data" / "processed" / "test.duckdb") as connection:
            import src.database as database_module

            with patch.object(
                database_module,
                "_iter_stata_chunks",
                side_effect=RuntimeError("synthetic injected failure"),
            ):
                with self.assertRaisesRegex(DatabaseError, "transaction rolled back"):
                    load_verified_cleaned_data(
                        connection,
                        data_path,
                        quality_report_path=sidecar,
                        table_name="test_fixture_woman_records",
                        allow_test_fixtures=True,
                        project_root=root,
                    )
            self.assertNotIn("test_fixture_woman_records", inspect_tables(connection))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM import_metadata").fetchone()[0], 0)

    def test_production_import_rejects_synthetic_fixture(self):
        project_temp, root, data_path, sidecar = self._fixture_project()
        self.addCleanup(project_temp.cleanup)
        with database_connection(root / "data" / "processed" / "test.duckdb") as connection:
            with self.assertRaisesRegex(DatabaseError, "Synthetic fixtures require"):
                load_verified_cleaned_data(
                    connection,
                    data_path,
                    quality_report_path=sidecar,
                    project_root=root,
                )


if __name__ == "__main__":
    unittest.main()
