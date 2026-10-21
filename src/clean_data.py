"""Validate approved DHS IR microdata and write an unchanged processed copy.

No values are recoded, and no rows are removed. This conservative first cleaner
reports quality issues for review until NFHS-5-specific decisions are approved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

import pandas as pd

from src import config
from src.acquire_data import DHS_SURVEY_PAGE
from src.validate_data import ValidationError, validate_ir_file

REQUIRED_COLUMNS = (
    "v000",
    "v001",
    "v002",
    "v003",
    "v012",
    "v025",
    "v190",
    "v208",
    "v453",
)
CATEGORICAL_CANDIDATES = ("v025", "v190", "v213", "v455")


class CleaningError(RuntimeError):
    """Input, provenance, or output does not satisfy the safe cleaning contract."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for block in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_missing(value: Any, pandas_module: Any = pd) -> bool:
    return bool(pandas_module.isna(value)) or type(value).__name__ == "StataMissingValue"


def _normalize_code(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        return str(int(number)) if number.is_integer() else format(number, ".15g")
    return str(value).strip()


def _row_fingerprint(row: tuple[Any, ...]) -> bytes:
    normalized = [
        ("stata-missing", str(value))
        if type(value).__name__ == "StataMissingValue"
        else ("missing", "")
        if pd.isna(value)
        else (type(value).__name__, repr(value))
        for value in row
    ]
    encoded = json.dumps(normalized, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).digest()


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "not installed"


def _validate_inside(path: Path, parent: Path, description: str) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.is_relative_to(parent.resolve()):
        raise CleaningError(f"{description} must be inside {parent.resolve()}.")
    return resolved


def _write_json_temp(destination: Path, payload: dict[str, Any]) -> Path:
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=destination.parent,
        prefix=f".{destination.name}.",
        suffix=".tmp",
        delete=False,
    ) as temporary_file:
        temporary_path = Path(temporary_file.name)
        json.dump(payload, temporary_file, indent=2, sort_keys=True)
        temporary_file.write("\n")
        temporary_file.flush()
        os.fsync(temporary_file.fileno())
    return temporary_path


def clean_ir_dataset(
    input_path: str | Path,
    output_path: str | Path,
    *,
    provenance_path: str | Path | None = None,
    expected_v000_value: str | None = None,
    chunk_size: int = 25_000,
    project_root: Path = config.PROJECT_ROOT,
    minimum_size_bytes: int = 1_000_000,
) -> dict[str, Any]:
    """Create an unchanged processed copy and a quality report for verified IR data.

    Input must be stored under data/raw/individual/ and output must be an explicit
    .dta path under data/processed/. Every row and value is retained. A positive
    V208 count is reported as recent-birth context (months 0-59 per DHS-7); it is
    not used to filter the output.
    """
    root = Path(project_root).resolve()
    raw_root = root / "data" / "raw" / "individual"
    processed_root = root / "data" / "processed"
    source = _validate_inside(Path(input_path), raw_root, "Raw input")
    destination = _validate_inside(Path(output_path), processed_root, "Processed output")

    if not source.is_file():
        raise CleaningError(f"Input dataset does not exist: {source}. No output was created.")
    if source.suffix.lower() != ".dta":
        raise CleaningError("Input must be an extracted Stata .dta file, not a ZIP archive.")
    if destination.suffix.lower() != ".dta":
        raise CleaningError("Processed output must use the .dta extension.")
    if source == destination:
        raise CleaningError("Processed output cannot be the raw input file.")
    if chunk_size < 1:
        raise ValueError("chunk_size must be a positive integer.")
    if destination.exists():
        raise CleaningError(f"Refusing to overwrite existing processed output: {destination}")

    sidecar = (
        Path(provenance_path).expanduser().resolve()
        if provenance_path is not None
        else source.with_suffix(source.suffix + ".provenance.json")
    )
    if not sidecar.is_file():
        raise CleaningError(
            f"Validation provenance not found: {sidecar}. Run src.validate_data first with "
            "the India v000 identifier verified from official documentation."
        )
    try:
        provenance = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CleaningError(f"Could not read validation provenance: {error}") from error

    source_hash = _sha256(source)
    source_size = source.stat().st_size
    if Path(str(provenance.get("file_path", ""))).expanduser().resolve() != source:
        raise CleaningError("Validation provenance belongs to a different input path.")
    if provenance.get("file_size_bytes") != source_size or provenance.get("sha256", "").lower() != source_hash:
        raise CleaningError("Input size or checksum does not match its validation provenance.")
    if provenance.get("survey_identity_match") is not True:
        raise CleaningError("Survey identity is not verified in the validation provenance.")
    verified_v000 = provenance.get("expected_v000_value")
    if not verified_v000:
        raise CleaningError("Validation provenance has no verified expected v000 value.")
    if expected_v000_value is not None and expected_v000_value != verified_v000:
        raise CleaningError("Requested v000 value differs from validation provenance.")

    try:
        validation = validate_ir_file(
            source,
            expected_v000_value=str(verified_v000),
            parser="pandas",
            chunk_size=chunk_size,
            minimum_size_bytes=minimum_size_bytes,
        )
    except ValidationError as error:
        raise CleaningError(f"Input validation failed: {error}") from error
    if validation.survey_identity_match is not True:
        raise CleaningError("The actual v000 values do not match the verified expected identifier.")

    try:
        import pyreadstat

        _, stata_metadata = pyreadstat.read_dta(source, metadataonly=True)
    except Exception as error:
        raise CleaningError(f"Could not read Stata schema metadata: {error}") from error

    available_columns = list(stata_metadata.column_names)
    missing_required = [name for name in REQUIRED_COLUMNS if name not in available_columns]
    if missing_required:
        raise CleaningError(
            "Required mapped columns are missing: " + ", ".join(missing_required) + ". No output was created."
        )

    source_types = {
        name: str(stata_metadata.readstat_variable_types.get(name, "unknown"))
        for name in available_columns
    }
    labels = stata_metadata.column_names_to_labels or {}
    variable_to_label = stata_metadata.variable_to_label or {}
    value_label_sets = stata_metadata.value_labels or {}
    category_code_counts: dict[str, Counter[str]] = {
        name: Counter() for name in CATEGORICAL_CANDIDATES if name in available_columns
    }
    missing_counts: Counter[str] = Counter({name: 0 for name in available_columns})
    special_missing_counts: Counter[str] = Counter({name: 0 for name in available_columns})
    respondent_keys: set[tuple[str, str, str]] = set()
    full_row_hashes: set[bytes] = set()
    duplicate_key_rows = 0
    duplicate_full_rows = 0
    missing_key_rows = 0
    record_count = 0
    recent_birth_records = 0
    v012_out_of_range = 0
    v208_invalid_values = 0
    observed_v000: set[str] = set()

    try:
        reader = pd.read_stata(
            source,
            iterator=True,
            chunksize=chunk_size,
            convert_categoricals=False,
            convert_missing=True,
        )
        with reader:
            for chunk in reader:
                record_count += len(chunk)
                for column in available_columns:
                    values = chunk[column]
                    missing_mask = values.map(_is_missing)
                    missing_counts[column] += int(missing_mask.sum())
                    special_missing_counts[column] += int(
                        values.map(lambda value: type(value).__name__ == "StataMissingValue").sum()
                    )

                observed_v000.update(
                    str(value).strip()
                    for value in chunk["v000"].loc[~chunk["v000"].map(_is_missing)].unique()
                )
                if "v001" in chunk and "v002" in chunk and "v003" in chunk:
                    key_columns = chunk[["v001", "v002", "v003"]]
                    missing_keys = key_columns.apply(lambda column: column.map(_is_missing)).any(axis=1)
                    missing_key_rows += int(missing_keys.sum())
                    for row in key_columns.loc[~missing_keys].itertuples(index=False, name=None):
                        key = tuple(_normalize_code(value) for value in row)
                        if key in respondent_keys:
                            duplicate_key_rows += 1
                        else:
                            respondent_keys.add(key)

                for row in chunk.itertuples(index=False, name=None):
                    row_hash = _row_fingerprint(row)
                    if row_hash in full_row_hashes:
                        duplicate_full_rows += 1
                    else:
                        full_row_hashes.add(row_hash)

                age = chunk["v012"]
                valid_age = ~age.map(_is_missing)
                numeric_age = pd.to_numeric(age.loc[valid_age], errors="coerce")
                v012_out_of_range += int((~numeric_age.between(15, 49) | numeric_age.isna()).sum())

                births = chunk["v208"]
                valid_births = ~births.map(_is_missing)
                numeric_births = pd.to_numeric(births.loc[valid_births], errors="coerce")
                recent_birth_records += int((numeric_births > 0).sum())
                v208_invalid_values += int(
                    (numeric_births.isna() | (numeric_births < 0) | (numeric_births % 1 != 0)).sum()
                )

                for variable, counts in category_code_counts.items():
                    counts.update(
                        _normalize_code(value)
                        for value in chunk[variable].loc[~chunk[variable].map(_is_missing)]
                    )
    except Exception as error:
        raise CleaningError(f"Could not scan the IR data in chunks: {error}") from error

    if str(verified_v000).strip() not in observed_v000:
        raise CleaningError(
            f"Scanned v000 values {sorted(observed_v000)} do not include the verified "
            f"identifier {verified_v000!r}. No output was created."
        )

    categorical_review: dict[str, dict[str, Any]] = {}
    for variable, observed in category_code_counts.items():
        label_name = variable_to_label.get(variable)
        documented_labels = value_label_sets.get(label_name, {}) if label_name else {}
        if documented_labels:
            documented_codes = {_normalize_code(code) for code in documented_labels}
            undocumented = {code: count for code, count in observed.items() if code not in documented_codes}
            categorical_review[variable] = {
                "status": "checked against embedded Stata value labels",
                "observed_code_counts": dict(observed),
                "undocumented_code_counts": undocumented,
                "value_labels": { _normalize_code(code): str(label) for code, label in documented_labels.items() },
            }
        else:
            categorical_review[variable] = {
                "status": "no embedded value labels; codes require manual review",
                "observed_code_counts": dict(observed),
                "undocumented_code_counts": dict(observed),
                "value_labels": {},
            }

    quality_issues: list[str] = []
    if duplicate_key_rows:
        quality_issues.append(f"{duplicate_key_rows} repeated DHS respondent keys (v001, v002, v003) found; all retained.")
    if duplicate_full_rows:
        quality_issues.append(f"{duplicate_full_rows} repeated full-row hashes found; all retained.")
    if missing_key_rows:
        quality_issues.append(f"{missing_key_rows} rows have at least one missing respondent-key component; retained.")
    if v012_out_of_range:
        quality_issues.append(f"{v012_out_of_range} non-missing v012 values are outside the documented 15-49 respondent age range; retained for review.")
    if v208_invalid_values:
        quality_issues.append(f"{v208_invalid_values} v208 values are not non-negative integers; retained for review.")
    for variable, details in categorical_review.items():
        if details["undocumented_code_counts"]:
            quality_issues.append(
                f"{variable} contains codes not verified by embedded value labels or missing labels; review the NFHS-5 dictionary."
            )

    if destination.exists():
        raise CleaningError(f"Refusing to overwrite existing processed output: {destination}")
    quality_path = destination.with_suffix(destination.suffix + ".quality.json")
    if quality_path.exists():
        raise CleaningError(f"Refusing to overwrite existing quality report: {quality_path}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    decisions = [
        "No values recoded or replaced; Stata and extended missing values are preserved.",
        "No records filtered or removed; repeated respondent keys and full-row duplicates are reported only.",
        "v012 values outside 15-49 are reported, not removed or clipped.",
        "Categorical codes are checked against embedded Stata value labels when available; otherwise marked for manual review.",
        "v208 > 0 is counted as a recent-birth candidate using DHS-7 months 0-59 definition; it is not used to filter output.",
        "Output .dta is copied byte-for-byte from the verified source; all survey columns are preserved.",
    ]
    report: dict[str, Any] = {
        "status": "completed_without_mutating_data",
        "source_file": source.name,
        "source_path_relative_to_project": str(source.relative_to(root)),
        "source_size_bytes": source_size,
        "source_sha256": source_hash,
        "source_url": provenance.get("source_listing_url", DHS_SURVEY_PAGE),
        "expected_v000_value": verified_v000,
        "observed_v000_values": sorted(observed_v000),
        "survey_identity_match": True,
        "input_record_count": record_count,
        "output_record_count": record_count,
        "recent_birth_candidate_records_v208_gt_zero": recent_birth_records,
        "recent_birth_definition": "DHS-7 V208: births in months 0-59 before interview; month 0 is interview month.",
        "recent_birth_filter_applied": False,
        "duplicate_respondent_key_rows": duplicate_key_rows,
        "duplicate_full_row_hashes": duplicate_full_rows,
        "rows_with_missing_respondent_key": missing_key_rows,
        "missing_value_counts": dict(missing_counts),
        "stata_special_missing_counts": dict(special_missing_counts),
        "categorical_code_review": categorical_review,
        "range_checks": {
            "v012_documented_15_to_49_out_of_range_count": v012_out_of_range,
            "v208_nonnegative_integer_violation_count": v208_invalid_values,
        },
        "column_schema": [
            {
                "name": name,
                "stata_storage_type": source_types[name],
                "label": str(labels.get(name, "")),
            }
            for name in available_columns
        ],
        "quality_issues": quality_issues,
        "cleaning_decisions": decisions,
        "processing_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "output_file": str(destination.relative_to(root)),
        "software_versions": {
            "python": sys.version.split()[0],
            "pandas": pd.__version__,
            "pyreadstat": _version("pyreadstat"),
        },
    }

    temporary_output: Path | None = None
    temporary_report: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=destination.parent, prefix=f".{destination.name}.", suffix=".tmp", delete=False
        ) as temporary_file:
            temporary_output = Path(temporary_file.name)
        shutil.copyfile(source, temporary_output)
        if _sha256(temporary_output) != source_hash:
            raise CleaningError("Temporary output checksum differs from verified source; refusing to install it.")
        report["output_sha256"] = _sha256(temporary_output)
        report["output_size_bytes"] = temporary_output.stat().st_size
        temporary_report = _write_json_temp(quality_path, report)
        os.replace(temporary_output, destination)
        temporary_output = None
        try:
            os.replace(temporary_report, quality_path)
            temporary_report = None
        except OSError:
            destination.unlink(missing_ok=True)
            raise
    finally:
        if temporary_output is not None:
            temporary_output.unlink(missing_ok=True)
        if temporary_report is not None:
            temporary_report.unlink(missing_ok=True)

    print(f"Processed copy created: {destination}")
    print(f"All {record_count:,} input records retained; no values were recoded.")
    print(f"Quality report: {quality_path}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Verified extracted IR .dta under data/raw/individual/")
    parser.add_argument("output", type=Path, help="New .dta output under data/processed/; it will not be overwritten")
    parser.add_argument("--provenance", type=Path, help="Validation sidecar; defaults to INPUT.dta.provenance.json")
    parser.add_argument("--expected-v000", help="Expected identifier previously verified with src.validate_data")
    parser.add_argument("--chunk-size", type=int, default=25_000)
    arguments = parser.parse_args()
    try:
        clean_ir_dataset(
            arguments.input,
            arguments.output,
            provenance_path=arguments.provenance,
            expected_v000_value=arguments.expected_v000,
            chunk_size=arguments.chunk_size,
        )
        return 0
    except CleaningError as error:
        print(f"STOP: {error}")
        print("No processed output was installed unless the complete copy and quality report were verified.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
