"""Dashboard blocked-state tests (Streamlit AppTest; no network, no real data)."""

import unittest
from pathlib import Path

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover
    AppTest = None

APP = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"
MESSAGE = "Threshold tuning and calibration are awaiting authorized NFHS-5 data and a validated trained model."


@unittest.skipIf(AppTest is None, "streamlit not installed")
class DashboardBlockedStateTests(unittest.TestCase):
    def _page_text(self, page):
        at = AppTest.from_file(str(APP), default_timeout=30).run()
        at.sidebar.radio[0].set_value(page).run()
        self.assertFalse(at.exception)
        return " ".join(m.value for m in at.markdown)

    def test_threshold_and_calibration_pages_show_blocked_message(self):
        for page in ("Threshold Evaluation", "Calibration"):
            with self.subTest(page=page):
                self.assertIn(MESSAGE, self._page_text(page))

    def test_every_required_page_starts_without_error(self):
        required = ("Overview", "District analytics", "Triage / review", "Explainability", "Fairness", "What-if")
        for page in required + ("Threshold Evaluation", "Calibration"):
            with self.subTest(page=page):
                at = AppTest.from_file(str(APP), default_timeout=30).run()
                self.assertIn(page, at.sidebar.radio[0].options)
                at.sidebar.radio[0].set_value(page).run()
                self.assertFalse(at.exception)
                self.assertTrue(at.title, f"{page} rendered no title")

    def test_new_pages_are_blocked_and_show_no_numbers(self):
        for page in ("District analytics", "Triage / review", "Explainability", "Fairness", "What-if"):
            with self.subTest(page=page):
                at = AppTest.from_file(str(APP), default_timeout=30).run()
                at.sidebar.radio[0].set_value(page).run()
                self.assertFalse(at.exception)
                self.assertIn("BLOCKED", " ".join(m.value for m in at.markdown))
                self.assertEqual(len(at.metric), 0)
                self.assertEqual(len(at.dataframe), 0)

    def test_what_if_page_is_labelled_scenario_analysis_and_blocked(self):
        at = AppTest.from_file(str(APP), default_timeout=30).run()
        at.sidebar.radio[0].set_value("What-if").run()
        self.assertFalse(at.exception)
        text = " ".join(m.value for m in at.markdown)
        self.assertIn("Scenario analysis, not causal effect", text)
        self.assertIn("BLOCKED", text)
        self.assertEqual(len(at.metric) + len(at.dataframe) + len(at.slider) + len(at.number_input), 0)

    def test_app_has_no_external_resources(self):
        source = APP.read_text(encoding="utf-8")
        self.assertNotIn("http://", source)
        self.assertNotIn("https://", source)


if __name__ == "__main__":
    unittest.main()
