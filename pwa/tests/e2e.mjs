// Real-browser smoke test (Chrome or Edge, headless) driven over the DevTools protocol.
// Covers: installability, service worker, language switching, validation, local persistence
// and offline reload. Not part of `unittest discover`; run with:
//   node pwa/tests/e2e.mjs            (set BROWSER=<path to chrome/msedge> to override)
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CANDIDATES = [
  process.env.BROWSER,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
].filter(Boolean);
const browserPath = CANDIDATES.find((p) => existsSync(p));
if (!browserPath) { console.log("SKIP: no Chrome/Edge found"); process.exit(0); }

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".webmanifest": "application/manifest+json", ".png": "image/png", ".svg": "image/svg+xml" };
const server = http.createServer((req, res) => {
  const rel = decodeURIComponent(new URL(req.url, "http://x").pathname).replace(/^\/+/, "") || "index.html";
  const file = path.join(root, rel);
  if (!file.startsWith(root) || !existsSync(file) || rel.startsWith("tests")) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream", "cache-control": "no-store" });
  res.end(readFileSync(file));
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const origin = `http://127.0.0.1:${server.address().port}`;

const profile = mkdtempSync(path.join(os.tmpdir(), "sakhisetu-e2e-"));
const browser = spawn(browserPath, [
  "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
  "--disable-gpu", "--no-default-browser-check", "--window-size=390,844",
  // Optional extra flags, e.g. BROWSER_ARGS=--no-sandbox when running as root in a Linux container.
  ...(process.env.BROWSER_ARGS ? process.env.BROWSER_ARGS.split(/\s+/).filter(Boolean) : []),
  "about:blank",
], { stdio: ["ignore", "ignore", "pipe"] });

const wsUrl = await new Promise((resolve, reject) => {
  let buffer = "";
  const timer = setTimeout(() => reject(new Error("browser did not start")), 20000);
  browser.stderr.on("data", (d) => {
    buffer += d;
    const m = buffer.match(/DevTools listening on (ws:\/\/\S+)/);
    if (m) { clearTimeout(timer); resolve(m[1]); }
  });
});

// ---- minimal CDP client ----
const ws = new WebSocket(wsUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let nextId = 1;
const pending = new Map();
ws.addEventListener("message", (e) => {
  const msg = JSON.parse(e.data);
  if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
});
const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  const id = nextId++;
  pending.set(id, (msg) => (msg.error ? reject(new Error(`${method}: ${msg.error.message}`)) : resolve(msg.result)));
  ws.send(JSON.stringify({ id, method, params, sessionId }));
});

const { targetId } = await send("Target.createTarget", { url: "about:blank" });
const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
const cdp = (method, params) => send(method, params, sessionId);
await cdp("Page.enable");
await cdp("Runtime.enable");
await cdp("Network.enable");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function evaluate(expression) {
  const r = await cdp("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}
async function waitFor(expression, label, timeout = 10000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    try { if (await evaluate(expression)) return; } catch { /* page navigating */ }
    await sleep(100);
  }
  throw new Error(`timeout waiting for: ${label}`);
}
const text = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)})?.textContent ?? ""`);
async function setValue(selector, value) {
  await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)});
    el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event("input", {bubbles: true})); })()`);
}
const submit = () => evaluate(`document.querySelector("form button[type=submit]").click()`);

const results = [];
async function step(name, fn) {
  try { await fn(); results.push([name, true]); console.log(`PASS  ${name}`); }
  catch (error) { results.push([name, false]); console.log(`FAIL  ${name}\n      ${error.message}`); }
}

try {
  await cdp("Page.navigate", { url: `${origin}/index.html` });
  await waitFor(`document.querySelector("#app h1")`, "home rendered");

  await step("home shows model-unavailable banner and disclaimer in English", async () => {
    assert.match(await text("#app .banner"), /does not predict risk/);
    assert.match(await text("#app .disclaimer"), /not a diagnostic tool/);
  });

  await step("service worker registers, activates and precaches the shell", async () => {
    await waitFor(`navigator.serviceWorker.ready.then(r => !!r.active)`, "sw active");
    const cached = await evaluate(`caches.keys().then(async ks => { const c = await caches.open(ks[0]);
      return (await c.keys()).map(r => new URL(r.url).pathname); })`);
    for (const f of ["/index.html", "/js/app.js", "/js/triage.js", "/locales/ta.json", "/css/styles.css"]) {
      assert.ok(cached.includes(f), `${f} not cached`);
    }
  });

  await step("manifest is linked and the page reports no installability errors", async () => {
    const manifest = await evaluate(`fetch(document.querySelector('link[rel=manifest]').href).then(r => r.json())`);
    assert.equal(manifest.display, "standalone");
    const { installabilityErrors } = await cdp("Page.getInstallabilityErrors");
    assert.deepEqual(installabilityErrors.map((e) => e.errorId), []);
  });

  await step("validation errors are shown and focus moves to the first invalid field", async () => {
    await evaluate(`location.hash = "#/register"`);
    await waitFor(`document.querySelector("#name")`, "register form");
    await submit();
    await waitFor(`document.querySelector("#name-error").textContent.length > 0`, "error shown");
    assert.match(await text("#name-error"), /required/);
    assert.equal(await evaluate(`document.querySelector("#name").getAttribute("aria-invalid")`), "true");
    assert.equal(await evaluate(`document.activeElement.id`), "name");
  });

  await step("phone-width layout (360px) has no horizontal overflow on any screen", async () => {
    await cdp("Emulation.setDeviceMetricsOverride", { width: 360, height: 740, deviceScaleFactor: 2, mobile: true });
    for (const route of ["home", "register", "followup", "records"]) {
      await evaluate(`location.hash = "#/${route}"`);
      await sleep(400);
      const overflow = await evaluate(`document.documentElement.scrollWidth - window.innerWidth`);
      assert.ok(overflow <= 0, `${route}: overflows by ${overflow}px`);
      if (process.env.SCREENSHOT_DIR) {
        const { data } = await cdp("Page.captureScreenshot", { format: "png" });
        writeFileSync(path.join(process.env.SCREENSHOT_DIR, `${route}.png`), Buffer.from(data, "base64"));
      }
    }
    await evaluate(`location.hash = "#/register"`);
  });

  await step("language switching translates the UI and sets html lang", async () => {
    for (const [code, re] of [["hi", /\u092E\u0939\u093F\u0932\u093E/], ["kn", /\u0CAE\u0CB9\u0CBF\u0CB3\u0CC6/],
      ["te", /\u0C2E\u0C39\u0C3F\u0C33/], ["ta", /\u0BAA\u0BC6\u0BA3\u0BCD/]]) {
      await evaluate(`(() => { const s = document.querySelector("#lang-select"); s.value = "${code}";
        s.dispatchEvent(new Event("change")); })()`);
      await waitFor(`document.documentElement.lang === "${code}"`, `lang ${code}`);
      await waitFor(`/[^\\u0000-\\u007F]/.test(document.querySelector("#app h1").textContent)`, `h1 ${code}`);
      assert.match(await text("#app h1"), re, code);
    }
    // Hindi chosen last for the persistence checks below.
    await evaluate(`(() => { const s = document.querySelector("#lang-select"); s.value = "hi";
      s.dispatchEvent(new Event("change")); })()`);
    await waitFor(`document.documentElement.lang === "hi"`, "hi");
  });

  await step("register then follow-up then review: saved locally, model unavailable, no prediction", async () => {
    await setValue("#name", "Test Woman");
    await setValue("#age", "26");
    await submit();
    await waitFor(`location.hash.startsWith("#/followup/")`, "followup route");
    await waitFor(`document.querySelector("#weeks")`, "followup form");
    await setValue("#weeks", "28");
    await setValue("#systolic", "150");
    await setValue("#diastolic", "100");
    await evaluate(`document.querySelector("#sign-headache").click()`);
    await submit();
    await waitFor(`location.hash.startsWith("#/review/")`, "review route");
    await waitFor(`document.querySelector(".badge.unavailable")`, "review rendered");
    const page = await text("#app");
    assert.ok(page.includes("150/100"), "recorded BP shown");
    assert.ok(!/\b(high|low) risk\b/i.test(page), "no risk label");
    assert.equal(await evaluate(`document.querySelector(".triage.danger")?.dataset.level`), "urgent", "danger sign is urgent");
    assert.equal(await evaluate(`[...document.querySelectorAll("[data-tip]")].map((e) => e.dataset.tip).join()`), "headache,bp");
    assert.equal(await evaluate(`document.querySelectorAll("#missing li").length`), 2, "Hb and eyelid not checked");
  });

  await step("records list marks the record as saved on this device only (not synchronized)", async () => {
    await evaluate(`location.hash = "#/records"`);
    await waitFor(`document.querySelector(".card .badge.local")`, "records rendered").catch(async (e) => { throw new Error(e.message + " :: " + (await text("#app")).slice(0, 300)); });
    assert.equal(await evaluate(`document.querySelectorAll(".badge.synced").length`), 0);
    assert.match(await text("#app"), /Test Woman/);
  });

  await step("privacy: screen-lock note shown; export warns it is unencrypted and cancel saves nothing", async () => {
    await evaluate(`location.hash = "#/records"`);
    await waitFor(`document.querySelector("#export-btn")`, "export button");
    assert.ok((await text("#device-lock-note")).trim().length > 0, "device-lock note missing");
    // Count files the app tries to save, and capture the confirmation message.
    await evaluate(`(() => { window.__blobs = 0; const orig = URL.createObjectURL.bind(URL);
      URL.createObjectURL = (b) => { window.__blobs++; return orig(b); };
      window.__asked = []; window.confirm = (m) => { window.__asked.push(m); return false; }; })()`);
    await evaluate(`document.querySelector("#export-btn").click()`);
    await sleep(200);
    assert.equal(await evaluate(`window.__asked.length`), 1, "no confirmation before export");
    assert.equal(await evaluate(`window.__blobs`), 0, "file created despite cancel");
    // The message is the current language's warning text (the English source says "not encrypted").
    const lang = await evaluate(`document.documentElement.lang`);
    const locale = (code) => JSON.parse(readFileSync(path.join(root, "locales", `${code}.json`), "utf8"));
    assert.equal(await evaluate(`window.__asked[0]`), locale(lang)["export.confirm"]);
    assert.match(locale("en")["export.confirm"], /not encrypted/);
    await evaluate(`window.confirm = (m) => { window.__asked.push(m); return true; }`);
    await evaluate(`document.querySelector("#export-btn").click()`);
    await waitFor(`window.__blobs === 1`, "export after confirm");
  });

  // Routes to check for layout. The review route needs a saved follow-up, so it is resolved from
  // the records list (a record exists at this point).
  async function layoutRoutes() {
    await evaluate(`location.hash = "#/records"`);
    await waitFor(`document.querySelector('a[href^="#/review/"]')`, "review link");
    const review = await evaluate(`document.querySelector('a[href^="#/review/"]').getAttribute("href")`);
    return ["#/home", "#/register", "#/followup", "#/records", review];
  }
  // Visible elements that stick out of the viewport horizontally or clip their own text.
  const OVERFLOW_PROBE = `(() => {
    const w = window.innerWidth, bad = [];
    for (const el of document.body.querySelectorAll("*")) {
      if (el.closest(".skip-link, .visually-hidden, [hidden], noscript, script, option")) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const clipsText = getComputedStyle(el).overflowX !== "visible" && el.scrollWidth > el.clientWidth + 1;
      if (r.right > w + 1 || r.left < -1 || clipsText) {
        bad.push(el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + (el.className ? "." + String(el.className).split(" ")[0] : "")
          + " [" + Math.round(r.left) + "," + Math.round(r.right) + "] " + (el.textContent || "").trim().slice(0, 40));
      }
    }
    return bad.slice(0, 5);
  })()`;

  await step("laptop layout (1280px): no overflow, top bar visible, content centred, forms usable", async () => {
    await cdp("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
    for (const route of await layoutRoutes()) {
      await evaluate(`location.hash = ${JSON.stringify(route)}`);
      await sleep(400);
      const overflow = await evaluate(`document.documentElement.scrollWidth - window.innerWidth`);
      assert.ok(overflow <= 0, `${route}: overflows by ${overflow}px`);
      const layout = await evaluate(`(() => {
        const box = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.right, r.width]; };
        return { w: document.documentElement.clientWidth, main: box("#app"), brand: box("#brand"), lang: box("#lang-select") };
      })()`);
      for (const k of ["brand", "lang"]) {
        assert.ok(layout[k][2] > 0 && layout[k][1] <= layout.w, `${route}: top bar ${k} not visible`);
      }
      const [left, right, width] = layout.main;
      assert.ok(width >= 320 && width <= layout.w, `${route}: content width ${width}px`);
      assert.ok(Math.abs(left - (layout.w - right)) <= 2, `${route}: content not centred (${left} vs ${layout.w - right})`);
      if (process.env.SCREENSHOT_DIR) {
        const { data } = await cdp("Page.captureScreenshot", { format: "png" });
        writeFileSync(path.join(process.env.SCREENSHOT_DIR, `laptop-${route.split("/")[1]}.png`), Buffer.from(data, "base64"));
      }
    }
    await evaluate(`location.hash = "#/register"`);
    await waitFor(`document.querySelector("#name")`, "register form");
    const input = await evaluate(`(() => { const r = document.querySelector("#name").getBoundingClientRect(),
      m = document.querySelector("#app").getBoundingClientRect(); return [r.width, r.left >= m.left - 1 && r.right <= m.right + 1]; })()`);
    assert.ok(input[0] >= 200 && input[1], `name field width ${input[0]}px or outside content`);
  });

  await step("long translations (360px): no element overflows or clips in any language, incl. error messages", async () => {
    await cdp("Emulation.setDeviceMetricsOverride", { width: 360, height: 740, deviceScaleFactor: 2, mobile: true });
    const routes = await layoutRoutes();
    for (const code of ["en", "hi", "kn", "te", "ta"]) {
      await evaluate(`(() => { const s = document.querySelector("#lang-select"); s.value = "${code}";
        s.dispatchEvent(new Event("change")); })()`);
      await waitFor(`document.documentElement.lang === "${code}"`, `lang ${code}`);
      for (const route of routes) {
        await evaluate(`location.hash = ${JSON.stringify(route)}`);
        await sleep(300);
        if (route === "#/register") { await submit(); await sleep(200); } // render validation messages too
        const overflow = await evaluate(`document.documentElement.scrollWidth - window.innerWidth`);
        assert.ok(overflow <= 0, `${code} ${route}: page overflows by ${overflow}px`);
        const bad = await evaluate(OVERFLOW_PROBE);
        assert.deepEqual(bad, [], `${code} ${route}: ${bad.join(" | ")}`);
      }
    }
    // Restore Hindi for the persistence checks below.
    await evaluate(`(() => { const s = document.querySelector("#lang-select"); s.value = "hi";
      s.dispatchEvent(new Event("change")); })()`);
    await waitFor(`document.documentElement.lang === "hi"`, "hi");
  });

  await step("offline reload: app shell loads, language and records persist", async () => {
    await cdp("Network.emulateNetworkConditions", { offline: true, latency: 0, downloadThroughput: 0, uploadThroughput: 0 });
    await cdp("Page.reload");
    await waitFor(`document.querySelector("#app h1")`, "offline render");
    assert.equal(await evaluate(`document.documentElement.lang`), "hi");
    await evaluate(`location.hash = "#/records"`);
    await waitFor(`document.querySelector(".card .badge.local")`, "offline records");
    assert.match(await text("#app"), /Test Woman/);
    assert.equal(await evaluate(`navigator.onLine`), false);
    // Triage must work with no internet: a pale eyelid alone asks for a visit and a blood test.
    await evaluate(`document.querySelector('a[href^="#/followup/"]').click()`);
    await waitFor(`document.querySelector("#pallor")`, "offline follow-up form");
    await setValue("#weeks", "30");
    await evaluate(`document.querySelector("#pallor").value = "pale"`);
    await submit();
    await waitFor(`document.querySelector(".triage")?.dataset.level === "soon"`, "offline triage result");
    assert.equal(await evaluate(`!!document.querySelector('[data-tip="anaemia"]') && !!document.querySelector("#general-tips")`), true);
    // Offline status chip should say offline (Hindi).
    await waitFor(`document.querySelector("#net-status").textContent.trim().length > 0`, "status chip");
    await cdp("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  });

  await step("delete removes the record from this device", async () => {
    await evaluate(`location.hash = "#/records"`);
    await waitFor(`document.querySelector(".card .badge.local")`, "records rendered");
    await evaluate(`window.confirm = () => true`);
    await evaluate(`document.querySelector(".btn.danger").click()`);
    await waitFor(`!document.querySelector(".card .badge.local")`, "record deleted");
  });
} finally {
  ws.close();
  browser.kill();
  server.close();
  await sleep(500);
  try { rmSync(profile, { recursive: true, force: true }); } catch { /* temp dir cleanup is best-effort */ }
}

const failed = results.filter(([, ok]) => !ok).length;
console.log(`\n${results.length - failed}/${results.length} browser checks passed (${path.basename(browserPath)})`);
process.exit(failed ? 1 : 0);
