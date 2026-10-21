"""Checks docs/prediction_contract.schema.json with a real JSON Schema validator.

SOFTWARE TEST, NOT MODEL EVIDENCE: all payloads are hand-written examples.
"""

import json
import unittest
from pathlib import Path

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None

SCHEMA = json.loads((Path(__file__).resolve().parent.parent / "docs" / "prediction_contract.schema.json").read_text(encoding="utf-8"))


def base(**over):
    return {"schemaVersion": "1.0", "status": "unavailable", "modelVersion": None, "output": None, **over}


@unittest.skipIf(jsonschema is None, "jsonschema not installed")
class PredictionContractSchemaTests(unittest.TestCase):
    def valid(self, payload):
        jsonschema.validate(payload, SCHEMA)

    def invalid(self, payload):
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(payload, SCHEMA)

    def test_schema_itself_is_valid(self):
        jsonschema.Draft202012Validator.check_schema(SCHEMA)

    def test_request(self):
        self.valid({"schemaVersion": "1.0", "inputs": {"weeksPregnant": 20, "signs": ["fever"]}})
        self.invalid({"schemaVersion": "1.0", "inputs": {"weeksPregnant": 20, "signs": ["bogus"]}})
        self.invalid({"schemaVersion": "1.0", "inputs": {"signs": []}})

    def test_four_response_states(self):
        self.valid(base())
        self.valid(base(status="incomplete", missingInputs=["hb"]))
        self.valid(base(status="error", errorCode="model_failure"))
        self.valid(base(status="ok", modelVersion="v1", output={"riskScore": 0.4}))

    def test_state_rules(self):
        self.invalid(base(output={"riskScore": 0.4}))  # score without ok
        self.invalid(base(status="ok", modelVersion=None, output={"riskScore": 0.4}))
        self.invalid(base(status="ok", modelVersion="v1", output={"riskScore": 1.5}))
        self.invalid(base(status="incomplete"))
        self.invalid(base(status="error"))
        self.invalid(base(status="other"))


if __name__ == "__main__":
    unittest.main()
