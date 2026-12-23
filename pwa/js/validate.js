// Pure validation helpers. Errors are {field: {key, params}} so the UI can translate them.

const err = (key, params = {}) => ({ key, params });

function toInt(value) {
  const text = String(value ?? "").trim();
  return /^-?\d+$/.test(text) ? Number(text) : NaN;
}

function toNumber(value) {
  const text = String(value ?? "").trim();
  return /^-?\d+(\.\d+)?$/.test(text) ? Number(text) : NaN;
}

function checkRange(value, min, max, parse) {
  const n = parse(value);
  if (Number.isNaN(n) || n < min || n > max) return err("err.range", { min, max });
  return null;
}

const blank = (v) => String(v ?? "").trim() === "";

export function validateBeneficiary(input) {
  const errors = {};
  const name = String(input.name ?? "").trim();
  if (!name) errors.name = err("err.required");
  else if (name.length > 60) errors.name = err("err.tooLong", { max: 60 });
  if (blank(input.age)) errors.age = err("err.required");
  else {
    const e = checkRange(input.age, 10, 55, toInt);
    if (e) errors.age = e;
  }
  return errors;
}

export function validateFollowUp(input, today = new Date()) {
  const errors = {};
  if (!input.beneficiaryId) errors.beneficiaryId = err("err.required");

  const date = String(input.visitDate ?? "").trim();
  if (!date) errors.visitDate = err("err.required");
  else {
    const parsed = new Date(`${date}T00:00:00`);
    const endOfToday = new Date(today);
    endOfToday.setHours(23, 59, 59, 999);
    if (Number.isNaN(parsed.getTime())) errors.visitDate = err("err.required");
    else if (parsed > endOfToday) errors.visitDate = err("err.future");
  }

  if (blank(input.weeks)) errors.weeks = err("err.required");
  else {
    const e = checkRange(input.weeks, 1, 45, toInt);
    if (e) errors.weeks = e;
  }

  if (!blank(input.systolic) || !blank(input.diastolic)) {
    if (blank(input.systolic)) errors.systolic = err("err.required");
    else {
      const e = checkRange(input.systolic, 60, 260, toInt);
      if (e) errors.systolic = e;
    }
    if (blank(input.diastolic)) errors.diastolic = err("err.required");
    else {
      const e = checkRange(input.diastolic, 30, 160, toInt);
      if (e) errors.diastolic = e;
    }
    if (!errors.systolic && !errors.diastolic && toInt(input.systolic) <= toInt(input.diastolic)) {
      errors.diastolic = err("err.bpOrder");
    }
  }

  if (!blank(input.hb)) {
    const e = checkRange(input.hb, 3, 20, toNumber);
    if (e) errors.hb = e;
  }
  if (!blank(input.ancVisits)) {
    const e = checkRange(input.ancVisits, 0, 12, toInt);
    if (e) errors.ancVisits = e;
  }
  return errors;
}

export const DANGER_SIGNS = ["bleeding", "headache", "convulsion", "abdominal", "fetal", "fever", "swelling"];

export const PALLOR_VALUES = ["normal", "pale"]; // inner lower eyelid; anything else means "not checked"

export function normalizeFollowUp(input) {
  const opt = (v, parse) => (blank(v) ? null : parse(v));
  return {
    beneficiaryId: input.beneficiaryId,
    visitDate: String(input.visitDate).trim(),
    weeks: toInt(input.weeks),
    systolic: opt(input.systolic, toInt),
    diastolic: opt(input.diastolic, toInt),
    hb: opt(input.hb, toNumber),
    ancVisits: opt(input.ancVisits, toInt),
    pallor: PALLOR_VALUES.includes(input.pallor) ? input.pallor : null,
    signs: DANGER_SIGNS.filter((s) => input.signs && input.signs.includes(s)),
  };
}

export function normalizeBeneficiary(input) {
  return { name: String(input.name).trim(), age: toInt(input.age) };
}
