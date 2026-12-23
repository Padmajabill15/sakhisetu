// Offline triage: fixed, readable rules. This is NOT a model and gives no score or diagnosis.
// Every rule and its source is listed in docs/triage_rules.md; keep the two in step.
// The rules are not yet reviewed by a clinician.

import { DANGER_SIGNS } from "./validate.js";

export const LEVELS = Object.freeze(["routine", "soon", "urgent"]);
export const LIMITS = Object.freeze({
  bpHigh: { systolic: 140, diastolic: 90 },
  bpSevere: { systolic: 160, diastolic: 110 },
  hbLow: 11, // g/dL; below this is anaemia in pregnancy
  hbSevere: 7, // g/dL; below this is severe anaemia
});
// Most time-critical first, so the most important advice is at the top of the screen.
const SIGN_ORDER = ["convulsion", "bleeding", "headache", "abdominal", "fetal", "swelling", "fever"];
export const TIP_TOPICS = Object.freeze([...SIGN_ORDER, "bp", "anaemia"]);
export const GENERAL_TIPS = Object.freeze(["food", "iron", "rest", "visits", "plan"]);

const known = (v) => typeof v === "number" && Number.isFinite(v);

// Returns { level, reasons: [{ level, key, params, tip }], missing: [label keys] }.
export function triageFollowUp(followUp) {
  const reasons = [];
  const add = (level, key, tip, params = {}) => reasons.push({ level, key, params, tip });

  const signs = Array.isArray(followUp.signs) ? followUp.signs : [];
  for (const sign of SIGN_ORDER) if (signs.includes(sign)) add("urgent", `sign.${sign}`, sign);

  const { systolic, diastolic, hb } = followUp;
  const reaches = (limit) => (known(systolic) && systolic >= limit.systolic)
    || (known(diastolic) && diastolic >= limit.diastolic);
  const bp = `${systolic ?? "?"}/${diastolic ?? "?"}`;
  if (reaches(LIMITS.bpSevere)) add("urgent", "why.bpSevere", "bp", { bp });
  else if (reaches(LIMITS.bpHigh)) add("soon", "why.bpHigh", "bp", { bp });

  if (known(hb) && hb < LIMITS.hbSevere) add("urgent", "why.hbSevere", "anaemia", { hb });
  else if (known(hb) && hb < LIMITS.hbLow) add("soon", "why.hbLow", "anaemia", { hb });
  // A pale eyelid always asks for a blood test, even beside a normal reading.
  if (followUp.pallor === "pale") add("soon", "why.pale", "anaemia");

  const missing = [];
  if (!known(systolic) || !known(diastolic)) missing.push("label.bp");
  if (!known(hb)) missing.push("label.hb");
  if (followUp.pallor !== "pale" && followUp.pallor !== "normal") missing.push("label.pallor");

  const level = reasons.reduce((top, r) => (LEVELS.indexOf(r.level) > LEVELS.indexOf(top) ? r.level : top), "routine");
  reasons.sort((a, b) => LEVELS.indexOf(b.level) - LEVELS.indexOf(a.level)); // stable: keeps SIGN_ORDER
  return { level, reasons, missing };
}

// Each topic once, in order of urgency.
export function tipTopics(triage) {
  return [...new Set(triage.reasons.map((r) => r.tip))];
}

// Guard against a danger sign being added to the form without a rule for it.
if (DANGER_SIGNS.some((s) => !SIGN_ORDER.includes(s))) throw new Error("Danger sign without a triage rule");
