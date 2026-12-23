// Run with:  node --test pwa/tests/unit.test.mjs
// Tests only the pure modules (validation, translation, local store, risk review).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import path from "node:path";

import { LANGUAGES, createTranslator, pickInitialLanguage } from "../js/i18n.js";
import { MODEL_STATUS, reviewFollowUp } from "../js/risk.js";
import { createMemoryAdapter, createStore } from "../js/store.js";
import {
  DANGER_SIGNS, normalizeBeneficiary, normalizeFollowUp, validateBeneficiary, validateFollowUp,
} from "../js/validate.js";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const locale = (code) => JSON.parse(readFileSync(path.join(root, "locales", `${code}.json`), "utf8"));
const TODAY = new Date("2026-10-20T10:00:00");

// ---------- validation ----------
test("beneficiary: valid input has no errors", () => {
  assert.deepEqual(validateBeneficiary({ name: "Lakshmi", age: "24" }), {});
});

test("beneficiary: blank name, missing/invalid age", () => {
  assert.equal(validateBeneficiary({ name: "  ", age: "24" }).name.key, "err.required");
  assert.equal(validateBeneficiary({ name: "A", age: "" }).age.key, "err.required");
  assert.equal(validateBeneficiary({ name: "A", age: "9" }).age.key, "err.range");
  assert.equal(validateBeneficiary({ name: "A", age: "56" }).age.key, "err.range");
  assert.equal(validateBeneficiary({ name: "A", age: "2x" }).age.key, "err.range");
  assert.equal(validateBeneficiary({ name: "A".repeat(61), age: "20" }).name.key, "err.tooLong");
});

const goodFollowUp = { beneficiaryId: "b1", visitDate: "2026-10-20", weeks: "20", signs: [] };

test("follow-up: minimal valid input", () => {
  assert.deepEqual(validateFollowUp(goodFollowUp, TODAY), {});
});

test("follow-up: required fields, future date and ranges", () => {
  assert.equal(validateFollowUp({}, TODAY).beneficiaryId.key, "err.required");
  assert.equal(validateFollowUp({ ...goodFollowUp, visitDate: "2026-10-21" }, TODAY).visitDate.key, "err.future");
  assert.equal(validateFollowUp({ ...goodFollowUp, weeks: "0" }, TODAY).weeks.key, "err.range");
  assert.equal(validateFollowUp({ ...goodFollowUp, weeks: "46" }, TODAY).weeks.key, "err.range");
  assert.equal(validateFollowUp({ ...goodFollowUp, hb: "25" }, TODAY).hb.key, "err.range");
  assert.equal(validateFollowUp({ ...goodFollowUp, ancVisits: "13" }, TODAY).ancVisits.key, "err.range");
});

test("follow-up: blood pressure must be given as a pair and in order", () => {
  assert.equal(validateFollowUp({ ...goodFollowUp, systolic: "120" }, TODAY).diastolic.key, "err.required");
  assert.equal(validateFollowUp({ ...goodFollowUp, diastolic: "80" }, TODAY).systolic.key, "err.required");
  assert.equal(validateFollowUp({ ...goodFollowUp, systolic: "80", diastolic: "90" }, TODAY).diastolic.key, "err.bpOrder");
  assert.deepEqual(validateFollowUp({ ...goodFollowUp, systolic: "120", diastolic: "80", hb: "10.5" }, TODAY), {});
});

test("normalizers coerce types, null optionals, drop unknown signs", () => {
  const f = normalizeFollowUp({ ...goodFollowUp, systolic: "120", diastolic: "80", signs: ["fever", "bogus"] });
  assert.equal(f.weeks, 20);
  assert.equal(f.hb, null);
  assert.equal(f.ancVisits, null);
  assert.deepEqual(f.signs, ["fever"]);
  assert.deepEqual(normalizeBeneficiary({ name: " Asha ", age: "30" }), { name: "Asha", age: 30 });
});

// ---------- local store ----------
test("store: records persist, are marked local-only, and sort newest first", async () => {
  let n = 0;
  const store = createStore(createMemoryAdapter(), () => `2026-10-20T10:00:0${n++}Z`);
  const a = await store.addBeneficiary({ name: "A", age: 22 });
  const b = await store.addBeneficiary({ name: "B", age: 30 });
  assert.equal(a.syncStatus, "local");
  assert.deepEqual((await store.listBeneficiaries()).map((r) => r.name), ["B", "A"]);
  const f = await store.addFollowUp({ beneficiaryId: a.id, visitDate: "2026-10-01", weeks: 12, signs: [] });
  assert.equal(f.syncStatus, "local");
  assert.equal((await store.getFollowUp(f.id)).weeks, 12);
  assert.equal((await store.listFollowUps(b.id)).length, 0);
});

test("store: follow-up for unknown beneficiary is rejected; delete cascades", async () => {
  const store = createStore(createMemoryAdapter());
  await assert.rejects(store.addFollowUp({ beneficiaryId: "nope", visitDate: "2026-10-01", weeks: 5 }));
  const a = await store.addBeneficiary({ name: "A", age: 22 });
  await store.addFollowUp({ beneficiaryId: a.id, visitDate: "2026-10-01", weeks: 5, signs: [] });
  await store.deleteBeneficiary(a.id);
  assert.equal((await store.listBeneficiaries()).length, 0);
  assert.equal((await store.listFollowUps()).length, 0);
});

// ---------- risk review: never a prediction ----------
test("risk review never produces a prediction and reports model unavailable", () => {
  assert.equal(MODEL_STATUS.available, false);
  const none = reviewFollowUp({ signs: [] });
  assert.equal(none.modelAvailable, false);
  assert.equal(none.prediction, null);
  assert.equal(none.referralAdvised, false);
  const some = reviewFollowUp({ signs: ["bleeding"] });
  assert.equal(some.prediction, null);
  assert.equal(some.referralAdvised, true);
});

// ---------- translations ----------
test("all five languages are offered", () => {
  assert.deepEqual(LANGUAGES.map((l) => l.code), ["en", "hi", "kn", "te", "ta"]);
});

test("every locale has exactly the English keys, non-empty, with matching placeholders", () => {
  const en = locale("en");
  const placeholders = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
  for (const { code } of LANGUAGES) {
    const dict = locale(code);
    assert.deepEqual(Object.keys(dict).sort(), Object.keys(en).sort(), `${code}: key mismatch`);
    for (const [key, value] of Object.entries(dict)) {
      assert.ok(value.trim().length > 0, `${code}.${key} is empty`);
      assert.equal(placeholders(value), placeholders(en[key]), `${code}.${key} placeholders differ`);
    }
  }
});

test("every danger sign and error key used by the code exists in English", () => {
  const en = locale("en");
  for (const s of DANGER_SIGNS) assert.ok(`sign.${s}` in en, `sign.${s}`);
  for (const key of ["err.required", "err.range", "err.tooLong", "err.future", "err.bpOrder"]) assert.ok(key in en, key);
});

test("non-English locales are actually translated (script check)", () => {
  const scripts = { hi: /[ऀ-ॿ]/, kn: /[ಀ-೿]/, te: /[ఀ-౿]/, ta: /[஀-௿]/ };
  for (const [code, re] of Object.entries(scripts)) {
    assert.match(locale(code)["home.register"], re, code);
    assert.match(locale(code)["disclaimer.main"], re, code);
  }
});

test("translator: interpolation, fallback to English, then to the key", () => {
  const t = createTranslator({ a: "Hi {n}" }, { a: "Hello {n}", b: "Only English" });
  assert.equal(t("a", { n: 3 }), "Hi 3");
  assert.equal(t("b"), "Only English");
  assert.equal(t("missing"), "missing");
  assert.equal(t("a"), "Hi {n}");
});

test("initial language: saved choice, then browser language, then English", () => {
  assert.equal(pickInitialLanguage("ta", ["hi"]), "ta");
  assert.equal(pickInitialLanguage(null, ["fr-FR", "kn-IN"]), "kn");
  assert.equal(pickInitialLanguage("xx", []), "en");
});

test("safety wording: model-unavailable and not-diagnostic text present in every language", () => {
  for (const { code } of LANGUAGES) {
    const d = locale(code);
    for (const key of ["banner.model", "review.noPrediction", "disclaimer.main", "sync.note", "sync.local"]) {
      assert.ok(d[key] && d[key].length > 20 || key === "sync.local", `${code}.${key}`);
    }
  }
  assert.match(locale("en")["banner.model"], /does not predict risk/);
  assert.match(locale("en")["disclaimer.main"], /not a diagnostic tool/);
});

// ---------- offline triage rules (docs/triage_rules.md). Software tests, not clinical validation ----------
import { GENERAL_TIPS, LEVELS, TIP_TOPICS, tipTopics, triageFollowUp } from "../js/triage.js";

const checked = { weeks: 28, systolic: 118, diastolic: 76, hb: 11.5, pallor: "normal", signs: [] };
const levelOf = (over) => triageFollowUp({ ...checked, ...over }).level;

test("triage: everything checked and normal is routine, with nothing missing", () => {
  assert.deepEqual(triageFollowUp(checked), { level: "routine", reasons: [], missing: [] });
});

test("triage: every danger sign alone is urgent, whatever the measurements", () => {
  for (const sign of DANGER_SIGNS) {
    const r = triageFollowUp({ ...checked, signs: [sign] });
    assert.equal(r.level, "urgent", sign);
    assert.deepEqual(tipTopics(r), [sign]);
  }
});

test("triage: blood pressure limits, either number alone is enough", () => {
  for (const [systolic, diastolic, want] of [[139, 89, "routine"], [140, 89, "soon"], [139, 90, "soon"],
    [159, 109, "soon"], [160, 80, "urgent"], [120, 110, "urgent"], [160, 110, "urgent"]]) {
    assert.equal(levelOf({ systolic, diastolic }), want, `${systolic}/${diastolic}`);
  }
});

test("triage: haemoglobin limits", () => {
  for (const [hb, want] of [[11, "routine"], [10.9, "soon"], [7, "soon"], [6.9, "urgent"], [3, "urgent"]]) {
    assert.equal(levelOf({ hb }), want, String(hb));
  }
});

test("triage: a pale eyelid asks for a blood test and never lowers the level", () => {
  assert.equal(levelOf({ pallor: "pale" }), "soon");
  assert.equal(levelOf({ pallor: "pale", hb: null }), "soon");
  assert.equal(levelOf({ pallor: "pale", hb: 6 }), "urgent");
  assert.equal(levelOf({ pallor: "normal", hb: 6 }), "urgent"); // a pink eyelid does not cancel a low reading
  assert.deepEqual(tipTopics(triageFollowUp({ ...checked, pallor: "pale", hb: 9 })), ["anaemia"]); // shown once
});

test("triage: unmeasured values are reported, not treated as normal; old records work", () => {
  const old = triageFollowUp({ weeks: 20, systolic: null, diastolic: null, hb: null, signs: [] }); // no pallor field
  assert.equal(old.level, "routine");
  assert.deepEqual(old.missing, ["label.bp", "label.hb", "label.pallor"]);
  assert.equal(triageFollowUp({}).level, "routine");
});

test("triage: most urgent reason comes first and carries no score", () => {
  const r = triageFollowUp({ ...checked, systolic: 150, diastolic: 95, hb: 9, signs: ["fever", "convulsion"] });
  assert.deepEqual(r.reasons.map((x) => x.key), ["sign.convulsion", "sign.fever", "why.bpHigh", "why.hbLow"]);
  assert.deepEqual(Object.keys(r).sort(), ["level", "missing", "reasons"]);
});

test("triage: every text the rules can show exists in every language", () => {
  const keys = [...LEVELS.map((l) => `level.${l}`), "level.urgent.action", "level.soon.action", "review.noSigns",
    ...["bpSevere", "bpHigh", "hbSevere", "hbLow", "pale"].map((k) => `why.${k}`), "tip.bp", "tip.anaemia",
    ...TIP_TOPICS.flatMap((x) => ["cause", "do", "avoid"].map((p) => `tip.${x}.${p}`)),
    ...GENERAL_TIPS.map((g) => `general.${g}`), "label.bp", "label.hb", "label.pallor", "triage.basis"];
  for (const { code } of LANGUAGES) for (const key of keys) assert.ok(locale(code)[key]?.trim(), `${code} ${key}`);
  assert.match(locale("en")["triage.basis"], /not AI/);
});

test("follow-up: eyelid colour is stored only as a known value", () => {
  assert.equal(normalizeFollowUp({ ...goodFollowUp, pallor: "pale" }).pallor, "pale");
  assert.equal(normalizeFollowUp({ ...goodFollowUp, pallor: "bogus" }).pallor, null);
  assert.equal(normalizeFollowUp(goodFollowUp).pallor, null);
});

// ---------- storage resilience, i18n fallback, export / clear ----------
import {
  DB_VERSION, MIGRATIONS, STORES, classifyStorageError, upgradeSchema,
} from "../js/store.js";
import { networkStatusKey } from "../js/i18n.js";

test("schema: version equals the number of migrations and upgrades run in order from any old version", () => {
  assert.equal(DB_VERSION, MIGRATIONS.length);
  const created = [];
  const db = { createObjectStore: (name, opts) => created.push([name, opts.keyPath]) };
  upgradeSchema(db, 0);
  assert.deepEqual(created.map((c) => c[0]).sort(), Object.values(STORES).sort());
  created.length = 0;
  upgradeSchema(db, DB_VERSION); // already current: nothing runs
  assert.equal(created.length, 0);
});

test("storage errors: quota is distinguished from other failures", () => {
  assert.equal(classifyStorageError({ name: "QuotaExceededError" }), "quota");
  assert.equal(classifyStorageError({ code: 22 }), "quota");
  assert.equal(classifyStorageError(new Error("boom")), "storage");
  assert.equal(classifyStorageError(undefined), "storage");
});

test("storage failure surfaces to the caller instead of being swallowed", async () => {
  const failing = { ...createMemoryAdapter(), put: async () => { throw Object.assign(new Error("full"), { name: "QuotaExceededError" }); } };
  const store = createStore(failing);
  await assert.rejects(store.addBeneficiary({ name: "A", age: 20 }), (e) => classifyStorageError(e) === "quota");
  for (const code of ["en", "hi", "kn", "te", "ta"]) {
    for (const key of ["err.storage", "err.quota"]) assert.ok(locale(code)[key]?.trim(), `${code} ${key}`);
  }
});

test("translator: missing, empty or blank entries fall back to English, never blank", () => {
  const en = { a: "Hello {n}", b: "Bye" };
  const t = createTranslator({ a: "", b: "   ", c: "x" }, en);
  assert.equal(t("a", { n: 3 }), "Hello 3");
  assert.equal(t("b"), "Bye");
  assert.equal(t("missing"), "missing"); // last resort is the key, not an empty string
  assert.equal(createTranslator({}, en)("b"), "Bye");
});

test("network indicator maps online/offline to translated labels", () => {
  assert.equal(networkStatusKey(true), "status.online");
  assert.equal(networkStatusKey(false), "status.offline");
  for (const code of ["en", "hi", "kn", "te", "ta"]) {
    assert.ok(locale(code)["status.online"].trim() && locale(code)["status.offline"].trim());
  }
});

test("storage-loss notice and export/clear texts exist in every language", () => {
  for (const code of ["en", "hi", "kn", "te", "ta"]) {
    for (const key of ["storage.lossNotice", "btn.export", "btn.clearAll", "confirm.clearAll", "confirm.clearAll.again", "export.done", "cleared"]) {
      assert.ok(locale(code)[key]?.trim(), `${code} ${key}`);
    }
  }
});

test("export: complete JSON snapshot that survives a round trip", async () => {
  const store = createStore(createMemoryAdapter(), () => "2026-10-21T00:00:00.000Z");
  const w = await store.addBeneficiary({ name: "Lakshmi", age: 24 });
  await store.addFollowUp({ beneficiaryId: w.id, visitDate: "2026-10-20", weeks: 20, signs: ["fever"] });
  const parsed = JSON.parse(JSON.stringify(await store.exportAll()));
  assert.equal(parsed.app, "SakhiSetu");
  assert.equal(parsed.schemaVersion, DB_VERSION);
  assert.equal(parsed.exportedAt, "2026-10-21T00:00:00.000Z");
  assert.equal(parsed.beneficiaries.length, 1);
  assert.equal(parsed.followups.length, 1);
  assert.equal(parsed.followups[0].beneficiaryId, w.id);
});

test("clear-all removes every woman and follow-up", async () => {
  const store = createStore(createMemoryAdapter());
  const w = await store.addBeneficiary({ name: "A", age: 20 });
  await store.addFollowUp({ beneficiaryId: w.id, visitDate: "2026-10-20", weeks: 10, signs: [] });
  await store.clearAll();
  assert.deepEqual(await store.listBeneficiaries(), []);
  assert.deepEqual(await store.listFollowUps(), []);
});

test("clear-all in the app asks for two confirmations", () => {
  const src = readFileSync(path.join(root, "js", "app.js"), "utf8");
  const body = src.slice(src.indexOf("async function clearAllRecords"));
  assert.match(body.slice(0, 400), /confirm\(t\("confirm\.clearAll"\)\)\s*\|\|\s*!confirm\(t\("confirm\.clearAll\.again"\)\)/);
});

// ---------- risk adapter and prediction contract (docs/prediction_contract*) ----------
import {
  SCHEMA_VERSION, STATUSES, createRiskAdapter, requestFromFollowUp, riskAdapter,
  validateRequest, validateResponse,
} from "../js/risk.js";

const schema = JSON.parse(readFileSync(path.join(root, "..", "docs", "prediction_contract.schema.json"), "utf8"));
const goodRequest = { schemaVersion: SCHEMA_VERSION, inputs: { ageYears: 24, weeksPregnant: 28, systolic: 120, diastolic: 80, hb: 10.5, ancVisits: 3, signs: ["fever"] } };
// TEST STUB ONLY: a fake "approved" model to exercise the adapter. No such model exists.
const stubModel = (over = {}) => ({ approved: true, version: "test-stub-0", requiredInputs: ["hb"], predict: () => ({ riskScore: 0.5 }), ...over });

test("contract: adapter constants match the JSON schema", () => {
  assert.equal(schema.$defs.request.properties.schemaVersion.const, SCHEMA_VERSION);
  assert.equal(schema.$defs.response.properties.schemaVersion.const, SCHEMA_VERSION);
  assert.deepEqual([...schema.$defs.response.properties.status.enum].sort(), [...STATUSES].sort());
  assert.deepEqual(schema.$defs.response.required, ["schemaVersion", "status", "modelVersion", "output"]);
  assert.deepEqual(schema.$defs.inputs.properties.signs.items.enum, DANGER_SIGNS);
});

test("risk adapter state 1 'unavailable': no approved model -> always unavailable, no output", () => {
  for (const adapter of [riskAdapter, createRiskAdapter(), createRiskAdapter({ model: stubModel({ approved: false }) })]) {
    const r = adapter.predict(goodRequest);
    assert.equal(r.status, "unavailable");
    assert.equal(r.output, null);
    assert.equal(r.modelVersion, null);
    assert.deepEqual(validateResponse(r), []);
  }
  assert.equal(riskAdapter.predict({}).status, "unavailable"); // even for junk input
});

test("risk adapter state 2 'incomplete': configured model needs missing inputs", () => {
  const request = { ...goodRequest, inputs: { ...goodRequest.inputs, hb: null } };
  const r = createRiskAdapter({ model: stubModel() }).predict(request);
  assert.equal(r.status, "incomplete");
  assert.deepEqual(r.missingInputs, ["hb"]);
  assert.equal(r.output, null);
  assert.deepEqual(validateResponse(r), []);
});

test("risk adapter state 3 'error': invalid request, model failure, invalid model output", () => {
  const adapter = createRiskAdapter({ model: stubModel() });
  const bad = adapter.predict({ schemaVersion: SCHEMA_VERSION, inputs: { weeksPregnant: 99, signs: [] } });
  assert.equal(bad.status, "error");
  assert.equal(bad.errorCode, "invalid_request");
  const thrown = createRiskAdapter({ model: stubModel({ predict: () => { throw new Error("x"); } }) }).predict(goodRequest);
  assert.equal(thrown.errorCode, "model_failure");
  const outOfRange = createRiskAdapter({ model: stubModel({ predict: () => ({ riskScore: 1.7 }) }) }).predict(goodRequest);
  assert.equal(outOfRange.status, "error");
  assert.equal(outOfRange.errorCode, "invalid_response");
  for (const r of [bad, thrown, outOfRange]) {
    assert.equal(r.output, null);
    assert.deepEqual(validateResponse(r), []);
  }
});

test("risk adapter state 4 'ok': only for a complete request and a valid model output", () => {
  const r = createRiskAdapter({ model: stubModel() }).predict(goodRequest);
  assert.equal(r.status, "ok");
  assert.equal(r.modelVersion, "test-stub-0");
  assert.deepEqual(r.output, { riskScore: 0.5 });
  assert.deepEqual(validateResponse(r), []);
});

test("response validator rejects contract violations", () => {
  const base = { schemaVersion: SCHEMA_VERSION, status: "unavailable", modelVersion: null, output: null };
  assert.deepEqual(validateResponse(base), []);
  assert.notDeepEqual(validateResponse({ ...base, output: { riskScore: 0.2 } }), []); // score without ok
  assert.notDeepEqual(validateResponse({ ...base, status: "ok", modelVersion: null, output: { riskScore: 0.2 } }), []);
  assert.notDeepEqual(validateResponse({ ...base, status: "ok", modelVersion: "v", output: { riskScore: -0.1 } }), []);
  assert.notDeepEqual(validateResponse({ ...base, status: "incomplete" }), []); // needs missingInputs
  assert.notDeepEqual(validateResponse({ ...base, status: "error" }), []); // needs errorCode
  assert.notDeepEqual(validateResponse({ ...base, status: "maybe" }), []);
  assert.notDeepEqual(validateResponse({ ...base, extra: 1 }), []);
  assert.notDeepEqual(validateResponse(null), []);
});

test("request validator and follow-up mapping", () => {
  assert.deepEqual(validateRequest(goodRequest), []);
  assert.notDeepEqual(validateRequest({ ...goodRequest, schemaVersion: "0" }), []);
  assert.notDeepEqual(validateRequest({ ...goodRequest, inputs: { ...goodRequest.inputs, signs: ["bogus"] } }), []);
  const req = requestFromFollowUp({ weeks: 20, systolic: null, signs: ["fever"] }, { age: 24 });
  assert.equal(req.inputs.ageYears, 24);
  assert.equal(req.inputs.weeksPregnant, 20);
  assert.equal(req.inputs.systolic, null);
  assert.deepEqual(validateRequest(req), []);
});

test("review screen data never carries a prediction, whatever the adapter says", () => {
  const review = reviewFollowUp({ weeks: 20, signs: [] }, { age: 24 });
  assert.equal(review.status, "unavailable");
  assert.equal(review.prediction, null);
  assert.equal(review.modelAvailable, false);
});
