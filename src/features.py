"""Conservative feature preparation and provisional risk-label design.

No default predictive features or complete high-risk label are approved. The
functions require verified-cleaned provenance and explicit population context.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from src import config


class FeatureError(RuntimeError):
    """Feature/label input is unverified, incomplete, or unsupported."""


@dataclass(frozen=True)
class FeatureSpec:
    """A reviewed non-sensitive predictor transformation specification."""

    source_column: str
    kind: Literal["numeric", "categorical"]
    mapping_reference: str
    provenance_status: Literal["verified", "synthetic_test_fixture"]
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class VerifiedCleanedData:
    frame: pd.DataFrame
    source_path: Path
    source_sha256: str
    expected_v000_value: str
    data_origin: str
    raw_source_filename: str | None = None
    raw_source_sha256: str | None = None


SENSITIVE_AUDIT_COLUMNS = frozenset({"v012", "v025", "v190", "v213"})
OUTCOME_OR_POST_OUTCOME_COLUMNS = frozenset(
    {"v453", "v438", "v208", "m13", "m14", "m19", "high_risk"}
)

# These source concepts have meanings in the DHS-7 manual, but their suitability
# and coding for the project prediction population remain unreviewed. Do not use
# them as model inputs by default.
DEFAULT_PREDICTOR_SPECS: tuple[FeatureSpec, ...] = ()

SUPPORTED_PROVISIONAL_CRITERIA = {
    "hemoglobin_below_11_g_dl": {
        "source_column": "v453",
        "manual_definition": "Hemoglobin g/dL with one implied decimal place (DHS-7 manual p.80).",
        "threshold": 11.0,
        "stored_scale_divisor": 10.0,
        "threshold_source": "Criterion threshold explicitly supplied in Prompt 7; original build document unavailable.",
        "eligibility_requirement": "Caller must provide a verified target-population mask and confirm measurement timing/eligibility.",
    },
    "maternal_height_below_145_cm": {
        "source_column": "v438",
        "manual_definition": "Respondent height in centimeters with one implied decimal; divide stored value by 10 (DHS-7 manual p.79).",
        "threshold": 145.0,
        "stored_scale_divisor": 10.0,
        "threshold_source": "Criterion threshold explicitly supplied in Prompt 7; original build document unavailable.",
        "eligibility_requirement": "Caller must provide a verified target-population mask and confirm measurement eligibility.",
    },
}

UNRESOLVED_RISK_CRITERIA = {
    "maternal_age_at_birth": "v012 is age at interview, not a verified age-at-birth variable for the relevant pregnancy.",
    "birth_interval_under_24_months": "No confirmed IR variable, birth-pair reference, or NFHS-5 coding is documented in the repository.",
    "previous_cesarean_delivery": "No confirmed variable mapping or eligible pregnancy reference has been verified.",
    "multiple_birth": "No confirmed IR mapping for the relevant pregnancy/plurality is documented in the repository.",
    "low_birth_weight": "m19 is birth weight but country-specific units/reference period and relation to the target pregnancy remain unverified; it is post-delivery and leakage-prone.",
    "no_or_late_antenatal_care": "m13/m14 describe a manual-defined prior birth-history population; NFHS-5 codes, current-pregnancy applicability, and the meaning of 'late' are unresolved.",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for block in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_missing(value: Any) -> bool:
    if type(value).__name__ == "StataMissingValue":
        return True
    return bool(pd.isna(value))


def _normalize_category(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number) and number.is_integer():
            return str(int(number))
        return format(number, ".15g")
    return str(value).strip()


def load_verified_cleaned_data(
    file_path: str | Path,
    *,
    quality_report_path: str | Path | None = None,
    columns: tuple[str, ...] | list[str],
    project_root: str | Path = config.PROJECT_ROOT,
    allow_test_fixtures: bool = False,
) -> VerifiedCleanedData:
    """Load only selected columns from a checksum-verified cleaner output."""
    root = Path(project_root).expanduser().resolve()
    processed_root = root / "data" / "processed"
    path = Path(file_path).expanduser().resolve()
    if not path.is_relative_to(processed_root.resolve()):
        raise FeatureError(f"Input must be a cleaned file under {processed_root}.")
    if not path.is_file() or path.suffix.lower() != ".dta":
        raise FeatureError("Expected an existing processed Stata .dta file.")
    if not columns or len(set(columns)) != len(columns):
        raise FeatureError("Request a non-empty, unique list of columns to load.")

    report_path = (
        Path(quality_report_path).expanduser().resolve()
        if quality_report_path
        else path.with_suffix(path.suffix + ".quality.json")
    )
    if not report_path.is_file():
        raise FeatureError(f"Cleaner provenance report not found: {report_path}")
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FeatureError(f"Could not parse cleaner provenance: {error}") from error
    if report.get("status") != "completed_without_mutating_data":
        raise FeatureError("Input is not marked as a verified conservative cleaning output.")
    if Path(str(report.get("output_file", ""))).as_posix() != path.relative_to(root).as_posix():
        raise FeatureError("Cleaner provenance refers to a different processed file.")
    if report.get("output_size_bytes") != path.stat().st_size:
        raise FeatureError("Processed file size does not match cleaner provenance.")
    source_hash = _sha256(path)
    if report.get("output_sha256", "").lower() != source_hash:
        raise FeatureError("Processed file checksum does not match cleaner provenance.")
    if report.get("survey_identity_match") is not True or not report.get("expected_v000_value"):
        raise FeatureError("Survey identity is not verified in cleaner provenance.")
    data_origin = "synthetic_test_fixture" if report.get("test_fixture") is True else "verified_cleaned_individual"
    if data_origin == "synthetic_test_fixture" and not allow_test_fixtures:
        raise FeatureError("Synthetic data requires explicit test-fixture opt-in.")

    try:
        import pyreadstat

        _, metadata = pyreadstat.read_dta(path, metadataonly=True)
        available = set(metadata.column_names)
        read_columns = list(dict.fromkeys(("v000", *columns)))
        missing = sorted(set(read_columns) - available)
        if missing:
            raise FeatureError("Requested feature columns are absent: " + ", ".join(missing))
        loaded_frame = pd.read_stata(
            path,
            columns=read_columns,
            convert_categoricals=False,
            convert_missing=False,
        )
    except FeatureError:
        raise
    except Exception as error:
        raise FeatureError(f"Could not read selected verified columns: {error}") from error

    observed_v000 = {str(value).strip() for value in loaded_frame["v000"].dropna().unique()}
    expected = str(report["expected_v000_value"]).strip()
    if expected not in observed_v000:
        raise FeatureError("Loaded v000 values do not contain the verified expected survey identifier.")
    if len(loaded_frame) != report.get("output_record_count"):
        raise FeatureError("Loaded record count does not match cleaner provenance.")
    frame = loaded_frame.loc[:, list(columns)]
    return VerifiedCleanedData(
        frame=frame,
        source_path=path,
        source_sha256=source_hash,
        expected_v000_value=expected,
        data_origin=data_origin,
        raw_source_filename=report.get("source_file"),
        raw_source_sha256=report.get("source_sha256"),
    )


def build_predictive_features(
    data: VerifiedCleanedData,
    feature_specs: tuple[FeatureSpec, ...] | list[FeatureSpec] = DEFAULT_PREDICTOR_SPECS,
    *,
    allow_test_fixtures: bool = False,
) -> pd.DataFrame:
    """Build a deterministic feature matrix from explicitly reviewed specifications.

    Missing numeric values remain missing. Categorical codes are one-hot encoded
    against explicit levels; missing or unknown codes stay NA instead of becoming
    an all-zero/low-risk value. No predictor is approved by default because the
    original build document and NFHS-5 file dictionary are unavailable.
    """
    if data.data_origin == "synthetic_test_fixture" and not allow_test_fixtures:
        raise FeatureError("Synthetic feature generation requires explicit test-fixture opt-in.")
    if not feature_specs:
        raise FeatureError(
            "No non-sensitive predictive variables are approved. Review the original build document, "
            "NFHS-5 dictionary, prediction time, and fairness policy before configuring features."
        )

    output: dict[str, pd.Series] = {}
    used: set[str] = set()
    for spec in feature_specs:
        source = spec.source_column
        if source in used:
            raise FeatureError(f"Feature source is duplicated: {source}")
        used.add(source)
        if source in SENSITIVE_AUDIT_COLUMNS:
            raise FeatureError(f"{source} is reserved for fairness auditing and cannot enter predictors by default.")
        if source in OUTCOME_OR_POST_OUTCOME_COLUMNS:
            raise FeatureError(f"{source} is an outcome component or post-outcome field and is excluded to prevent leakage.")
        if not spec.mapping_reference.strip():
            raise FeatureError(f"Feature {source} requires a mapping reference.")
        if spec.provenance_status == "synthetic_test_fixture":
            if not allow_test_fixtures or data.data_origin != "synthetic_test_fixture":
                raise FeatureError("Synthetic feature specifications require a labelled test fixture and explicit opt-in.")
        elif spec.provenance_status != "verified":
            raise FeatureError(f"Feature {source} has unverified provenance.")
        if source not in data.frame.columns:
            raise FeatureError(f"Feature source column is missing: {source}")
        values = data.frame[source]
        if spec.kind == "numeric":
            converted = pd.to_numeric(values, errors="coerce")
            invalid = values.map(lambda value: not _is_missing(value)) & converted.isna()
            if invalid.any():
                raise FeatureError(f"Feature {source} has non-numeric values; no coercion was applied.")
            output[source] = converted
        elif spec.kind == "categorical":
            if not spec.categories or len(set(spec.categories)) != len(spec.categories):
                raise FeatureError(f"Categorical feature {source} requires unique, explicit categories.")
            normalized = values.map(lambda value: pd.NA if _is_missing(value) else _normalize_category(value))
            known = normalized.isin(spec.categories) | normalized.isna()
            for category in spec.categories:
                encoded = normalized.eq(category).astype("Float64")
                encoded.loc[~known] = pd.NA
                encoded.loc[normalized.isna()] = pd.NA
                output[f"{source}__{category}"] = encoded
        else:
            raise FeatureError(f"Unsupported feature kind for {source}: {spec.kind}")

    result = pd.DataFrame(output, index=data.frame.index)
    result.attrs["source_filename"] = data.source_path.name
    result.attrs["source_sha256"] = data.source_sha256
    result.attrs["data_origin"] = data.data_origin
    result.attrs["feature_sources"] = sorted(used)
    result.attrs["imputation_applied"] = False
    return result


def _numeric_series(series: pd.Series, divisor: float) -> tuple[pd.Series, pd.Series]:
    missing = series.map(_is_missing)
    numeric = pd.to_numeric(series.mask(missing), errors="coerce")
    invalid = ~missing & numeric.isna()
    numeric = numeric.astype("Float64") / divisor
    numeric.loc[invalid] = pd.NA
    return numeric, invalid


def construct_provisional_high_risk(
    data: VerifiedCleanedData,
    *,
    eligible_population: pd.Series,
    criterion_validity: dict[str, pd.Series],
    allow_test_fixtures: bool = False,
) -> pd.DataFrame:
    """Create an audit-only, incomplete research label from supported components.

    `eligible_population` must be a separately verified Boolean mask for the
    intended prediction-time cohort; this function does not interpret v213.
    `criterion_validity` must contain a verified, aligned Boolean/nullable mask
    for each supported criterion. A
    positive supported criterion yields provisional True. A negative value is
    never inferred: unresolved criteria mean otherwise-negative rows remain NA.
    The result is a research construct, not a diagnosis or validated standard.
    """
    if data.data_origin == "synthetic_test_fixture" and not allow_test_fixtures:
        raise FeatureError("Synthetic label construction requires explicit test-fixture opt-in.")
    if not isinstance(eligible_population, pd.Series) or len(eligible_population) != len(data.frame):
        raise FeatureError("Provide a Boolean eligibility Series aligned row-for-row with the verified data.")
    population = eligible_population.astype("boolean")
    if not population.index.equals(data.frame.index):
        raise FeatureError("Eligibility Series index must match the verified cleaned data index.")
    expected_columns = {item["source_column"] for item in SUPPORTED_PROVISIONAL_CRITERIA.values()}
    missing = sorted(expected_columns - set(data.frame.columns))
    if missing:
        raise FeatureError("Supported provisional criteria require columns: " + ", ".join(missing))
    missing_validity = sorted(set(SUPPORTED_PROVISIONAL_CRITERIA) - set(criterion_validity))
    if missing_validity:
        raise FeatureError(
            "Provide verified validity masks for supported criteria: " + ", ".join(missing_validity)
        )
    validity_masks: dict[str, pd.Series] = {}
    for criterion, validity in criterion_validity.items():
        if not isinstance(validity, pd.Series) or len(validity) != len(data.frame):
            raise FeatureError(f"Validity mask for {criterion} must be a row-aligned Series.")
        if not validity.index.equals(data.frame.index):
            raise FeatureError(f"Validity mask for {criterion} index must match the cleaned data index.")
        validity_masks[criterion] = validity.astype("boolean")

    result = pd.DataFrame(index=data.frame.index)
    audit_records: list[str] = []
    positive_any = pd.Series(False, index=data.frame.index, dtype="boolean")
    for criterion, definition in SUPPORTED_PROVISIONAL_CRITERIA.items():
        variable = definition["source_column"]
        values, invalid = _numeric_series(data.frame[variable], definition["stored_scale_divisor"])
        eligible = population.eq(True)
        ineligible = population.eq(False)
        measurement_validity = validity_masks[criterion]
        observed = eligible & measurement_validity.eq(True) & values.notna() & ~invalid
        positive = observed & values.lt(definition["threshold"])
        state = pd.Series("UNKNOWN", index=data.frame.index, dtype="string")
        state.loc[ineligible] = "NOT_IN_TARGET_POPULATION"
        state.loc[population.isna()] = "ELIGIBILITY_UNKNOWN"
        state.loc[eligible & measurement_validity.isna()] = "MEASUREMENT_VALIDITY_UNKNOWN"
        state.loc[eligible & measurement_validity.eq(False).fillna(False)] = "INVALID_VALUE"
        state.loc[eligible & measurement_validity.eq(True) & values.isna() & ~invalid] = "MISSING_MEASUREMENT"
        state.loc[eligible & measurement_validity.eq(True) & invalid] = "INVALID_VALUE"
        state.loc[observed & ~positive] = "OBSERVED_NOT_TRIGGERED"
        state.loc[positive] = "TRIGGERED"
        result[f"{criterion}_audit"] = state
        result[f"{criterion}_contributed"] = positive.astype("boolean")
        positive_any = positive_any | positive.fillna(False)

    high_risk = pd.Series(pd.NA, index=data.frame.index, dtype="boolean")
    high_risk.loc[positive_any] = True
    result["high_risk"] = high_risk
    for row_index in result.index:
        row_audit: dict[str, Any] = {
            criterion: str(result.at[row_index, f"{criterion}_audit"])
            for criterion in SUPPORTED_PROVISIONAL_CRITERIA
        }
        row_audit.update(
            {
                criterion: {"status": "UNRESOLVED", "reason": reason}
                for criterion, reason in UNRESOLVED_RISK_CRITERIA.items()
            }
        )
        audit_records.append(
            json.dumps(row_audit, sort_keys=True)
        )
    result["criteria_audit"] = audit_records
    result.attrs["label_status"] = "provisional_incomplete_research_construct"
    result.attrs["unresolved_criteria"] = dict(UNRESOLVED_RISK_CRITERIA)
    result.attrs["unresolved_negative_policy"] = "No supported positive criterion means unknown, never low-risk/False."
    result.attrs["clinical_warning"] = "Research construct only; not a medical diagnosis or validated clinical standard."
    result.attrs["source_filename"] = data.source_path.name
    result.attrs["source_sha256"] = data.source_sha256
    result.attrs["data_origin"] = data.data_origin
    return result
