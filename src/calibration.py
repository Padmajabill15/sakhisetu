"""Probability calibration assessment for SakhiSetu.

Calibration measures how closely a model's predicted probabilities match
observed event frequencies. This module provides reliability-diagram data,
Brier scores, and optional Platt/isotonic recalibration, all with explicit
data-split discipline to prevent leakage.

WHY A PREDICTED SCORE IS NOT A CLINICAL PROBABILITY
----------------------------------------------------
A logistic regression or XGBoost output in [0, 1] is a *discriminative score*,
not a validated clinical probability of maternal complications. Several factors
prevent direct clinical interpretation:

1. **Label validity**: The provisional composite target is an incomplete
   research construct that has not been clinically reviewed or validated against
   confirmed maternal outcomes. A model fitted on an unvalidated label cannot
   produce clinically calibrated probabilities for that label.

2. **Population shift**: Model probabilities are calibrated relative to the
   class prevalence in the training set. If the triage population differs in
   risk composition from the survey sample (e.g., higher-risk clinic attendees
   vs. survey respondents), probabilities will be miscalibrated even if the
   Brier score appeared good on the held-out test.

3. **Feature availability**: Features selected for the survey setting may not
   map exactly to what a frontline worker can record at triage time. Missing or
   imputed features shift predicted probabilities in ways that are not accounted
   for in a survey-derived calibration.

4. **Distributional shift over time**: NFHS-5 data are from 2019–21. Health
   system, nutrition, and care-seeking patterns may have changed.

5. **Not a diagnostic threshold**: Even a well-calibrated model output of, say,
   0.30 means "in survey respondents with this feature profile, 30% had the
   provisional positive label" — not "this woman has a 30% probability of
   experiencing a maternal complication."

Any deployment as a decision-support tool requires external clinical validation,
a de-biasing review, and sign-off by qualified health professionals.

No real model exists. These functions prepare the calibration workflow for
when verified data and a trained model become available.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


class CalibrationBlocked(RuntimeError):
    """Calibration prerequisites are absent, invalid, or imply leakage."""


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReliabilityDiagram:
    """Quantile-binned calibration curve data."""

    fraction_of_positives: tuple[float, ...]  # observed positive rate per bin
    mean_predicted_probability: tuple[float, ...]  # mean predicted prob per bin
    bin_counts: tuple[int, ...]
    n_bins: int
    strategy: str  # 'quantile' or 'uniform'
    partition: str
    data_origin: str
    synthetic_warning: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "fraction_of_positives": list(self.fraction_of_positives),
            "mean_predicted_probability": list(self.mean_predicted_probability),
            "bin_counts": list(self.bin_counts),
            "n_bins": self.n_bins,
            "strategy": self.strategy,
            "partition": self.partition,
            "data_origin": self.data_origin,
            "synthetic_warning": self.synthetic_warning,
        }


@dataclass(frozen=True)
class CalibrationMetrics:
    """Scalar calibration metrics for a single evaluation."""

    brier_score: float
    reliability_diagram: ReliabilityDiagram | None
    min_samples_for_diagram: int
    diagram_generated: bool
    partition: str
    data_origin: str
    synthetic_warning: str | None
    brier_skill_score: float | None = None  # vs. constant-prevalence baseline
    expected_calibration_error: float | None = None  # needs the diagram bins
    calibration_intercept: float | None = None
    calibration_slope: float | None = None
    n_samples: int = 0
    prevalence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "brier_score": self.brier_score,
            "brier_skill_score": self.brier_skill_score,
            "expected_calibration_error": self.expected_calibration_error,
            "calibration_intercept": self.calibration_intercept,
            "calibration_slope": self.calibration_slope,
            "n_samples": self.n_samples,
            "prevalence": self.prevalence,
            "diagram_generated": self.diagram_generated,
            "min_samples_for_diagram": self.min_samples_for_diagram,
            "reliability_diagram": (
                self.reliability_diagram.to_dict()
                if self.reliability_diagram is not None
                else None
            ),
            "partition": self.partition,
            "data_origin": self.data_origin,
            "synthetic_warning": self.synthetic_warning,
        }


@dataclass(frozen=True)
class CalibratorBundle:
    """A fitted post-hoc calibrator with provenance."""

    method: str  # 'platt' (logistic) or 'isotonic'
    calibrator: Any  # fitted sklearn object
    fit_partition: str  # 'calibration', 'validation' or 'train_validation'
    data_origin: str
    synthetic_warning: str | None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MIN_SAMPLES_FOR_DIAGRAM = 30
_MIN_BIN_SIZE = 5


def _require_sklearn() -> None:
    try:
        import sklearn  # noqa: F401
    except ImportError as error:
        raise CalibrationBlocked(
            "scikit-learn is required for calibration assessment."
        ) from error


def _validate_inputs(
    y_true: np.ndarray,
    probabilities: np.ndarray,
    *,
    partition_name: str,
) -> None:
    if y_true.ndim != 1 or probabilities.ndim != 1:
        raise CalibrationBlocked(
            f"{partition_name}: y_true and probabilities must be 1-D arrays."
        )
    if len(y_true) != len(probabilities):
        raise CalibrationBlocked(
            f"{partition_name}: length mismatch — "
            f"y_true has {len(y_true)} rows, probabilities has {len(probabilities)}."
        )
    if len(y_true) == 0:
        raise CalibrationBlocked(f"{partition_name}: empty arrays supplied.")
    bad = ~np.isfinite(probabilities) | (probabilities < 0.0) | (probabilities > 1.0)
    if bad.any():
        raise CalibrationBlocked(
            f"{partition_name}: {int(bad.sum())} probability value(s) are outside [0, 1] "
            "or non-finite."
        )
    unique = np.unique(y_true)
    if not set(unique.tolist()).issubset({0, 1}):
        raise CalibrationBlocked(
            f"{partition_name}: y_true must contain only 0 and 1; "
            f"found {sorted(set(unique.tolist()) - {0, 1})}."
        )
    if len(unique) < 2:
        raise CalibrationBlocked(
            f"{partition_name}: both class labels (0 and 1) required; "
            f"only {unique.tolist()} found."
        )


def _check_data_origin(data_origin: str, *, allow_synthetic: bool) -> str | None:
    if data_origin == "synthetic_test_fixture":
        if not allow_synthetic:
            raise CalibrationBlocked(
                "Synthetic fixtures require allow_synthetic=True. "
                "Real-data calibration refuses synthetic inputs."
            )
        return (
            "SYNTHETIC SOFTWARE TEST ONLY — metrics are not SakhiSetu/NFHS-5 findings."
        )
    if data_origin != "verified_cleaned_individual":
        raise CalibrationBlocked(
            f"Unrecognised data_origin '{data_origin}'; expected "
            "'verified_cleaned_individual' or 'synthetic_test_fixture'."
        )
    return None


# ---------------------------------------------------------------------------
# Public API: calibration metrics
# ---------------------------------------------------------------------------


def assess_calibration(
    y_true: np.ndarray,
    probabilities: np.ndarray,
    *,
    partition: str,
    data_origin: str = "verified_cleaned_individual",
    allow_synthetic: bool = False,
    n_bins: int = 10,
    strategy: str = "quantile",
    min_samples_for_diagram: int = _MIN_SAMPLES_FOR_DIAGRAM,
) -> CalibrationMetrics:
    """Compute Brier score and, where sufficient samples exist, a reliability diagram.

    The reliability diagram uses quantile binning by default to ensure roughly
    equal bin populations, reducing the risk of misleading empty-bin artefacts.

    Parameters
    ----------
    y_true:
        Integer array of true labels (0/1). Must contain both classes.
    probabilities:
        Float array of predicted probabilities in [0, 1].
    partition:
        Label for the data split evaluated (e.g., 'test', 'validation').
        Used in provenance only; does NOT enforce split policy.
    data_origin:
        Provenance tag.
    allow_synthetic:
        Must be True when data_origin is synthetic_test_fixture.
    n_bins:
        Target number of reliability diagram bins; reduced automatically for
        small samples.
    strategy:
        'quantile' (equal-frequency bins) or 'uniform' (equal-width bins).
        'quantile' is recommended to avoid sparse-bin artefacts.
    min_samples_for_diagram:
        Minimum number of samples required to generate a diagram. Brier score
        is still reported regardless.
    """
    _require_sklearn()
    from sklearn.calibration import calibration_curve
    from sklearn.metrics import brier_score_loss

    y = np.asarray(y_true, dtype=int)
    probs = np.asarray(probabilities, dtype=float)
    _validate_inputs(y, probs, partition_name=partition)
    synthetic_warning = _check_data_origin(data_origin, allow_synthetic=allow_synthetic)

    if strategy not in {"quantile", "uniform"}:
        raise CalibrationBlocked(
            f"strategy must be 'quantile' or 'uniform'; got '{strategy}'."
        )

    brier = float(brier_score_loss(y, probs))
    n = len(y)
    diagram: ReliabilityDiagram | None = None
    diagram_generated = False

    if n >= min_samples_for_diagram:
        # Cap bins so each has at least _MIN_BIN_SIZE samples on average.
        safe_bins = max(2, min(int(n_bins), n // _MIN_BIN_SIZE))
        try:
            frac_pos, mean_pred = calibration_curve(
                y, probs, n_bins=safe_bins, strategy=strategy
            )
            # calibration_curve doesn't return counts directly; compute them.
            bin_counts = _compute_bin_counts(probs, safe_bins, strategy=strategy)
            diagram = ReliabilityDiagram(
                fraction_of_positives=tuple(float(v) for v in frac_pos),
                mean_predicted_probability=tuple(float(v) for v in mean_pred),
                bin_counts=tuple(int(c) for c in bin_counts),
                n_bins=safe_bins,
                strategy=strategy,
                partition=partition,
                data_origin=data_origin,
                synthetic_warning=synthetic_warning,
            )
            diagram_generated = True
        except Exception as exc:
            # Non-fatal: report Brier score without diagram and note the failure.
            diagram = None
            diagram_generated = False
            synthetic_warning = (
                (synthetic_warning or "") +
                f" Reliability diagram could not be generated: {exc}"
            ).strip()

    prevalence = float(y.mean())
    baseline = prevalence * (1.0 - prevalence)  # Brier of a constant-prevalence forecast
    skill = float(1.0 - brier / baseline) if baseline > 0 else None
    ece = None
    if diagram is not None:
        counts = np.asarray(diagram.bin_counts, dtype=float)
        gap = np.abs(
            np.asarray(diagram.fraction_of_positives) - np.asarray(diagram.mean_predicted_probability)
        )
        if counts.sum() > 0 and len(counts) == len(gap):
            ece = float((counts * gap).sum() / counts.sum())
    intercept, slope = _calibration_intercept_slope(y, probs)

    return CalibrationMetrics(
        brier_score=brier,
        brier_skill_score=skill,
        expected_calibration_error=ece,
        calibration_intercept=intercept,
        calibration_slope=slope,
        n_samples=int(n),
        prevalence=prevalence,
        reliability_diagram=diagram,
        min_samples_for_diagram=min_samples_for_diagram,
        diagram_generated=diagram_generated,
        partition=partition,
        data_origin=data_origin,
        synthetic_warning=synthetic_warning,
    )


def _calibration_intercept_slope(
    y: np.ndarray, probs: np.ndarray
) -> tuple[float | None, float | None]:
    """Logistic recalibration of outcome on logit(p): ideal is intercept 0, slope 1.

    Returns (None, None) when the fit is unstable (e.g. perfectly separated data).
    """
    from sklearn.linear_model import LogisticRegression

    eps = 1e-6
    logit = np.log(np.clip(probs, eps, 1 - eps) / (1 - np.clip(probs, eps, 1 - eps)))
    if np.ptp(logit) < 1e-9:
        return None, None
    try:
        fit = LogisticRegression(C=1e6, max_iter=1000).fit(logit.reshape(-1, 1), y)
    except Exception:
        return None, None
    return float(fit.intercept_[0]), float(fit.coef_[0][0])


def _compute_bin_counts(
    probabilities: np.ndarray,
    n_bins: int,
    *,
    strategy: str,
) -> list[int]:
    """Compute the number of samples in each calibration bin."""
    if strategy == "quantile":
        quantiles = np.linspace(0, 1, n_bins + 1)
        bins = np.percentile(probabilities, quantiles * 100)
        bins[0] = 0.0
        bins[-1] = 1.0 + 1e-10
    else:
        bins = np.linspace(0.0, 1.0 + 1e-10, n_bins + 1)
    counts = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        mask = (probabilities >= lo) & (probabilities < hi)
        counts.append(int(mask.sum()))
    return counts


# ---------------------------------------------------------------------------
# Public API: leakage guard
# ---------------------------------------------------------------------------


def check_partition_separation(
    *,
    calibrator_fit: str | None,
    threshold_selection: str,
    final_evaluation: str = "test",
) -> None:
    """Raise unless calibration fitting, threshold selection and final test are separate.

    ``calibrator_fit=None`` means no post-hoc calibrator is used. A calibrator
    fitted on the same partition used to pick the threshold would make that
    threshold's validation metrics optimistic, so a dedicated 'calibration'
    partition is required whenever a calibrator is applied.
    """
    if final_evaluation != "test":
        raise CalibrationBlocked("Final evaluation must use the held-out 'test' partition.")
    if threshold_selection == "test":
        raise CalibrationBlocked("Threshold selection must never use the test partition.")
    if calibrator_fit is None:
        return
    if calibrator_fit == "test":
        raise CalibrationBlocked("A calibrator must never be fitted on the test partition.")
    if calibrator_fit == threshold_selection:
        raise CalibrationBlocked(
            f"Calibrator fitting and threshold selection both use '{calibrator_fit}'; "
            "use a separate calibration partition to avoid leakage."
        )


# ---------------------------------------------------------------------------
# Public API: post-hoc calibration fitting
# ---------------------------------------------------------------------------


def fit_calibrator(
    y_fit: np.ndarray,
    probabilities_fit: np.ndarray,
    *,
    method: str = "platt",
    fit_partition: str = "validation",
    data_origin: str = "verified_cleaned_individual",
    allow_synthetic: bool = False,
) -> CalibratorBundle:
    """Fit a post-hoc Platt (logistic) or isotonic calibrator.

    The calibrator must be fitted on **validation** data (or a dedicated
    calibration fold), never on the test set. Fitted on training data it tends
    to overfit; the 'validation' default is recommended when a three-way split
    is available.

    Parameters
    ----------
    y_fit:
        Integer labels (0/1) for the calibration-fit partition.
    probabilities_fit:
        Predicted probabilities from the already-trained model for the same
        partition. These are *not* raw model scores; they must already be in
        [0, 1].
    method:
        'platt' (logistic regression) or 'isotonic'.
    fit_partition:
        Which data split was used: 'calibration' (a dedicated fold, preferred),
        'validation' or 'train_validation'. Use check_partition_separation to
        confirm it is distinct from the threshold-selection partition.
    data_origin, allow_synthetic:
        Same semantics as assess_calibration.
    """
    _require_sklearn()
    from sklearn.isotonic import IsotonicRegression
    from sklearn.linear_model import LogisticRegression

    y = np.asarray(y_fit, dtype=int)
    probs = np.asarray(probabilities_fit, dtype=float)
    _validate_inputs(y, probs, partition_name=f"calibrator_fit/{fit_partition}")
    synthetic_warning = _check_data_origin(data_origin, allow_synthetic=allow_synthetic)

    if method not in {"platt", "isotonic"}:
        raise CalibrationBlocked(
            f"method must be 'platt' or 'isotonic'; got '{method}'."
        )
    if fit_partition not in {"calibration", "validation", "train_validation"}:
        raise CalibrationBlocked(
            f"fit_partition must be 'calibration', 'validation' or 'train_validation'; "
            f"got '{fit_partition}'. Do not fit a calibrator on the test set."
        )

    if method == "platt":
        calibrator = LogisticRegression(max_iter=1000)
        calibrator.fit(probs.reshape(-1, 1), y)
    else:
        calibrator = IsotonicRegression(out_of_bounds="clip")
        calibrator.fit(probs, y)

    return CalibratorBundle(
        method=method,
        calibrator=calibrator,
        fit_partition=fit_partition,
        data_origin=data_origin,
        synthetic_warning=synthetic_warning,
    )


def apply_calibrator(
    bundle: CalibratorBundle,
    probabilities: np.ndarray,
) -> np.ndarray:
    """Apply a fitted calibrator to a new set of predicted probabilities.

    Returns calibrated probabilities clipped to [0, 1].
    """
    probs = np.asarray(probabilities, dtype=float)
    if probs.ndim != 1:
        raise CalibrationBlocked("apply_calibrator expects a 1-D probability array.")
    bad = ~np.isfinite(probs) | (probs < 0.0) | (probs > 1.0)
    if bad.any():
        raise CalibrationBlocked(
            f"apply_calibrator: {int(bad.sum())} input probability value(s) are "
            "outside [0, 1] or non-finite."
        )
    if bundle.method == "platt":
        calibrated = bundle.calibrator.predict_proba(probs.reshape(-1, 1))[:, 1]
    else:
        calibrated = bundle.calibrator.predict(probs)
    return np.clip(calibrated, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Public API: save calibration provenance
# ---------------------------------------------------------------------------


def save_calibration_provenance(
    metrics: CalibrationMetrics,
    output_path: str | Path,
    *,
    overwrite: bool = False,
    validation_metrics: CalibrationMetrics | None = None,
    model_identity: dict[str, Any] | None = None,
    calibrator: CalibratorBundle | None = None,
) -> Path:
    """Write calibration assessment provenance to a JSON file.

    ``metrics`` is the final-report assessment (normally the test partition).
    ``calibrator`` records post-hoc calibration, if any, without storing the
    fitted object.
    """
    if metrics.data_origin != "synthetic_test_fixture" and not model_identity:
        raise CalibrationBlocked("model_identity is required to save real-data calibration provenance.")
    path = Path(output_path).expanduser().resolve()
    if path.exists() and not overwrite:
        raise CalibrationBlocked(
            f"Calibration provenance file already exists: {path}. "
            "Pass overwrite=True to replace it."
        )
    record: dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "calibration_metrics": metrics.to_dict(),
        "validation_calibration_metrics": (
            validation_metrics.to_dict() if validation_metrics is not None else None
        ),
        "model_identity": model_identity,
        "posthoc_calibrator": (
            {"method": calibrator.method, "fit_partition": calibrator.fit_partition}
            if calibrator is not None
            else None
        ),
        "is_clinically_calibrated_probability": False,
        "clinical_warning": (
            "A probability score is not a clinically validated probability "
            "of maternal complications. See src/calibration.py module docstring "
            "for a full explanation."
        ),
        "leakage_note": (
            "Calibration assessed on the partition labelled in 'partition'. "
            "If a post-hoc calibrator was fitted, it must have been fitted on "
            "validation data, not the test set."
        ),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    except OSError as error:
        raise CalibrationBlocked(
            f"Could not write calibration provenance: {error}"
        ) from error
    return path
