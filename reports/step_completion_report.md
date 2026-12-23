# Step completion report

Date: 2026-10-21. Actual results and blockers only. Nothing here is model evidence: no real data, trained
model or validated metric exists.

## Test results (run 2026-10-21, after all changes in this step)

| Command | Result |
|---|---|
| `.\.venv\Scripts\python.exe -m unittest discover -s tests` | Ran 186 tests, OK |
| `node --test pwa/tests/unit.test.mjs` | 33 tests, 33 pass, 0 fail |
| `SAKHISETU_PWA_E2E=1 node pwa/tests/e2e.mjs` (Chrome) | 10/10 browser checks passed |
| `git add -n .` filtered for data/PDF/model/database/`.venv`/`tmp` paths | no matches |

Update 2026-10-23 (Step 2): e2e extended with a 1280px laptop-layout check and an all-languages overflow/clipping
check at 360px; `BROWSER=/opt/pw-browsers/chromium BROWSER_ARGS=--no-sandbox node pwa/tests/e2e.mjs` in a Linux
Chromium container: 12/12 browser checks passed. JS unit tests on the project machine: 33/33 pass. Not yet re-run in
Windows Chrome. The overflow check covers strings shown on home, register (incl. errors), follow-up, records and
review screens, not every locale key.

The e2e run is in desktop Chrome with an emulated 360px width. It has not been run on a physical Android device.

## Delivered since the last report

- PWA storage: schema versioning with a migration list, separate quota-exceeded error, storage-loss notice,
  JSON export, clear-all with two confirmations, English fallback for blank translations.
- Risk adapter ([pwa/js/risk.js](../pwa/js/risk.js)) validated against the
  [prediction contract](../docs/prediction_contract.md). It returns `unavailable` while no approved model is
  configured. The four states (unavailable, incomplete, error, ok) are unit-tested with a clearly labelled
  stub model; the shipped app has none, and the review screen shows no score even for `ok`.
- Dashboard: five new pages, all BLOCKED with no numbers (District analytics, Triage / review, Explainability,
  Fairness, What-if). What-if is labelled "Scenario analysis, not causal effect".
- [src/fairness.py](../src/fairness.py): per-group metrics, bootstrap CIs, gaps, small-group suppression
  (default 30). Tested on synthetic arrays only.
- Docs: [architecture](../docs/architecture.md), [prediction contract](../docs/prediction_contract.md),
  [privacy and safety](../docs/privacy_and_safety.md) (PWA review done), PENDING templates, a
  [translation review sheet](../docs/translation_review_sheet.md), a [demo script](../docs/demo_script.md).
- `requirements.txt` pinned to the `.venv` versions; Makefile works on Windows and Linux (the Makefile has
  not itself been run).

## Blockers (nothing below can be done by code alone)

1. **No authorized individual-level NFHS-5 data.** District analytics, training, threshold, calibration,
   explainability and fairness on real data are all blocked.
2. **No approved target definition** ([target_definition.md](../docs/target_definition.md) is PENDING clinical review).
3. **No trained or approved model**, so Triage / review and What-if stay BLOCKED and the app shows *Model unavailable*.
4. **Translations unreviewed.** Hindi, Kannada, Telugu and Tamil need native-speaker review.
5. **No physical-device test** of install, offline use or export/clear-all on a real browser.
6. **Clinical safety, ethics and legal sign-off** are PENDING ([privacy_and_safety.md](../docs/privacy_and_safety.md)).

## Step 3 (2026-10-23): fairness wired to training runs

- `src/train.py`: optional `audit_group_columns` in the approval manifest (refused if they are the target or a
  predictor); each run saves `test_predictions.csv` (test position, true label, score, thresholded prediction,
  audit fields; no survey identifiers) with its SHA-256 in `evaluation.json`. Output stays in ignored run folders.
- `src/run_fairness.py` (`python -m src.run_fairness models/<run_id>`): verifies checksum, row count and threshold
  agreement, then writes `fairness_report.json`. Synthetic runs need `--allow-synthetic` and are stamped SYNTHETIC.
- Dashboard Fairness page shows a report only if it is a real audit tied to the same model and prediction
  checksums; otherwise it stays BLOCKED.
- Tests: `tests/test_run_fairness.py` (8 tests, synthetic only). Linux py3.10 cross-check: 194 run, 1 fail (known
  Windows-path assertion in test_acquire_data), 1 skip. Not yet re-run in the Windows `.venv`.
- No real fairness result exists: no authorized data, approved target or trained model.

## Step 4 (2026-10-23): data dictionary and notebooks

- `docs/data_dictionary.md`: verification levels; **0 variables verified** against an NFHS-5 file; the 19 candidates
  from `reports/variable_mapping.md` listed as UNVERIFIED (DHSG4 definition only) with the open check for each.
- `notebooks/01_eda_nfhs.ipynb`, `02_modeling.ipynb`, `03_fairness.ipynb`: call `src/` only, check prerequisites,
  print BLOCKED when absent; saved without outputs. All code cells executed in order (Linux py3.10): every step
  printed BLOCKED, no errors. Not run inside Jupyter.

## Step 5 (2026-10-23): privacy decision — option (a), accept and warn

- Records screen shows a "no PIN — keep your screen lock on" note; export now asks for confirmation first, stating
  the file is not encrypted and what it contains. New keys `export.confirm`, `privacy.deviceLock` in all 5 locales
  (non-English drafted without native review; rows added to the translation review sheet). Service worker cache
  bumped to v5. `docs/privacy_and_safety.md` findings 1 and 3 marked accepted for the prototype.
- Results: e2e 13/13 (Linux Chromium; new privacy check, overflow check covers the new note in all languages);
  JS unit 33/33; Python (Linux py3.10) 194 run, 1 known Windows-path failure, 1 skip.
- Windows Chrome (project machine, 2026-10-23): 12/12 after Step 2, then 13/13 after Step 5.
- Windows `.venv` (project machine, 2026-10-23, after Step 5): `python -m unittest discover -s tests` ran 194 tests, OK.

## Step 6 (2026-10-24): hand-off material for the external blockers

- `docs/target_definition.md`: clinical review packet (intended use, label-construct choice, component table with
  timing/leakage, rules to set, sign-off block, manifest-filling steps). Nothing approved.
- `docs/training_manifest.template.json` + `tests/test_manifest_template.py` (3 tests): template mirrors
  `TrainingPlan` fields and is refused by `load_training_plan` while unapproved.
- `docs/dhs_access_request.md`: draft text for the owner's own DHS application (not submitted).
- Checklist ticked only for runs actually recorded; README updated.
- Results (Linux py3.10): 197 run, 1 known Windows-path failure, 1 skip; JS unit 33/33. `git add -n .` re-checked:
  no data/PDF/model/tmp paths. Not yet re-run in the Windows `.venv`.

## Step 7 (2026-10-24): public-data alternatives while NFHS-5 access is pending

- **UCI Maternal Health Risk** (owner-downloaded, CC BY 4.0): `src/public_benchmark.py`. Real run: 1,014 rows,
  562 exact duplicates removed, 452 used; XGBoost selected on validation; test n=91 (23 positives): recall 0.957,
  precision 0.564, ROC-AUC 0.921, Brier 0.124 (full table generated in `reports/public_benchmark_results.md`).
  Reproduced identically on a second run. Not NFHS-5, not clinically validated.
- **NFHS-5 district fact sheets**: the data.gov.in link failed for the owner; used the CC BY 4.0 community CSV
  extraction (github.com/pratapvardhan/NFHS-5, sha256 55fa761b…). `src/district_factsheets.py` keeps 15 maternal
  indicators for 341 districts / 21 states/UTs (Phase 1 only); 70 suppressed and 186 low-precision values flagged.
  Official spot check: PENDING (`docs/district_spotcheck.md`, 12 values pre-filled).
- Dashboard: District analytics and Public benchmark (UCI) pages render real data (checked with Streamlit
  AppTest); NFHS-5 model pages remain BLOCKED. PWA unchanged (still *Model unavailable*).
- Tests (Linux py3.10, 2026-10-24): 216 run, 1 known Windows-path failure, 1 skip. Not yet re-run in the Windows `.venv`.

## Step 8 (2026-12-23): Windows re-check and Vercel settings

- Windows `.venv`: all 21 test files, run in three parallel groups (87 + 44 + 85), 216 run, OK (1 skip: the browser
  test, run separately). JS unit 33/33. Browser test 13/13 in Windows Chrome.
- All nine dashboard pages rendered with the local public data and no errors; NFHS-5 model pages remain BLOCKED.
- Added `pwa/vercel.json` and `pwa/.vercelignore` (static hosting, Root Directory `pwa`); corrected README statements
  about the dashboard pages and trained models. `test_pwa` and `test_dashboard` re-run after this: OK.

## Step 9 (2026-12-23): offline triage, tips and eyelid check

- `pwa/js/triage.js`: fixed rules (danger signs, BP, haemoglobin, eyelid colour) giving urgent / soon / routine, with
  reasons, first steps, things to avoid, possible causes and daily care tips in 5 languages. Works offline; not AI.
- Rules, sources and our own choices: `docs/triage_rules.md`. **No clinical review yet; translations unreviewed**
  (rows added to the translation review sheet).
- Windows: JS unit 42/42; browser test 13/13 in Chrome, now including triage with the network off.

## Known issues

- Resolved 2026-10-21: the root `tmp*` folders came from an external Linux sandbox test run that could not delete files, not from the test suite; they were removed. `docs/project_master_guide.md` is now in the repo.
- The PWA has no app lock and exports are unencrypted: **accepted as prototype limitations** (Step 5); the app
  now warns before export and shows a screen-lock note. Not suitable for real beneficiary data as is.

## Next step

Obtain authorized data and a clinically reviewed target; in parallel, run the manual checklist in
[testing_and_release_checklist.md](../docs/testing_and_release_checklist.md) and get the translations reviewed.
