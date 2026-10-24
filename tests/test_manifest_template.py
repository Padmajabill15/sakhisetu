"""The training-manifest template must stay in sync with TrainingPlan and must never authorize training."""

import dataclasses
import json
import unittest
from pathlib import Path

from src.features import FeatureSpec
from src.train import TrainingBlocked, TrainingPlan, load_training_plan

TEMPLATE = Path(__file__).resolve().parent.parent / "docs" / "training_manifest.template.json"


class ManifestTemplateTests(unittest.TestCase):
    def test_template_lists_exactly_the_training_plan_fields(self):
        raw = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(set(raw), {f.name for f in dataclasses.fields(TrainingPlan)})
        feature_fields = {f.name for f in dataclasses.fields(FeatureSpec)}
        for feature in raw["features"]:
            self.assertEqual(set(feature), feature_fields)

    def test_unfilled_template_is_refused(self):
        with self.assertRaisesRegex(TrainingBlocked, "not explicitly approved"):
            load_training_plan(TEMPLATE)

    def test_template_is_not_synthetic_and_not_pre_approved(self):
        raw = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(raw["approval_status"], "pending")
        self.assertFalse(raw["label_is_clinically_reviewed"])
        self.assertFalse(raw["allow_synthetic_test"])


if __name__ == "__main__":
    unittest.main()
