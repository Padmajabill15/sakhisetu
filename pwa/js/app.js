// SakhiSetu ASHA-facing PWA. Plain ES modules, no build step.
// Records are stored only on this device (IndexedDB). No risk model is integrated: advice comes from
// the fixed rules in triage.js and works offline.

import { LANGUAGES, DEFAULT_LANGUAGE, createTranslator, loadDictionary, networkStatusKey, pickInitialLanguage } from "./i18n.js";
import { classifyStorageError, createIndexedDbAdapter, createStore } from "./store.js";
import {
  DANGER_SIGNS, PALLOR_VALUES, normalizeBeneficiary, normalizeFollowUp, validateBeneficiary, validateFollowUp,
} from "./validate.js";
import { reviewFollowUp } from "./risk.js";
import { GENERAL_TIPS, tipTopics, triageFollowUp } from "./triage.js";

const LANG_KEY = "sakhisetu.lang";
const appEl = document.getElementById("app");
let t = (k) => k;
let lang = DEFAULT_LANGUAGE;
let englishDictionary = {};
let store = null;
let deferredInstall = null;

// ---------- small DOM helpers (text is always set via textContent, never innerHTML) ----------
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === false || value == null) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "text") el.textContent = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    el.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return el;
}

// Replace the page content; arrays are flattened and null/false are skipped.
function mount(...nodes) {
  appEl.replaceChildren(...nodes.flat().filter((n) => n != null && n !== false));
}

function readStorage(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function writeStorage(key, value) {
  try { localStorage.setItem(key, value); } catch { /* storage may be blocked */ }
}

function toast(message) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 3500);
}

function todayIso() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

// ---------- shared UI pieces ----------
function modelBanner() {
  return h("div", { class: "banner", role: "note" }, h("strong", {}, t("banner.model")));
}
function disclaimer() {
  return h("p", { class: "disclaimer" }, t("disclaimer.main"));
}
function storageNotice() {
  return h("p", { class: "muted", role: "note" }, t("storage.lossNotice"));
}
function storageErrorText(error) {
  return t(classifyStorageError(error) === "quota" ? "err.quota" : "err.storage");
}
function syncBadge(record) {
  const synced = record.syncStatus === "synced";
  return h("span", { class: `badge ${synced ? "synced" : "local"}` }, synced ? t("sync.synced") : t("sync.local"));
}
function backLink(href = "#/home") {
  return h("a", { class: "btn small", href }, "← " + t("nav.back"));
}

function field({ id, label, type = "text", hint, optional, attrs = {}, value = "" }) {
  const errorId = `${id}-error`;
  const hintId = `${id}-hint`;
  const input = h("input", {
    id, name: id, type, value, "aria-describedby": [hint ? hintId : null, errorId].filter(Boolean).join(" "),
    autocomplete: "off", ...attrs,
  });
  return h("div", { class: "field", "data-field": id },
    h("label", { for: id }, label, optional ? ` (${t("field.optional")})` : ""),
    input,
    hint ? h("p", { class: "hint", id: hintId }, hint) : null,
    h("p", { class: "error", id: errorId, "aria-live": "polite" }),
  );
}

function showErrors(form, errors) {
  let first = null;
  for (const wrap of form.querySelectorAll("[data-field]")) {
    const name = wrap.dataset.field;
    const control = wrap.querySelector("input, select");
    const message = wrap.querySelector(".error");
    const error = errors[name];
    message.textContent = error ? t(error.key, error.params) : "";
    control.setAttribute("aria-invalid", error ? "true" : "false");
    if (error && !first) first = control;
  }
  const summary = form.querySelector(".form-error");
  summary.textContent = first ? t("err.fixFields") : "";
  if (first) first.focus();
}

function formValues(form) {
  const data = Object.fromEntries(new FormData(form).entries());
  data.signs = [...form.querySelectorAll('input[name="signs"]:checked')].map((el) => el.value);
  return data;
}

function levelBadge(level) {
  return h("span", { class: `badge level-${level}` }, t(`level.${level}`));
}

// Result of the offline rules: how urgent, why, and what was not checked.
function triageCard(triage) {
  const style = { urgent: "danger", soon: "", routine: "ok" }[triage.level];
  const action = triage.level === "routine" ? "review.noSigns" : `level.${triage.level}.action`;
  return h("section", { class: `banner triage ${style}`.trim(), "data-level": triage.level, role: triage.level === "urgent" ? "alert" : null },
    h("h2", {}, t(`level.${triage.level}`)),
    h("p", {}, t(action)),
    triage.reasons.length
      ? [h("h3", {}, t("triage.why")),
         h("ul", { class: "signs" }, triage.reasons.map((r) => h("li", {}, t(r.key, r.params))))]
      : null);
}
function tipCard(topic) {
  const title = topic === "bp" || topic === "anaemia" ? `tip.${topic}` : `sign.${topic}`;
  return h("section", { class: "card tips", "data-tip": topic },
    h("h2", {}, t(title)),
    ["do", "avoid", "cause"].map((part) => [
      h("h3", {}, t(`tips.${part}`)),
      h("p", {}, t(`tip.${topic}.${part}`))]).flat());
}

// ---------- screens ----------
function renderHome() {
  mount(
    h("h1", {}, t("home.title")),
    modelBanner(),
    h("nav", { class: "menu", "aria-label": t("nav.home") },
      h("a", { class: "btn primary", href: "#/register" }, t("home.register")),
      h("a", { class: "btn primary", href: "#/followup" }, t("home.followup")),
      h("a", { class: "btn", href: "#/records" }, t("home.records")),
    ),
    h("p", { class: "muted" }, t("home.privacy")),
    storageNotice(),
    deferredInstall
      ? h("div", { class: "card" },
          h("p", {}, t("install.hint")),
          h("button", { class: "btn small", type: "button", onclick: promptInstall }, t("install.button")))
      : null,
    disclaimer(),
  );
}

function renderRegister() {
  const form = h("form", { novalidate: true, "aria-labelledby": "page-title" },
    field({ id: "name", label: t("field.name"), hint: t("field.name.hint"), attrs: { maxlength: "80", autocapitalize: "words" } }),
    field({ id: "age", label: t("field.age"), type: "text", attrs: { inputmode: "numeric", pattern: "[0-9]*" } }),
    h("p", { class: "error form-error", role: "alert" }),
    h("div", { class: "btn-row" },
      h("button", { class: "btn primary", type: "submit" }, t("btn.save")),
      h("a", { class: "btn", href: "#/home" }, t("btn.cancel"))),
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = formValues(form);
    const errors = validateBeneficiary(values);
    showErrors(form, errors);
    if (Object.keys(errors).length) return;
    try {
      const record = await store.addBeneficiary(normalizeBeneficiary(values));
      toast(t("register.saved"));
      location.hash = `#/followup/${record.id}`;
    } catch (error) {
      form.querySelector(".form-error").textContent = storageErrorText(error);
    }
  });
  mount(h("h1", { id: "page-title" }, t("register.title")), modelBanner(), form, disclaimer());
}

async function renderFollowUp(beneficiaryId) {
  const people = await store.listBeneficiaries();
  if (!people.length) {
    mount(
      h("h1", {}, t("followup.title")),
      h("p", {}, t("followup.chooseFirst")),
      h("div", { class: "btn-row" }, h("a", { class: "btn primary", href: "#/register" }, t("home.register")), backLink()),
    );
    return;
  }
  const select = h("select", { id: "beneficiaryId", name: "beneficiaryId", "aria-describedby": "beneficiaryId-error" },
    h("option", { value: "" }, t("field.beneficiary.choose")),
    people.map((p) => h("option", { value: p.id, selected: p.id === beneficiaryId }, `${p.name} (${t("records.age", { n: p.age })})`)),
  );
  const num = (id, label, optional, extra = {}) =>
    field({ id, label: t(label), optional, attrs: { inputmode: "numeric", pattern: "[0-9]*", ...extra } });

  const form = h("form", { novalidate: true },
    h("div", { class: "field", "data-field": "beneficiaryId" },
      h("label", { for: "beneficiaryId" }, t("field.beneficiary")), select,
      h("p", { class: "error", id: "beneficiaryId-error", "aria-live": "polite" })),
    field({ id: "visitDate", label: t("field.visitDate"), type: "date", value: todayIso(), attrs: { max: todayIso() } }),
    num("weeks", "field.weeks", false),
    num("systolic", "field.systolic", true),
    num("diastolic", "field.diastolic", true),
    field({ id: "hb", label: t("field.hb"), optional: true, attrs: { inputmode: "decimal" } }),
    h("div", { class: "field", "data-field": "pallor" },
      h("label", { for: "pallor" }, t("field.pallor"), ` (${t("field.optional")})`),
      h("select", { id: "pallor", name: "pallor", "aria-describedby": "pallor-hint pallor-error" },
        h("option", { value: "" }, t("pallor.notChecked")),
        PALLOR_VALUES.map((v) => h("option", { value: v }, t(`pallor.${v}`)))),
      h("p", { class: "hint", id: "pallor-hint" }, t("field.pallor.hint")),
      h("p", { class: "error", id: "pallor-error", "aria-live": "polite" })),
    num("ancVisits", "field.anc", true),
    h("fieldset", {},
      h("legend", {}, t("signs.title")),
      DANGER_SIGNS.map((sign) =>
        h("div", { class: "check" },
          h("input", { type: "checkbox", id: `sign-${sign}`, name: "signs", value: sign }),
          h("label", { for: `sign-${sign}` }, t(`sign.${sign}`))))),
    h("p", { class: "error form-error", role: "alert" }),
    h("div", { class: "btn-row" },
      h("button", { class: "btn primary", type: "submit" }, t("btn.save")),
      h("a", { class: "btn", href: "#/home" }, t("btn.cancel"))),
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = formValues(form);
    const errors = validateFollowUp(values);
    showErrors(form, errors);
    if (Object.keys(errors).length) return;
    try {
      const record = await store.addFollowUp(normalizeFollowUp(values));
      toast(t("followup.saved"));
      location.hash = `#/review/${record.id}`;
    } catch (error) {
      form.querySelector(".form-error").textContent = storageErrorText(error);
    }
  });
  mount(h("h1", {}, t("followup.title")), modelBanner(), form, disclaimer());
}

async function renderReview(followUpId) {
  const followUp = await store.getFollowUp(followUpId);
  const person = followUp ? await store.getBeneficiary(followUp.beneficiaryId) : null;
  if (!followUp || !person) { location.hash = "#/records"; return; }
  const review = reviewFollowUp(followUp, person);
  const triage = triageFollowUp(followUp);
  const val = (v, suffix = "") => (v == null ? t("review.notRecorded") : `${v}${suffix}`);
  const bp = followUp.systolic == null ? null : `${followUp.systolic}/${followUp.diastolic} mmHg`;

  mount(
    h("h1", {}, t("review.title")),
    h("div", { class: "card" },
      h("div", { class: "row" }, h("strong", {}, person.name), syncBadge(followUp)),
      h("span", { class: "badge unavailable" }, t("review.badge")),
      h("p", {}, t("review.noPrediction")),
    ),
    triageCard(triage),
    triage.missing.length
      ? h("div", { class: "card", id: "missing" },
          h("h2", {}, t("missing.title")),
          h("ul", { class: "signs" }, triage.missing.map((key) => h("li", {}, t(key)))),
          h("p", { class: "muted" }, t("missing.note")))
      : null,
    tipTopics(triage).map(tipCard),
    triage.level === "urgent" ? null : h("section", { class: "card", id: "general-tips" },
      h("h2", {}, t("general.title")),
      h("ul", { class: "signs" }, GENERAL_TIPS.map((tip) => h("li", {}, t(`general.${tip}`))))),
    h("div", { class: "card" },
      h("h2", {}, t("review.signsRecorded")),
      review.recordedSigns.length
        ? h("ul", { class: "signs" }, review.recordedSigns.map((s) => h("li", {}, t(`sign.${s}`))))
        : h("p", { class: "muted" }, t("review.notRecorded"))),
    h("div", { class: "card" },
      h("h2", {}, t("review.values")),
      h("dl", { class: "values" },
        h("dt", {}, t("label.date")), h("dd", {}, followUp.visitDate),
        h("dt", {}, t("label.weeks")), h("dd", {}, `${followUp.weeks} ${t("unit.weeks")}`),
        h("dt", {}, t("label.bp")), h("dd", {}, val(bp)),
        h("dt", {}, t("label.hb")), h("dd", {}, val(followUp.hb, " g/dL")),
        h("dt", {}, t("label.pallor")), h("dd", {}, t(followUp.pallor ? `pallor.${followUp.pallor}` : "pallor.notChecked")),
        h("dt", {}, t("label.anc")), h("dd", {}, val(followUp.ancVisits)))),
    h("p", { class: "muted", id: "triage-basis" }, t("triage.basis")),
    h("p", { class: "muted" }, t("sync.note")),
    h("div", { class: "btn-row" },
      h("a", { class: "btn primary", href: "#/records" }, t("home.records")),
      h("a", { class: "btn", href: "#/home" }, t("nav.home"))),
    disclaimer(),
  );
}

async function renderRecords() {
  const people = await store.listBeneficiaries();
  const cards = [];
  for (const person of people) {
    const followUps = await store.listFollowUps(person.id);
    cards.push(h("section", { class: "card", "aria-label": person.name },
      h("div", { class: "row" }, h("h2", {}, person.name), syncBadge(person)),
      h("p", { class: "muted" }, `${t("records.age", { n: person.age })} · ${t("records.followups", { n: followUps.length })}`),
      followUps.length
        ? h("ul", { class: "signs" }, followUps.map((f) =>
            h("li", {}, `${f.visitDate} · ${f.weeks} ${t("unit.weeks")} `, levelBadge(triageFollowUp(f).level), " ",
              h("a", { href: `#/review/${f.id}`, "aria-label": `${t("btn.review")}: ${person.name}, ${f.visitDate}` }, t("btn.review")))))
        : h("p", { class: "muted" }, t("records.noFollowups")),
      h("div", { class: "btn-row" },
        h("a", { class: "btn small", href: `#/followup/${person.id}`, "aria-label": `${t("btn.addFollowup")}: ${person.name}` }, t("btn.addFollowup")),
        h("button", {
          class: "btn small danger", type: "button", "aria-label": `${t("btn.delete")}: ${person.name}`,
          onclick: async () => {
            if (!confirm(t("confirm.delete"))) return;
            try { await store.deleteBeneficiary(person.id); toast(t("deleted")); } catch { toast(t("err.generic")); }
            renderRoute();
          },
        }, t("btn.delete")))));
  }
  mount(
    h("h1", {}, t("records.title")),
    h("p", { class: "muted" }, t("sync.note")),
    storageNotice(),
    h("p", { class: "muted", id: "device-lock-note" }, t("privacy.deviceLock")),
    cards.length ? cards : h("p", {}, t("records.empty")),
    h("div", { class: "btn-row" },
      backLink(),
      h("button", { class: "btn small", type: "button", id: "export-btn", onclick: exportRecords }, t("btn.export")),
      cards.length
        ? h("button", { class: "btn small danger", type: "button", onclick: clearAllRecords }, t("btn.clearAll"))
        : null),
    disclaimer(),
  );
}

async function exportRecords() {
  // Accepted prototype limitation: the file is plain JSON, so warn before it leaves the app.
  if (!confirm(t("export.confirm"))) return;
  try {
    const data = await store.exportAll();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const link = h("a", { href: URL.createObjectURL(blob), download: `sakhisetu-export-${todayIso()}.json` });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    toast(t("export.done"));
  } catch {
    toast(t("err.generic"));
  }
}

async function clearAllRecords() {
  // Two explicit confirmations: clearing cannot be undone and the export is the only copy.
  if (!confirm(t("confirm.clearAll")) || !confirm(t("confirm.clearAll.again"))) return;
  try { await store.clearAll(); toast(t("cleared")); } catch { toast(t("err.generic")); }
  renderRoute();
}

// ---------- routing ----------
async function renderRoute() {
  const [, page = "home", arg] = (location.hash || "#/home").split("/");
  try {
    if (page === "register") renderRegister();
    else if (page === "followup") await renderFollowUp(arg);
    else if (page === "review") await renderReview(arg);
    else if (page === "records") await renderRecords();
    else renderHome();
  } catch {
    mount(h("div", { class: "banner danger", role: "alert" }, t("err.generic")));
  }
  appEl.focus({ preventScroll: true });
}

// ---------- language ----------
async function setLanguage(code) {
  const [dictionary, english] = await Promise.all([
    loadDictionary(code).catch(() => ({})),
    englishDictionary && Object.keys(englishDictionary).length ? englishDictionary : loadDictionary("en").catch(() => ({})),
  ]);
  englishDictionary = english;
  lang = code;
  t = createTranslator(dictionary, englishDictionary);
  document.documentElement.lang = code;
  writeStorage(LANG_KEY, code);
  document.getElementById("lang-label").textContent = t("lang.label");
  document.getElementById("lang-select").value = code;
  document.title = t("app.name");
  document.getElementById("brand").textContent = t("app.name");
  updateNetStatus();
  await renderRoute();
}

function updateNetStatus() {
  const chip = document.getElementById("net-status");
  chip.textContent = t(networkStatusKey(navigator.onLine));
}

async function promptInstall() {
  if (!deferredInstall) return;
  deferredInstall.prompt();
  await deferredInstall.userChoice.catch(() => {});
  deferredInstall = null;
  renderRoute();
}

// ---------- startup ----------
async function start() {
  const select = document.getElementById("lang-select");
  for (const l of LANGUAGES) select.append(h("option", { value: l.code, lang: l.code }, l.label));
  select.addEventListener("change", () => setLanguage(select.value));
  window.addEventListener("hashchange", renderRoute);
  window.addEventListener("online", updateNetStatus);
  window.addEventListener("offline", updateNetStatus);
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredInstall = event;
    if ((location.hash || "#/home") === "#/home" || location.hash === "") renderRoute();
  });

  try {
    store = createStore(createIndexedDbAdapter());
  } catch {
    store = null;
  }
  const initial = pickInitialLanguage(readStorage(LANG_KEY), navigator.languages || [navigator.language]);
  await setLanguage(initial);
  // Ask the browser not to evict our data under storage pressure (it may still decline).
  try { navigator.storage?.persist?.(); } catch { /* optional */ }
  if (!store) appEl.prepend(h("div", { class: "banner danger", role: "alert" }, t("err.storage")));

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("sw.js").catch(() => { /* app still works online without it */ });
  }
}

start();
