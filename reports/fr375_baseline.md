# FR375 Published Aggregate Baseline

## Source and extraction

Source: International Institute for Population Sciences (IIPS) and ICF, *National Family Health Survey (NFHS-5), 2019-21: India: Volume I*, DHS publication FR375, March 2022. Official publication record: <https://dhsprogram.com/publications/publication-fr375-dhs-final-reports.cfm>. Official PDF: <https://dhsprogram.com/pubs/pdf/FR375/FR375.pdf>.

The local `data/raw/docs/FR375.pdf` is 10,920,570 bytes. Its SHA-256 is `ce1fa5e3c93e5f0019583688e0431c9ec1c2c028b624a4dd76f07c5f5e81128a`, matching `data/raw/docs/FR375.pdf.provenance.json`. Text was extracted locally from the verified PDF using `pdfplumber 0.11.10` in the existing `.venv`; no values were inferred from external mirrors.

Page references below give **PDF page number first** and the printed report page in parentheses, read from the page footer. They are aggregate published descriptions, not individual-level rows.

## Maternal-health tables located

- **Table 8.2, “Health problems during pregnancy”** — PDF p.310 (printed p.274). The caption limits the denominator to women age 15-49 with a live birth in the five years before the survey, for the most recent live birth; the table reports percentages for specified pregnancy problems by residence. This is retrospective self-report, not an incidence measure for a current pregnancy.
- **Table 8.3, “Antenatal care”** — PDF p.310 (printed p.274), continuing onto PDF p.311 (printed p.275). The caption covers women age 15-49 with a live birth in the prior five years and shows ANC provider distribution for the most recent live birth. On the first page, the total column reports 85.1% receiving ANC from a skilled provider; this is a published survey-weighted aggregate, not a woman-level value.
- **Table 8.4, “Antenatal care by state/union territory”** — PDF p.312 (printed p.276), continuing onto PDF p.313 (printed p.277). Its caption uses the same recent-live-birth population and reports provider distribution and skilled-provider ANC percentage by state/UT. The India row reports 85.1% receiving ANC from a skilled provider. State/UT results are aggregate estimates only.
- **Table 8.5, “Number of antenatal care visits and timing of first visit”** — PDF p.312 (printed p.276), continuing on p.313. The caption describes number of ANC visits for the most recent live birth and timing of first visit, with residence-specific distributions. A “don't know/missing” category appears in the printed table; it must not be silently treated as zero.
- **Table 8.7, “Components of antenatal care”** — PDF p.314 (printed p.278), continuing on PDF p.315 (printed p.279). The caption covers women age 15-49 with a live birth in the preceding five years and reports percentages receiving IFA, taking IFA for stated durations, TT injections, protection against neonatal tetanus, and an intestinal-parasite drug. Table 8.7 on PDF p.314 reports 58.7% with four or more ANC visits overall; it also reports IFA and other care components, with denominators and subgroup breakdowns shown in the table.

These figures are transcribed only where the table text and denominator were legible in the extracted PDF. The single national figures above are not estimates from this project's microdata and are not model performance or validation results. They are not joined to, or used as, individual records.

## Limits

- FR375 tables are retrospective, survey-weighted aggregates. The ANC tables describe recent live births and cannot be treated as observations for currently pregnant individuals.
- The report is Volume I and does not establish individual-record coding, missing-value conventions, or the exact file column set; use the approved NFHS-5 data dictionary and DHS-7 recode manual for those.
- No district-level estimates were extracted or invented here. State/UT aggregate values are not training examples.
- No real individual-level EDA has run because the approved Individual Recode is not present locally.
