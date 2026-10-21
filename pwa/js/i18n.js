// Translation support. Locale files live in ../locales/<code>.json (English is the fallback).

export const LANGUAGES = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी" },
  { code: "kn", label: "ಕನ್ನಡ" },
  { code: "te", label: "తెలుగు" },
  { code: "ta", label: "தமிழ்" },
];
export const DEFAULT_LANGUAGE = "en";

export function createTranslator(dictionary, fallback = {}) {
  return function t(key, params = {}) {
    // Missing or blank entries fall back to English, then to the key; never an empty string.
    const usable = (v) => typeof v === "string" && v.trim() !== "";
    const template = usable(dictionary[key]) ? dictionary[key] : usable(fallback[key]) ? fallback[key] : key;
    return template.replace(/\{(\w+)\}/g, (m, name) => (name in params ? String(params[name]) : m));
  };
}

export function networkStatusKey(online) {
  return online ? "status.online" : "status.offline";
}

export function isSupported(code) {
  return LANGUAGES.some((l) => l.code === code);
}

export function pickInitialLanguage(saved, navigatorLanguages = []) {
  if (isSupported(saved)) return saved;
  for (const tag of navigatorLanguages) {
    const base = String(tag).toLowerCase().split("-")[0];
    if (isSupported(base)) return base;
  }
  return DEFAULT_LANGUAGE;
}

export async function loadDictionary(code, fetchImpl = fetch) {
  const response = await fetchImpl(`locales/${code}.json`);
  if (!response.ok) throw new Error(`Could not load locale ${code}`);
  return response.json();
}
