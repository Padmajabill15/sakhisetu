"""Tests for the factsheet review queue using a mocked temporary PDF reader."""

import csv
import hashlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from src.extract_factsheets import create_review_queue


class FakePdf:
    pages = [types.SimpleNamespace(extract_text=lambda: "District table text for review")]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FactsheetFallbackTests(unittest.TestCase):
    def test_creates_page_provenance_and_manual_review_row(self):
        pdfplumber_stub = types.ModuleType("pdfplumber")
        pdfplumber_stub.open = lambda _path: FakePdf()
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "temporary.pdf"
            source.write_bytes(b"temporary fixture only")
            output = Path(directory) / "review.csv"
            with patch.dict(sys.modules, {"pdfplumber": pdfplumber_stub}):
                create_review_queue(
                    source,
                    "https://www.nfhsiips.in/nfhsuser/example.pdf",
                    output,
                    project_root=Path(directory),
                )
            with output.open(encoding="utf-8-sig", newline="") as input_file:
                row = next(csv.DictReader(input_file))
            self.assertEqual(row["source_pdf"], "temporary.pdf")
            self.assertEqual(row["source_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertEqual(row["page_number"], "1")
            self.assertEqual(row["extraction_status"], "needs_manual_review")
            self.assertEqual(row["aggregate_only"], "true")
            self.assertEqual(row["page_text_for_review"], "District table text for review")


if __name__ == "__main__":
    unittest.main()