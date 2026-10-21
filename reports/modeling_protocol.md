# Baseline Modeling Protocol — Step 7

## Status and blocking conditions

The original `SakhiSetu_Build_Document.md` and the requested
`reports/feature_and_label_specification.md` are absent from this workspace.
The closest available report is `reports/feature_engineering_protocol.md`,
which explicitly records that the project specification is unavailable, no
default predictors are approved, and most proposed label criteria are
unresolved.

There is no authorized NFHS-5 IR dataset, no processed real `.dta`, no
verified `high_risk` target, and no real model run. DHS access still requires
registration and project-specific approval. `src.train` is deliberately blocked
unless a separately reviewed approval-manifest JSON confirms:

- Complete label definition and clinical review status
- Prediction time and target population
- Verified state/UT group definition and column
- Individually mapped, prediction-time-available features with mapping
  references
- Approval status, approval reference, and reviewer name

This block must not be bypassed by marking unresolved fields approved just to
run the code. A model trained on unresolved mappings or fabricated approvals
is not a SakhiSetu result.

## Training design

`src.train` compares scikit-learn Logistic Regression with XGBoost. Both are placed in sklearn `Pipeline`s so transformations are fitted only on the training partition. The current preprocessing behavior is:

- Numeric values: median imputation and standard scaling, fitted using training rows only. Missingness indicators are added by the imputer.
- Categorical values: `src.features` maps explicitly approved categories to deterministic one-hot columns; unknown and missing category values remain missing. Most-frequent imputation is then fitted on the training partition and missing indicators are added.
- No data-driven feature selection or preprocessing fit uses validation or test partitions.
- No oversampling dependency is installed or used. Logistic Regression uses `class_weight="balanced"`; XGBoost's `scale_pos_weight` is calculated from the training partition only.

The feature/label plan is supplied separately as JSON to `--approval`. It must specify approval status/reference/reviewer, label definition and review status, prediction time, target values, group column and group definition, explicit feature specifications with mapping references, a precision floor, and random seed. A real run only accepts a verified cleaned dataset with matching cleaner provenance. Synthetic fixture manifests require a separate explicit test flag and are written outside project `models/` and `reports/` only.

## Target and feature restrictions

The target is a research outcome, not a medical diagnosis. The current provisional composite is incomplete and not clinically validated. It cannot satisfy the real training gate until the outcome is complete and reviewed. Unknown labels are excluded from fitting/evaluation and reported as exclusions; undocumented target values stop training.

`src.features` blocks known fairness-audit attributes and known label/post-outcome fields from predictive features. The current candidate map does not approve a non-sensitive, prediction-time-complete feature set. Historical birthweight, delivery, and antenatal-care fields are not automatically used: they may be unavailable at the intended current-pregnancy triage time or refer to a previous pregnancy. The current pregnancy population must be defined through a reviewed code/eligibility specification, not guessed from raw values.

## Split strategy and geographic limitations

The implemented strategy requires a reviewed state/union-territory grouping column and uses deterministic, two-stage `GroupShuffleSplit` to allocate disjoint groups to train, validation, and test. It searches deterministic seeded group splits until all three partitions contain both classes, otherwise it stops rather than falling back to a row-random split. Fractions default to approximately 60/20/20.

A state/UT holdout can probe geographic distribution shift, but it does **not** prove the absence of all geographic leakage. State boundaries, sampling clusters, adjacent areas, shared collection systems, temporal shifts, and unequal state-level prevalence still affect generalization. A split with held-out states is not external clinical validation.

## Model selection, threshold, and test isolation

Each model is fitted on training data. Model selection and threshold selection use validation data only. The threshold maximizes F2 (recall-weighted) subject to the precision floor recorded in the approval plan. The selected model and threshold are then applied once to the held-out test partition. The test data are not used to tune features, model parameters, class weights, threshold, or model choice.

Test reporting includes ROC-AUC and average precision only when both classes occur, recall, precision, F1, confusion matrix, threshold, Brier score, and quantile-bin calibration points where class support permits. Precision is reported beside recall so a recall-prioritized threshold does not hide false-positive burden. No metric is reported in this document because real training has not run.

## Class imbalance handling

Justification: high-risk pregnancy complications are genuinely rare in
population-level surveys; failing to account for this would produce
predominantly negative predictions.

- **Logistic Regression**: `class_weight="balanced"` scales sample weights
  inversely by training-set class frequency.
- **XGBoost**: `scale_pos_weight = n_negative / n_positive` computed from the
  training partition only.

No oversampling (SMOTE or equivalent) is used. No resampling dependency is
required.

## Evaluation metrics

Reported metrics when both classes are present in the evaluated partition:

| Metric | Partition | Notes |
|--------|-----------|-------|
| ROC-AUC | Test | Only when both classes present |
| Average precision (PR-AUC) | Test | Only when both classes present |
| Recall | Test | At selected threshold |
| Precision | Test | At selected threshold; always shown with recall |
| F1 score | Test | At selected threshold |
| Confusion matrix | Test | Labels 0 and 1 |
| Threshold | Validation | F2-maximizing, subject to precision floor |
| Brier score | Test | Probability calibration |
| Calibration curve | Test | Quantile bins; count reduced for small sets |
| Validation F2 / recall / precision | Validation | Model selection only |

**No real metrics are reported in this document.** Real training has not run.
Any numbers produced by synthetic software tests are labelled
`synthetic_software_test` and are not SakhiSetu or NFHS-5 performance findings.

## Artifact storage

| Run type | Output root | Git status |
|----------|-------------|------------|
| Real verified training | `models/<run_YYYYMMDDTHHMMSSZ>/` | Ignored (`models/`) |
| Synthetic software test | Caller-supplied temp dir outside `models/` and `reports/` | Never committed |

Each run directory contains:

- `<model_name>.joblib` — fitted scikit-learn pipeline (preprocessor + classifier)
- `evaluation.json` — full metadata: source provenance, split groups and counts,
  model configurations, validation model-selection results, test metrics,
  feature schema, software versions, limitations, and a SHA-256 artifact
  checksum.

Existing runs are never overwritten; each run gets a unique timestamp-based
directory. The `evaluation.json` checksum is verified by `src.explain` before
any explanation attempt.

## SHAP and explainability preparation

`src.explain` provides a guarded explanation interface for a future real-data
model:

- `load_verified_model_bundle` — refuses missing, synthetic, or
  checksum-mismatched artifacts.
- `create_shap_explainer` — constructs a `shap.Explainer` from approved
  background features; does not compute values.
- `explain_global` — computes global SHAP values from caller-supplied
  evaluation data.
- `explain_case` — explains exactly one de-identified case row; callers must
  enforce privacy review.

**No SHAP values are generated in this step.** Once a reviewed real model
exists:

1. Load the verified bundle with `load_verified_model_bundle`.
2. Supply a training-derived (or explicitly described) background sample to
   `create_shap_explainer`.
3. For global summaries, supply held-out evaluation rows to `explain_global`.
4. For individual cases, supply de-identified rows and complete privacy review
   before displaying results.

Explanation is not causation and is not clinical rationale.

## Current dependency status

Python 3.14.7, scikit-learn 1.9.1, XGBoost 3.4.1, SHAP 0.54.1, joblib 1.6.0,
DuckDB 1.5.6. `imbalanced-learn` is absent and is not required. These versions
have not been validated on real SakhiSetu data; no package install or upgrade
was performed for this step.

## Prerequisites before legitimate model evaluation

The following must be completed before any real training run is performed or
any real performance claim is made:

1. **Data access**: Obtain DHS registration and project approval. Download the
   official NFHS-5 Individual Recode through the authorized portal
   (`IAIR7EDT.ZIP`); inspect its contents, actual `.dta` filename, and
   dictionary.
2. **Survey validation**: Confirm `v000`, actual column names, value labels,
   special missing codes, unit conventions, measurement eligibility, and
   reference periods against the delivered data dictionary and NFHS-5
   questionnaire.
3. **Build document**: Locate the original `SakhiSetu_Build_Document.md`.
   Reconcile exact thresholds, label logic, and feature list. If unavailable,
   treat all design choices as provisional and document the source of each
   decision.
4. **Clinical review**: Resolve all unresolved criteria recorded in
   `src.features.UNRESOLVED_RISK_CRITERIA`. A qualified maternal-health
   reviewer must confirm the target population, prediction time, label
   components, thresholds, and prediction-time availability of each feature.
5. **Approval manifest**: Create a reviewed JSON approval manifest with exact
   feature mappings, label values, verified group column, clinical review
   attestation (`label_is_clinically_reviewed: true`), and
   `approval_status: "approved"`. Do not set these fields without genuine
   review.
6. **Pipeline execution**: Run the real-data pipeline after steps 1–5:
   ```powershell
   .\.venv\Scripts\python.exe -m src.train data\processed\cleaned_ir.dta `
       --approval reports\approved_training_plan.json
   ```
7. **Post-training review**: Inspect the `evaluation.json`, calibration, and
   split-group composition. External clinical, data-governance, and
   transportability review remain required before any deployment or
   decision-support use.

## Note on `feature_and_label_specification.md`

The prompt requested `reports/feature_and_label_specification.md`. This file
does not exist as a separate document. Its content is covered by
`reports/feature_engineering_protocol.md` (criterion-by-criterion status
table, population eligibility policy, label design and audit trail) and by
`reports/variable_mapping.md` (candidate variable inventory with verification
status). These two documents together constitute the feature and label
specification for Step 7. They must be updated when real data are available and
clinical review is complete before any approval manifest is issued.
