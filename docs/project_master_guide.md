# SakhiSetu — Complete Project Master Guide

**From current repository to a tested, offline-first maternal-health triage-support application**

Version 2.0 | Prepared 21 October 2026


## 1. How to use this document

This is the single source of truth for building SakhiSetu with Claude/Cursor. Give Claude this document, then ask it to execute only the next phase listed in Section 16. Do not ask it to implement the entire project in one huge run: inspect, implement, test, report, and checkpoint phase by phase to reduce usage and prevent regressions.

Important: Claude must inspect the actual repository before acting. The project currently has a Streamlit dashboard, but no verified Android app, no multilingual ASHA-facing frontend, and no completed offline ASHA workflow. The repository contains untracked files, so Claude must preserve them and must not assume that earlier roadmap steps are complete.

This guide supersedes outdated assumptions in earlier notes where they conflict with the current state. It does not claim that any unverified feature, metric, model, test, or data download exists.


## 2. Project identity and elevator pitch

Project name: SakhiSetu. Keep this name consistently across the repository, UI, documentation, presentation, and demo. Do not create a separate Arogya-Dhruva project.

SakhiSetu is an offline-first, multilingual maternal-health triage-support application designed to help ASHA workers and ANMs organize follow-up and prioritize cases for review. It combines an explainable risk-support workflow with explicit model limitations and fairness evaluation.

One-line pitch: “SakhiSetu helps frontline health workers organize maternal follow-up, understand risk-support signals, and evaluate whether a model performs equitably across communities.”

SDG alignment: SDG 3 — Good Health and Well-being; SDG 5 — Gender Equality.

SakhiSetu is a research and decision-support prototype, not a diagnostic system, a replacement for clinical judgment, or an emergency-care service. It must never advise a user to delay urgent medical care.


## 3. Problem statement, users, and research gap

Problem: Frontline workers need practical ways to record pregnancy follow-ups and identify cases that require timely human review. A digital tool may be difficult to use when connectivity is poor, devices vary, or language is a barrier.

Primary users:
• ASHA workers using Android phones in the field.
• ANMs/supervisors using laptops for review and planning.
• Researchers/evaluators using the Streamlit dashboard for aggregate analysis, model evaluation, and fairness reporting.

Research gap to test rather than assume: Many prototypes focus on a risk score alone. SakhiSetu aims to combine offline-capable workflows, multilingual accessibility, explainability, and explicit subgroup fairness auditing. Do not claim that no comparable product exists unless a documented literature/product review supports that statement.

Core research question: Can a carefully validated, interpretable triage-support model help prioritize follow-up while maintaining acceptable performance across rural/urban, wealth, caste/tribal, and other relevant groups—and can the application remain useful when offline?


## 4. Scope and feature requirements

P0 — must-have foundation:
1. Preserve the existing Streamlit dashboard and all working code.
2. Build a responsive installable Progressive Web App (PWA) for Android and laptops.
3. Create an ASHA-facing workflow: home, beneficiary registration, pregnancy/follow-up form, saved records, and review screen.
4. Support English, Hindi, Kannada, Telugu, and Tamil through a translation dictionary; verify wording with competent speakers before real-world use.
5. Implement an offline app shell and local persistence. Make online/synced status explicit.
6. Provide a safe model-unavailable state until a validated model artifact exists.
7. Include input validation, accessible controls, clear errors, privacy-by-design, and a visible decision-support disclaimer.
8. Provide tests, setup instructions, and a clear status report.

P1 — data and analytics:
• Authorized NFHS-5 ingestion and provenance checks.
• Reproducible cleaning, variable mapping, EDA, and DuckDB analytics.
• A clinically reviewed target/label specification and documented feature list.
• Baseline model and challenger model, leakage-safe validation, threshold evaluation, and calibration assessment.
• SHAP explanations where the chosen model and data support them.
• Fairness metrics by appropriate subgroups, with sample sizes and uncertainty.
• A what-if analysis clearly labeled as scenario analysis, not causal proof.

P2 — advanced and deployment:
• Fairness mitigation experiments, comparing trade-offs.
• Optional secure synchronization only after a threat/privacy review and an explicit product decision.
• PWA packaging/install guidance and laptop deployment.
• Final model card, data statement, test report, demo script, and presentation materials.

Do not build every P1/P2 feature before a working, tested P0 application exists.


## 5. Current status and known blockers

Known current status from the project updates:
• The repository currently contains a Streamlit dashboard.
• No verified Android app, multilingual ASHA-facing frontend, or offline ASHA UI exists yet.
• Earlier threshold sweep and train.py used different tie-breaking; this was aligned to prefer the higher threshold. Keep a test ensuring both workflows agree.
• Git files are currently untracked, so a meaningful baseline diff review has not been produced. Do not delete or reset these files.
• Authorized NFHS-5 individual-level data from DHS is pending.
• Clinical sign-off on the target definition and training manifest is pending.
• A genuine training run has not been completed.
• A dedicated calibration split may be required if post-hoc calibration is used.
• The provisional minimum recall target of 0.70 requires stakeholder/clinical sign-off.

Treat these as blockers, not reasons to fabricate results. Build and test data-independent software using synthetic fixtures, but mark all such results as software tests only.


## 6. Architecture and repository strategy

Recommended architecture:
A. ASHA-facing PWA:
   • Responsive UI shared across Android and laptops.
   • Service worker for the app shell and explicitly selected static assets.
   • IndexedDB for local records and app settings.
   • Translation dictionaries and accessible form controls.
   • Local inference adapter interface, but no claim of offline AI until a real model is packaged and tested.
B. Existing Streamlit research/admin dashboard:
   • District-level descriptive analytics, evaluation, fairness, and scenario pages.
   • Keep it working; do not force it to become the mobile PWA.
C. Python data/model layer:
   • Ingestion and schema validation.
   • Data cleaning and variable dictionary.
   • DuckDB analytics.
   • Feature/label pipeline.
   • Training, evaluation, threshold selection, calibration, explainability, fairness.
   • Versioned artifacts and machine-readable provenance.
D. Shared contracts:
   • Document a versioned input/output schema between UI and inference.
   • UI must safely handle “model unavailable,” “data incomplete,” and “prediction failed.”
   • Never put raw training data or private credentials in frontend assets.

Suggested structure (adapt to the actual repository; do not reorganize everything just to match this example):
sakhisetu/
  README.md
  docs/
    project_master_guide.md
    architecture.md
    data_dictionary.md
    target_definition.md
    model_card.md
    data_statement.md
    privacy_and_safety.md
    testing_and_release_checklist.md
  data/
    raw/                 # ignored by Git; authorized files only
    processed/           # ignored or tightly controlled as appropriate
  notebooks/
    01_eda_nfhs.ipynb
    02_modeling.ipynb
    03_fairness.ipynb
  src/
    ingest.py
    clean.py
    features.py
    train.py
    evaluate_threshold.py
    calibration.py
    explain.py
    fairness.py
    config.py
  dashboard/             # preserve existing Streamlit app
  webapp/                # add only if compatible with actual repo
  tests/
  reports/
  requirements.txt or existing dependency manifest
  .gitignore

Claude must first report the actual repository tree and existing entry points, then adapt the plan. Never replace the existing stack without explaining why and obtaining approval.


## 7. Data acquisition, provenance, and privacy

Primary dataset: authorized NFHS-5 India DHS Individual Recode data, subject to DHS account approval and the relevant terms of use. The exact downloaded archive and file name must be discovered from the approved source; do not hardcode an outdated filename. Prior notes mention IAIR7BFL.dta and a later archive IAIR7EDT.ZIP, so verify the actual contents rather than assuming either is correct.

Rules:
1. The user must download/access data through their own authorized DHS account and keep credentials private. Never ask them to paste passwords, session cookies, or tokens into chat or source files.
2. Do not bypass access restrictions or substitute an unverified mirror as the primary source.
3. Record source title, release/version, access date, license/terms, file name, size, checksum, and transformation history.
4. Keep raw files and restricted data out of Git. Confirm `.gitignore` rules before any data operation.
5. Inspect the recode manual/codebook before mapping variables. Variable names and codes must be verified, not guessed.
6. Check country/survey identity and file integrity; record row counts and missingness.
7. Compare selected aggregate statistics with official published tables as a sanity check, accounting for survey weights and population definitions.
8. District fact sheets and other aggregate public tables may support descriptive analytics or interface demos, but aggregate data cannot replace individual-level data for a woman-level supervised model.
9. Do not use synthetic data to claim real prevalence, model quality, clinical validity, or fairness outcomes.
10. Never upload identifiable beneficiary information to third-party tools or cloud services without an approved privacy and security design.


## 8. Data cleaning and EDA

After authorized data is available:
1. Inventory files and schemas; preserve a reproducible raw-data manifest.
2. Create a variable dictionary with original variable, meaning, code labels, missing codes, units, derivation, and intended use.
3. Explicitly convert special missing codes using the official recode documentation; do not blindly replace every negative or high numeric value.
4. Verify eligibility and analysis population. Do not assume all records represent current pregnancies; NFHS-5 is a survey and often records retrospective birth/pregnancy information.
5. Check duplicates, impossible values, date/age consistency, missingness, weights, strata, PSU/cluster, and state/district codes.
6. Produce EDA: sample flow, distributions, missingness, label prevalence, subgroup counts, geographic coverage, and relevant cross-tabs.
7. Use survey weights where appropriate for population estimates, or document why an unweighted analysis is used. Do not compare weighted published statistics to unweighted sample proportions as if they must match.
8. Save figures, tables, code version, data manifest, and a concise EDA report.
9. Make the pipeline fail loudly on schema mismatch or missing required variables; do not silently continue with partial data.

Checkpoint: a second person should be able to understand which records were included, what each variable means, and how every reported statistic was produced.


## 9. Target definition and clinical safety

The earlier proposal suggested a composite high_risk label involving anemia, age at birth, short birth interval, prior cesarean, short maternal height, multiple birth, low birth weight, and ANC timing. This is only a provisional research idea, not an approved clinical label.

Before training, a qualified clinical reviewer must approve:
• The intended outcome and intended use.
• Which criteria are evidence-based and appropriate for this population and time period.
• How missing or conflicting values are handled.
• Whether the target represents an existing risk-factor checklist, retrospective risk classification, or another clearly named construct.
• Which variables may be used as predictors at the time a frontline worker would actually make a decision.
• How target components that occur after the decision point are excluded from features to prevent leakage.
• The limitations of using retrospective NFHS data to represent a prospective field workflow.

Important leakage warning: if low birth weight or later ANC information is part of the label, the same information—or close proxies—must not appear in model features when they would not be known at the intended decision time. A model trained to reproduce a composite label does not automatically predict future complications or mortality. It may simply identify the components used to construct the label.

Do not call the output a clinical diagnosis or a calibrated clinical probability without appropriate evidence. Use cautious language such as “model-estimated support score” only after a valid model exists. Until then, use “model unavailable” or unmistakably labeled synthetic demo examples.

The provisional recall target of 0.70 is a proposed evaluation goal, not a clinical standard. It requires sign-off and should be accompanied by precision, false positives, subgroup performance, and uncertainty.


## 10. Feature engineering and leakage prevention

Create a documented, reproducible feature pipeline. For each feature record:
• Source variable and code mapping.
• Unit and allowed range.
• Whether available at the point of use.
• Missing-value handling.
• Whether it is predictive, sensitive, or used only for auditing.
• Any known proxy or leakage risk.

Keep sensitive attributes (for example caste/tribal status, religion, wealth group, rural/urban) out of predictive features by default unless a formal ethical review explicitly justifies their use. They may be required for fairness auditing. Do not assume removing a sensitive column removes proxy effects.

Use preprocessing fitted on training data only. Avoid fitting encoders, imputers, scalers, feature selection, calibration, or resampling on validation/test data. Make train/validation/test boundaries explicit and reproducible.

Because NFHS data are clustered and geographically structured, compare appropriate split strategies. A state-held-out or grouped geographic evaluation can test generalization better than a purely random split, but the exact method must be justified and sample sizes reported. Do not claim that a split prevents all leakage merely because it is state-stratified.


## 11. Modeling, evaluation, threshold tuning, and calibration

Model development:
1. Establish a simple baseline (for example logistic regression) before a more complex model.
2. Add a tree-based challenger only if dependencies, data volume, and evaluation support it.
3. Use a fixed random seed and a recorded training manifest.
4. Handle class imbalance only within training folds; document sample weights and survey design decisions.
5. Compare models on validation data using metrics appropriate to the target and class balance.
6. Keep the final test set untouched until model selection, preprocessing, calibration policy, and threshold policy are locked.

Threshold tuning:
• Evaluate a configurable grid of thresholds using validation data only.
• Report confusion matrix, recall, precision, specificity, F1, balanced accuracy, ROC-AUC, and precision-recall metrics where appropriate.
• If no threshold reaches the recall target, report that honestly.
• Specify deterministic tie-breaking; the threshold sweep and train.py must use exactly the same policy. Test this explicitly.
• Save selected threshold, metric table, model hash/version, data manifest, split identity, code version, policy, and timestamp.

Calibration:
• Calibration is optional and must be justified.
• If using post-hoc calibration, reserve a dedicated calibration split or use a documented leakage-safe cross-validation procedure.
• Compare Brier score and reliability/calibration plots before and after calibration when data are sufficient.
• Do not fit calibration on the final test set.
• Do not label a probability “clinically calibrated” solely because a calibration metric was calculated.
• If data are insufficient, clearly mark calibration as blocked or not evaluated.

Real evaluation remains blocked until authorized data, approved target, and a genuine training run exist. Synthetic fixtures may test metric functions and edge cases only.


## 12. Explainability with SHAP

After a valid model exists:
• Confirm SHAP support for the selected model and installed versions.
• Produce global feature-importance summaries and per-record explanations on appropriate evaluation examples.
• Verify explanations are numerically and semantically consistent with model inputs.
• Translate technical factors into plain language without implying causation.
• Explain that SHAP describes how the model used inputs; it does not prove why a medical outcome occurred.
• Do not expose sensitive data in screenshots, logs, reports, or demo videos.
• If no valid model exists, build the page state and explanatory UI using clearly labeled mock fixtures, but do not show invented SHAP values as real model output.


## 13. Fairness audit and mitigation

Audit the model after valid evaluation. Potential groups include rural/urban, wealth quintile, caste/tribal categories, and other justified groups supported by the data. Apply privacy and ethical review to reporting sensitive groups.

Report by group:
• Sample count and positive-label count.
• True-positive rate/recall, false-positive rate, precision, selection rate, and relevant calibration metrics where estimable.
• Absolute gaps and uncertainty intervals where feasible.
• Missingness and data coverage differences.
• Overall performance alongside subgroup performance.

Small subgroup sizes can make metrics unstable. Suppress or flag unreliable estimates rather than treating them as definitive. Fairness metrics can conflict; no single metric proves a model is fair.

Mitigation experiments may include sample reweighting, threshold-based approaches, or other justified methods. Evaluate each on validation data and confirm on the untouched test set after the approach is locked. Document changes to accuracy, recall, precision, calibration, and subgroup gaps. Do not promise that a particular gap will shrink before measuring it.

Do not use group-specific thresholds in a real deployment without legal, clinical, ethical, and operational review. Fairness results are a research audit, not certification.


## 14. PWA, offline behavior, multilingual UI, and data safety

PWA requirements:
• Responsive layouts for small Android screens and laptop screens.
• Installability with manifest, icons, HTTPS deployment requirements, and service-worker registration as appropriate.
• Cache only the app shell and explicitly approved static resources. Provide an understandable “offline/online” indicator.
• Store records locally with IndexedDB (or a justified equivalent), with schema versioning and safe error handling.
• Explain that browser storage can be cleared or lost if the device is reset; offline storage is not a substitute for a backup.
• Avoid storing unnecessary sensitive details. Add a local data-clear/export workflow only after the privacy implications are considered.
• No silent upload. If synchronization is added later, require explicit consent, secure authentication, encryption in transit, conflict handling, access controls, and a threat/privacy review.
• Do not place secrets or API keys in frontend code.

Multilingual UI:
• Use centralized translation dictionaries rather than scattered inline strings.
• Support English, Hindi, Kannada, Telugu, and Tamil as initial configurable languages.
• Store language choice locally, handle long text and appropriate fonts, and test layout overflow.
• Clinical instructions must be reviewed by qualified speakers/health professionals before real use. Machine-translated safety-critical text is not sufficient.
• If a translation is missing, use a clearly handled fallback and do not display blank or misleading labels.

Offline AI:
Offline UI and offline inference are different. The app can open and save local forms offline before AI exists. Genuine offline inference requires a trained, approved model, a compatible runtime, packaging, device-performance tests, and model-version management. Do not claim offline AI until this path is demonstrated end-to-end.


## 15. Existing Streamlit dashboard

Preserve the existing Streamlit dashboard as the research/admin analytics surface. Inspect the current pages before adding or renaming anything. The intended page capabilities are:
1. Overview: project status, data provenance, and model readiness.
2. District analytics: aggregate statistics only where source and denominator are valid.
3. Triage/review: only valid model outputs; otherwise a clear unavailable/demo state.
4. Explainability: SHAP output from a real model, with limitations.
5. Fairness: subgroup metrics, sample sizes, uncertainty, and mitigation comparisons.
6. What-if: clearly labeled scenario analysis. Unless a causal design exists, do not describe slider changes as proven real-world intervention effects.

Never display invented district rates, invented model scores, fabricated fairness gaps, or synthetic data as real. Label every demo dataset and demo result at the point of display.


## 16. Phase-by-phase execution plan and short Claude prompts

Use one phase at a time. Paste the relevant prompt, inspect Claude's report, and continue only after the checkpoint passes.

PHASE 0 — Repository audit and safe baseline
Prompt:
“Inspect the entire SakhiSetu repository, Git status, entry points, dependencies, tests, existing Streamlit pages, and current data/model artifacts. Do not modify files yet. Report what exists, what is untracked, which features are verified, blockers, and a safe implementation order. Do not assume previous steps are complete.”

Checkpoint: an accurate repository inventory and no destructive changes.

PHASE 1 — Stabilize current tests and project safety
Prompt:
“Using the repository audit, run existing tests and inspect .gitignore, dependency manifests, and data/secret handling. Fix only clear, reproducible issues without deleting or overwriting user work. Add regression tests for threshold tie-breaking consistency between train.py and evaluate_threshold.py. Report exact commands and actual results; do not claim unrun tests passed.”

Checkpoint: existing behavior understood; sensitive files remain excluded; deterministic threshold policy tested.

PHASE 2 — Build PWA shell
Prompt:
“Implement a responsive, installable SakhiSetu PWA for Android and laptops while preserving the Streamlit dashboard. First confirm the best frontend stack for this repository. Build the app shell, navigation, home screen, beneficiary form, follow-up form, records list, accessible layout, and model-unavailable state. Add setup instructions and tests. Do not claim offline operation until tested.”

Checkpoint: app starts locally and works at phone/laptop viewport sizes.

PHASE 3 — Offline storage and language support
Prompt:
“Extend the SakhiSetu PWA with service-worker app-shell caching and local record persistence using IndexedDB or a justified equivalent. Add centralized English, Hindi, Kannada, Telugu, and Tamil dictionaries with a language selector. Test offline reload, create/read/update behavior, language switching, missing translations, and storage errors. Do not add synchronization or real AI yet.”

Checkpoint: offline app shell and local records tested; limitations documented.

PHASE 4 — Data readiness and authorized ingestion
Prompt:
“Inspect the data pipeline and implement safe NFHS-5 ingestion readiness: manifest, schema checks, checksum, codebook-based variable mapping, row-count report, and fail-loudly validation. Do not download restricted data, request credentials, bypass access, or substitute an unverified mirror. If authorized data is absent, finish tests with synthetic fixtures and report real-data work as BLOCKED.”

Checkpoint: ingestion code is testable without pretending the real dataset exists.

PHASE 5 — EDA and data dictionary
Prompt:
“Implement reproducible EDA and a data dictionary only for variables verified against the official NFHS-5 recode documentation. Report missingness, population filters, weights/design variables, subgroup counts, and aggregate sanity checks. If the authorized dataset is absent, generate the pipeline and synthetic tests only; mark all real-data findings BLOCKED.”

Checkpoint: clear population and variable definitions; no guessed mappings.

PHASE 6 — Clinical target and feature review
Prompt:
“Create a target-definition proposal and training-manifest template. Identify target-component leakage, post-decision variables, missing-data rules, and sensitive attributes. Do not finalize the label or train until clinical sign-off is recorded. Add validation that prevents outcome leakage and document the intended decision-time inputs.”

Checkpoint: reviewer approval required before training.

PHASE 7 — DuckDB analytics
Prompt:
“Implement or complete DuckDB tables and reproducible SQL analytics for valid district-level aggregates, urban/rural comparisons, ANC timing where supported, and wealth-group analysis. Validate denominators, weights, join keys, and missingness. Use only verified data; label fixtures as synthetic and report actual test results.”

Checkpoint: SQL queries tested and definitions documented.

PHASE 8 — Model training and evaluation
Prompt:
“Inspect the approved target, data manifest, and feature pipeline. If authorized data and clinical approval are missing, do not train a real model. Otherwise train a baseline and justified challenger with leakage-safe splits, reproducible seeds, documented class imbalance handling, and a held-out test set. Save model card, manifest, and genuine metrics. Never fabricate performance.”

Checkpoint: genuine model artifact plus reproducible training command, or a clear blocker.

PHASE 9 — Threshold selection and calibration
Prompt:
“Verify train.py and evaluate_threshold.py use identical deterministic threshold tie-breaking. Tune thresholds on validation data only; report precision/recall trade-offs and all required metrics. Add calibration only with a leakage-safe calibration split or justified cross-validation. Keep the final test set untouched. If prerequisites are absent, report BLOCKED and test software with synthetic fixtures only.”

Checkpoint: saved provenance matches actual threshold policy; real metrics only if supported.

PHASE 10 — SHAP explainability
Prompt:
“Implement global and per-record SHAP explanations for the verified trained model, with tests and plain-language limitations. Never invent SHAP values. If no valid model exists, complete only the UI/data contract and clearly labeled mock-state tests.”

Checkpoint: explanations linked to a model/version and tested.

PHASE 11 — Fairness audit
Prompt:
“Implement subgroup fairness evaluation with sample counts, recall/TPR, FPR, precision, selection rate, relevant uncertainty, and caveats. Audit only groups supported by the data and approved for analysis. Do not report results until a real evaluation run exists. Add synthetic unit tests that are explicitly not model evidence.”

Checkpoint: reproducible fairness report or a clearly marked blocker.

PHASE 12 — Mitigation
Prompt:
“Compare justified fairness mitigation methods on validation data, documenting overall and subgroup trade-offs. Preserve an untouched test set and evaluate the selected approach only after it is locked. Do not claim gaps improved unless actual results demonstrate it. Avoid group-specific thresholds in deployment without formal review.”

Checkpoint: before/after evaluation with methods, caveats, and evidence.

PHASE 13 — Integrate PWA, model interface, and Streamlit
Prompt:
“Integrate the ASHA PWA with a versioned prediction interface only if a real approved model exists. Support model-unavailable, incomplete-input, offline, and inference-error states. Keep Streamlit as the research/admin dashboard. Do not expose raw training data or sensitive records. Test all interfaces and preserve existing functionality.”

Checkpoint: end-to-end flow works, or clearly indicates model unavailable.

PHASE 14 — What-if analysis, safety, and privacy review
Prompt:
“Implement a what-if page as scenario analysis, clearly separating model association from causal effects. Review privacy, local storage, data deletion, offline behavior, sensitive data exposure, disclaimers, and translated safety text. Do not add cloud sync without explicit security design.”

Checkpoint: scenario and privacy limitations visible.

PHASE 15 — Final verification and demo
Prompt:
“Run all available tests, lint/type checks if configured, and a manual end-to-end checklist for laptop, Android viewport, PWA install, offline reload, local persistence, language switching, Streamlit, data readiness, model readiness, explanations, and fairness pages. Inspect Git status and diff where possible; if files remain untracked, say so and review their contents directly. Create README, architecture, data statement, model card or blocked template, limitations, setup instructions, and a 3-minute demo script. Report only actual results and remaining blockers.”

Checkpoint: reproducible run instructions, honest report, no false claims.


## 17. Testing checklist

Software tests:
• Existing unit tests continue to pass.
• Invalid schema, missing required variables, corrupt/empty files, and single-class labels fail safely.
• Threshold selection and deterministic tie-breaking are tested.
• Train/validation/calibration/test separation is enforced and documented.
• Feature preprocessing is fitted only on training data.
• Artifact metadata and model identity are persisted.
• Fairness metrics handle absent groups and small counts safely.
• PWA form validation, local persistence, offline reload, language switching, and storage failure are tested.
• UI handles no model, invalid input, inference exception, and incomplete data.
• Existing Streamlit pages still start.
• Sensitive files are ignored by Git; no secrets are committed.

Manual checks:
• Android-sized screen and laptop layout.
• Keyboard navigation, labels, contrast, readable errors, and long translated strings.
• Install PWA and launch it after disconnecting network.
• Save and retrieve a test record offline.
• Restart browser/app and verify expected persistence.
• Confirm every synthetic fixture has a visible demo label.
• Confirm no model score appears when no approved model is available.

Every report must distinguish automated tests, manual checks, synthetic fixtures, and real-data/model evaluation.


## 18. Git and change-management rules

Because the repository currently has untracked files:
1. Begin with git status and a file inventory.
2. Do not run git reset --hard, git clean, mass deletion, or destructive migration commands.
3. Do not overwrite existing files without reading them first.
4. Make small, phase-scoped changes.
5. Review changed and untracked files directly if a conventional diff cannot show them.
6. Never commit raw datasets, local records, credentials, tokens, model artifacts containing sensitive information, or large generated outputs unless explicitly approved and safe.
7. Ask before initializing/restructuring Git or making commits. A commit is not a prerequisite for coding, but a safe backup/checkpoint is recommended.
8. At the end of every phase report files created/changed, commands run, actual test output, known failures, and next recommended phase.


## 19. Documentation and final deliverables

The finished repository should include:
• README.md: project summary, problem, research gap, features, architecture, setup, limitations, screenshots, demo steps.
• docs/architecture.md: PWA, Streamlit, data/model layers, offline boundaries.
• docs/data_dictionary.md: verified variables and derivations.
• docs/target_definition.md: approved target, rationale, timing, leakage analysis, reviewer sign-off.
• docs/data_statement.md: source, authorization, survey design, population, limitations, and transformations.
• docs/model_card.md: intended use, training data, splits, metrics, calibration, fairness, limitations, version.
• docs/privacy_and_safety.md: local storage, data minimization, deletion, sync policy, safety messaging.
• reports/step_completion_report.md: real work completed and blockers.
• requirements/dependency manifest with tested versions.
• Test suite and reproducible commands.
• Demo script and screenshots/video that do not expose sensitive information.

If a deliverable is blocked, create a template that explicitly says “pending” rather than filling it with invented content.


## 20. Success criteria and reporting rules

The original draft proposed targets such as ROC-AUC ≥ 0.78, recall ≥ 0.70, urban/rural TPR gap ≤ 0.10, wealth-group TPR gap ≤ 0.10, and dashboard load-to-interactive under five seconds. Treat these as provisional project goals only. The recall target needs sign-off; fairness gaps are not universally achievable or sufficient proof of fairness. Report targets alongside actual results and methods, and do not tune to a target using the final test set.

Product readiness:
• PWA works on phone and laptop.
• Offline app shell and local record persistence have been demonstrated.
• Language selector works and translations are reviewed.
• Model-unavailable state is safe and clear.
• Existing Streamlit dashboard remains usable.

Research readiness:
• Authorized dataset and provenance verified.
• Clinical target and manifest approved.
• Real training/evaluation is reproducible.
• Threshold and calibration decisions are leakage-safe.
• SHAP and fairness outputs correspond to actual model runs.
• Limitations and subgroup uncertainty are documented.

Never write résumé claims such as “87% accuracy,” “AUC 0.82,” or “reduced fairness gap by X%” unless the exact number was produced by a reproducible run and is accurately described. Never call a software demo a clinically validated system.


## 21. Final 3-minute demonstration structure

0:00–0:30 — Problem and user: explain the ASHA follow-up prioritization challenge and the offline-first goal.
0:30–1:10 — PWA: show mobile/laptop layout, language switching, beneficiary form, and saving a clearly labeled test record.
1:10–1:35 — Offline: disconnect network, reload the app shell, and retrieve the saved test record. State exactly what works offline.
1:35–2:05 — Research dashboard: show verified aggregate analytics or explicitly labeled demo data. Explain provenance.
2:05–2:35 — Model/explainability/fairness: show real outputs only if a valid trained model and evaluation exist. Otherwise show the blocked-state message and explain the validation plan.
2:35–3:00 — Limitations and next steps: explain that SakhiSetu supports human review, does not diagnose, and requires data/clinical approval before real risk outputs.

Do not stage fake metrics or present synthetic records as real women or real NFHS observations.


## 22. First instruction to Claude

Paste this first, along with this document:

“Read the attached SakhiSetu Complete Project Master Guide fully. Treat it as the project specification, but verify all facts against the current repository. Start with Phase 0 only: inspect the repository, Git status, existing Streamlit dashboard, tests, dependencies, and artifacts. Do not modify any files yet. Return a concise inventory of what exists, what is missing, which items are blocked by authorized data/clinical approval, and the safest next action. Preserve every existing file. Do not claim tests or features exist unless verified.”

After reviewing Claude’s Phase 0 report, ask it to execute Phase 1. Continue phase by phase. This is more reliable and generally uses less context than asking Claude to build everything in one turn.
