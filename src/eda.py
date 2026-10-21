"""Run reproducible, non-model exploratory checks on verified DHS IR data.

This module does not construct a risk label, modify observations, or train a model.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

from src import config
from src.acquire_data import DHS_SURVEY_PAGE

IDENTIFIER_COLUMNS = ("v000", "v001", "v002", "v003")
PROPOSED_VARIABLES = ("v012", "v190", "v453", "v025", "v213", "v208", "m14", "m19", "v438", "v445")
CATEGORICAL_CODES = {"v025": {1, 2}, "v190": {1, 2, 3, 4, 5}}


class EDAError(RuntimeError):
    """Input data is absent, unreadable, or not verified as the requested survey."""


@dataclass
class EDAResult:
    input_file: str
    input_size_bytes: int
    input_sha256: str
    run_timestamp_utc: str
    survey_identity: str
    record_count: int
    duplicate_identifier_rows: int
    identifier_rows_missing_key: int
    missing_values: dict[str, int]
    special_missing_values: dict[str, int]
    available_columns: list[str]
    source_data_types: dict[str, str]
    column_types: dict[str, str]
    distributions: dict[str, dict[str, int]]
    quality_issues: list[str]
    population_note: str
    output_directory: str
    figures_directory: str
    software_versions: dict[str, str]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "not installed"


def _load_verified_provenance(data_path: Path, provenance_path: Path | None) -> dict[str, Any]:
    default_sidecar = (
        data_path.with_suffix(data_path.suffix + ".provenance.json")
        if data_path.parent == config.RAW_INDIVIDUAL_DIR.resolve()
        else config.RAW_INDIVIDUAL_DIR / f"{data_path.name}.provenance.json"
    )
    sidecar = provenance_path or default_sidecar
    if not sidecar.is_file():
        raise EDAError(
            f"Verification provenance not found: {sidecar}. Run src.validate_data on the "
            "authorized .dta and confirm its v000 value against official DHS documentation first."
        )
    try:
        provenance = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise EDAError(f"Could not read validation provenance {sidecar}: {error}") from error

    expected_path = Path(str(provenance.get("file_path", ""))).expanduser().resolve()
    if expected_path != data_path:
        raise EDAError("Validation provenance belongs to a different dataset path.")
    if provenance.get("survey_identity_match") is not True:
        raise EDAError(
            "Survey identity is not verified. Re-run src.validate_data with the exact "
            "expected v000 code confirmed by the official recode manual."
        )
    if not provenance.get("sha256") or provenance["sha256"].lower() != _sha256(data_path):
        raise EDAError("Dataset checksum does not match its validation provenance.")
    if provenance.get("file_size_bytes") != data_path.stat().st_size:
        raise EDAError("Dataset size does not match its validation provenance.")
    return provenance


def _missing_mask(series: Any, pandas_module: Any) -> Any:
    return series.map(
        lambda value: bool(pandas_module.isna(value))
        or type(value).__name__ == "StataMissingValue"
    )


def _write_bar_svg(path: Path, variable: str, counts: dict[str, int]) -> None:
    items = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:20]
    if not items:
        return
    width = 900
    row_height = 24
    height = 65 + row_height * len(items)
    max_count = max(count for _, count in items) or 1
    rows = []
    for index, (label, count) in enumerate(items):
        y = 42 + index * row_height
        safe_label = html.escape(label[:38])
        bar_width = max(1, int(580 * count / max_count))
        rows.append(
            f'<text x="8" y="{y + 14}" font-size="12">{safe_label}</text>'
            f'<rect x="320" y="{y}" width="{bar_width}" height="16" fill="#277da1" />'
            f'<text x="{330 + bar_width}" y="{y + 13}" font-size="12">{count:,}</text>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        '<rect width="100%" height="100%" fill="white" />'
        f'<text x="8" y="24" font-size="16" font-weight="bold">{html.escape(variable)} distribution</text>'
        + "".join(rows)
        + "</svg>\n"
    )
    path.write_text(svg, encoding="utf-8")


def analyze_ir_dataset(
    file_path: str | Path | None = None,
    *,
    provenance_path: str | Path | None = None,
    expected_v000_value: str | None = None,
    chunk_size: int = 25_000,
    reports_dir: Path = config.REPORTS_DIR,
    figures_dir: Path = config.REPORTS_DIR / "figures",
) -> EDAResult:
    """Generate non-destructive summary reports for checksum-verified IR data."""
    path = Path(file_path) if file_path is not None else config.RAW_INDIVIDUAL_DIR
    path = path.expanduser().resolve()
    if path.is_dir():
        candidates = sorted(path.glob("*.dta"))
        if len(candidates) != 1:
            raise EDAError(
                f"Expected exactly one IR .dta file in {path}; found {len(candidates)}. "
                "Obtain the file through the approved DHS access process first."
            )
        path = candidates[0]
    if not path.exists():
        raise EDAError(f"Input dataset does not exist: {path}. No EDA report was created.")
    if not path.is_file() or path.suffix.lower() != ".dta":
        raise EDAError("Input must be an existing extracted Stata .dta file; ZIP files are not accepted.")
    if chunk_size < 1:
        raise ValueError("chunk_size must be a positive integer.")

    try:
        import pandas as pd
    except ImportError as error:
        raise EDAError("Pandas is required. Use the project's compatible virtual environment.") from error

    provenance_file = Path(provenance_path).resolve() if provenance_path else None
    provenance = _load_verified_provenance(path, provenance_file)
    if expected_v000_value is not None and provenance.get("expected_v000_value") != expected_v000_value:
        raise EDAError("Requested v000 value differs from the verified provenance record.")

    try:
        import pyreadstat

        _, stata_metadata = pyreadstat.read_dta(path, metadataonly=True)
        available_columns = list(stata_metadata.column_names)
        variable_labels = stata_metadata.column_names_to_labels or {}
        source_data_types = {
            name: str(stata_metadata.readstat_variable_types.get(name, "unknown"))
            for name in available_columns
        }
    except Exception as error:
        raise EDAError(f"Cannot read Stata schema metadata from {path.name}: {error}") from error

    missing_identifiers = [name for name in IDENTIFIER_COLUMNS if name not in available_columns]
    if missing_identifiers:
        raise EDAError(
            "Required DHS respondent identity columns are missing: "
            + ", ".join(missing_identifiers)
            + ". No EDA report was created."
        )

    selected_columns = list(dict.fromkeys(
        [*IDENTIFIER_COLUMNS, *(name for name in PROPOSED_VARIABLES if name in available_columns)]
    ))
    missing_values = Counter({name: 0 for name in selected_columns})
    special_missing = Counter({name: 0 for name in selected_columns})
    type_sets: dict[str, set[str]] = {name: set() for name in selected_columns}
    distributions: dict[str, Counter[str]] = {name: Counter() for name in PROPOSED_VARIABLES if name in available_columns}
    seen_keys: set[tuple[str, ...]] = set()
    observed_survey_ids: set[str] = set()
    duplicate_identifier_rows = 0
    identifier_rows_missing_key = 0
    record_count = 0
    quality_issues: list[str] = []
    expected_columns_missing = [name for name in PROPOSED_VARIABLES if name not in available_columns]
    for name in expected_columns_missing:
        quality_issues.append(f"Proposed variable {name} is unavailable in this IR file.")

    try:
        reader = pd.read_stata(
            path,
            columns=selected_columns,
            iterator=True,
            chunksize=chunk_size,
            convert_categoricals=False,
            convert_missing=True,
        )
        with reader:
            for frame in reader:
                record_count += len(frame)
                for column in selected_columns:
                    type_sets[column].add(str(frame[column].dtype))
                    missing_mask = _missing_mask(frame[column], pd)
                    missing_values[column] += int(missing_mask.sum())
                    special_missing[column] += int(
                        frame[column].map(lambda value: type(value).__name__ == "StataMissingValue").sum()
                    )
                observed_survey_ids.update(
                    str(value).strip()
                    for value in frame["v000"].loc[~_missing_mask(frame["v000"], pd)].unique()
                )
                key_frame = frame[list(IDENTIFIER_COLUMNS)]
                key_missing = key_frame.apply(lambda column: _missing_mask(column, pd)).any(axis=1)
                identifier_rows_missing_key += int(key_missing.sum())
                for row in key_frame.loc[~key_missing].itertuples(index=False, name=None):
                    key = tuple(str(value) for value in row)
                    if key in seen_keys:
                        duplicate_identifier_rows += 1
                    else:
                        seen_keys.add(key)

                for variable in distributions:
                    column = frame[variable]
                    normal_values = column.loc[~_missing_mask(column, pd)]
                    for value, count in normal_values.value_counts(dropna=False).items():
                        distributions[variable][str(value)] += int(count)
    except Exception as error:
        raise EDAError(f"Could not scan selected Stata columns: {error}") from error

    survey_id = provenance.get("expected_v000_value")
    if not survey_id:
        raise EDAError("Validation provenance does not record an expected v000 survey identifier.")
    if expected_v000_value is not None and survey_id != expected_v000_value:
        raise EDAError("Survey identifier does not match the requested value.")
    if str(survey_id).strip() not in observed_survey_ids:
        raise EDAError(
            f"Scanned v000 values {sorted(observed_survey_ids)} do not contain the "
            f"verified expected identifier {survey_id!r}. No EDA report was created."
        )
    if "v012" in available_columns:
        out_of_range = sum(
            count for value, count in distributions["v012"].items()
            if _numeric_outside(value, 15, 49)
        )
        if out_of_range:
            quality_issues.append(f"v012 has {out_of_range} non-missing values outside the documented 15-49 respondent age range.")
    if "v213" in available_columns:
        quality_issues.append(
            "Population was not restricted: v213 is summarized as stored, but its NFHS-5 "
            "value labels and eligibility codes must be confirmed before defining an "
            "analysis cohort. All IR respondents remain in these summaries."
        )
    for variable, allowed_codes in CATEGORICAL_CODES.items():
        if variable not in distributions:
            continue
        unexpected = {
            value: count
            for value, count in distributions[variable].items()
            if not _is_allowed_code(value, allowed_codes)
        }
        if unexpected:
            quality_issues.append(f"{variable} contains values outside documented codes {sorted(allowed_codes)}: {unexpected}.")

    timestamp = datetime.now(timezone.utc).isoformat()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    report_root = Path(reports_dir).resolve()
    figure_root = Path(figures_dir).resolve()
    if not report_root.is_relative_to(config.PROJECT_ROOT.resolve()) or not figure_root.is_relative_to(config.PROJECT_ROOT.resolve()):
        raise EDAError("EDA outputs must remain inside the project reports directory.")
    output_directory = report_root / "eda" / f"run_{run_id}"
    run_figures_directory = figure_root / f"eda_run_{run_id}"
    output_directory.mkdir(parents=True, exist_ok=False)
    run_figures_directory.mkdir(parents=True, exist_ok=False)

    versions = {
        "python": sys.version.split()[0],
        "pandas": pd.__version__,
        "numpy": _version("numpy"),
        "pyreadstat": _version("pyreadstat"),
    }
    result = EDAResult(
        input_file=path.name,
        input_size_bytes=path.stat().st_size,
        input_sha256=_sha256(path),
        run_timestamp_utc=timestamp,
        survey_identity=survey_id,
        record_count=record_count,
        duplicate_identifier_rows=duplicate_identifier_rows,
        identifier_rows_missing_key=identifier_rows_missing_key,
        missing_values=dict(missing_values),
        special_missing_values=dict(special_missing),
        available_columns=available_columns,
        source_data_types=source_data_types,
        column_types={name: ", ".join(sorted(types)) for name, types in type_sets.items()},
        distributions={name: dict(counts) for name, counts in distributions.items()},
        quality_issues=quality_issues,
        population_note=(
            "The IR is a women’s individual interview file, not a cohort restricted to currently "
            "pregnant respondents. v213 is the current-pregnancy indicator; m14/m19 describe "
            "last-birth history for the recode-defined reference period. No records were filtered."
        ),
        output_directory=str(output_directory),
        figures_directory=str(run_figures_directory),
        software_versions=versions,
    )

    (output_directory / "eda_summary.json").write_text(
        json.dumps(asdict(result), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    pd.DataFrame(
        [{"variable": name, "stata_storage_type": source_data_types[name], "label": variable_labels.get(name, "")}
         for name in available_columns]
    ).to_csv(output_directory / "available_columns.csv", index=False)
    with (output_directory / "column_metadata.csv").open("w", encoding="utf-8", newline="") as output:
        writer = pd.DataFrame(
            [{"variable": name, "label": variable_labels.get(name, ""), "dtype": result.column_types[name]}
             for name in selected_columns]
        ).to_csv(output, index=False)
    pd.DataFrame(
        [{"variable": name, "missing_count": count, "stata_special_missing_count": special_missing[name]}
         for name, count in missing_values.items()]
    ).to_csv(output_directory / "missing_values.csv", index=False)
    pd.DataFrame(
        [{"variable": name, "value": value, "count": count}
         for name, counts in result.distributions.items() for value, count in counts.items()]
    ).to_csv(output_directory / "distributions.csv", index=False)
    pd.DataFrame([{"issue": issue} for issue in quality_issues], columns=["issue"]).to_csv(
        output_directory / "quality_issues.csv", index=False
    )
    for variable, counts in result.distributions.items():
        _write_bar_svg(run_figures_directory / f"{variable}_distribution.svg", variable, counts)

    print(f"EDA completed on verified input {path.name}: {record_count:,} records.")
    print(f"Summary: {output_directory / 'eda_summary.json'}")
    print(f"Figures: {run_figures_directory}")
    return result


def _numeric_outside(value: str, lower: float, upper: float) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return True
    return not math.isfinite(number) or number < lower or number > upper


def _is_allowed_code(value: str, allowed: set[int]) -> bool:
    try:
        return float(value).is_integer() and int(float(value)) in allowed
    except (TypeError, ValueError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="Verified extracted IR .dta; defaults to data/raw/individual/.")
    parser.add_argument("--provenance", type=Path, help="Validation provenance JSON; defaults to the adjacent .dta.provenance.json.")
    parser.add_argument("--expected-v000", help="Expected identifier code confirmed against DHS documentation.")
    parser.add_argument("--chunk-size", type=int, default=25_000)
    arguments = parser.parse_args()
    try:
        analyze_ir_dataset(
            arguments.file,
            provenance_path=arguments.provenance,
            expected_v000_value=arguments.expected_v000,
            chunk_size=arguments.chunk_size,
        )
        return 0
    except EDAError as error:
        print(f"STOP: {error}")
        print("No EDA report was created unless the verified-data scan completed.")
        print(f"Official survey listing: {DHS_SURVEY_PAGE}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
