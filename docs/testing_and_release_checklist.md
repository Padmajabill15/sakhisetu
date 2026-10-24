# Testing and release checklist

**Status: in progress.** Items stay unchecked until someone runs them and records the result. Reconciled with
guide §17 ([docs/project_master_guide.md](project_master_guide.md)) on 2026-10-24.

Record each run as: date, commit, who ran it, result.

## Automated

- [x] `.\.venv\Scripts\python.exe -m unittest discover -s tests`: all pass, skips explained — 2026-10-23, after
  commit 549c24b, project owner on Windows: 194 OK (1 skip = browser e2e, which runs separately)
- [x] `node --test pwa/tests/unit.test.mjs`: all pass — 2026-10-23, 33/33
- [x] `$env:SAKHISETU_PWA_E2E='1'; node pwa/tests/e2e.mjs`: all pass (Chrome or Edge) — 2026-10-23, Windows
  Chrome, 13/13
- [x] `git add -n .` lists no data, PDF, model, database, credential or `.venv` files — re-checked 2026-10-24
- [ ] `requirements.txt` installs in a clean virtual environment

## PWA manual

- [ ] Installs and opens offline on a real Android phone (not yet done)
- [ ] 360px and 1280px layouts checked on screen (automated e2e checks pass; a person has not looked yet)
- [ ] All five languages reviewed by native speakers ([sheet](translation_review_sheet.md))
- [ ] Export, clear-all and storage-full behaviour checked in a real browser
- [x] `CACHE_VERSION` in `sw.js` bumped for this release — v5 (2026-10-23)

## Dashboard

- [x] Every page starts; blocked pages show no numbers — automated (`tests/test_dashboard.py`, Streamlit
  AppTest), 2026-10-23; not yet opened in a browser by a person
- [ ] Real pages shown only for a verified run, with its run id

## Documents (all currently PENDING)

- [ ] [Data statement](data_statement.md)
- [ ] [Target definition](target_definition.md) — review packet ready; awaiting clinician sign-off
- [ ] [Model card](model_card.md)
- [ ] [Privacy and safety](privacy_and_safety.md)

## Release gate

- [ ] Clinical reviewer sign-off: name, role, date
- [ ] No unvalidated metric or risk claim in README, app or reports
- [ ] Release tag and notes written
