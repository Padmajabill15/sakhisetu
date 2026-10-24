# DHS data-access request — draft

**For the project owner to submit personally** through their own account at the DHS Program website
(dhsprogram.com → Data → Register / New project). Do not share the account password or the approval email's
download links with anyone, including AI tools. Fill the `[brackets]`; keep the wording accurate.

## Form fields

**Project title**
SakhiSetu: offline-first maternal-health triage support with explainability and fairness evaluation

**Applicant**
Padmaja Ningappa Bill, MCA student, BMS College of Engineering, Bengaluru, India

**Co-researchers / supervisor**
[Supervisor name, designation, department, email]

**Countries and surveys requested**
India — National Family Health Survey 2019–21 (NFHS-5), Standard DHS.
Datasets: Individual Recode (IR). Optionally Household Recode (HR) only if household variables are needed and
not copied into the IR file. Stata format.

**Description of the study** (paste into the project description box)

> This is an academic research project for a Master of Computer Applications degree. It studies whether an
> interpretable, carefully validated model could help frontline health workers prioritise pregnancy
> follow-ups for human review, and whether such a model performs consistently across urban/rural, wealth and
> other population groups.
>
> We will use the NFHS-5 Individual Recode to (1) describe maternal-health indicators with appropriate survey
> weights, (2) build and evaluate a baseline logistic regression and a tree-based model for a clinically
> reviewed, research-defined outcome, using state-level held-out validation, and (3) report subgroup
> performance with sample sizes and uncertainty, suppressing small groups.
>
> The work is decision-support research only. It will not produce individual diagnoses, will not be deployed
> with real patients, and makes no attempt to identify respondents. Data will be stored only on the
> applicant's computer, excluded from version control, not shared with third parties or uploaded to cloud
> services, and used only for this project. Results will be reported as aggregate statistics, citing DHS and
> IIPS as the data source.

**Expected outputs**
MCA project report and presentation; possibly a conference paper. [Expected completion: month year]

## Before submitting

- [ ] Supervisor has seen and agreed to be named
- [ ] Description matches what you will actually do (edit it if your plan changes)
- [ ] You have read the DHS terms of use (no redistribution, no re-identification, cite the source)

## After approval

1. Download the IR Stata archive yourself; place the extracted `.dta` in `data/raw/individual/`.
2. Record name, size, SHA-256 and access date (the repo's acquire/validate tools write a provenance file).
3. Confirm `git status` does not list the data file before any commit.
