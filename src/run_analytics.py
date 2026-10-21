"""Execute only schema- and provenance-eligible DuckDB analytics."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src import config
from src.database import DatabaseError, REAL_TABLE_NAME, TEST_TABLE_PREFIX


class AnalyticsError(RuntimeError):
    """A requested analysis is blocked by absent or unverified prerequisites."""


@dataclass(frozen=True)
class QueryDefinition:
    name: str
    required_columns: dict[str, tuple[str, ...]]
    required_capabilities: tuple[str, ...]
    description: str


QUERIES = {
    "district_risk_burden": QueryDefinition(
        name="district_risk_burden",
        required_columns={
            "district_aggregates": (
                "geography_level", "geography_name", "geography_code", "geography_code_system",
                "indicator_name", "indicator_value", "denominator", "source_document",
                "source_sha256", "source_url", "source_page", "source_table", "extraction_status", "data_origin",
            )
        },
        required_capabilities=("district_geography_verified", "verified_risk_outcome"),
        description="Published aggregate risk burden by verified district geography; no district join is performed.",
    ),
    "urban_rural_comparison": QueryDefinition(
        name="urban_rural_comparison",
        required_columns={REAL_TABLE_NAME: ("v025", "v453")},
        required_capabilities=("urban_rural_hb_verified",),
        description="Stored hemoglobin distribution grouped by a verified NFHS-5 residence code.",
    ),
    "anc_timing_distribution": QueryDefinition(
        name="anc_timing_distribution",
        required_columns={REAL_TABLE_NAME: ("m13",)},
        required_capabilities=("anc_timing_m13_verified",),
        description="Stored first-ANC timing for the verified MIDX reference population and code conventions.",
    ),
    "risk_indicator_combinations": QueryDefinition(
        name="risk_indicator_combinations",
        required_columns={
            "risk_indicator_observations": (
                "v001", "v002", "v003", "indicator_name", "indicator_value", "source_variable", "data_origin",
            )
        },
        required_capabilities=("risk_indicator_dictionary_verified",),
        description="Counts pairs of existing verified positive indicator observations; creates no indicators or risk label.",
    ),
    "risk_by_wealth_quintile": QueryDefinition(
        name="risk_by_wealth_quintile",
        required_columns={REAL_TABLE_NAME: ("v190", "high_risk")},
        required_capabilities=("wealth_risk_verified", "verified_risk_outcome"),
        description="Risk rate by verified wealth quintile; blocked until an approved high_risk outcome exists.",
    ),
}

SQL_DIRECTORY = config.PROJECT_ROOT / "sql"


def _load_sql(name: str) -> str:
    if name not in QUERIES:
        raise AnalyticsError(f"Unknown query: {name}")
    path = SQL_DIRECTORY / f"{name}.sql"
    if not path.is_file():
        raise AnalyticsError(f"SQL file not found: {path}")
    return path.read_text(encoding="utf-8")


def _table_names(connection: Any) -> set[str]:
    return {row[0] for row in connection.execute("SHOW TABLES").fetchall()}


def _columns(connection: Any, table: str) -> set[str]:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise AnalyticsError(f"Unsafe table name: {table!r}")
    return {row[0] for row in connection.execute(f'DESCRIBE "{table}"').fetchall()}


def _check_columns(connection: Any, definition: QueryDefinition) -> None:
    tables = _table_names(connection)
    for table, required in definition.required_columns.items():
        if table not in tables:
            raise AnalyticsError(
                f"Analysis '{definition.name}' requires table '{table}', which is not available."
            )
        missing = sorted(set(required) - _columns(connection, table))
        if missing:
            raise AnalyticsError(
                f"Analysis '{definition.name}' is blocked; table '{table}' lacks required columns: "
                + ", ".join(missing)
            )


def _check_capabilities(connection: Any, definition: QueryDefinition) -> None:
    tables = _table_names(connection)
    if "analytics_capabilities" not in tables:
        raise AnalyticsError("Database capability approvals are missing; initialize the current schema first.")
    for capability in definition.required_capabilities:
        row = connection.execute(
            "SELECT enabled, evidence_reference, reviewed_by FROM analytics_capabilities WHERE capability_name = ?",
            [capability],
        ).fetchone()
        if row is None or row[0] is not True:
            raise AnalyticsError(
                f"Analysis '{definition.name}' is blocked: capability '{capability}' has not been reviewed and enabled."
            )
        if not row[1] or not row[2]:
            raise AnalyticsError(
                f"Analysis '{definition.name}' is blocked: capability '{capability}' lacks reviewer evidence."
            )


def _source_origin(connection: Any, definition: QueryDefinition, allow_test_fixtures: bool) -> tuple[str, list[dict[str, Any]]]:
    tables = _table_names(connection)
    origins: set[str] = set()
    sources: list[dict[str, Any]] = []
    if REAL_TABLE_NAME in definition.required_columns:
        if "import_metadata" not in tables:
            raise AnalyticsError("Import provenance metadata is missing.")
        rows = connection.execute(
            "SELECT table_name, source_filename, source_sha256, raw_source_filename, raw_source_sha256, "
            "CAST(imported_at AS VARCHAR), row_count, data_origin "
            "FROM import_metadata WHERE table_name = ? OR table_name LIKE ?",
            [REAL_TABLE_NAME, f"{TEST_TABLE_PREFIX}%"],
        ).fetchall()
        if not rows:
            raise AnalyticsError("No imported cleaned-data provenance is available.")
        for table_name, filename, sha, raw_filename, raw_sha, imported_at, row_count, origin in rows:
            if table_name == REAL_TABLE_NAME and origin != "verified_cleaned_individual":
                raise AnalyticsError("Production woman_records table is not marked as verified real data.")
            if table_name.startswith(TEST_TABLE_PREFIX) and origin != "synthetic_test_fixture":
                raise AnalyticsError("Test fixture provenance is not explicitly labelled synthetic.")
            origins.add(origin)
            sources.append(
                {
                    "table_name": table_name,
                    "source_filename": filename,
                    "source_sha256": sha,
                    "raw_source_filename": raw_filename,
                    "raw_source_sha256": raw_sha,
                    "imported_at": str(imported_at),
                    "row_count": int(row_count),
                    "data_origin": origin,
                }
            )
        if "synthetic_test_fixture" in origins and not allow_test_fixtures:
            raise AnalyticsError("Synthetic database fixture detected; pass explicit test-only opt-in to run it.")
        if "verified_cleaned_individual" in origins and "synthetic_test_fixture" in origins:
            raise AnalyticsError("Mixed real and synthetic sources are not allowed in a single analytics run.")
    if "district_aggregates" in definition.required_columns:
        rows = connection.execute(
            "SELECT DISTINCT source_document, source_sha256, source_url, data_origin "
            "FROM district_aggregates WHERE extraction_status = 'verified'"
        ).fetchall()
        for document, sha, url, origin in rows:
            if origin == "synthetic_test_fixture":
                if not allow_test_fixtures:
                    raise AnalyticsError("Synthetic aggregate fixture detected; test-only opt-in is required.")
            elif origin != "verified_public_aggregate":
                raise AnalyticsError(f"Unrecognized district aggregate origin: {origin}")
            origins.add(origin)
            sources.append({"source_document": document, "source_sha256": sha, "source_url": url, "data_origin": origin})
    if "risk_indicator_observations" in definition.required_columns:
        rows = connection.execute(
            "SELECT DISTINCT data_origin FROM risk_indicator_observations"
        ).fetchall()
        for (origin,) in rows:
            if origin == "synthetic_test_fixture" and not allow_test_fixtures:
                raise AnalyticsError("Synthetic indicator fixture detected; test-only opt-in is required.")
            if origin not in {"synthetic_test_fixture", "verified_cleaned_individual"}:
                raise AnalyticsError(f"Unrecognized indicator data origin: {origin}")
            origins.add(origin)
    if not origins:
        raise AnalyticsError("No provenance-backed source data is available for this analysis.")
    if origins == {"synthetic_test_fixture"}:
        return "synthetic_test_fixture", sources
    if origins == {"verified_cleaned_individual"}:
        return "verified_cleaned_individual", sources
    if origins == {"verified_public_aggregate"}:
        return "verified_public_aggregate", sources
    raise AnalyticsError(f"Mixed or unsupported data origins are not permitted: {sorted(origins)}")


def run_query(
    database_path: str | Path,
    query_name: str,
    *,
    report_directory: str | Path | None = None,
    project_root: str | Path = config.PROJECT_ROOT,
    allow_test_fixtures: bool = False,
) -> dict[str, Any]:
    """Validate prerequisites, execute one SQL query, and export a non-empty report."""
    db_path = Path(database_path).expanduser().resolve()
    if not db_path.is_file():
        raise AnalyticsError(f"Database does not exist: {db_path}. No analysis was run.")
    definition = QUERIES.get(query_name)
    if definition is None:
        raise AnalyticsError(f"Unknown query: {query_name}")

    try:
        import duckdb
        import pandas as pd
    except ImportError as error:
        raise AnalyticsError("DuckDB and pandas are required in the selected project environment.") from error

    try:
        connection = duckdb.connect(str(db_path), read_only=True)
    except Exception as error:
        raise AnalyticsError(f"Could not open DuckDB database read-only: {error}") from error
    try:
        _check_columns(connection, definition)
        _check_capabilities(connection, definition)
        data_origin, source_provenance = _source_origin(connection, definition, allow_test_fixtures)
        result_frame = connection.execute(_load_sql(query_name)).fetchdf()
    except AnalyticsError:
        raise
    except Exception as error:
        raise AnalyticsError(f"Query '{query_name}' failed: {error}") from error
    finally:
        connection.close()

    if result_frame.empty:
        raise AnalyticsError(
            f"Query '{query_name}' returned no rows. No report was exported; prerequisites or source data may be unavailable."
        )

    root = Path(project_root).expanduser().resolve()
    output_root = Path(report_directory).expanduser().resolve() if report_directory else root / "reports" / "analytics"
    if not output_root.is_relative_to((root / "reports").resolve()):
        raise AnalyticsError("Analytics exports must be written under this project's reports/ directory.")
    if data_origin == "synthetic_test_fixture":
        if not allow_test_fixtures:
            raise AnalyticsError("Synthetic reports require explicit test-only opt-in.")
        if output_root.is_relative_to(config.REPORTS_DIR.resolve()):
            raise AnalyticsError("Synthetic fixture results cannot be exported into the production reports directory.")

    run_timestamp = datetime.now(timezone.utc)
    run_id = run_timestamp.strftime("%Y%m%dT%H%M%S%fZ")
    output_root.mkdir(parents=True, exist_ok=True)
    csv_path = output_root / f"{query_name}_{run_id}.csv"
    metadata_path = output_root / f"{query_name}_{run_id}.metadata.json"
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=output_root,
        prefix=f".{csv_path.name}.", suffix=".tmp", delete=False
    ) as temporary_file:
        temporary_csv = Path(temporary_file.name)
    temporary_metadata: Path | None = None
    csv_installed = False
    try:
        result_frame.to_csv(temporary_csv, index=False)
        report_metadata = {
            "query_name": query_name,
            "description": definition.description,
            "database_file": db_path.name,
            "data_origin": data_origin,
            "source_provenance": source_provenance,
            "execution_timestamp_utc": run_timestamp.isoformat(),
            "result_row_count": len(result_frame),
            "result_columns": list(result_frame.columns),
            "sql_file": f"sql/{query_name}.sql",
            "test_fixture_warning": (
                "Synthetic test fixture only; not a maternal-health finding."
                if data_origin == "synthetic_test_fixture"
                else None
            ),
        }
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output_root,
            prefix=f".{metadata_path.name}.", suffix=".tmp", delete=False
        ) as temporary_file:
            temporary_metadata = Path(temporary_file.name)
            json.dump(report_metadata, temporary_file, indent=2, sort_keys=True)
            temporary_file.write("\n")
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_csv, csv_path)
        csv_installed = True
        os.replace(temporary_metadata, metadata_path)
        temporary_metadata = None
    except Exception as error:
        if csv_installed:
            csv_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        raise AnalyticsError(f"Could not atomically export analytics report: {error}") from error
    finally:
        temporary_csv.unlink(missing_ok=True)
        if temporary_metadata is not None:
            temporary_metadata.unlink(missing_ok=True)

    return {
        "query_name": query_name,
        "data_origin": data_origin,
        "row_count": len(result_frame),
        "csv_path": str(csv_path),
        "metadata_path": str(metadata_path),
    }


def run_all_eligible(
    database_path: str | Path,
    *,
    report_directory: str | Path | None = None,
    project_root: str | Path = config.PROJECT_ROOT,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Run eligible named queries, explicitly collecting blockers for others."""
    successes: list[dict[str, Any]] = []
    blocked: dict[str, str] = {}
    for query_name in QUERIES:
        try:
            successes.append(
                run_query(
                    database_path,
                    query_name,
                    report_directory=report_directory,
                    project_root=project_root,
                )
            )
        except AnalyticsError as error:
            blocked[query_name] = str(error)
    return successes, blocked


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=config.DATABASE_PATH)
    parser.add_argument("--query", choices=tuple(QUERIES), help="Run one named query; omit to check all queries.")
    parser.add_argument("--report-directory", type=Path, help="Optional directory under reports/ for exported results.")
    arguments = parser.parse_args()
    try:
        if arguments.query:
            result = run_query(
                arguments.database,
                arguments.query,
                report_directory=arguments.report_directory,
            )
            print(json.dumps(result, indent=2))
            return 0
        successes, blocked = run_all_eligible(
            arguments.database,
            report_directory=arguments.report_directory,
        )
        print(json.dumps({"completed": successes, "blocked": blocked}, indent=2))
        return 0 if successes else 2
    except AnalyticsError as error:
        print(f"STOP: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
