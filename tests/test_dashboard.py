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
    def setUp(self):
        # Blocked-state checks must not depend on data that happens to exist on this machine.
        import os
        from unittest.mock import patch as env_patch
        missing = str(Path(__file__).resolve().parent / "no_such_dir" / "missing.csv")
        patcher = env_patch.dict(os.environ, {"SAKHISETU_FACTSHEET_FILE": missing,
                                              "SAKHISETU_BENCHMARK_ROOT": str(Path(missing).parent)})
        patcher.start()
        self.addCleanup(patcher.stop)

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

    def _benchmark_page(self, root):
        from unittest.mock import patch as env_patch
        import os
        with env_patch.dict(os.environ, {"SAKHISETU_BENCHMARK_ROOT": str(root)}):
            at = AppTest.from_file(str(APP), default_timeout=60).run()
            at.sidebar.radio[0].set_value("Public benchmark (UCI)").run()
        self.assertFalse(at.exception, at.exception)
        return at

    def test_public_benchmark_page_is_blocked_without_a_run(self):
        import tempfile
        with tempfile.TemporaryDirectory() as empty:
            at = self._benchmark_page(empty)
        self.assertIn("BLOCKED", " ".join(m.value for m in at.markdown))
        self.assertEqual(len(at.metric) + len(at.dataframe), 0)

    def test_public_benchmark_page_renders_a_checked_run(self):
        # SYNTHETIC fixture run, relabelled only to exercise the page; not a real result.
        import json
        import tempfile
        try:
            import test_public_benchmark as fixture
        except ImportError:  # pragma: no cover
            from tests import test_public_benchmark as fixture
        from src import public_benchmark as pb
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            csv = root / "fixture.csv"
            fixture.synthetic_frame().to_csv(csv, index=False)
            report = pb.run_benchmark(csv, output_root=root / "runs", allow_synthetic=True)
            path = Path(report["run_directory"]) / "benchmark_report.json"
            saved = json.loads(path.read_text(encoding="utf-8"))
            saved.update(status="completed_public_benchmark", data_origin=pb.PUBLIC_ORIGIN)
            path.write_text(json.dumps(saved), encoding="utf-8")
            at = self._benchmark_page(root / "runs")
        self.assertEqual(len(at.tabs), 5)
        self.assertGreaterEqual(len(at.metric), 5)
        self.assertIn("Scenario analysis, not causal effect", " ".join(m.value for m in at.markdown))

    def test_district_page_renders_checked_aggregate_table(self):
        # SYNTHETIC fixture values; only the layout mimics the real fact-sheet CSV.
        import os
        import tempfile
        from unittest.mock import patch as env_patch
        try:
            import test_district_factsheets as fixture
        except ImportError:  # pragma: no cover
            from tests import test_district_factsheets as fixture
        from src import district_factsheets as dfs
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            destination = root / "maternal_indicators.csv"
            dfs.write_processed(fixture.write_fixture(root), destination)
            with env_patch.dict(os.environ, {"SAKHISETU_FACTSHEET_FILE": str(destination)}):
                at = AppTest.from_file(str(APP), default_timeout=60).run()
                at.sidebar.radio[0].set_value("District analytics").run()
        self.assertFalse(at.exception, at.exception)
        self.assertNotIn("BLOCKED", " ".join(m.value for m in at.markdown))
        self.assertIn("Not woman-level data", " ".join(w.value for w in at.warning))
        self.assertGreaterEqual(len(at.dataframe), 1)

    def test_app_has_no_external_resources(self):
        source = APP.read_text(encoding="utf-8")
        self.assertNotIn("http://", source)
        self.assertNotIn("https://", source)


if __name__ == "__main__":
    unittest.main()
