"""SHAP interface for a future verified real-data model; no implicit explanations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


class ExplanationBlocked(RuntimeError):
    """Explanation prerequisites are absent or belong to non-real test artifacts."""


def load_verified_model_bundle(
    model_path: str | Path,
    evaluation_path: str | Path,
) -> tuple[Any, dict[str, Any]]:
    """Load a model only from a completed verified-individual evaluation bundle."""
    artifact = Path(model_path).expanduser().resolve()
    metadata_path = Path(evaluation_path).expanduser().resolve()
    if not artifact.is_file() or not metadata_path.is_file():
        raise ExplanationBlocked("Model artifact or evaluation metadata is missing; no explanation was created.")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ExplanationBlocked(f"Could not read model evaluation metadata: {error}") from error
    if metadata.get("status") != "completed_verified_training":
        raise ExplanationBlocked("Explanation requires a completed, verified real-data model bundle.")
    if metadata.get("data_origin") != "verified_cleaned_individual":
        raise ExplanationBlocked("Synthetic or aggregate-only models cannot be used for SakhiSetu explanations.")
    if metadata.get("artifact_sha256") != _sha256(artifact):
        raise ExplanationBlocked("Model artifact checksum does not match evaluation metadata.")
    try:
        import joblib

        model = joblib.load(artifact)
    except Exception as error:
        raise ExplanationBlocked(f"Could not load the approved model artifact: {error}") from error
    return model, metadata


def create_shap_explainer(model: Any, background_features: pd.DataFrame) -> Any:
    """Create a SHAP explainer from approved background features; does not compute values."""
    if not isinstance(background_features, pd.DataFrame) or background_features.empty:
        raise ExplanationBlocked("A non-empty, reviewed background feature frame is required.")
    try:
        import shap
    except ImportError as error:
        raise ExplanationBlocked("SHAP is not installed in the selected environment.") from error
    try:
        return shap.Explainer(model.predict_proba, background_features)
    except Exception as error:
        raise ExplanationBlocked(f"Could not initialize the SHAP explainer for this model pipeline: {error}") from error


def explain_global(explainer: Any, evaluation_features: pd.DataFrame) -> Any:
    """Compute global SHAP values only when a caller supplies reviewed evaluation data."""
    if not isinstance(evaluation_features, pd.DataFrame) or evaluation_features.empty:
        raise ExplanationBlocked("Non-empty reviewed evaluation features are required for global SHAP values.")
    try:
        return explainer(evaluation_features)
    except Exception as error:
        raise ExplanationBlocked(f"SHAP global explanation failed: {error}") from error


def explain_case(explainer: Any, case_features: pd.DataFrame) -> Any:
    """Explain one or more explicitly selected cases; callers must enforce privacy review."""
    if not isinstance(case_features, pd.DataFrame) or len(case_features) != 1:
        raise ExplanationBlocked("Provide exactly one de-identified case row for an individual explanation.")
    try:
        return explainer(case_features)
    except Exception as error:
        raise ExplanationBlocked(f"SHAP case explanation failed: {error}") from error


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for block in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
