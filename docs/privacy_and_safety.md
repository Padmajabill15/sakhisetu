# Privacy and safety

**Status: technical review done for the PWA (2026-10-21); legal, ethics and clinical sign-off PENDING.**
The findings below come from reading `pwa/js/*.js`, `sw.js` and `index.html` and running the tests; they
are not a legal opinion.

## PWA privacy review

### Fields stored (IndexedDB database `sakhisetu`, on the device only)

| Record | Fields |
|---|---|
| Woman | `id` (random UUID), `name` (free text, max 60), `age`, `createdAt`, `syncStatus` (always `"local"`) |
| Follow-up | `id`, `beneficiaryId`, `visitDate`, `weeks`, `systolic`, `diastolic`, `hb`, `ancVisits`, `pallor` (eyelid colour: `normal`, `pale` or not checked), `signs[]` (fixed list of 7 danger signs), `createdAt`, `syncStatus` |

Also in `localStorage`: the chosen language code (`sakhisetu.lang`) and nothing else. The service-worker
cache holds only app files, never records. No phone number, address, ID number, GPS or device
identifier is requested or stored.

### Deletion

- Per woman: **Delete** removes her and all her follow-ups (confirmation first; tested).
- Everything: **Clear all records** (two confirmations; tested).
- Uninstalling the app or clearing site data also removes everything.
- Not covered: JSON export files already saved elsewhere are outside the app's control.

### Network calls

Searched `pwa/js`, `sw.js` and `index.html` for `fetch`, `XMLHttpRequest`, `WebSocket`, `sendBeacon`,
`EventSource` and external URLs. Results:

- `fetch` appears only for same-origin files: `locales/<code>.json` (`i18n.js`) and the service worker's
  cache-first handler, which ignores cross-origin requests.
- No XHR, WebSocket, beacon or event-stream use. No analytics, fonts, CDNs or third-party scripts.
  The only URL-like string in app files is the SVG namespace in `icons/icon.svg`.
- Records are never sent anywhere. The e2e test also reloads the app offline with records intact.

### Offline triage advice (added 2026-12-23)

The review screen shows an urgency level, reasons, first steps, things to avoid and possible causes from fixed rules in
`pwa/js/triage.js`. **The rules and wording have no clinical sign-off**; see [triage_rules.md](triage_rules.md). The level is
worked out on screen and is not stored. Main hazard: a *routine* result being taken as "safe". The app therefore always
says it is not, and lists what was not checked.

### Safety text in all five languages

The model-unavailable banner, "no risk result" message, the not-a-diagnosis disclaimer, the
referral advice and the "not synchronized" notice exist in en, hi, kn, te and ta (unit tests enforce
identical keys and non-empty values across all five). Their **accuracy is unverified**: the four
non-English versions are unreviewed drafts, see the [review sheet](translation_review_sheet.md). The
browser e2e checks the English wording only.

### Findings and gaps

1. **No app lock.** Anyone holding an unlocked phone can open the records. **Accepted for the research prototype
   (2026-10-23):** the Saved records screen tells the worker the app has no PIN and to keep the phone's screen lock on.
   An app PIN is out of scope until a real deployment decision.
2. **Name is free text.** The hint asks for a nickname, but nothing prevents a full name or other identifying detail.
3. **Exports are plain, unencrypted JSON** containing names and ages. **Accepted for the research prototype
   (2026-10-23):** before any export the app asks for confirmation, stating the file is not encrypted, what it
   contains, and to keep it only on a device the worker controls and delete it when no longer needed. Encrypted
   export is out of scope for the prototype; handling rules for real use remain PENDING below.
4. **Browser storage can be lost** (cleared data, uninstall, low space). The app says so and offers export; there is no backup.
5. **No consent flow or privacy notice** beyond the on-screen privacy line.
6. The native `confirm()` dialogs take the browser's button language; only our message text is translated.
7. Physical-device testing has not been done.

## To complete (human owner required)

| Topic | Value |
|---|---|
| Data protection obligations (e.g. DPDP Act 2023) and legal basis | PENDING |
| Ethics / institutional approval reference | PENDING |
| Consent wording for ASHA workers and beneficiaries | PENDING |
| Device loss, shared phones, screen-lock guidance (finding 1) | In-app note added (prototype); deployment policy PENDING |
| Rules for exported files: where kept, who may hold them, deletion (finding 3) | Pre-export warning added (prototype); deployment rules PENDING |
| Hazard analysis (false reassurance, missed danger sign, wrong-language text) | PENDING |
| Escalation path when a danger sign is recorded | PENDING (local guidance applies) |
| Incident and error reporting contact | PENDING |
| Clinical safety reviewer and sign-off | PENDING: name, role, date |
