# SakhiSetu Data Foundation Checkpoint

**Checkpoint date:** 2026-10-18  
**Scope:** repository/data/readiness audit only. No real individual-level cleaning, import, or analysis was performed in this checkpoint.

## Repository verification

- `SakhiSetu_Build_Document.md` was searched for in the workspace; it is not present. The schema and query review therefore follows the available Step 0-4 implementation, reports, and official documentation referenced there.
- The audited modules exist: `src/acquire_data.py`, `src/validate_data.py`, `src/eda.py`, `src/clean_data.py`, `src/database.py`, and `src/run_analytics.py`.
- All five SQL files exist in `sql/`. Tests exist for acquisition, validation, EDA, cleaning, database import, and analytics.
- `reports/` contains the variable map, FR375 baseline, cleaning protocol, database design, and figures placeholder. This checkpoint is the latest audit report.
- Python is 3.14.7. The existing project `.venv` has DuckDB 1.5.6 and the already-used pandas/pyreadstat dependencies. No packages were installed or upgraded.
- No individual `.dta`, processed `.dta`, or DuckDB database exists in the project. Raw files are the FR375 PDF, its provenance sidecar, and empty-directory placeholders. FR375 is an aggregate publication, not individual data; it is 10,920,570 bytes and its SHA-256 matches its provenance record (`ce1fa5e3c93e5f0019583688e0431c9ec1c2c028b624a4dd76f07c5f5e81128a`).
- DHS registration and project-specific access approval remain prerequisites for the restricted India NFHS-5 Individual Recode. No login, restricted download, mirror, or credential use was attempted.
- No final risk label, feature engineering, model training, fairness mitigation, or dashboard implementation exists.

## Test and runtime results

Executed from PowerShell:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Observed result: 45 tests passed, 0 failed.** There is a non-failing `ResourceWarning` from an HTTP 403 fixture in an existing acquisition test. Tests that exercise the database and SQL use temporary DuckDB files and explicitly marked synthetic fixtures only; no test result is a maternal-health finding.

Executed the actual analytics CLI against its default path:

```powershell
.\.venv\Scripts\python.exe -m src.run_analytics
```

Observed exit status: `2`. It listed all five queries as blocked because `data/processed/sakhisetu.duckdb` does not exist. It created neither the database nor an analytics report. This is the correct no-data status, not a successful empty analysis.

Git ignore checks passed for raw/processed Stata data, DuckDB and WAL files, analytics exports, credentials, and virtual environments. Source/editor diagnostics for the database and analytics files were clear.

## Database and lineage status

`src.database` creates schema version 2 when explicitly initialized. Schema objects include:

- `database_schema`: current schema version and initialization timestamp.
- `woman_records`: created only by importing a verified cleaned `.dta`; no such table exists yet.
- `import_metadata`: processed-copy filename/path/checksum, original raw filename/checksum from the cleaner's quality report, import time, row count, schema version, source origin, quality-report checksum, schema metadata, capability metadata, and SQL missing-value policy.
- `district_aggregates`: reserved for reviewed aggregate indicators with geography level/code system, denominator, source document/checksum/URL/page/table, extraction status, origin, and review notes. It is empty and no district/LGD mapping is assumed.
- `risk_indicator_observations`: reserved for a future reviewed long-format indicator table. It is empty; this checkpoint does not create indicator values.
- `analytics_capabilities`: query-specific human review gates, disabled on initialization.

Imports require a processed `.dta` under `data/processed/`, its matching cleaner quality report, verified survey identity, matching checksums, expected columns and row count. Imports are chunked and transactional. The same processed checksum is idempotent; re-import into another table is rejected. Synthetic input can only enter a `test_fixture_*` table with explicit test-only opt-in.

The cleaner's `.dta` output is byte-identical to its source. On DuckDB import, pandas null-like Stata missings become SQL `NULL`; the source `.dta` remains the authoritative copy for tagged missing-value distinctions. This is recorded in metadata and must be considered during SQL interpretation.

## SQL query review

| Query | Required schema | Readiness and constraints |
|---|---|---|
| `district_risk_burden` | `district_aggregates`: geography level/name/code/code system, indicator/value/denominator, source and verification fields. | Requires reviewed district geography and approved risk outcome capability plus verified aggregate rows. Does not join district codes to individuals. Blocked now: no rows, outcome, or verified district mapping. |
| `urban_rural_comparison` | `woman_records.v025`, `woman_records.v453`. | Requires NFHS-5 residence codes, hemoglobin scale, and eligible measurement population verified. SQL summarizes stored values by stored residence code; it does not infer weights, recode categories, or apply clinical cutoffs. Blocked now: no woman table and no capability approval. |
| `anc_timing_distribution` | `woman_records.m13`. | Requires NFHS-5 codes, special missing conventions, and reference population verified. DHS-7 manual defines M13 as timing of the first ANC visit in months from pregnancy start for a specific last-birth reference population. SQL groups stored non-NULL values; it does not assert they represent all currently pregnant respondents. Blocked pending data/dictionary and capability approval. |
| `risk_indicator_combinations` | `risk_indicator_observations`: respondent key, indicator name/value, source variable, origin. | Can run without a final composite outcome only if individual indicator rows already exist and their definitions/encodings are approved. This project has not created those rows. Blocked now by empty table and disabled dictionary gate. |
| `risk_by_wealth_quintile` | `woman_records.v190` and future `woman_records.high_risk`. | Requires verified wealth codes and an approved risk outcome. `high_risk` does not exist and is intentionally not created; query is blocked. |

The runner validates required columns for every query before execution, requires capability approvals with evidence/reviewer attribution, checks source origin, opens DuckDB read-only, rejects empty results, and writes CSV plus provenance metadata only for eligible results. Synthetic fixture results require an API-level explicit opt-in, are labelled “not a maternal-health finding,” and cannot be exported beneath the repository's production `reports/` path.

## Audit findings and targeted corrections

- The original build document is missing from the workspace, so its exact SQL specification could not be compared.
- Before this checkpoint, `import_metadata` stored the processed-copy checksum but not the original raw file checksum/name. Added separate `raw_source_filename` and `raw_source_sha256` fields populated from the cleaner quality report. Schema version is now 2; older version-1 databases are rejected rather than silently treated as compatible.
- Earlier analytics tests checked missing query columns for only selected queries. Added a table-driven test that omits a required column for each of the five query definitions and verifies fail-closed behavior.
- Analytics CSV/metadata files are installed separately. Added rollback cleanup if metadata installation fails after CSV installation, with a regression test proving no partial report remains.
- README previously said the repository contained “no dataset,” although FR375 is present. Wording now distinguishes the published aggregate report from the absent individual-level dataset.
- Checksum helpers are implemented locally in the acquisition, validation, cleaning, database, and EDA modules. This is small duplicated code with slightly different context; it remains unchanged to avoid an unnecessary shared refactor during the checkpoint.

## Exact next actions after DHS approval

1. Register and obtain project-specific approval directly from The DHS Program. Download the currently listed `IAIR7EDT.ZIP` only through the approved portal; inspect the archive and record its actual extracted `.dta` filename. Do not assume the ZIP's internal name.
2. Validate the actual India/DHS-VII `v000` value against the official data dictionary and DHS-7 recode manual. Then run (replace the placeholder with the inspected filename):

```powershell
.\.venv\Scripts\python.exe -m src.validate_data data\raw\individual\<verified-extracted-name>.dta --expected-v000 IA7
```

3. Clean to a new, unused processed filename:

```powershell
.\.venv\Scripts\python.exe -m src.clean_data data\raw\individual\<verified-extracted-name>.dta data\processed\cleaned_ir.dta --expected-v000 IA7
```

4. Initialize the database and import the verified cleaned file:

```powershell
.\.venv\Scripts\python.exe -c "from src.database import initialize_database, load_verified_cleaned_data; from pathlib import Path; c=initialize_database(); print(load_verified_cleaned_data(c, Path('data/processed/cleaned_ir.dta'))); c.close()"
```

5. Review the NFHS-5 dictionary, clinical/data governance requirements, and query prerequisites. Only then, through a reviewed code change with cited evidence and named reviewer, enable relevant capabilities. Run an individual query only after its prerequisites are satisfied, for example:

```powershell
.\.venv\Scripts\python.exe -m src.run_analytics --query urban_rural_comparison
```

It should continue to report the specific gate that remains blocked until then. Never create a risk label or claim real analytical results before its definition and source data are approved.

## Step 6 Feature and Label Design (2026-10-18)

### Verification

The original `SakhiSetu_Build_Document.md` is still absent. Python 3.14.7 remains selected. There are no raw individual `.dta` files, processed `.dta` files, or DuckDB databases. FR375 remains the only real data asset and is a published aggregate report, not individual observations. DHS registration and project approval are still pending.

The updated complete test command, `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`, passed **52 tests with 0 failures**. Tests use only temporary synthetic fixtures. One non-failing `ResourceWarning` remains from the existing acquisition HTTP-403 fixture. `src/features.py` has no editor diagnostics. No real features or label values were generated.

### Criterion support and implementation boundary

The thresholds listed in Prompt 7 are treated as proposed project criteria, not as contents verified from the missing build document or as a clinical standard. The repository's DHS-7 manual review supports these variable concepts:


Only the `v453` and `v438` components are implemented, and only for a caller-supplied, separately verified target-population mask. The code does not decode `v213`, because NFHS-5 categories were not inspected. A triggered supported component yields a **provisional positive**; no positive supported component yields unknown (`NA`), not a negative, because the remaining criteria are unresolved. Each row's JSON audit lists observed/missing/invalid states for supported components and explicit unresolved reasons for disabled criteria. The code warns that the result is a research construct, not a diagnosis or validated clinical standard.

`build_predictive_features` has no approved default features. It requires explicit mapping specifications and blocks known fairness-audit fields and outcome/post-outcome fields from the predictive matrix. Missing numeric values remain missing; categorical values require explicit categories, and missing/unknown categories remain missing. No imputation occurs.

The intended prediction time is when a frontline worker is prioritizing follow-up for a currently pregnant woman, using information available at that encounter. Prior birth, delivery, birthweight, and retrospective ANC variables may be unavailable then or describe a different pregnancy; they are not automatically included as predictors. The intended use is triage support, not prediction of maternal death.

### Remaining blockers


## Step 7 Baseline Modeling (2026-10-18)

The modeling implementation is in `src/train.py`; the guarded SHAP interface is in `src/explain.py`; tests are in `tests/test_train.py`; the protocol is in `reports/modeling_protocol.md`. The original build document and `reports/feature_and_label_specification.md` are still absent. `reports/feature_engineering_protocol.md` confirms that there is no approved default predictor set and that the provisional target is incomplete.

Environment check in the existing `.venv`: Python 3.14.7, scikit-learn 1.9.1, XGBoost 3.4.1, SHAP 0.54.1. `imbalanced-learn` is not installed and is not required; the baseline uses training-only class weights. No installation or upgrade was performed.

Final test run: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` completed with **62 passed, 0 failed**. A non-failing ResourceWarning remains from the existing HTTP-403 acquisition fixture. The training tests' fitted models/reports live in automatically cleaned temporary folders and are explicitly labelled synthetic software tests.

The actual repository still has zero raw IR `.dta`, processed `.dta`, DuckDB database, or model artifacts. DHS approval is pending. No real model was trained and no AUC, recall, precision, F1, calibration, or other performance value is claimed. SHAP values were not generated; the SHAP API refuses synthetic/non-verified bundles.

The training gate is intentionally not satisfiable from the current files: there is no reviewed approval manifest, complete/clinically reviewed target, verified prediction-time population, approved non-sensitive predictor set, or verified state/UT split field. The only implemented target logic remains provisional and incomplete. The synthetic pipeline validates software behavior, not clinical performance. The exact real-data command and required approvals are recorded in `reports/modeling_protocol.md`.
