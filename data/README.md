# Data Acquisition and Use

No NFHS-5 microdata or fact-sheet PDF is bundled with this project. Files placed below `data/raw/` and `data/processed/` are ignored by Git; keep approved data local and secure.

## Individual Recode (Primary Dataset)

The official DHS Program listing identifies the survey as **India: Standard DHS, 2019-21** and currently lists `IAIR7EDT.ZIP` (367 MB) as the Individual Recode Stata download. The build note's `IAIR7BFL.dta` name is not the current name shown on that listing. The ZIP is a restricted-access download, not a public URL.

Access steps:

1. Register directly on the official DHS Program website.
2. Submit a project-specific dataset request with contact details, project title, and a concise research description.
3. Wait for country-level access approval. DHS says it normally reviews requests in 24-48 hours on weekdays and may request more information.
4. After approval, sign in yourself and download the Individual Recode Stata ZIP using the DHS website's supported download flow. Never put passwords, cookies, or tokens in this project or in chat.
5. Follow the DHS terms: use the data only for the approved project, store it securely, do not attempt to identify respondents or communities, do not redistribute the microdata, and submit resulting publications as required by DHS.
6. Extract the approved Stata file into `data/raw/individual/` without renaming the archive to `.dta`. Preserve the original ZIP locally if your approval and storage policy allow it.
7. Run `python -m src.validate_data path\to\extracted-file.dta --expected-v000 IA7` only after confirming the expected identifier code against the official recode manual. `IA7` denotes the India country code and DHS-7 phase; the validator reports observed `v000` values and refuses to assert identity when no expected code is supplied.

The validator checks file size and SHA-256, variable names (`v000`, `v012`, `v190`, `v453`, `v025`), total records, and missing values. Pandas scans only those columns in chunks; pyreadstat can inspect a bounded sample and labels missing counts as sample-only. Neither mode performs feature engineering, creates labels, trains a model, or sends local data anywhere.

After validation provenance confirms the dataset checksum and expected `v000`, run EDA with `python -m src.eda path\to\extracted-file.dta --expected-v000 IA7`. The EDA command also accepts no file argument and then looks in `data/raw/individual/`. Reports are written into unique run folders under `reports/eda/` and `reports/figures/`; generated EDA outputs are ignored by Git. EDA stops without creating reports when the dataset is missing, its checksum changed, its identity was not verified, or DHS respondent key columns are absent. It does not train a model or construct a risk label.

After the data map and dictionary have been reviewed, run the conservative cleaning pass with an explicit new `.dta` output under `data/processed/`:

```powershell
.\.venv\Scripts\python.exe -m src.clean_data data\raw\individual\<verified-extracted-name>.dta data\processed\<new-cleaned-name>.dta --expected-v000 IA7
```

It rechecks the validator provenance and actual survey identifier, reports duplicate/missing/code/range issues, and writes a quality JSON beside the output. It preserves all source records and values byte-for-byte: no rows are removed, no special missing values are recoded, and `v208 > 0` is reported only as a recent-birth candidate count. See `reports/cleaning_protocol.md` for the documented rules and limitations. Replace the placeholders and identifier only after confirming them against the authorized file documentation.

## Public FR375 Report

`src.acquire_data` is configured to fetch the publicly accessible official report at <https://dhsprogram.com/pubs/pdf/FR375/FR375.pdf> into `data/raw/docs/FR375.pdf`. The downloader checks HTTPS and official host, HTTP status, content type, size limits, PDF signature, SHA-256, and writes a local `.provenance.json` record. It downloads to a temporary file and atomically installs only after checks pass. Existing destinations are never overwritten.

Run a no-network preview with `python -m src.acquire_data --dry-run`; use `python -m src.acquire_data --download-fr375` to retrieve the public report. The DHS-7 Standard Recode Manual is at <https://dhsprogram.com/pubs/pdf/DHSG4/Recode7_DHS_10Sep2018_DHSG4.pdf>.

## District Fact-Sheet Fallback (Aggregate Only)

The official NFHS/IIPS site is <https://www.nfhsiips.in/nfhsuser/index.php>. Its public landing page directs users to **Documents > Publications** for reports and fact sheets; the correct NFHS-5 district PDF should be selected there and its direct URL recorded. The current homepage foregrounds NFHS-6, so do not infer a fact-sheet filename or substitute a different survey round. Use only the public, official HTTPS host. After locating the NFHS-5 PDF in the site menu, use the downloader with that exact observed URL and a simple filename:

```powershell
python -c "from src.acquire_data import download_factsheet; download_factsheet('PASTE_THE_PUBLIC_URL_YOU_SELECTED', 'district_factsheet.pdf')"
```

The function only accepts the NFHS/IIPS host, saves below `data/raw/factsheets/`, checks the HTTP response, PDF signature and size, records the source URL, size and SHA-256, and refuses to overwrite existing files. Do not run it with a guessed URL.

After obtaining an official PDF, create a page-indexed review CSV:

```powershell
python -m src.extract_factsheets data\raw\factsheets\district.pdf `
  --source-url "https://www.nfhsiips.in/nfhsuser/path-to-the-official-pdf.pdf" `
  --output data\processed\factsheets\district_review.csv
```

The script preserves the original PDF and records its filename, official source URL, source SHA-256, page number, and extracted page text. It creates blank indicator/value fields marked `needs_manual_review`; a person must transcribe each indicator into its own row, verify it against the cited PDF page, and update the review status. Do not treat automated PDF text order as verified table structure. Keep the page citation and notes, flag uncertain readings, and mark `aggregate_only=true`. District summaries are for descriptive fallback analysis only: they are not woman-level observations and cannot provide the same training or validation capability as the approved individual recode.

`pdfplumber` is listed in the root requirements but is not installed automatically. Install project dependencies only in the project virtual environment after checking Python/package compatibility.