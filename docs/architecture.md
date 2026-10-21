# Architecture

Describes the code as it is in this repository. SakhiSetu is a research prototype; no individual-level
data, trained model or validated risk output exists (see [README](../README.md)).

## Layers

```text
 ┌────────────────────────┐   ┌─────────────────────────────┐
 │ pwa/  (ASHA field app) │   │ dashboard/app.py (Streamlit)│
 │ browser only, offline  │   │ reviewer / analyst view     │
 └───────────┬────────────┘   └──────────────┬──────────────┘
             │ no code or data shared        │ reads JSON files from models/<run>/
             │ (manual JSON export only)     │
                                      ┌───────┴───────────────────────────────┐
                                      │ src/  Python pipeline                 │
                                      │ data/, sql/, models/ (all local)      │
                                      └───────────────────────────────────────┘
```

The PWA and the Python side are **independent**. They share no code, no API and no database.

## 1. PWA (`pwa/`)

- Plain HTML/CSS/ES modules, no build step, no npm dependency, no server component.
- `js/app.js` screens and routing (hash routes: home, register, followup, review, records).
  `js/validate.js` validation, `js/store.js` records, `js/i18n.js` and `locales/*.json` (en, hi, kn, te, ta),
  `js/risk.js` review logic.
- **No model.** `risk.js` always returns `prediction: null`; the review screen says *Model unavailable*
  and lists ticked danger signs with "refer promptly" advice. Nothing is scored or inferred.
- **Storage:** IndexedDB (database `sakhisetu`, versioned with `MIGRATIONS` in `store.js`), device-local.
  Every record has `syncStatus: "local"`; there is no sync service, so nothing is ever "synchronized".
  Data can be lost if browser data is cleared; the user can export a JSON copy or clear everything
  (two confirmations).
- **Offline boundary:** `sw.js` precaches only the app shell (HTML, JS, CSS, locales, icons) under
  `CACHE_VERSION`; bump it when any precached file changes. Records are never in the cache. After one
  online visit the app loads and works fully offline. The service worker only handles same-origin GETs.
- **Network boundary:** the app makes no network requests for data. Online access is only needed to
  load or update the app shell.
- Tests: `pwa/tests/unit.test.mjs` (Node), `pwa/tests/e2e.mjs` (Chrome/Edge, opt in with
  `SAKHISETU_PWA_E2E=1`), and `tests/test_pwa.py`.

## 2. Dashboard (`dashboard/app.py`, Streamlit)

- Pages: Overview, District analytics, Triage / review, Explainability, Fairness, What-if,
  Threshold Evaluation, Calibration.
- Only Overview, Threshold Evaluation and Calibration have content. The other five show an explicit
  **BLOCKED** state and no numbers.
- It reads, read-only, the newest `models/<run>/evaluation.json` whose `status` is
  `completed_verified_training` and `data_origin` is `verified_cleaned_individual`, plus that run's
  `threshold_provenance.json` and `calibration_provenance.json`. With none present, it shows the blocked message.
- No external resources are loaded (checked by `tests/test_dashboard.py`).

## 3. Python pipeline (`src/`)

| Area | Modules |
|---|---|
| Config and paths | `config.py` |
| Acquisition and provenance | `acquire_data.py` |
| Validation and cleaning | `validate_data.py`, `clean_data.py` |
| Exploration | `eda.py` |
| Aggregate fallback | `extract_factsheets.py` |
| Database and analytics | `database.py`, `run_analytics.py`, queries in `sql/` |
| Features and labels | `features.py` |
| Training | `train.py` |
| Threshold and calibration | `evaluate_threshold.py`, `calibration.py` |
| Explainability | `explain.py` (SHAP helpers; nothing generated yet) |

Stage design, gates and rationale are in the reports linked below. Each stage refuses to run on
unverified input and reports a blocked status instead of producing output.

## Local data and artifacts (not committed)

`data/raw/`, `data/processed/`, DuckDB files, `models/`, `reports/figures/`, `reports/eda/` and
`reports/analytics/` are git-ignored. Model runs under `models/<run>/` are the only interface between
the training code and the dashboard.

## Related reports (not duplicated here)

- [Data foundation checkpoint](../reports/data_foundation_checkpoint.md)
- [FR375 baseline](../reports/fr375_baseline.md)
- [Variable mapping](../reports/variable_mapping.md)
- [Cleaning protocol](../reports/cleaning_protocol.md)
- [Database design](../reports/database_design.md)
- [Feature engineering protocol](../reports/feature_engineering_protocol.md)
- [Modeling protocol](../reports/modeling_protocol.md)
- [Threshold and calibration protocol](../reports/threshold_and_calibration_protocol.md)
- [Step 8 completion report](../reports/step8_completion_report.md)
- [Translation review sheet](translation_review_sheet.md)
