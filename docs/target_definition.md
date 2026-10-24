# Target definition — clinical review packet

**Status: PENDING clinical review. No target is approved; training is refused until Section 6 is signed.**
Prepared 2026-10-24 for a qualified clinical reviewer (obstetrics / community medicine). Guide §9–10.

This packet asks the reviewer to make decisions. It does not propose that any criterion is clinically correct.
Thresholds below are **as currently written in the code** (`src/features.py`), recorded for review, not
recommendations. Their source in the code is noted as a prompt instruction, not a cited guideline.

Background, if needed: [feature engineering protocol](../reports/feature_engineering_protocol.md),
[variable mapping](../reports/variable_mapping.md), [modeling protocol](../reports/modeling_protocol.md),
[data dictionary](data_dictionary.md).

## 1. Intended use (reviewer to confirm or correct)

- **User:** ASHA worker or ANM during routine pregnancy follow-up.
- **Decision supported:** whether a woman's record should be prioritised for **human review** by an ANM or
  doctor. Not a diagnosis, not a referral decision, never a reason to delay care when a danger sign is present.
- **Decision point:** a follow-up visit during the current pregnancy.

> Reviewer: ☐ Agree ☐ Agree with changes (write below) ☐ Disagree
>
> Notes:

## 2. The core problem to decide first

NFHS-5 is a **cross-sectional, retrospective survey**. Most maternal details describe a woman's **most recent
past birth**, recorded after delivery, not a pregnancy in progress. A model trained on it can at best learn
patterns in past births; it cannot be assumed to predict outcomes of a current pregnancy.

Choose what the label will represent:

| Option | Meaning | Main limitation |
|---|---|---|
| A | A **risk-factor checklist** that is fully known at the decision point (e.g. height, prior obstetric history) | A rule may be simpler and safer than a model; a model would mostly reproduce the checklist |
| B | A **retrospective classification** of the most recent birth (e.g. complication or low birth weight occurred) | Outcomes happen after the decision point; results describe past births, not prospective risk |
| C | Another named construct (describe) | — |
| D | NFHS-5 is not suitable for a supervised label; use descriptive analytics only | No model is trained |

> Reviewer choice: ☐ A ☐ B ☐ C ☐ D  Notes:

## 3. Candidate label components

"Timing" is relative to the decision point in Section 1. A component that is also a predictor is leakage:
**anything used in the label is automatically barred as a predictor** (`OUTCOME_OR_POST_OUTCOME_COLUMNS` in
`src/features.py`).

| Component | Source variable (DHSG4) | As currently coded | Known at decision point? | Leakage / validity risk | Code status | Reviewer decision |
|---|---|---|---|---|---|---|
| Anaemia | `v453` haemoglobin, g/dL ×10 | below 11.0 g/dL | Measured **at interview**, not necessarily during pregnancy | Measurement timing; altitude/smoking adjustment; who was measured | Implemented (provisional) | ☐ Include ☐ Exclude ☐ Change: |
| Short maternal height | `v438` height, cm ×10 | below 145 cm | Yes (stable) | Measured subset only | Implemented (provisional) | ☐ Include ☐ Exclude ☐ Change: |
| Maternal age at birth | not mapped (`v012` is age at interview) | — | Yes, if derived correctly | Needs birth-history date derivation | Unresolved | ☐ Include ☐ Exclude ☐ Change: |
| Short birth interval (< 24 months) | not mapped | — | Yes, for prior births | Needs birth-pair reference | Unresolved | ☐ Include ☐ Exclude ☐ Change: |
| Previous caesarean | not mapped | — | Yes | Variable not verified | Unresolved | ☐ Include ☐ Exclude ☐ Change: |
| Multiple birth | not mapped | — | Only for current pregnancy if scanned | Plurality of which pregnancy | Unresolved | ☐ Include ☐ Exclude ☐ Change: |
| Low birth weight | `m19` birth weight | — | **No — after delivery** | Strong post-decision leakage; unit coding | Unresolved | ☐ Include ☐ Exclude ☐ Change: |
| No / late ANC | `m13`, `m14` (last birth) | — | Partly; refers to a **past** birth | Prior-birth base population; "late" undefined | Unresolved | ☐ Include ☐ Exclude ☐ Change: |

## 4. Rules the reviewer must set

| Question | Current code behaviour | Reviewer decision |
|---|---|---|
| Positive rule (any one component? a score?) | Any one triggered component gives a provisional positive | |
| When is a woman **negative**? | Never inferred while any component is unresolved; she stays *unknown* and is excluded from training | |
| Missing or invalid measurement | Recorded as unknown, never as negative | |
| Eligible population (who is in the cohort) | Must be supplied as a verified mask; `v213` is not interpreted automatically | |
| Predictors allowed at the decision point | None approved (`DEFAULT_PREDICTOR_SPECS` is empty) | List: |
| Sensitive attributes (age, residence, wealth, pregnancy status) | Barred as predictors; used only for the fairness audit | ☐ Keep barred ☐ Allow (justify): |
| Minimum recall target | 0.70 is provisional, not a clinical standard | ☐ Accept ☐ Change to: ☐ No target |
| Acceptable false-positive burden on ANMs | Not set | |

## 5. Stated limitations (to appear in the model card)

- The label is a research construct, not a diagnosis or a validated clinical standard.
- A model trained to reproduce a composite label may simply rediscover its components.
- Retrospective survey data do not represent a prospective field workflow without external validation.
- A state/UT held-out split tests geographic shift but does not remove all leakage or bias.

## 6. Sign-off

Training stays blocked until this section is complete **and** the training manifest
([template](training_manifest.template.json)) is filled in with `"approval_status": "approved"` and this
document's reference.

| Field | Value |
|---|---|
| Reviewer name | PENDING |
| Role and qualification | PENDING |
| Institution | PENDING |
| Date | PENDING |
| Decision | ☐ Approved ☐ Approved with changes (listed above) ☐ Rejected |
| Reference written into the manifest (`approval_reference`) | PENDING |
| Signature | |

## 7. After sign-off: filling the training manifest

1. Copy `docs/training_manifest.template.json` to a local file outside Git (it names the reviewer); do not edit
   the template itself — `tests/test_manifest_template.py` checks that it stays unapproved.
2. Replace every `PENDING` value with the decisions above. JSON allows no comments; extra keys are rejected.
3. Set `approval_status` to `"approved"` and both `label_is_complete` and `label_is_clinically_reviewed` to
   `true` **only** if Section 6 says Approved.
4. Add only predictors the reviewer listed in Section 4, each with a level-2 data-dictionary entry.
5. Put approved fairness-audit fields (e.g. residence, wealth group) in `audit_group_columns`, never in `features`.
6. Train: `python -m src.train data/processed/<cleaned>.dta --approval <your manifest>.json`.
