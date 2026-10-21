# Testing and release checklist

**Status: PENDING.** Items stay unchecked until someone runs them and records the result. The guide's
§17 was not available when this template was written, so this list is built from the commands in the
repository; reconcile it with §17.

Record each run as: date, commit, who ran it, result.

## Automated

- [ ] `.\.venv\Scripts\python.exe -m unittest discover -s tests`: all pass, skips explained
- [ ] `node --test pwa/tests/unit.test.mjs`: all pass
- [ ] `$env:SAKHISETU_PWA_E2E='1'; node pwa/tests/e2e.mjs`: all pass (Chrome or Edge)
- [ ] `git add -n .` lists no data, PDF, model, database, credential or `.venv` files
- [ ] `requirements.txt` installs in a clean virtual environment

## PWA manual

- [ ] Installs and opens offline on a real Android phone (not yet done)
- [ ] 360px and 1280px layouts checked on screen
- [ ] All five languages reviewed by native speakers ([sheet](translation_review_sheet.md))
- [ ] Export, clear-all and storage-full behaviour checked in a real browser
- [ ] `CACHE_VERSION` in `sw.js` bumped for this release

## Dashboard

- [ ] Every page starts; blocked pages show no numbers
- [ ] Real pages shown only for a verified run, with its run id

## Documents (all currently PENDING)

- [ ] [Data statement](data_statement.md)
- [ ] [Target definition](target_definition.md)
- [ ] [Model card](model_card.md)
- [ ] [Privacy and safety](privacy_and_safety.md)

## Release gate

- [ ] Clinical reviewer sign-off: name, role, date
- [ ] No unvalidated metric or risk claim in README, app or reports
- [ ] Release tag and notes written
