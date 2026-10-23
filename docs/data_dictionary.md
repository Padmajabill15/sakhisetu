# SakhiSetu data dictionary

Status: **PENDING — no variable is verified against an NFHS-5 file yet.**
Last updated: 2026-10-23. Source of the entries below: [reports/variable_mapping.md](../reports/variable_mapping.md).

## Verification levels

A variable may be used in the pipeline only at level 2.

| Level | Meaning |
|---|---|
| 0 — Candidate | Named as possibly useful; nothing checked. |
| 1 — Manual definition checked | Meaning, unit and base population read from the DHS-7 Recode Manual (DHSG4, page cited). |
| 2 — **Verified** | Level 1 **plus** presence, value labels, special/missing codes, units and coverage confirmed in the authorized NFHS-5 IR file and its own data dictionary. |

## Verified variables (level 2)

_None._ This table stays empty until authorized NFHS-5 individual data are inspected (guide §7–8).

| Variable | Meaning | Unit / codes | Missing codes | Derivation | Intended use | Verified on (date, file checksum) |
|---|---|---|---|---|---|---|

## UNVERIFIED — pending NFHS-5 file and recode-dictionary check

Every entry below is at **level 1** (definition from DHSG4) unless noted. Full wording, base populations and
caveats are in [reports/variable_mapping.md](../reports/variable_mapping.md); this table is a summary.

| Variable | Meaning (DHSG4) | Unit / scaling to confirm | Intended role | Main open check |
|---|---|---|---|---|
| `v000` | Survey identifier (country code + recode phase) | Expected `IA7` is inferred, not observed | Provenance check only; never a predictor | Observed value in the file |
| `v001` | Cluster / sample-point number | Identifier | Survey design; not a predictor | Presence |
| `v002` | Household number | Identifier | Record key; not a predictor | Presence |
| `v003` | Respondent line number | Identifier | Record key; not a predictor | Presence |
| `v012` | Age in completed years at interview | Years | Candidate predictor; subgroup attribute | Range, special codes |
| `v025` | Type of place of residence (urban/rural) | Value labels | Audit group; contextual predictor only after review | NFHS-5 codes/labels |
| `v190` | Wealth index group (household-based) | Ordered groups | Audit group; predictor only after ethics review | Codes, availability |
| `v453` | Hemoglobin level | g/dL with 1 implied decimal | Candidate measurement after coverage review; never a label by itself | Measured subset, special codes |
| `v455` | Result of hemoglobin measurement | Status codes | Data-quality field, not a predictor | Codes |
| `v213` | Currently pregnant | Yes/no/DK codes | Population descriptor; not all records are pregnancies | Codes |
| `v214` | Duration of current pregnancy (imputed) | Months; imputation rules | Descriptor; predictor only after timing review | Unit, special values |
| `v208` | Births in the last five years (months 0–59) | Count | Descriptive cohort indicator | Availability |
| `MIDX` | Index into birth-history records (`1` = most recent) | Index | Selects a birth-history entry; not a current pregnancy | File layout |
| `m13` | Months of pregnancy at first ANC visit (last birth) | Months; special values | Historical descriptor; **leakage risk** as a current-pregnancy feature | Codes, base population |
| `m14` | Number of ANC visits (last birth); `0` = none | Count | Historical descriptor; **leakage risk** | Special values, period |
| `m19` | Child's birth weight | kg (3 implied dp) or g; `9996` = not weighed | Possible outcome component only; **post-decision, leakage risk** | Unit, codes |
| `v438` | Height | cm with 1 implied decimal | Candidate measurement after quality review | Measured subset, codes |
| `v445` | BMI | 2 implied decimals | Candidate derived measure | Measured subset, codes |
| other `hv*` household fields | Household conditions; some copied to IR, some need a merge | — | Context variables; fairness review required | Whether present in IR or needs household recode |

## Derived variables

_None defined._ The provisional composite label in `src/features.py` (`construct_provisional_high_risk`) is a
research proposal pending clinical review ([target_definition.md](target_definition.md)); it is not an approved
derivation and is not listed here until signed off.

## How to promote a variable to level 2

1. Open the authorized IR file's own data dictionary and value labels; record the file name and SHA-256.
2. Confirm presence, codes, special/missing values, unit scaling and the population it covers.
3. Move the row into **Verified variables** with those details and the date; keep the DHSG4 page reference.
4. If a check fails or differs from DHSG4, record it in `reports/variable_mapping.md` and leave the row here.
