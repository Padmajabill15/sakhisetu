"""District fact-sheet ingestion tests. Fixture values are SYNTHETIC; only the file layout mimics the real CSV."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src import district_factsheets as dfs


def write_fixture(folder: Path, *, notes=None, value=55.0, drop=None, columns=None) -> Path:
    rows = []
    for number, name in enumerate(dfs.MATERNAL_INDICATORS, start=30):
        if name == drop:
            continue
        # Mimic the source: leading number and a footnote marker before " (%)".
        raw = f"{number}. {name[:-4]}{number % 9 + 1} (%)"
        for district in ("Alpha", "Beta"):
            rows.append({"State": "Test State", "State-Code": "TS", "District": district, "Indicator": raw,
                         "NFHS-5": value, "NFHS-4": 50.0, "NFHS-5-note": None, "NFHS-4-note": None})
    rows.append({"State": "Test State", "State-Code": "TS", "District": "Alpha", "Indicator": "1. Unrelated indicator (%)",
                 "NFHS-5": 10.0, "NFHS-4": 9.0, "NFHS-5-note": None, "NFHS-4-note": None})
    frame = pd.DataFrame(rows)
    for index, note in (notes or {}).items():
        frame.loc[index, "NFHS-5-note"] = note
    if columns:
        frame = frame.rename(columns=columns)
    path = folder / "NFHS-5-Districts.csv"
    frame.to_csv(path, index=False)
    (folder / (path.name + ".provenance.json")).write_text(
        json.dumps({"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "note": "synthetic fixture"}), encoding="utf-8")
    return path


class DistrictFactsheetTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_indicator_text_is_cleaned_of_numbers_and_footnotes(self):
        self.assertEqual(dfs.clean_indicator("83. Pregnant women age 15-49 years who are anaemic (<11.0 g/dl)22 (%)"),
                         "Pregnant women age 15-49 years who are anaemic (<11.0 g/dl) (%)")
        self.assertEqual(dfs.clean_indicator("34. Mothers whose last birth was protected against neonatal tetanus9 (%)"),
                         "Mothers whose last birth was protected against neonatal tetanus (%)")
        self.assertEqual(dfs.clean_indicator("42. Institutional births (%)"), "Institutional births (%)")
        self.assertEqual(dfs.clean_indicator("81. Children age 6-59 months who are anaemic (<11.0 g/dl)22 (%)"),
                         "Children age 6-59 months who are anaemic (<11.0 g/dl) (%)")

    def test_builds_table_and_flags_precision_notes(self):
        path = write_fixture(self.root, notes={0: dfs.NOTE_LOW_PRECISION, 1: dfs.NOTE_SUPPRESSED})
        table, meta = dfs.build_maternal_table(path)
        self.assertEqual(len(table), 2 * len(dfs.MATERNAL_INDICATORS))
        self.assertEqual(meta["districts"], 2)
        self.assertEqual(meta["suppressed_values"], 1)
        self.assertEqual(meta["low_precision_values"], 1)
        self.assertEqual(int(table["nfhs5"].isna().sum()), 1)  # suppressed value is never shown
        self.assertNotIn("Unrelated indicator (%)", set(table["indicator"]))

    def test_unrecorded_or_changed_file_is_refused(self):
        path = write_fixture(self.root)
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaisesRegex(dfs.FactsheetDataError, "checksum"):
            dfs.build_maternal_table(path)
        (self.root / (path.name + ".provenance.json")).unlink()
        with self.assertRaisesRegex(dfs.FactsheetDataError, "provenance"):
            dfs.build_maternal_table(path)

    def test_schema_missing_indicator_unknown_note_and_range_fail_loudly(self):
        cases = [
            (dict(columns={"NFHS-5": "NFHS5"}), "Unexpected columns"),
            (dict(drop=dfs.MATERNAL_INDICATORS[0]), "Indicators not found"),
            (dict(notes={0: "Something else"}), "Unrecognised"),
            (dict(value=140.0), "outside 0-100"),
        ]
        for kwargs, message in cases:
            with self.subTest(message=message):
                folder = self.root / message.replace(" ", "_")
                folder.mkdir()
                with self.assertRaisesRegex(dfs.FactsheetDataError, message):
                    dfs.build_maternal_table(write_fixture(folder, **kwargs))

    def test_processed_output_is_checksum_gated(self):
        path = write_fixture(self.root)
        destination = self.root / "out" / "maternal_indicators.csv"
        dfs.write_processed(path, destination)
        table, meta = dfs.load_processed(destination)
        self.assertEqual(len(table), meta["rows"])
        destination.write_text("tampered\n", encoding="utf-8")
        self.assertEqual(dfs.load_processed(destination), (None, None))

    def test_spotcheck_status_is_read_from_the_document(self):
        doc = self.root / "spot.md"
        self.assertEqual(dfs.spotcheck_status(doc), "PENDING")
        doc.write_text("# x\n\n**Status: PASSED (12/12, reviewer, 2026-10-25)**\n", encoding="utf-8")
        self.assertEqual(dfs.spotcheck_status(doc), "PASSED (12/12, reviewer, 2026-10-25)")


if __name__ == "__main__":
    unittest.main()
