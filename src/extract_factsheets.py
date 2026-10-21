"""Create a human-review queue from public NFHS district fact-sheet PDFs."""

from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path

from src import config
from src.acquire_data import AcquisitionError, _validate_official_url

FIELDNAMES = (
    "state_or_ut",
    "district",
    "survey_round",
    "source_pdf",
    "source_url",
    "source_sha256",
    "page_number",
    "indicator_name",
    "indicator_value",
    "unit_or_denominator",
    "page_text_for_review",
    "extraction_status",
    "review_notes",
    "aggregate_only",
)


class FactsheetError(RuntimeError):
    """A source factsheet cannot be indexed safely."""


def create_review_queue(
    pdf_path: str | Path,
    source_url: str,
    output_csv: str | Path,
    *,
    survey_round: str = "NFHS-5",
    project_root: Path = config.PROJECT_ROOT,
) -> Path:
    """Extract page text to a CSV review queue without guessing table values."""
    source = Path(pdf_path).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".pdf":
        raise FactsheetError("Provide an existing local PDF file from an official source.")
    try:
        _validate_official_url(source_url)
    except AcquisitionError as error:
        raise FactsheetError(str(error)) from error

    try:
        import pdfplumber
    except ImportError as error:
        raise FactsheetError(
            "pdfplumber is required to index fact-sheet pages. Install it in the "
            "project environment after checking Python compatibility."
        ) from error

    destination = Path(output_csv).expanduser().resolve()
    if not destination.is_relative_to(project_root.resolve()):
        raise FactsheetError("Factsheet review output must be written inside the project folder.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with source.open("rb") as source_file:
        for block in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(block)
    source_sha256 = digest.hexdigest()
    try:
        with pdfplumber.open(source) as pdf:
            with destination.open("w", encoding="utf-8-sig", newline="") as output_file:
                writer = csv.DictWriter(output_file, fieldnames=FIELDNAMES)
                writer.writeheader()
                for page_number, page in enumerate(pdf.pages, start=1):
                    writer.writerow(
                        {
                            "state_or_ut": "",
                            "district": "",
                            "survey_round": survey_round,
                            "source_pdf": source.name,
                            "source_url": source_url,
                            "source_sha256": source_sha256,
                            "page_number": page_number,
                            "indicator_name": "",
                            "indicator_value": "",
                            "unit_or_denominator": "",
                            "page_text_for_review": page.extract_text() or "",
                            "extraction_status": "needs_manual_review",
                            "review_notes": "Enter each indicator/value as its own reviewed row; verify against the PDF.",
                            "aggregate_only": "true",
                        }
                    )
    except Exception as error:
        raise FactsheetError(f"Could not extract review text from {source.name}: {error}") from error

    print(f"Created review queue for {source.name} at {destination}")
    print("All rows require human verification; district aggregates are not woman-level records.")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="Local official factsheet PDF; original is left unchanged.")
    parser.add_argument("--source-url", required=True, help="Official HTTPS URL where this PDF was obtained.")
    parser.add_argument(
        "--output",
        type=Path,
        default=config.PROCESSED_FACTSHEETS_DIR / "factsheet_review.csv",
    )
    parser.add_argument("--survey-round", default="NFHS-5")
    arguments = parser.parse_args()
    try:
        create_review_queue(
            arguments.pdf,
            arguments.source_url,
            arguments.output,
            survey_round=arguments.survey_round,
        )
        return 0
    except FactsheetError as error:
        print(f"ERROR: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())