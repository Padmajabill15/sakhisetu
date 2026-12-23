# SakhiSetu ASHA app (PWA)

An installable, offline-capable web app for ASHA workers on Android phones and laptops.
Plain HTML/CSS/JavaScript (ES modules); there is no build step and no npm dependency.
The Streamlit dashboard in `dashboard/` is a separate tool and is unchanged.

## Status and limits (read first)

- **Research prototype. Not a diagnostic tool.** It does not replace a doctor, ANM or local guidance.
- **No risk model is integrated.** No approved target or genuinely trained model exists, so the
  review screen says *Model unavailable* and shows no score, label or prediction. Nothing runs
  offline or online that could be called AI inference.
- **Offline triage uses fixed rules, not AI**: urgent, soon or routine, with reasons, first steps, things to avoid and
  possible causes. The rules are based on published guidelines but have no clinical sign-off; see
  [docs/triage_rules.md](../docs/triage_rules.md).
- **Records stay on the device** (IndexedDB), each marked *Saved on this device only*. There is no
  sync service, so nothing is ever marked *Synchronized*. Clearing app data deletes the records.
- Stored data is minimal: name or nickname, age, and the follow-up values entered. No phone number,
  address or ID number is requested.
- Hindi, Kannada, Telugu and Tamil texts were drafted without a native-speaker review. Have each
  reviewed by a qualified speaker (ideally with ASHA field input) before real use.

## Run

```
python -m http.server 8080 --directory pwa        # or: make serve-pwa
```

Open http://localhost:8080. `localhost` counts as a secure context, so the service worker and
install prompt work. For a real phone, serve the `pwa/` folder over **HTTPS** (browsers only allow
service workers and installation on HTTPS or localhost). For quick Android testing over USB, run
`adb reverse tcp:8080 tcp:8080` and open http://localhost:8080 in Chrome on the phone.

Install: Chrome/Edge show an install icon in the address bar, and the home screen shows an
*Install app* button when the browser offers it. Open the app once online so the shell is cached;
after that it opens offline.

## Deploy to Vercel

This folder is a static site, so there is nothing to build. Import the GitHub repository in Vercel and set
**Root Directory** to `pwa`; `vercel.json` holds the remaining settings. Vercel serves HTTPS, so offline use and
installation work there. Only this app goes to Vercel: the Streamlit dashboard needs a Python host.

## Layout

```
pwa/
├── index.html, manifest.webmanifest, sw.js
├── css/styles.css
├── js/app.js        screens, routing, DOM
├── js/validate.js   form validation and normalisation (pure)
├── js/store.js      local record store (IndexedDB adapter + in-memory adapter for tests)
├── js/i18n.js       translator and language selection
├── js/risk.js       model adapter: never returns a prediction
├── js/triage.js     offline triage rules and tip topics (pure)
├── locales/         en, hi, kn, te, ta (one JSON file each, same keys)
├── icons/           app icons; regenerate PNGs with python pwa/tools/make_icons.py
└── tests/           unit.test.mjs (Node) and e2e.mjs (real browser)
```

### Maintaining translations

Edit `locales/<code>.json`. Every language must have exactly the keys of `en.json` with the same
`{placeholders}`; the tests enforce this. To add a language, add the JSON file, add it to `LANGUAGES`
in `js/i18n.js`, and add it to the `SHELL` list in `sw.js`.

### Changing the app

Bump `CACHE_VERSION` in `sw.js` whenever any precached file changes, otherwise installed copies keep
serving the old files. `tests/test_pwa.py` checks that every runtime file is precached.

## Tests

```
python -m unittest discover -s tests -v          # includes tests/test_pwa.py (static + Node unit tests)
set SAKHISETU_PWA_E2E=1                           # also run the real-browser test (needs Chrome or Edge)
node --test pwa/tests/unit.test.mjs               # JavaScript unit tests only
node pwa/tests/e2e.mjs                            # browser test only; BROWSER=<path> to choose a browser
                                                  # BROWSER_ARGS=--no-sandbox if running as root in Linux
```

The browser test covers: installability (no DevTools installability errors), service worker
precaching, validation messages, 360px layout without horizontal scroll, 1280px laptop layout (no overflow,
visible top bar, centred content, usable form fields), no element overflowing or clipping at 360px in any of the
five languages on any screen (including validation messages), switching between all five
languages, saving a woman and a follow-up, the model-unavailable review, offline reload with
records and language persisting, and deletion. It has not been run on a physical Android device.
