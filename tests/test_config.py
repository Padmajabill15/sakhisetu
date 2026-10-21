"""Basic checks for the project layout and path configuration."""

import unittest

from src import config


class ProjectFoundationTests(unittest.TestCase):
    def test_expected_project_directories_exist(self):
        expected_directories = (
            "data/raw",
            "data/processed",
            "notebooks",
            "src",
            "dashboard",
            "reports/figures",
            "tests",
        )
        for directory in expected_directories:
            with self.subTest(directory=directory):
                self.assertTrue((config.PROJECT_ROOT / directory).is_dir())

    def test_configured_paths_are_project_relative(self):
        self.assertEqual(config.RAW_DATA_DIR, config.DATA_DIR / "raw")
        self.assertEqual(config.PROCESSED_DATA_DIR, config.DATA_DIR / "processed")
        self.assertEqual(config.REPORTS_DIR, config.PROJECT_ROOT / "reports")
        for path in (config.RAW_DATA_DIR, config.PROCESSED_DATA_DIR, config.REPORTS_DIR):
            with self.subTest(path=path):
                self.assertTrue(path.is_relative_to(config.PROJECT_ROOT))
                self.assertTrue(path.is_dir())


if __name__ == "__main__":
    unittest.main()
