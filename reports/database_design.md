# SakhiSetu DuckDB Design

## Status and scope

The original `SakhiSetu_Build_Document.md` is not available in this workspace. This schema follows the Step 0–3 source map and cleaning protocol and is deliberately conservative. No IR dataset is present locally; no real microdata has been imported, and this design contains no row-count claims for real NFHS-5 data.

Step 6 adds a separate provisional feature/label API in `src/features.py`, but no real label or feature matrix has been constructed. That code is not part of the database schema or imported records; see `reports/feature_engineering_protocol.md` for its unresolved mappings and restrictions.

The default database path is `data/processed/sakhisetu.duckdb`, derived from `src/config.py`. Database files, WAL files, raw and processed data, and generated analytics exports are ignored by Git.

## Tables

### `database_schema`

One singleton record stores `schema_version` and initialization time. Current schema version is `2`. Initialization creates missing schema objects in a transaction and rejects an incompatible stored version. Version 2 includes separate raw-source filename/checksum columns in `import_metadata`; version-1 databases are rejected rather than implicitly upgraded.

### `woman_records`

Created only when an authorized cleaned `.dta` is imported. It preserves every source column and row from the byte-identical processed Stata file. Required validation columns are `v000`, `v001`, `v002`, `v003`, `v012`, `v025`, `v190`, `v208`, and `v453`; additional source fields remain available. This is not a derived clinical cohort and does not contain a project-created `high_risk` label.

The source `.dta` retains the authoritative Stata encodings, labels, and tagged missing values. DuckDB import uses pandas' regular missing conversion, so null-like Stata missing values become SQL `NULL`. The import metadata records this behavior; inspect source `.dta` and its quality report before interpreting missing values.

### `import_metadata`

Primary key: `(table_name, source_sha256)`. Stores processed source filename/path/checksum, original raw-source filename/checksum from the cleaning report, import timestamp, row count, schema version, data origin, quality-report checksum, column schema JSON, capability JSON, and missing-value policy. Re-importing the same checksum into the same table returns `already_imported`; attempting another table for the same checksum is rejected.

### `district_aggregates`

Reserved for reviewed public aggregate results. Each row carries survey round, geography level/name/code/code system, indicator name/value/unit/denominator, source document/checksum/URL/page/table, extraction status, data origin, review notes, and import timestamp. No district identifier or LGD crosswalk is assumed. Geography and indicator interpretation must be verified from official documents before insertion. Aggregate rows must never be joined to or treated as individual observations.

### `risk_indicator_observations`

Reserved for a future, reviewed long-format mapping from respondent keys to already-defined indicator observations. It is empty by default. The database layer does not derive indicator values or define a composite outcome. `data_origin` separates verified individual data from explicitly marked synthetic fixtures.

### `analytics_capabilities`

Named analysis gates start disabled. Enabling one requires a reviewer and evidence reference. This guards analyses that depend on NFHS-5-specific measurement/value codes, a clinically approved risk outcome, a validated district geography, or an approved indicator dictionary. The helper records an assertion for audit; a reviewer must still verify the cited evidence and code before enabling a gate.

## Data lineage and import

1. Obtain the DHS archive only after registration and project-specific access approval; do not automate portal login or use a mirror.
2. Inspect the authorized archive and extracted filename. The currently listed official archive name does not prove its internal filename.
3. Validate the extracted `.dta` with `src.validate_data`, confirming actual `v000` against the official recode documentation and saving its checksum provenance under `data/raw/individual/`.
4. Run the conservative cleaner. It checks the source provenance, reports quality issues, and makes a byte-identical `.dta` copy plus `.quality.json` under `data/processed/` without removing records or recoding values.
5. Initialize DuckDB and import only that processed file. The importer verifies its cleaning report, checksum, identity, required schema, and row count; it inserts chunks and metadata in one transaction. Any failure rolls back table and metadata changes.
6. Use SQL through `src.run_analytics`. It opens the database read-only, validates tables/columns, checks reviewer capability gates and provenance origins, refuses empty results, and writes CSV plus JSON provenance to a unique `reports/analytics/` run path.

Example after access and validation (replace the filename with the inspected extracted name):

```powershell
.\.venv\Scripts\python.exe -c "from src.database import initialize_database; c=initialize_database(); print(c.execute('SHOW TABLES').fetchall()); c.close()"
.\.venv\Scripts\python.exe -c "from src.database import initialize_database, load_verified_cleaned_data; from pathlib import Path; c=initialize_database(); print(load_verified_cleaned_data(c,Path('data/processed/cleaned_ir.dta'))); c.close()"
.\.venv\Scripts\python.exe -m src.run_analytics --query urban_rural_comparison
```

The analytics command will remain blocked until the relevant capability has been explicitly reviewed and enabled with evidence, even when columns exist.

## SQL catalogue and prerequisites

- `sql/district_risk_burden.sql`: verified district-level risk-rate aggregates only. Requires reviewed district geography, a verified outcome, vetted source pages/tables, and rows in `district_aggregates`. No LGD join is performed.
- `sql/urban_rural_comparison.sql`: stored hemoglobin distribution grouped by `v025`; requires approved residence code mapping, hemoglobin scale and eligible measurement population. It reports stored `v453` values without applying a clinical threshold.
- `sql/anc_timing_distribution.sql`: stored `m13` timing values for the verified `MIDX` reference population; requires NFHS-5 code, missing-value, and population verification. The general manual defines `m13` as months from pregnancy start for a specified last-birth population; it is not current ANC timing for every woman.
- `sql/risk_indicator_combinations.sql`: pair counts from existing, reviewed positive rows in `risk_indicator_observations`; requires an approved indicator dictionary. It derives no indicators and no composite high-risk label.
- `sql/risk_by_wealth_quintile.sql`: requires an approved `high_risk` column, verified wealth codes, and a reviewed outcome capability. It is blocked because the project has not constructed that outcome.

The runner refuses unknown or missing prerequisites and empty results. It distinguishes verified cleaned individual data, verified public aggregates, and synthetic test fixtures. Synthetic output requires explicit test-only opt-in and a report directory outside this repository; every fixture report is labelled and says it is not a maternal-health finding.

## Remaining blockers

- DHS registration and project approval are still required for the IR microdata.
- NFHS-5 data-specific dictionary, actual extracted file structure, codes, values, and row count remain unverified.
- No verified district code or LGD mapping has been established.
- The final high-risk label and verified indicator observations do not exist and are intentionally not created in this step.
- No database containing real SakhiSetu data exists yet; the default `sakhisetu.duckdb` is created only when explicitly initialized.
