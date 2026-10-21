"""DuckDB schema and provenance-checked import helpers for SakhiSetu."""

from __future__ import annotations

import hashlib
import json
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from src import config
from src.clean_data import REQUIRED_COLUMNS

SCHEMA_VERSION = 2
REAL_TABLE_NAME = "woman_records"
TEST_TABLE_PREFIX = "test_fixture_"
MISSING_VALUE_POLICY = (
    "For SQL interoperability, pandas/DuckDB null-like Stata missing values are stored as SQL NULL. "
    "The verified processed .dta remains unchanged and is the authoritative source for tagged missing codes."
)


class DatabaseError(RuntimeError):
    """Database initialization or data import failed validation."""

ANALYSIS_CAPABILITIES = {
    "urban_rural_hb_verified": "NFHS-5 v025 codes, v453 measurement population, and stored scale verified",
    "anc_timing_m13_verified": "NFHS-5 m13 values, missing codes, and MIDX reference population verified",
    "district_geography_verified": "District variable and official geography crosswalk verified",
    "verified_risk_outcome": "Clinically and methodologically approved risk outcome exists",
    "wealth_risk_verified": "Risk outcome and NFHS-5 v190 wealth codes verified",
    "risk_indicator_dictionary_verified": "Indicator definitions and binary encodings verified",
}

def _duckdb_module() -> Any:
    try:
        import duckdb
    except ImportError as error:
        raise DatabaseError(
            "DuckDB is required. Use the project's existing environment or install the reviewed "
            "requirements after checking Python compatibility."
        ) from error
    return duckdb


def _quote_identifier(identifier: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", identifier):
        raise DatabaseError(f"Unsafe SQL identifier: {identifier!r}")
    return f'"{identifier}"'


def initialize_database(database_path: str | Path = config.DATABASE_PATH):
    """Create/open the database and initialize its versioned project schema."""
    duckdb = _duckdb_module()
    path = Path(database_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(path))
    try:
        connection.execute("BEGIN TRANSACTION")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS database_schema (
                singleton BOOLEAN PRIMARY KEY CHECK (singleton),
                schema_version INTEGER NOT NULL,
                initialized_at TIMESTAMPTZ NOT NULL
            )
            """
        )
        current = connection.execute(
            "SELECT schema_version FROM database_schema WHERE singleton = TRUE"
        ).fetchone()
        if current is None:
            connection.execute(
                "INSERT INTO database_schema VALUES (TRUE, ?, ?)",
                [SCHEMA_VERSION, datetime.now(timezone.utc)],
            )
        elif current[0] != SCHEMA_VERSION:
            raise DatabaseError(
                f"Database schema version {current[0]} is not supported; expected {SCHEMA_VERSION}."
            )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS import_metadata (
                table_name VARCHAR NOT NULL,
                source_sha256 VARCHAR NOT NULL,
                source_filename VARCHAR NOT NULL,
                source_path VARCHAR NOT NULL,
                raw_source_filename VARCHAR NOT NULL,
                raw_source_sha256 VARCHAR NOT NULL,
                imported_at TIMESTAMPTZ NOT NULL,
                row_count BIGINT NOT NULL CHECK (row_count >= 0),
                schema_version INTEGER NOT NULL,
                data_origin VARCHAR NOT NULL,
                quality_report_sha256 VARCHAR NOT NULL,
                column_schema_json VARCHAR NOT NULL,
                analysis_capabilities_json VARCHAR NOT NULL,
                missing_value_policy VARCHAR NOT NULL,
                PRIMARY KEY (table_name, source_sha256)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS district_aggregates (
                survey_round VARCHAR NOT NULL,
                geography_level VARCHAR NOT NULL,
                geography_name VARCHAR,
                geography_code VARCHAR,
                geography_code_system VARCHAR,
                indicator_name VARCHAR NOT NULL,
                indicator_value DOUBLE,
                indicator_unit VARCHAR,
                denominator BIGINT,
                source_document VARCHAR NOT NULL,
                source_sha256 VARCHAR NOT NULL,
                source_url VARCHAR NOT NULL,
                source_page INTEGER,
                source_table VARCHAR,
                extraction_status VARCHAR NOT NULL,
                data_origin VARCHAR NOT NULL DEFAULT 'verified_public_aggregate',
                review_notes VARCHAR,
                imported_at TIMESTAMPTZ NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS risk_indicator_observations (
                v001 VARCHAR NOT NULL,
                v002 VARCHAR NOT NULL,
                v003 VARCHAR NOT NULL,
                indicator_name VARCHAR NOT NULL,
                indicator_value BOOLEAN NOT NULL,
                source_variable VARCHAR NOT NULL,
                data_origin VARCHAR NOT NULL,
                PRIMARY KEY (v001, v002, v003, indicator_name)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS analytics_capabilities (
                capability_name VARCHAR PRIMARY KEY,
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                evidence_reference VARCHAR,
                reviewed_by VARCHAR,
                reviewed_at TIMESTAMPTZ
            )
            """
        )
        for capability_name in ANALYSIS_CAPABILITIES:
            connection.execute(
                "INSERT INTO analytics_capabilities (capability_name, enabled) "
                "VALUES (?, FALSE) ON CONFLICT (capability_name) DO NOTHING",
                [capability_name],
            )
        connection.execute("COMMIT")
        return connection
    except Exception:
        try:
            connection.execute("ROLLBACK")
        except Exception:
            pass
        connection.close()
        raise


@contextmanager
def database_connection(database_path: str | Path = config.DATABASE_PATH):
    """Open and safely close a database connection, initializing its schema."""
    connection = initialize_database(database_path)
    try:
        yield connection
    finally:
        connection.close()


def close_connection(connection: Any) -> None:
    """Close a DuckDB connection explicitly."""
    connection.close()


def inspect_tables(connection: Any) -> list[str]:
    """Return user-visible table and view names in sorted order."""
    return sorted(row[0] for row in connection.execute("SHOW TABLES").fetchall())


def inspect_table_schema(connection: Any, table_name: str) -> list[dict[str, str]]:
    """Describe a table without reading its data rows."""
    quoted = _quote_identifier(table_name)
    tables = set(inspect_tables(connection))
    if table_name not in tables:
        raise DatabaseError(f"Table does not exist: {table_name}")
    rows = connection.execute(f"DESCRIBE {quoted}").fetchall()
    return [{"column": row[0], "type": row[1], "nullable": str(row[2])} for row in rows]


def enable_analysis_capability(
    connection: Any,
    capability_name: str,
    *,
    evidence_reference: str,
    reviewed_by: str,
) -> None:
    """Record human evidence and reviewer before a future query can run."""
    if capability_name not in ANALYSIS_CAPABILITIES:
        raise DatabaseError(f"Unknown analysis capability: {capability_name}")
    if not evidence_reference.strip() or not reviewed_by.strip():
        raise DatabaseError("Capability approval requires both evidence and reviewer attribution.")
    connection.execute(
        """
        UPDATE analytics_capabilities
        SET enabled = TRUE, evidence_reference = ?, reviewed_by = ?, reviewed_at = ?
        WHERE capability_name = ?
        """,
        [evidence_reference.strip(), reviewed_by.strip(), datetime.now(timezone.utc), capability_name],
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for block in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _iter_stata_chunks(path: Path, chunk_size: int) -> Iterator[Any]:
    try:
        import pandas as pd
    except ImportError as error:
        raise DatabaseError("Pandas is required to read the verified Stata file.") from error
    reader = pd.read_stata(
        path,
        iterator=True,
        chunksize=chunk_size,
        convert_categoricals=False,
        convert_missing=False,
    )
    with reader:
        yield from reader


def _load_cleaning_report(
    cleaned_path: Path,
    report_path: Path | None,
    project_root: Path,
) -> tuple[dict[str, Any], Path, str]:
    sidecar = report_path or cleaned_path.with_suffix(cleaned_path.suffix + ".quality.json")
    if not sidecar.is_file():
        raise DatabaseError(f"Cleaning quality report not found: {sidecar}")
    try:
        report = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DatabaseError(f"Could not read cleaning quality report: {error}") from error
    if report.get("status") != "completed_without_mutating_data":
        raise DatabaseError("Input is not marked as a successfully completed conservative cleaning output.")
    if Path(str(report.get("output_file", ""))).as_posix() != cleaned_path.relative_to(project_root).as_posix():
        raise DatabaseError("Cleaning report refers to a different output file.")
    if report.get("output_size_bytes") != cleaned_path.stat().st_size:
        raise DatabaseError("Cleaned data size does not match its quality report.")
    source_hash = _sha256(cleaned_path)
    if report.get("output_sha256", "").lower() != source_hash:
        raise DatabaseError("Cleaned data checksum does not match its quality report.")
    if report.get("survey_identity_match") is not True or not report.get("expected_v000_value"):
        raise DatabaseError("Cleaned data survey identity is not verified.")
    if report.get("input_record_count") != report.get("output_record_count"):
        raise DatabaseError("Cleaning report does not confirm that all records were retained.")
    if not report.get("source_file") or not report.get("source_sha256"):
        raise DatabaseError("Cleaning report is missing original raw-source filename/checksum provenance.")
    if len(str(report["source_sha256"])) != 64:
        raise DatabaseError("Cleaning report contains an invalid original raw-source SHA-256 value.")
    return report, sidecar, source_hash


def load_verified_cleaned_data(
    connection: Any,
    cleaned_path: str | Path,
    *,
    quality_report_path: str | Path | None = None,
    table_name: str = REAL_TABLE_NAME,
    allow_test_fixtures: bool = False,
    chunk_size: int = 25_000,
    project_root: str | Path = config.PROJECT_ROOT,
) -> dict[str, Any]:
    """Import a verified processed .dta in a transaction, refusing duplicates.

    Test fixtures must be explicitly marked in their quality JSON, imported to a
    `test_fixture_*` table, and opted into explicitly. They cannot populate the
    production `woman_records` table.
    """
    root = Path(project_root).expanduser().resolve()
    processed_root = root / "data" / "processed"
    path = Path(cleaned_path).expanduser().resolve()
    if not path.is_relative_to(processed_root.resolve()):
        raise DatabaseError(f"Cleaned input must be under {processed_root}.")
    if not path.is_file() or path.suffix.lower() != ".dta":
        raise DatabaseError("Cleaned input must be an existing extracted .dta file.")
    if chunk_size < 1:
        raise ValueError("chunk_size must be a positive integer.")

    report_path = Path(quality_report_path).expanduser().resolve() if quality_report_path else None
    report, sidecar, data_hash = _load_cleaning_report(path, report_path, root)
    is_fixture = report.get("test_fixture") is True or report.get("data_origin") == "synthetic_test_fixture"
    if is_fixture:
        if not allow_test_fixtures or not table_name.startswith(TEST_TABLE_PREFIX):
            raise DatabaseError(
                "Synthetic fixtures require allow_test_fixtures=True and a test_fixture_ table name."
            )
        data_origin = "synthetic_test_fixture"
    else:
        if allow_test_fixtures or table_name != REAL_TABLE_NAME:
            raise DatabaseError("Verified real cleaned data must be imported only to woman_records.")
        data_origin = "verified_cleaned_individual"

    quoted_table = _quote_identifier(table_name)
    sidecar_hash = _sha256(sidecar)
    try:
        import pyreadstat

        _, stata_metadata = pyreadstat.read_dta(path, metadataonly=True)
    except Exception as error:
        raise DatabaseError(f"Could not inspect cleaned Stata schema: {error}") from error

    available = list(stata_metadata.column_names)
    missing = [column for column in REQUIRED_COLUMNS if column not in available]
    if missing:
        raise DatabaseError("Cleaned input is missing required schema columns: " + ", ".join(missing))

    existing_imports = connection.execute(
        "SELECT table_name, row_count FROM import_metadata WHERE source_sha256 = ?",
        [data_hash],
    ).fetchall()
    if existing_imports:
        prior_table, prior_rows = existing_imports[0]
        if prior_table == table_name:
            return {
                "status": "already_imported",
                "table_name": table_name,
                "source_sha256": data_hash,
                "row_count": int(prior_rows),
                "data_origin": data_origin,
            }
        raise DatabaseError(
            f"This dataset checksum is already imported into {prior_table}; refusing a duplicate table import."
        )
    if table_name in inspect_tables(connection):
        raise DatabaseError(f"Target table already exists without a matching import record: {table_name}")

    connection.execute("BEGIN TRANSACTION")
    row_count = 0
    created_table = False
    try:
        for chunk in _iter_stata_chunks(path, chunk_size):
            if list(chunk.columns) != available:
                raise DatabaseError("Stata chunk columns changed during import.")
            chunk_ids = {
                str(value).strip()
                for value in chunk["v000"].dropna().unique()
            }
            expected_id = str(report["expected_v000_value"]).strip()
            if expected_id not in chunk_ids:
                raise DatabaseError("A data chunk does not contain the verified expected v000 identifier.")
            connection.register("_sakhisetu_import_chunk", chunk)
            try:
                if not created_table:
                    connection.execute(f"CREATE TABLE {quoted_table} AS SELECT * FROM _sakhisetu_import_chunk")
                    created_table = True
                else:
                    connection.execute(f"INSERT INTO {quoted_table} SELECT * FROM _sakhisetu_import_chunk")
            finally:
                connection.unregister("_sakhisetu_import_chunk")
            row_count += len(chunk)

        expected_rows = int(report["output_record_count"])
        if not created_table or row_count != expected_rows:
            raise DatabaseError(
                f"Imported {row_count} rows but cleaning provenance records {expected_rows}; transaction rolled back."
            )

        column_schema = report.get("column_schema", [])
        capabilities = report.get("analysis_capabilities", {})
        connection.execute(
            """
            INSERT INTO import_metadata (
                table_name, source_sha256, source_filename, source_path,
                raw_source_filename, raw_source_sha256, imported_at,
                row_count, schema_version, data_origin, quality_report_sha256,
                column_schema_json, analysis_capabilities_json, missing_value_policy
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                table_name,
                data_hash,
                path.name,
                str(path),
                str(report["source_file"]),
                str(report["source_sha256"]).lower(),
                datetime.now(timezone.utc),
                row_count,
                SCHEMA_VERSION,
                data_origin,
                sidecar_hash,
                json.dumps(column_schema, sort_keys=True),
                json.dumps(capabilities, sort_keys=True),
                MISSING_VALUE_POLICY,
            ],
        )
        connection.execute("COMMIT")
    except Exception as error:
        try:
            connection.execute("ROLLBACK")
        except Exception:
            pass
        if isinstance(error, DatabaseError):
            raise
        raise DatabaseError(f"Data import failed; transaction rolled back: {error}") from error

    return {
        "status": "imported",
        "table_name": table_name,
        "source_filename": path.name,
        "source_sha256": data_hash,
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "row_count": row_count,
        "schema_version": SCHEMA_VERSION,
        "data_origin": data_origin,
    }
