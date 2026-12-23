# Prediction contract

**Status: contract only. No approved model exists.** The adapter in [pwa/js/risk.js](../pwa/js/risk.js)
returns `unavailable` for every request until a model is explicitly configured and marked approved.
Machine-readable schema: [prediction_contract.schema.json](prediction_contract.schema.json)
(schema version `1.0`).

Model background: [modeling protocol](../reports/modeling_protocol.md),
[target definition](target_definition.md), [model card](model_card.md) (all PENDING).

## Request

```json
{
  "schemaVersion": "1.0",
  "inputs": {
    "ageYears": 24,
    "weeksPregnant": 28,
    "systolic": 120,
    "diastolic": 80,
    "hb": 10.5,
    "ancVisits": 3,
    "signs": ["fever"]
  }
}
```

`weeksPregnant` and `signs` are always required. Other fields may be `null` (not recorded). Ranges match
the PWA's form validation. Which inputs a particular model additionally requires is that model's
`requiredInputs` list.

## Response

```json
{ "schemaVersion": "1.0", "status": "unavailable", "modelVersion": null, "output": null,
  "message": "No approved model is configured." }
```

| status | meaning | `output` | other required fields |
|---|---|---|---|
| `unavailable` | no approved model configured (the only status the app can produce today) | `null` | none |
| `incomplete` | a configured model needs inputs that were not recorded | `null` | `missingInputs` (non-empty) |
| `error` | the model failed or returned something that breaks this contract | `null` | `errorCode` |
| `ok` | an approved model produced a result | `{ "riskScore": 0..1 }` | `modelVersion` (non-empty string) |

Rules:

1. Every response is validated before it is used. An invalid response from a model becomes
   `error` / `invalid_response`; it is never passed on.
2. Only `ok` carries a score. Any other status with a non-null `output` is invalid.
3. `riskScore` is a model score, not a calibrated clinical probability, unless the model card says
   otherwise after calibration review.
4. **The review screen does not display a score even for `ok`.** Showing one requires a separate,
   deliberate change after clinical sign-off. Today the screen shows *Model unavailable*, the recorded
   danger signs and advice from the separate fixed rules in [triage_rules.md](triage_rules.md), which are not a model.
5. A model counts as configured only if it is passed to the adapter with `approved: true`, a
   `version`, a `requiredInputs` list and a `predict(inputs)` function. The shipped app configures none.
6. The adapter runs entirely on the device; no input is sent anywhere.

## Changing the contract

Bump `schemaVersion` in the schema, in `risk.js` (`SCHEMA_VERSION`) and here, and update the tests. The
unit tests fail if the schema and the adapter's constants disagree.
