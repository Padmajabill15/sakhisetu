# Step 3 Cleaning Protocol

## Current status

No authorized NFHS-5 IR `.dta` file is available in `data/raw/individual/`. The cleaner has been exercised only with temporary synthetic Stata fixtures. No real individual-level records have been cleaned. The current public DHS listing names the restricted Stata archive `IAIR7EDT.ZIP`; verify its actual contents after approved download and do not assume the extracted `.dta` filename.

The original build document is not present in this workspace. This protocol follows the existing variable map and the official DHS-7 recode manual (DHSG4); confirm the project-specific requirements and NFHS-5 data dictionary once available.

## Provenance and identity checks

Before processing, `src.clean_data` requires:

- An existing extracted `.dta` inside `data/raw/individual/`.
- A validation sidecar created by `src.validate_data` for the exact same resolved path.
- Matching file size and SHA-256 checksum.
- `survey_identity_match: true` and the expected `v000` value from validation provenance.
- A second call to `validate_ir_file`, which re-reads selected identifier/mapped fields and verifies actual `v000` values against the expected value.
- Required columns `v000`, `v001`, `v002`, `v003`, `v012`, `v025`, `v190`, `v208`, and `v453`.

The cleaner never downloads data, accepts a ZIP as a Stata file, uses a mirror, or requests credentials. It refuses an existing output or quality-report path. Output paths must resolve inside the same project's `data/processed/` directory and use `.dta`.

## Definitions and supported checks

- `v000` identifies the survey; the expected exact value must already be verified against the official documentation and recorded in validator provenance.
- `v001`, `v002`, and `v003` form the respondent key (DHS-7 Recode Manual p.45). Repeated keys are counted, not removed.
- `v012` is respondent age in completed years (manual p.46). Values outside the general DHS women's interview age range 15-49 are reported for review, never clipped or removed.
- `v025` is de facto place-of-residence type (manual p.47), and `v190` is the wealth index (manual p.51). Observed codes are compared with embedded Stata value labels when those labels exist. If labels are absent, codes are reported as requiring manual review; the cleaner does not assume a code map.
- `v453` is hemoglobin in g/dL with one implied decimal place (manual p.80). No threshold or numeric plausibility bound is applied: measurement eligibility, storage scaling, and NFHS-5-specific value conventions need verification.
- `v208` is total births in interview months 0-59, where month 0 is the interview month (manual p.55). The cleaner reports the count of respondents with `v208 > 0` as a recent-birth candidate count. It does not filter on it or call those births live births.
- `MIDX` indexes birth-history occurrences; births in the recode-defined last three/five years have entries, and `MIDX=1` denotes the most recent occurrence (manual pp.67, 75). The cleaner does not reshape birth-history fields or treat them as a current pregnancy.
- `m13` is timing of the first antenatal visit in months from pregnancy start, for the manual-defined last-birth occurrence/population (manual p.69); it is numeric timing, not a provider category. Its actual NFHS-5 codes and eligibility still require dictionary review.
- `m14` counts antenatal visits for its manual-defined last-birth reference period; zero means no antenatal care (manual p.69). `m19` stores birth weight with country-dependent implied units and documents `9996` as not weighed (manual p.70). Neither is recoded; their NFHS-5 values are preserved.

## Cleaning decisions

This initial cleaner is deliberately conservative and makes a validated processed copy rather than guessing at substantive recodes:

- The output Stata file is copied byte-for-byte after its checksum is verified. All columns, records, value labels, ordinary values, and Stata extended-missing values remain unchanged.
- No record is filtered or removed. Duplicate DHS respondent keys and duplicate full-row fingerprints are counted and reported only. A hash is used for exact-row comparison; no respondent values are written to the report.
- Missing values and Stata special missing values are counted separately per column. Values such as `998`, `999`, and `9996` are not treated as missing unless their variable-specific documentation establishes that meaning. `m19=9996` is preserved as documented not-weighed, not replaced.
- Categorical candidates (`v025`, `v190`, `v213`, `v455`, `m13`) are checked against value labels embedded in the Stata file. Unlabelled candidate values are flagged as undocumented for review, not rejected or changed.
- `v208` is checked for non-negative integer values; `v012` is checked against 15-49. Violations remain in the output and are listed in the report.
- Every input column's name, Stata storage type, and label is listed. The file is read in chunks to bound memory while quality counts are collected.
- The quality JSON records source path/name, input checksum and size, expected and observed survey identifier, input/output record counts, output checksum and size, missingness, duplicate counts, code/range issues, recent-birth candidate count, timestamp, decisions, and software versions. It contains no respondent-level rows or identifiers.

These rules are verified against general DHS-7 documentation where cited. Actual NFHS-5 column presence, data dictionary labels, access terms, special values, category domains, counts, and quality findings remain unverified until authorized IR data is validated.

## Run after access approval

1. Obtain access through the official DHS Program process. Download the listed ZIP yourself after approval, inspect its contents, and extract the actual Stata file into `data/raw/individual/`.
2. Confirm the India `v000` value from the official file documentation, then validate the actual file:

```powershell
.\.venv\Scripts\python.exe -m src.validate_data data\raw\individual\<verified-extracted-name>.dta --expected-v000 IA7
```

3. Run the cleaner to a new processed filename. The output and its `.quality.json` report will not overwrite existing files:

```powershell
.\.venv\Scripts\python.exe -m src.clean_data data\raw\individual\<verified-extracted-name>.dta data\processed\<new-cleaned-name>.dta --expected-v000 IA7
```

Replace placeholders only with the actual extracted filename and a verified identifier. The current filename in the public listing is the ZIP name, not proof of its extracted member name. If access is delayed, stop at the existing aggregate FR375 report; do not fabricate or substitute individual data.
