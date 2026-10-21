// Risk adapter. No trained or approved model is integrated, so the shipped adapter always returns
// status "unavailable" and the review screen never shows a score or prediction. It only reports
// which danger signs were recorded, so the screen can show standard "refer promptly" safety advice.
// The request/response shapes are defined in docs/prediction_contract.md and
// docs/prediction_contract.schema.json; tests keep this file and the schema in step.

export const SCHEMA_VERSION = "1.0";
export const STATUSES = Object.freeze(["unavailable", "incomplete", "error", "ok"]);
export const MODEL_STATUS = Object.freeze({ available: false, reason: "model_unavailable" });

const isInt = (v) => Number.isInteger(v);
const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const inRange = (v, lo, hi) => v >= lo && v <= hi;
const SIGNS = ["bleeding", "headache", "convulsion", "abdominal", "fetal", "fever", "swelling"];
const INPUT_RULES = {
  ageYears: [isInt, 10, 55], weeksPregnant: [isInt, 1, 45], systolic: [isInt, 60, 260],
  diastolic: [isInt, 30, 160], hb: [isNum, 3, 20], ancVisits: [isInt, 0, 12],
};

// Returns a list of problems; empty means the request satisfies the contract.
export function validateRequest(request) {
  const problems = [];
  if (!request || typeof request !== "object") return ["request must be an object"];
  if (request.schemaVersion !== SCHEMA_VERSION) problems.push("schemaVersion");
  const inputs = request.inputs;
  if (!inputs || typeof inputs !== "object") return [...problems, "inputs"];
  for (const [name, [type, lo, hi]] of Object.entries(INPUT_RULES)) {
    const v = inputs[name];
    if (v != null && !(type(v) && inRange(v, lo, hi))) problems.push(`inputs.${name}`);
  }
  if (inputs.weeksPregnant == null) problems.push("inputs.weeksPregnant");
  if (!Array.isArray(inputs.signs) || new Set(inputs.signs).size !== inputs.signs.length
      || inputs.signs.some((s) => !SIGNS.includes(s))) problems.push("inputs.signs");
  for (const key of Object.keys(inputs)) {
    if (!(key in INPUT_RULES) && key !== "signs") problems.push(`inputs.${key} (unknown)`);
  }
  return problems;
}

// Returns a list of problems; empty means the response satisfies the contract.
export function validateResponse(response) {
  const problems = [];
  if (!response || typeof response !== "object") return ["response must be an object"];
  const allowed = ["schemaVersion", "status", "modelVersion", "output", "missingInputs", "errorCode", "message"];
  for (const key of Object.keys(response)) if (!allowed.includes(key)) problems.push(`${key} (unknown)`);
  if (response.schemaVersion !== SCHEMA_VERSION) problems.push("schemaVersion");
  if (!STATUSES.includes(response.status)) problems.push("status");
  const mv = response.modelVersion;
  if (!(mv === null || (typeof mv === "string" && mv.length > 0))) problems.push("modelVersion");
  const out = response.output;
  if (response.status === "ok") {
    if (typeof mv !== "string") problems.push("modelVersion required when ok");
    const keys = out && typeof out === "object" ? Object.keys(out) : [];
    if (!out || keys.length !== 1 || keys[0] !== "riskScore" || !isNum(out.riskScore) || !inRange(out.riskScore, 0, 1)) {
      problems.push("output.riskScore");
    }
  } else if (out !== null) {
    problems.push("output must be null unless status is ok");
  }
  if (response.status === "incomplete"
      && !(Array.isArray(response.missingInputs) && response.missingInputs.length > 0)) problems.push("missingInputs");
  if (response.status === "error" && typeof response.errorCode !== "string") problems.push("errorCode");
  return problems;
}

const reply = (status, extra = {}) => ({
  schemaVersion: SCHEMA_VERSION, status, modelVersion: null, output: null, ...extra,
});

// model: { approved: true, version, requiredInputs: [...], predict(inputs) -> { riskScore } } or null.
export function createRiskAdapter({ model = null } = {}) {
  return {
    predict(request) {
      if (!model || model.approved !== true) {
        return reply("unavailable", { message: "No approved model is configured." });
      }
      const problems = validateRequest(request);
      if (problems.length) return reply("error", { errorCode: "invalid_request", message: problems.join(", ") });
      const missing = (model.requiredInputs ?? []).filter((name) => request.inputs[name] == null);
      if (missing.length) return reply("incomplete", { missingInputs: missing });
      let response;
      try {
        response = reply("ok", { modelVersion: model.version, output: model.predict(request.inputs) });
      } catch {
        return reply("error", { errorCode: "model_failure" });
      }
      const invalid = validateResponse(response);
      if (invalid.length) return reply("error", { errorCode: "invalid_response", message: invalid.join(", ") });
      return response;
    },
  };
}

// The adapter the app uses. No model is configured, so it can only answer "unavailable".
export const riskAdapter = createRiskAdapter();

export function requestFromFollowUp(followUp, person = null) {
  return {
    schemaVersion: SCHEMA_VERSION,
    inputs: {
      ageYears: person ? person.age : null,
      weeksPregnant: followUp.weeks ?? null,
      systolic: followUp.systolic ?? null,
      diastolic: followUp.diastolic ?? null,
      hb: followUp.hb ?? null,
      ancVisits: followUp.ancVisits ?? null,
      signs: Array.isArray(followUp.signs) ? followUp.signs : [],
    },
  };
}

export function reviewFollowUp(followUp, person = null) {
  const signs = Array.isArray(followUp.signs) ? followUp.signs : [];
  const response = riskAdapter.predict(requestFromFollowUp(followUp, person));
  return {
    modelAvailable: response.status === "ok" && MODEL_STATUS.available,
    status: response.status,
    prediction: null, // never displayed: showing a score needs a separate, signed-off change
    recordedSigns: signs,
    referralAdvised: signs.length > 0,
  };
}
