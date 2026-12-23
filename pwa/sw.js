// App-shell service worker. Bump CACHE_VERSION whenever any precached file changes.
// This caches only the app itself. User records live in IndexedDB, not in this cache.
const CACHE_VERSION = "sakhisetu-shell-v6";
const SHELL = [
  "./",
  "index.html",
  "manifest.webmanifest",
  "css/styles.css",
  "js/app.js",
  "js/i18n.js",
  "js/store.js",
  "js/validate.js",
  "js/risk.js",
  "js/triage.js",
  "locales/en.json",
  "locales/hi.json",
  "locales/kn.json",
  "locales/te.json",
  "locales/ta.json",
  "icons/icon.svg",
  "icons/icon-192.png",
  "icons/icon-512.png",
  "icons/icon-maskable-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_VERSION).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET" || new URL(request.url).origin !== self.location.origin) return;
  event.respondWith(
    caches.match(request, { ignoreSearch: true }).then((cached) => {
      if (cached) return cached;
      return fetch(request).catch(() => {
        if (request.mode === "navigate") return caches.match("index.html");
        return Response.error();
      });
    }),
  );
});
