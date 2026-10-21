# Feature Engineering and Provisional Risk-Label Protocol

## Verification status

The original `SakhiSetu_Build_Document.md` is not present in this workspace. The thresholds described below are therefore recorded as criteria supplied in Prompt 7, not as verified contents of the build document. No authorized NFHS-5 IR dataset is present. All behavior has been tested only with clearly named temporary synthetic fixtures; no real features or labels have been generated.

DHS registration and project-specific access approval remain required. The official listing previously checked names `IAIR7EDT.ZIP`; after approval, inspect its contents and actual extracted `.dta` name rather than inferring it from the archive name.

## Intended population and prediction time

The intended use is a **triage-support estimate for a currently pregnant woman at the time a frontline worker prioritizes follow-up**, using information available at that encounter. It is not a prediction of maternal death, a diagnosis, or a validated clinical standard.

The women’s IR file is not inherently restricted to currently pregnant women. `v213` is documented as current pregnancy, but its NFHS-5 value labels and eligibility codes have not been inspected. `features.py` therefore requires a caller-supplied, row-aligned Boolean `eligible_population` mask for label construction and does not decode `v213` itself. Such a mask must not be supplied until its values and target population have been verified.

Historical birth and care variables may be unavailable at the proposed prediction time or may describe a different pregnancy. They must not be silently promoted to current-pregnancy predictors.

## Criterion review

Thresholds below are those explicitly supplied in Prompt 7. They are provisional research criteria and must be reconciled with the unavailable build document, the NFHS-5 questionnaire/dictionary, and qualified clinical review.

| Prompt criterion | Candidate variable / documentation | Engineering status | Reason and risk |
|---|---|---|---|
| Hemoglobin below 11 g/dL | `v453`: hemoglobin in g/dL with one implied decimal (DHS-7 manual p.80); raw stored value is scaled by 10 for units. | Implemented as a **conditionally evaluated** criterion when the caller supplies verified target-population eligibility. | Actual NFHS-5 measurement eligibility, pregnancy timing, selected biomarker population, and data-specific special codes remain unverified. It must not be interpreted clinically without review. |
| Maternal age at birth below 18 or above 35 | `v012` is current age at interview (manual p.46), not a verified age-at-birth value for the relevant pregnancy. | Disabled / unresolved. | Do not substitute current age for age at birth. A birth-specific age mapping and reference pregnancy are needed. |
| Birth interval below 24 months | No confirmed variable and exact birth-pair reference are documented in the current map. | Disabled / unresolved. | Variable name, interval construction, preceding birth reference, and missing/special codes must be verified. |
| Previous cesarean delivery | No confirmed variable mapping for the target pregnancy is in the current map. | Disabled / unresolved. | Do not infer it from provider or delivery variables without the NFHS-5 dictionary and exact question definition. Historical delivery fields may not be available at current triage time. |
| Maternal height below 145 cm | `v438`: respondent height in centimeters with one implied decimal; divide stored value by 10 (manual p.79). | Implemented as a **conditionally evaluated** criterion when the caller supplies verified target-population eligibility. | Actual NFHS-5 measurement eligibility and special codes remain unverified. The threshold is from Prompt 7, not the missing build document. |
| Multiple birth | No confirmed IR mapping for plurality of the relevant pregnancy is documented in the current map. | Disabled / unresolved. | Do not guess a variable or infer a current multiple pregnancy from historical birth records. |
| Birth weight below 2.5 kg | `m19`: birth weight, with country-dependent storage units; manual documents `9996` for not weighed (p.70). | Disabled / unresolved. | NFHS-5 units and labels are unverified. It is a post-delivery measure and would leak future information for a current-pregnancy triage prediction. `9996` must not be numerically compared to the threshold. |
| No or late antenatal care | `m14`: number of ANC visits, with `0` meaning no ANC; `m13`: first ANC timing in months from pregnancy start, for a manual-defined last-birth history population (manual p.69). | Disabled / unresolved as a current-pregnancy label component. | These variables may refer to a previous birth, not the current pregnancy. The meaning of “late,” exact NFHS-5 coding, and current-pregnancy availability are not confirmed. |

The current code evaluates only the two supported source-variable/scaling pairs, and only inside an explicitly supplied eligible population **and** explicit row-aligned validity masks for each measurement. Those masks must be defined from the verified NFHS-5 dictionary and measurement-status fields so special numeric codes are not treated as observed values. It does not produce a negative final label: if no implemented criterion triggers, `high_risk` remains unknown because the other criteria are unresolved. A positive from an implemented criterion is still **provisional**, not a validated medical determination.

## Feature-matrix policy

`src.features.load_verified_cleaned_data` accepts only a processed `.dta` whose adjacent (or explicitly supplied) cleaner quality report matches its path, output checksum, output size, and verified survey identity. It loads only requested columns. Synthetic reports are rejected unless test-fixture opt-in is explicit.

`build_predictive_features` requires an explicit `FeatureSpec` for each input, including transformation kind, mapping reference, and provenance status. It has no default predictor list because the original project design is unavailable and no non-sensitive, time-valid feature has yet been confirmed. It blocks known fairness attributes (`v012`, `v025`, `v190`, `v213`) and outcome/post-outcome components (`v453`, `v438`, `v208`, `m13`, `m14`, `m19`, `high_risk`) from the predictive matrix. These may be retained separately for population definition, audit, or label construction as appropriate.

No imputation is performed. Numeric missingness remains missing. Categorical features require explicit levels; missing and unknown levels remain NA across one-hot columns rather than becoming all-zero. Invalid numeric values raise an error rather than being silently coerced.

This is a framework for reviewed specifications, not an assertion that any current predictor is approved. Education, water/sanitation, wealth, residence, and access-to-care variables require exact NFHS-5 mapping, prediction-time review, and fairness review before inclusion.

## Label output and audit trail

`construct_provisional_high_risk` is separate from feature generation. It requires an eligibility Series and one verified measurement-validity Series per supported criterion, all aligned to the verified data. It returns a nullable Boolean `high_risk`, a per-supported-criterion audit status and contribution flag, and a JSON `criteria_audit` column containing each unresolved criterion and its reason.

- A supported positive criterion produces `high_risk=True` for an eligible row.
- Missing measurements, invalid values, unknown/ineligible population status, or no supported positive leave the composite unknown (`NA`), never automatically `False`.
- The unresolved criteria remain recorded on every row's audit trail.
- Source records are not modified; the function returns a separate result frame and writes no dataset or statistics to disk.

## Remaining requirements before real use

1. Obtain authorized DHS access and the actual NFHS-5 Individual Recode.
2. Read its delivered dictionary and verify `v000`, variable presence, code labels, missing values, units, measurement eligibility, and reference periods.
3. Locate and read the original build document; reconcile exact thresholds and label logic.
4. Define the target population and prediction time with a qualified maternal-health reviewer.
5. Resolve all currently disabled criteria or explicitly approve a narrower research label; assess whether historical/post-delivery variables cause temporal leakage.
6. Approve a non-sensitive, prediction-time-available feature specification and a missingness policy before model development.

No feature matrix or provisional label has been produced from real NFHS-5 data. The code and tests are preparation only.
