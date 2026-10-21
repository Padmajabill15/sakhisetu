"""Validate an authorized local NFHS-5 Individual Recode Stata file."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from src import config
from src.acquire_data import DHS_SURVEY_PAGE

EXPECTED_VARIABLES = ("v000", "v012", "v190", "v453", "v025")
DEFAULT_MINIMUM_SIZE_BYTES = 1_000_000


class ValidationError(RuntimeError):
    """An input cannot be safely inspected as an IR Stata data file."""


@dataclass
class IRValidationResult:
    file_path: str
    file_size_bytes: int
    sha256: str
    record_count: int
    available_variables: list[str]
    missing_expected_variables: list[str]
    observed_v000_values: list[str]
    expected_v000_value: str | None
    survey_identity_match: bool | None
    missing_value_counts: dict[str, int]
    missing_counts_scope: str


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as data_file:
        for block in iter(lambda: data_file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_ir_file(
    file_path: str | Path,
    *,
    expected_v000_value: str | None = None,
    parser: str = "pandas",
    sample_rows: int = 1000,
    chunk_size: int = 50_000,
    minimum_size_bytes: int = DEFAULT_MINIMUM_SIZE_BYTES,
) -> IRValidationResult:
    """Inspect a local .dta without retaining the full dataset in memory.

    Pandas scans the selected columns in chunks to count all records and missing
    values. The pyreadstat option reads a bounded sample and reports its missing
    counts separately from the metadata record count.
    """
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise ValidationError(
            f"IR dataset not found at {path}. Request access through the official DHS "
            "portal, then place the authorized extracted .dta file in data/raw/individual/."
        )
    if path.suffix.lower() != ".dta":
        raise ValidationError(
            "Expected an extracted .dta file. The official India NFHS-5 listing currently "
            "names IAIR7EDT.ZIP as its Stata download; do not rename the ZIP to .dta."
        )
    file_size = path.stat().st_size
    if file_size < minimum_size_bytes:
        raise ValidationError(
            f"File is suspiciously small ({file_size} bytes; minimum "
            f"{minimum_size_bytes}). It may be incomplete or an error page."
        )
    if sample_rows < 1 or chunk_size < 1:
        raise ValueError("sample_rows and chunk_size must be positive integers.")

    if parser == "pandas":
        result = _validate_with_pandas(path, expected_v000_value, chunk_size)
    elif parser == "pyreadstat":
        result = _validate_with_pyreadstat(path, expected_v000_value, sample_rows)
    else:
        raise ValueError("parser must be 'pandas' or 'pyreadstat'.")

    result.file_path = str(path)
    result.file_size_bytes = file_size
    result.sha256 = _sha256_file(path)
    return result


def _validate_with_pandas(
    path: Path, expected_v000_value: str | None, chunk_size: int
) -> IRValidationResult:
    try:
        import pandas as pd
    except ImportError as error:
        raise ValidationError(
            "Pandas is required for Stata validation. Install the project's reviewed "
            "requirements in the selected virtual environment first."
        ) from error

    with pd.read_stata(path, iterator=True, convert_categoricals=False) as metadata_reader:
        available = list(metadata_reader.variable_labels().keys())

    available_expected = [name for name in EXPECTED_VARIABLES if name in available]
    if "v000" not in available_expected:
        raise ValidationError("The .dta file has no v000 survey identifier variable.")
    missing_variables = [name for name in EXPECTED_VARIABLES if name not in available]
    reader = pd.read_stata(
        path,
        columns=available_expected,
        iterator=True,
        chunksize=chunk_size,
        convert_categoricals=False,
    )
    record_count = 0
    missing_counts = {name: 0 for name in available_expected}
    observed_ids: set[str] = set()
    with reader:
        for frame in reader:
            record_count += len(frame)
            for name, count in frame.isna().sum().to_dict().items():
                missing_counts[name] += int(count)
            observed_ids.update(str(value).strip() for value in frame["v000"].dropna().unique())

    identities = sorted(observed_ids)
    return IRValidationResult(
        file_path="",
        file_size_bytes=0,
        sha256="",
        record_count=record_count,
        available_variables=available,
        missing_expected_variables=missing_variables,
        observed_v000_values=identities[:20],
        expected_v000_value=expected_v000_value,
        survey_identity_match=(expected_v000_value in observed_ids) if expected_v000_value else None,
        missing_value_counts=missing_counts,
        missing_counts_scope="all records, selected expected variables",
    )


def _validate_with_pyreadstat(
    path: Path, expected_v000_value: str | None, sample_rows: int
) -> IRValidationResult:
    try:
        import pyreadstat
    except ImportError as error:
        raise ValidationError(
            "pyreadstat is required for this parser option. Install the project's "
            "reviewed requirements in the selected virtual environment first."
        ) from error

    _, metadata = pyreadstat.read_dta(path, metadataonly=True)
    available = list(metadata.column_names)
    if "v000" not in available:
        raise ValidationError("The .dta file has no v000 survey identifier variable.")
    missing_variables = [name for name in EXPECTED_VARIABLES if name not in available]
    selected = [name for name in EXPECTED_VARIABLES if name in available]
    sample, _ = pyreadstat.read_dta(path, usecols=selected, row_limit=sample_rows)
    observed_ids = sorted({str(value).strip() for value in sample["v000"].dropna().unique()})
    missing_counts = {
        name: int(count) for name, count in sample[selected].isna().sum().to_dict().items()
    }
    expected_rows = getattr(metadata, "number_rows", None)
    if expected_rows is None:
        raise ValidationError("pyreadstat did not expose the file's total row count.")
    return IRValidationResult(
        file_path="",
        file_size_bytes=0,
        sha256="",
        record_count=int(expected_rows),
        available_variables=available,
        missing_expected_variables=missing_variables,
        observed_v000_values=observed_ids[:20],
        expected_v000_value=expected_v000_value,
        survey_identity_match=(expected_v000_value in observed_ids) if expected_v000_value else None,
        missing_value_counts=missing_counts,
        missing_counts_scope=f"first {len(sample)} records only; counts are a sample",
    )


def save_validation_provenance(
    result: IRValidationResult, destination: str | Path | None = None
) -> Path:
    """Write a local-only validation record inside the project folder."""
    report_path = (
        Path(destination)
        if destination is not None
        else config.RAW_INDIVIDUAL_DIR
        / f"{Path(result.file_path).name}.provenance.json"
    )
    report_path = report_path.expanduser().resolve()
    if not report_path.is_relative_to(config.PROJECT_ROOT.resolve()):
        raise ValidationError("Validation provenance must be written inside the project folder.")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = asdict(result)
    report["source_listing_url"] = DHS_SURVEY_PAGE
    report["validated_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["record_count_is_validated"] = result.record_count > 0
    report["identity_check_requires_expected_value"] = result.survey_identity_match is None
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=config.RAW_INDIVIDUAL_DIR)
    parser.add_argument("--expected-v000", help="Exact identifier confirmed from official documentation.")
    parser.add_argument("--parser", choices=("pandas", "pyreadstat"), default="pandas")
    arguments = parser.parse_args()
    if arguments.file.is_dir():
        candidates = sorted(arguments.file.glob("*.dta"))
        if len(candidates) != 1:
            print(
                "STOP: expected one extracted .dta file in "
                f"{arguments.file}; found {len(candidates)}. DHS registration and "
                "project approval are required before obtaining the IR microdata."
            )
            print(f"Official survey listing: {DHS_SURVEY_PAGE}")
            return 2
        arguments.file = candidates[0]
    try:
        result = validate_ir_file(
            arguments.file,
            expected_v000_value=arguments.expected_v000,
            parser=arguments.parser,
        )
        report_path = save_validation_provenance(result)
        print(json.dumps(asdict(result), indent=2))
        print(f"Local provenance written to {report_path}")
        if result.missing_expected_variables:
            print("WARNING: expected variables are missing; review the recode manual.")
        if result.survey_identity_match is not True:
            print("WARNING: India survey identity is not confirmed against the supplied expected value.")
        return 0
    except ValidationError as error:
        print(f"STOP: {error}")
        print(f"Official access instructions: {DHS_SURVEY_PAGE}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())