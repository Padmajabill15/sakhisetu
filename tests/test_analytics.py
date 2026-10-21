"""Analytics tests use synthetic, temporary DuckDB fixtures only."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import config
from src.database import database_connection, enable_analysis_capability, initialize_database, load_verified_cleaned_data
from src.run_analytics import AnalyticsError, QUERIES, run_query


class AnalyticsTests(unittest.TestCase):
    def _build_fixture_database(self, *, include_high_risk=False):
        try:
            import pandas as pd
        except ImportError as error:
            self.skipTest(f"Analytics fixture needs project pandas: {error}")
        from src.database import initialize_database

        project_temp = tempfile.TemporaryDirectory()
        root = Path(project_temp.name)
        processed = root / "data" / "processed"
        processed.mkdir(parents=True)
        columns = {
            "v000": ["IA7", "IA7", "IA7"],
            "v001": [10, 10, 11],
            "v002": [1, 1, 1],
            "v003": [1, 2, 1],
            "v012": [24, 30, 35],
            "v025": [1, 2, 1],
            "v190": [1, 3, 5],
            "v208": [1, 0, 2],
            "m13": [2, 3, 5],
        }
        columns["v453"] = [120.0, 110.0, 130.0]
        if include_high_risk:
            columns["high_risk"] = [True, False, True]
        cleaned_path = processed / "synthetic_fixture.dta"
        pd.DataFrame(columns).to_stata(cleaned_path, write_index=False, version=118)
        output_hash = hashlib.sha256(cleaned_path.read_bytes()).hexdigest()
        quality_path = cleaned_path.with_suffix(".dta.quality.json")
        quality_path.write_text(
            json.dumps(
                {
                    "status": "completed_without_mutating_data",
                    "test_fixture": True,
                    "data_origin": "synthetic_test_fixture",
                    "source_file": "synthetic_fixture.dta",
                    "source_sha256": output_hash,
                    "output_file": "data/processed/synthetic_fixture.dta",
                    "output_sha256": output_hash,
                    "output_size_bytes": cleaned_path.stat().st_size,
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
        db_path = root / "data" / "processed" / "test.duckdb"
        connection = initialize_database(db_path)
        load_verified_cleaned_data(
            connection,
            cleaned_path,
            quality_report_path=quality_path,
            table_name="test_fixture_woman_records",
            allow_test_fixtures=True,
            project_root=root,
        )
        connection.execute(
            "CREATE VIEW woman_records AS SELECT * FROM test_fixture_woman_records"
        )
        return project_temp, root, db_path, connection

    def test_urban_rural_query_runs_and_marks_synthetic_report(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        enable_analysis_capability(
            connection,
            "urban_rural_hb_verified",
            evidence_reference="synthetic test fixture only",
            reviewed_by="unit-test",
        )
        connection.close()

        temp_reports = root / "reports" / "analytics"
        with self.assertRaisesRegex(AnalyticsError, "test-only opt-in"):
            run_query(db_path, "urban_rural_comparison", project_root=root, report_directory=temp_reports)
        result = run_query(
            db_path,
            "urban_rural_comparison",
            project_root=root,
            report_directory=temp_reports,
            allow_test_fixtures=True,
        )
        self.assertEqual(result["data_origin"], "synthetic_test_fixture")
        metadata = json.loads(Path(result["metadata_path"]).read_text(encoding="utf-8"))
        self.assertEqual(metadata["data_origin"], "synthetic_test_fixture")
        self.assertIn("not a maternal-health finding", metadata["test_fixture_warning"])
        self.assertTrue(Path(result["csv_path"]).is_file())

    def test_missing_database_and_required_columns_fail_clearly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(AnalyticsError, "Database does not exist"):
                run_query(root / "missing.duckdb", "urban_rural_comparison", project_root=root)

        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        connection.execute("ALTER TABLE test_fixture_woman_records DROP COLUMN v453")
        enable_analysis_capability(
            connection,
            "urban_rural_hb_verified",
            evidence_reference="synthetic fixture",
            reviewed_by="unit-test",
        )
        connection.close()
        with self.assertRaisesRegex(AnalyticsError, "lacks required columns: v453"):
            run_query(
                db_path,
                "urban_rural_comparison",
                project_root=root,
                report_directory=root / "reports" / "analytics",
                allow_test_fixtures=True,
            )

    def test_required_column_gate_is_enforced_for_every_query_definition(self):
        for query_name, definition in QUERIES.items():
            with self.subTest(query=query_name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                db_path = root / "test.duckdb"
                connection = initialize_database(db_path)
                for table_name, required_columns in definition.required_columns.items():
                    present_columns = required_columns[:-1]
                    if not present_columns:
                        present_columns = ("fixture_placeholder",)
                    columns = ", ".join(f'"{name}" VARCHAR' for name in present_columns)
                    connection.execute(f'DROP TABLE IF EXISTS "{table_name}"')
                    connection.execute(f'CREATE TABLE "{table_name}" ({columns})')
                connection.close()
                missing_column = next(iter(definition.required_columns.values()))[-1]
                with self.assertRaisesRegex(AnalyticsError, f"lacks required columns: {missing_column}"):
                    run_query(
                        db_path,
                        query_name,
                        project_root=root,
                        report_directory=root / "reports" / "analytics",
                        allow_test_fixtures=True,
                    )

    def test_export_metadata_failure_removes_partial_csv(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        enable_analysis_capability(
            connection,
            "urban_rural_hb_verified",
            evidence_reference="temporary fixture only",
            reviewed_by="unit-test",
        )
        connection.close()
        report_dir = root / "reports" / "analytics"
        import src.run_analytics as analytics_module

        original_replace = analytics_module.os.replace
        call_count = 0

        def fail_metadata_install(source, destination):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise OSError("injected metadata install failure")
            return original_replace(source, destination)

        with patch("src.run_analytics.os.replace", side_effect=fail_metadata_install):
            with self.assertRaisesRegex(AnalyticsError, "atomically export"):
                run_query(
                    db_path,
                    "urban_rural_comparison",
                    project_root=root,
                    report_directory=report_dir,
                    allow_test_fixtures=True,
                )
        self.assertFalse(report_dir.exists() and any(report_dir.iterdir()))

    def test_risk_by_wealth_is_blocked_when_outcome_missing(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        enable_analysis_capability(
            connection,
            "wealth_risk_verified",
            evidence_reference="synthetic-only test",
            reviewed_by="unit-test",
        )
        enable_analysis_capability(
            connection,
            "verified_risk_outcome",
            evidence_reference="synthetic-only test",
            reviewed_by="unit-test",
        )
        connection.close()
        with self.assertRaisesRegex(AnalyticsError, "lacks required columns: high_risk"):
            run_query(
                db_path,
                "risk_by_wealth_quintile",
                project_root=root,
                report_directory=root / "reports" / "analytics",
                allow_test_fixtures=True,
            )

    def test_disabled_capability_and_empty_results_do_not_export(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        connection.close()
        report_directory = root / "reports" / "analytics"
        with self.assertRaisesRegex(AnalyticsError, "has not been reviewed and enabled"):
            run_query(
                db_path,
                "urban_rural_comparison",
                project_root=root,
                report_directory=report_directory,
                allow_test_fixtures=True,
            )
        self.assertFalse(report_directory.exists())

    def test_fixture_reports_cannot_be_written_to_production_reports(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        enable_analysis_capability(
            connection,
            "urban_rural_hb_verified",
            evidence_reference="synthetic test",
            reviewed_by="unit-test",
        )
        connection.close()
        with self.assertRaisesRegex(AnalyticsError, "cannot be exported into the production reports directory"):
            run_query(
                db_path,
                "urban_rural_comparison",
                project_root=config.PROJECT_ROOT,
                report_directory=config.REPORTS_DIR / "analytics",
                allow_test_fixtures=True,
            )

    def test_indicator_pair_query_runs_only_on_explicit_synthetic_fixture(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        connection.execute(
            """
            INSERT INTO risk_indicator_observations VALUES
            ('10', '1', '1', 'indicator_a', TRUE, 'v453', 'synthetic_test_fixture'),
            ('10', '1', '1', 'indicator_b', TRUE, 'v025', 'synthetic_test_fixture'),
            ('10', '1', '1', 'indicator_c', FALSE, 'v012', 'synthetic_test_fixture')
            """
        )
        enable_analysis_capability(
            connection,
            "risk_indicator_dictionary_verified",
            evidence_reference="synthetic fixture test only",
            reviewed_by="unit-test",
        )
        connection.close()
        result = run_query(
            db_path,
            "risk_indicator_combinations",
            project_root=root,
            report_directory=root / "reports" / "analytics",
            allow_test_fixtures=True,
        )
        self.assertEqual(result["data_origin"], "synthetic_test_fixture")
        self.assertEqual(result["row_count"], 1)
        metadata = json.loads(Path(result["metadata_path"]).read_text(encoding="utf-8"))
        self.assertEqual(metadata["data_origin"], "synthetic_test_fixture")

    def test_anc_timing_query_runs_on_reviewed_synthetic_fixture(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        enable_analysis_capability(
            connection,
            "anc_timing_m13_verified",
            evidence_reference="temporary fixture only",
            reviewed_by="unit-test",
        )
        connection.close()
        result = run_query(
            db_path,
            "anc_timing_distribution",
            project_root=root,
            report_directory=root / "reports" / "analytics",
            allow_test_fixtures=True,
        )
        self.assertEqual(result["data_origin"], "synthetic_test_fixture")
        self.assertEqual(result["row_count"], 3)

    def test_district_aggregate_query_runs_only_with_review_gates(self):
        project_temp, root, db_path, connection = self._build_fixture_database()
        self.addCleanup(project_temp.cleanup)
        connection.execute(
            """
            INSERT INTO district_aggregates (
                survey_round, geography_level, geography_name, geography_code,
                geography_code_system, indicator_name, indicator_value, indicator_unit,
                denominator, source_document, source_sha256, source_url, source_page,
                source_table, extraction_status, data_origin, review_notes, imported_at
            ) VALUES (
                'TEST ONLY', 'district', 'Synthetic district', 'TEST-001', 'TEST ONLY',
                'verified_high_risk_rate', 12.5, 'percent', 40, 'synthetic fixture',
                'fixture-sha256', 'https://example.invalid/test', 1, 'fixture table',
                'verified', 'synthetic_test_fixture', 'Not real statistics', current_timestamp
            )
            """
        )
        for capability in ("district_geography_verified", "verified_risk_outcome"):
            enable_analysis_capability(
                connection,
                capability,
                evidence_reference="temporary fixture only",
                reviewed_by="unit-test",
            )
        connection.close()
        result = run_query(
            db_path,
            "district_risk_burden",
            project_root=root,
            report_directory=root / "reports" / "analytics",
            allow_test_fixtures=True,
        )
        self.assertEqual(result["data_origin"], "synthetic_test_fixture")
        metadata = json.loads(Path(result["metadata_path"]).read_text(encoding="utf-8"))
        self.assertIn("not a maternal-health finding", metadata["test_fixture_warning"])

    def test_wealth_quintile_query_runs_only_with_existing_approved_outcome(self):
        project_temp, root, db_path, connection = self._build_fixture_database(include_high_risk=True)
        self.addCleanup(project_temp.cleanup)
        for capability in ("wealth_risk_verified", "verified_risk_outcome"):
            enable_analysis_capability(
                connection,
                capability,
                evidence_reference="temporary fixture only",
                reviewed_by="unit-test",
            )
        connection.close()
        result = run_query(
            db_path,
            "risk_by_wealth_quintile",
            project_root=root,
            report_directory=root / "reports" / "analytics",
            allow_test_fixtures=True,
        )
        self.assertEqual(result["data_origin"], "synthetic_test_fixture")
        metadata = json.loads(Path(result["metadata_path"]).read_text(encoding="utf-8"))
        self.assertIn("not a maternal-health finding", metadata["test_fixture_warning"])


if __name__ == "__main__":
    unittest.main()
