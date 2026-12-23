# SakhiSetu

**SakhiSetu: Maternal Health Risk Triage Engine** is an MCA project exploring how health workers could prioritize follow-up for pregnant women who may need timely care. In India, access to maternal health services and the ability to identify who needs attention can vary by location and available resources. This project will investigate a responsible, evidence-based decision-support approach; it does not assume that a dataset or a validated model is already available.

## What SakhiSetu is

The planned system will organize approved maternal-health data and, after data quality, clinical review, and validation, may help a health worker prioritize follow-up. Any future risk output must be treated as a triage aid for trained people to review, not as a diagnosis, a replacement for clinical judgment, or a reason to delay care. This repository contains the code for an offline ASHA web app, a dashboard, and a data and modelling pipeline. It has no individual-level NFHS-5 data and no clinically validated model. The only model results are from a small public benchmark (see below), and they are not evidence of performance in India.

The project relates to **SDG 3: Good Health and Well-being**, through its focus on maternal health, and **SDG 5: Gender Equality**, through its focus on equitable access to health support for women. These are project goals, not claims that the software itself achieves either goal.

## Planned technology

- Python for project code
- pandas and NumPy for data handling
- DuckDB for local analytical queries
- scikit-learn and XGBoost for possible modeling after suitable data and review are available
- SHAP and Fairlearn for planned model explanation and fairness assessment, when supported by appropriate evidence
- Streamlit for a planned user interface
- Folium and Plotly for planned mapping and visualizations
- pyreadstat for supported statistical data formats, and pdfplumber for extracting text from approved PDF documents
- `unittest` for the initial dependency-free project checks

The requested packages are listed in `requirements.txt`; they are not installed automatically by this repository. Check package and Python-version compatibility before installing the full stack.

## Project layout

```text
sakhisetu/
├── data/
│   ├── raw/          # Local source data; intentionally not committed
│   └── processed/    # Local derived data; intentionally not committed
├── dashboard/       # Streamlit dashboard
├── docs/            # Architecture, contracts, privacy, review packets, templates
├── notebooks/       # EDA, modeling, fairness (call src/; print BLOCKED without data)
├── pwa/             # Offline-capable ASHA web app (own tests in pwa/tests)
├── reports/         # Protocols and reports; generated figures are not committed
├── sql/             # DuckDB schema and analytics queries
├── src/             # Python pipeline code (config, training, threshold evaluation, ...)
└── tests/           # Automated project checks
```

`.gitkeep` files preserve empty folders in Git. Dataset files, credentials, virtual environments, and generated model/figure artifacts are ignored. Do not put credentials in the repository or in chat.

## ASHA app (PWA)

`pwa/` holds an installable, offline-capable web app for ASHA workers (English, Hindi, Kannada, Telugu, Tamil). It stores records only on the device and gives offline triage advice (urgent, soon or routine) and health tips from [fixed rules](docs/triage_rules.md) that a clinician has not yet reviewed. It shows *Model unavailable* instead of any AI risk result, because no approved target or trained model exists. See [pwa/README.md](pwa/README.md) for run and test instructions. The Streamlit dashboard in `dashboard/` is separate and unchanged.

## Real-data results available now (public data)

While the NFHS-5 woman-level track waits for DHS access and clinical sign-off, two public sources give real,
clearly labelled results:

| Source | Command | Dashboard page | Caveats |
|---|---|---|---|
| NFHS-5 district fact sheets (community CSV extraction of the official IIPS PDFs, CC BY 4.0) in `data/raw/factsheets/` | `python -m src.district_factsheets` | District analytics | Aggregate only; Phase 1 (341 districts, 21 states/UTs); official spot check in [docs/district_spotcheck.md](docs/district_spotcheck.md) |
| UCI Maternal Health Risk (CC BY 4.0, rural Bangladesh) in `data/raw/public/` | `python -m src.public_benchmark` | Public benchmark (UCI) | Not NFHS-5 or India; dataset's own label; results in [reports/public_benchmark_results.md](reports/public_benchmark_results.md) |

Data files and model outputs stay in ignored folders. The ASHA app still shows *Model unavailable*: a benchmark
model trained on another country's data is not suitable for giving risk scores to ASHA workers.

## Documentation and status

- [docs/architecture.md](docs/architecture.md): PWA, dashboard and `src/` layers and offline boundaries.
- [docs/prediction_contract.md](docs/prediction_contract.md) and its JSON Schema: the request/response shape for any future model. The PWA risk adapter returns `unavailable` because no approved model exists.
- [docs/privacy_and_safety.md](docs/privacy_and_safety.md): PWA privacy review (fields stored, deletion, network use) and open items.
- PENDING templates (nothing may be filled in without real evidence): [data statement](docs/data_statement.md), [model card](docs/model_card.md), [data dictionary](docs/data_dictionary.md) (0 variables verified yet), [testing and release checklist](docs/testing_and_release_checklist.md).
- Waiting on people outside the code: [target definition review packet](docs/target_definition.md) and [training-manifest template](docs/training_manifest.template.json) (clinician), [DHS data-access request draft](docs/dhs_access_request.md) (project owner), [translation review sheet](docs/translation_review_sheet.md) (native speakers).
- [docs/translation_review_sheet.md](docs/translation_review_sheet.md): for native-speaker review of the four non-English languages.
- [docs/demo_script.md](docs/demo_script.md): 3-minute demo that shows blocked states honestly.
- [reports/step_completion_report.md](reports/step_completion_report.md): latest test results and blockers.

The Streamlit dashboard (`streamlit run dashboard/app.py`) has nine pages. District analytics and Public benchmark (UCI) show real public data once the files above are on your computer and their commands have been run. Overview, Threshold Evaluation and Calibration show results only when a verified NFHS-5 run exists. Triage / review, Explainability and What-if are BLOCKED and show no numbers. Fairness stays BLOCKED until `python -m src.run_fairness models/<run_id>` has audited a verified run; `src/fairness.py` and `src/run_fairness.py` are tested on synthetic data only.

## Windows setup

Open PowerShell in the project folder. First check the selected Python version with `py --version`. The foundation tests use Python's standard library and do not need third-party packages:

```powershell
py -m unittest discover -s tests -v
```

To create an isolated environment and install the planned dependencies, after checking that they support your selected Python version:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Using the environment's Python executable directly avoids PowerShell activation-policy issues. The `Makefile` provides `setup`, `test`, `serve-pwa` and `test-pwa` targets for GNU Make and picks the right virtual-environment layout on Windows (`.venv\Scripts`) and Linux/macOS (`.venv/bin`). Make is not included with Windows by default; if it is not installed, use the PowerShell commands above.

## Data and responsible use

No dataset is included. Before using individual-level data, obtain it through an authorized, documented route and follow its terms, privacy requirements, and institutional approvals. Do not attempt restricted NFHS-5 downloads or use credentials without authorization. If approved individual-level access is delayed, official NFHS-5 district fact sheets may be considered as an aggregate, descriptive fallback. District-level summaries cannot replace individual records for training or validating an individual maternal-risk triage model.

Any future version must be reviewed by qualified health professionals and evaluated for data quality, clinical safety, privacy, and performance across relevant groups before any real-world use. SakhiSetu is an academic decision-support project, not a medical diagnostic tool.

## DuckDB and SQL (after verified data is available)

The project includes a provenance-checked DuckDB import and gated SQL analytics workflow. See [reports/database_design.md](reports/database_design.md) for the schema, capability prerequisites, and commands. Database files and exported analytics are local-only and ignored by Git. No individual NFHS-5 records have been imported; risk and district analyses remain blocked until their source, outcome, and geography are verified.

The feature and provisional-label design is documented in [reports/feature_engineering_protocol.md](reports/feature_engineering_protocol.md). No default predictor set is approved, and the label function can only emit provisional positives from supported, observed criteria; otherwise outcomes remain unknown while mappings are unresolved. Nothing has been validated against real NFHS-5 individual data.

The baseline Logistic Regression/XGBoost pipeline is documented in [reports/modeling_protocol.md](reports/modeling_protocol.md). It requires a reviewed approval manifest, complete target, verified state/UT split field, and an authorized cleaned dataset; none are available yet, so no NFHS-5 model has been trained.
