# Step 8 Completion Report — Threshold Tuning and Calibration

Date: 2026-10-20

## 1. Readiness check

| Prerequisite | Status |
| --- | --- |
| Authorized NFHS-5 individual-level data (`data/raw/individual/`, `data/processed/`) | **Absent** (only `.gitkeep` files) |
| Clinically reviewed, complete target | **Absent** (training plan validation requires it; label is provisional) |
| Genuinely trained model (`models/`) | **Absent** (directory does not exist) |
| Train/validation/test splits | Software exists (`src/train.py`, state/UT group split); no real data to split |

**Real-data threshold tuning, calibration and test evaluation: BLOCKED.** No real
metrics were produced or are reported. All numbers produced by tests come from
synthetic arrays and are software checks only.

## 2. What was found already present

`src/evaluate_threshold.py`, `src/calibration.py`, their tests, the protocol and a
Streamlit dashboard existed from earlier work (130 tests passing at start). They were
extended, not rewritten.

## 3. Changes

- `src/evaluate_threshold.py`: specificity and balanced accuracy; `min_recall` policy
  with explicit unmet-target result; validation ROC-AUC/AP; full evaluation table in the
  saved record; `validate_split_provenance`; provenance requires model identity and
  disjoint splits for real data and refuses a test threshold that differs from the
  validation-selected one. Tie-break aligned with `src/train.py` (higher threshold).
- `src/calibration.py`: Brier skill score, ECE, calibration intercept/slope;
  `check_partition_separation`; `calibration` fit partition; provenance carries model
  identity, validation metrics, calibrator info and `is_clinically_calibrated_probability: false`.
- `src/train.py`: optional `min_recall_target` in the manifest; writes
  `threshold_provenance.json` and `calibration_provenance.json` per run. Default
  behaviour (F2 under precision floor) is unchanged. No post-hoc calibrator is fitted.
- `dashboard/app.py`: required blocked message; removed an external image URL (the
  dashboard now has no network resources, so it starts offline); specificity, balanced
  accuracy, calibration metrics and unmet-target state.
- Tests: `tests/test_evaluate_threshold.py`, `tests/test_calibration.py`,
  `tests/test_train.py` extended; `tests/test_dashboard.py` added.
- Docs: `reports/threshold_and_calibration_protocol.md` (addendum), this report.

## 4. Test results

Command: `.venv\Scripts\python.exe -m unittest discover -s tests -v`
Result: Ran 156 tests, OK (executed 2026-10-20; 130 before Step 8 work).

## 5. Remaining blockers

1. Authorized NFHS-5 IR data via DHS (external).
2. Clinical review/approval of the target and training manifest.
3. A real training run, then review of the saved artifacts.
4. A dedicated calibration partition if post-hoc calibration is wanted.
5. The recall target 0.70 is provisional and needs clinical sign-off.

## 6. Scope notes

This repository contains a Streamlit evaluation dashboard only. No Android app, offline
multilingual ASHA-facing frontend, or language-selection code exists in the repo, so
nothing in those areas was changed or verified. Step 9 was not started.
