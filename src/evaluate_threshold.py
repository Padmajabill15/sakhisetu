"""Threshold selection and classification metric evaluation for SakhiSetu.

All threshold selection uses validation data only. The held-out test set is
evaluated once after selection is complete. This module is a standalone
evaluation utility; it does not train, retrain, or recalibrate any model.

Results from synthetic software fixtures are labelled explicitly and must not
be presented as SakhiSetu or NFHS-5 performance findings.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


class EvaluationBlocked(RuntimeError):
    """Threshold or metric evaluation prerequisites are absent or invalid."""


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThresholdResult:
    """Metrics at a single threshold evaluated on a single partition."""

    threshold: float
    precision: float
    recall: float
    f1: float
    f2: float
    true_positive: int
    false_positive: int
    true_negative: int
    false_negative: int
    specificity: float = 0.0
    balanced_accuracy: float = 0.0


@dataclass(frozen=True)
class ThresholdSweep:
    """Full sweep of thresholds evaluated on validation data."""

    results: tuple[ThresholdResult, ...]
    selected: ThresholdResult | None  # None when a recall target cannot be met
    selection_criterion: str
    minimum_precision_floor: float
    partition: str  # always "validation" for a legitimate sweep
    data_origin: str
    synthetic_warning: str | None
    min_recall_target: float | None = None
    target_met: bool = True
    status: str = "selected"  # 'selected' or 'no_threshold_meets_recall_target'
    max_recall_at_precision_floor: float | None = None
    best_precision_at_target_recall: float | None = None
    validation_roc_auc: float | None = None
    validation_average_precision: float | None = None
    n_samples: int = 0
    n_positive: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected": asdict(self.selected) if self.selected is not None else None,
            "selection_criterion": self.selection_criterion,
            "minimum_precision_floor": self.minimum_precision_floor,
            "min_recall_target": self.min_recall_target,
            "target_met": self.target_met,
            "status": self.status,
            "max_recall_at_precision_floor": self.max_recall_at_precision_floor,
            "validation_roc_auc": self.validation_roc_auc,
            "validation_average_precision": self.validation_average_precision,
            "n_samples": self.n_samples,
            "n_positive": self.n_positive,
            "partition": self.partition,
            "data_origin": self.data_origin,
            "synthetic_warning": self.synthetic_warning,
            "sweep_length": len(self.results),
            "evaluation_table": [asdict(r) for r in self.results],
        }


@dataclass(frozen=True)
class TestEvaluation:
    """One-time final evaluation on the held-out test set."""

    roc_auc: float | None
    average_precision: float | None
    threshold_metrics: ThresholdResult
    has_both_classes: bool
    partition: str  # always "test"
    data_origin: str
    synthetic_warning: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "roc_auc": self.roc_auc,
            "average_precision": self.average_precision,
            "threshold_metrics": asdict(self.threshold_metrics),
            "has_both_classes": self.has_both_classes,
            "partition": self.partition,
            "data_origin": self.data_origin,
            "synthetic_warning": self.synthetic_warning,
        }


# ---------------------------------------------------------------------------
# Input validation helpers
# ---------------------------------------------------------------------------


def _require_sklearn() -> None:
    try:
        import sklearn  # noqa: F401
    except ImportError as error:
        raise EvaluationBlocked(
            "scikit-learn is required for threshold evaluation."
        ) from error


def _validate_labels_and_probs(
    y_true: np.ndarray,
    probabilities: np.ndarray,
    *,
    partition_name: str,
) -> None:
    if y_true.ndim != 1 or probabilities.ndim != 1:
        raise EvaluationBlocked(
            f"{partition_name}: y_true and probabilities must be 1-D arrays."
        )
    if len(y_true) != len(probabilities):
        raise EvaluationBlocked(
            f"{partition_name}: y_true length {len(y_true)} does not match "
            f"probabilities length {len(probabilities)}."
        )
    if len(y_true) == 0:
        raise EvaluationBlocked(f"{partition_name}: empty arrays supplied.")
    invalid_probs = ~np.isfinite(probabilities) | (probabilities < 0.0) | (probabilities > 1.0)
    if invalid_probs.any():
        raise EvaluationBlocked(
            f"{partition_name}: probabilities must be finite values in [0, 1]; "
            f"{int(invalid_probs.sum())} invalid value(s) found."
        )
    unique = np.unique(y_true)
    if not set(unique.tolist()).issubset({0, 1}):
        raise EvaluationBlocked(
            f"{partition_name}: y_true must contain only 0 and 1; "
            f"found unexpected values: {sorted(set(unique.tolist()) - {0, 1})}."
        )
    if len(unique) < 2:
        raise EvaluationBlocked(
            f"{partition_name}: both class labels (0 and 1) are required; "
            f"only {unique.tolist()} found. Cannot evaluate metrics."
        )


def _check_data_origin(data_origin: str, *, allow_synthetic: bool) -> str | None:
    if data_origin == "synthetic_test_fixture":
        if not allow_synthetic:
            raise EvaluationBlocked(
                "Synthetic fixtures require explicit allow_synthetic=True. "
                "Real-data evaluation refuses synthetic inputs."
            )
        return (
            "SYNTHETIC SOFTWARE TEST ONLY — metrics are not SakhiSetu/NFHS-5 findings."
        )
    if data_origin != "verified_cleaned_individual":
        raise EvaluationBlocked(
            f"Unrecognised data_origin '{data_origin}'; "
            "use 'verified_cleaned_individual' or 'synthetic_test_fixture'."
        )
    return None


# ---------------------------------------------------------------------------
# Metric computation at a single threshold
# ---------------------------------------------------------------------------


def _metrics_at_threshold(
    y_true: np.ndarray,
    probabilities: np.ndarray,
    threshold: float,
) -> ThresholdResult:
    from sklearn.metrics import confusion_matrix, f1_score, fbeta_score, precision_score, recall_score

    predictions = probabilities >= threshold
    cm = confusion_matrix(y_true, predictions, labels=[0, 1])
    tn, fp, fn, tp = int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1])
    specificity = tn / (tn + fp) if (tn + fp) else 0.0
    sensitivity = tp / (tp + fn) if (tp + fn) else 0.0
    return ThresholdResult(
        specificity=float(specificity),
        balanced_accuracy=float((specificity + sensitivity) / 2),
        threshold=float(threshold),
        precision=float(precision_score(y_true, predictions, zero_division=0)),
        recall=float(recall_score(y_true, predictions, zero_division=0)),
        f1=float(f1_score(y_true, predictions, zero_division=0)),
        f2=float(fbeta_score(y_true, predictions, beta=2, zero_division=0)),
        true_positive=tp,
        false_positive=fp,
        true_negative=tn,
        false_negative=fn,
    )


# ---------------------------------------------------------------------------
# Public API: threshold sweep on validation data
# ---------------------------------------------------------------------------


def sweep_thresholds(
    y_validation: np.ndarray,
    probabilities: np.ndarray,
    *,
    minimum_precision: float = 0.0,
    min_recall: float | None = None,
    data_origin: str = "verified_cleaned_individual",
    allow_synthetic: bool = False,
    n_thresholds: int | None = None,
) -> ThresholdSweep:
    """Evaluate classification thresholds on validation data and select the best.

    Selection criterion: highest F2 (recall-weighted, β=2) among thresholds
    that meet *minimum_precision*. If *min_recall* is given the policy changes:
    eligible thresholds must reach that recall on validation data and the one
    with the highest precision is chosen (ties: higher recall, then higher
    threshold). When no threshold reaches the recall target, nothing is
    selected: ``selected`` is None, ``target_met`` is False and the best
    achievable recall is reported so the trade-off can be reviewed. Ties are broken by recall then precision then
    higher threshold (matches src/train.py). If no threshold meets the precision
    floor, raises EvaluationBlocked rather than silently selecting a threshold
    that violates the approved constraint.

    Parameters
    ----------
    y_validation:
        Integer array of true labels (0/1) from the validation partition only.
    probabilities:
        Float array of positive-class predicted probabilities in [0, 1].
    minimum_precision:
        Precision floor; only thresholds at or above this are eligible.
    min_recall:
        Optional recall target in [0, 1] (provisionally 0.70 in the protocol).
    data_origin:
        Must be ``'verified_cleaned_individual'`` or
        ``'synthetic_test_fixture'``.
    allow_synthetic:
        Must be True when data_origin is synthetic_test_fixture.
    n_thresholds:
        If given, evaluate this many evenly spaced thresholds in [0, 1] in
        addition to every unique predicted probability. If None, only unique
        probabilities plus 0.0 and 1.0 are evaluated.
    """
    _require_sklearn()
    y_true = np.asarray(y_validation, dtype=int)
    probs = np.asarray(probabilities, dtype=float)
    _validate_labels_and_probs(y_true, probs, partition_name="validation")
    synthetic_warning = _check_data_origin(data_origin, allow_synthetic=allow_synthetic)

    if not (0.0 <= minimum_precision <= 1.0):
        raise EvaluationBlocked(
            f"minimum_precision must be in [0, 1]; got {minimum_precision}."
        )

    candidates = np.unique(np.concatenate(([0.0, 1.0], probs)))
    if n_thresholds is not None and n_thresholds > 0:
        grid = np.linspace(0.0, 1.0, int(n_thresholds))
        candidates = np.unique(np.concatenate((candidates, grid)))

    all_results = tuple(
        _metrics_at_threshold(y_true, probs, float(t)) for t in candidates
    )

    if min_recall is not None and not (0.0 <= min_recall <= 1.0):
        raise EvaluationBlocked(f"min_recall must be in [0, 1]; got {min_recall}.")

    from sklearn.metrics import average_precision_score, roc_auc_score

    common = dict(
        results=all_results,
        minimum_precision_floor=float(minimum_precision),
        min_recall_target=None if min_recall is None else float(min_recall),
        partition="validation",
        data_origin=data_origin,
        synthetic_warning=synthetic_warning,
        validation_roc_auc=float(roc_auc_score(y_true, probs)),
        validation_average_precision=float(average_precision_score(y_true, probs)),
        n_samples=int(len(y_true)),
        n_positive=int(y_true.sum()),
    )

    eligible = [r for r in all_results if r.precision >= minimum_precision]
    if not eligible:
        raise EvaluationBlocked(
            f"No threshold meets the precision floor of {minimum_precision:.3f}. "
            "Review the precision–recall trade-off before lowering the floor. "
            "No threshold was selected."
        )

    max_recall = float(max(r.recall for r in eligible))
    if min_recall is not None:
        criterion = (
            f"highest precision among thresholds with validation recall >= {min_recall:.2f} "
            "and precision >= floor; ties broken by recall, then higher threshold"
        )
        meeting = [r for r in eligible if r.recall >= min_recall]
        if not meeting:
            return ThresholdSweep(
                selected=None,
                selection_criterion=criterion,
                target_met=False,
                status="no_threshold_meets_recall_target",
                max_recall_at_precision_floor=max_recall,
                **common,
            )
        best = max(meeting, key=lambda r: (r.precision, r.recall, r.threshold))
        return ThresholdSweep(
            selected=best,
            selection_criterion=criterion,
            max_recall_at_precision_floor=max_recall,
            best_precision_at_target_recall=float(best.precision),
            **common,
        )

    # Primary: F2 (recall-weighted). Ties: recall, precision, higher threshold.
    best = max(
        eligible,
        key=lambda r: (r.f2, r.recall, r.precision, r.threshold),
    )

    return ThresholdSweep(
        selected=best,
        selection_criterion=(
            "F2-maximizing (β=2, recall-weighted) subject to minimum_precision floor; "
            "ties broken by recall, then precision, then higher threshold"
        ),
        max_recall_at_precision_floor=max_recall,
        **common,
    )


# ---------------------------------------------------------------------------
# Public API: one-time test-set evaluation
# ---------------------------------------------------------------------------


def evaluate_on_test(
    y_test: np.ndarray,
    probabilities: np.ndarray,
    *,
    threshold: float,
    data_origin: str = "verified_cleaned_individual",
    allow_synthetic: bool = False,
) -> TestEvaluation:
    """Apply a pre-selected threshold once to the held-out test set.

    This must be called only *after* threshold selection is complete on
    validation data. Do not loop over thresholds using this function;
    that would leak the test set into threshold selection.

    Parameters
    ----------
    y_test:
        Integer array of true labels (0/1) from the test partition only.
    probabilities:
        Float array of positive-class predicted probabilities in [0, 1].
    threshold:
        The threshold selected from validation data; must be in [0, 1].
    data_origin:
        Provenance tag; same rules as ``sweep_thresholds``.
    allow_synthetic:
        Must be True when data_origin is synthetic_test_fixture.
    """
    _require_sklearn()
    from sklearn.metrics import average_precision_score, roc_auc_score

    y_true = np.asarray(y_test, dtype=int)
    probs = np.asarray(probabilities, dtype=float)
    _validate_labels_and_probs(y_true, probs, partition_name="test")
    synthetic_warning = _check_data_origin(data_origin, allow_synthetic=allow_synthetic)

    if not (0.0 <= threshold <= 1.0):
        raise EvaluationBlocked(
            f"Threshold must be in [0, 1]; got {threshold}."
        )

    has_both = len(np.unique(y_true)) == 2
    roc_auc = float(roc_auc_score(y_true, probs)) if has_both else None
    avg_prec = float(average_precision_score(y_true, probs)) if has_both else None
    metrics = _metrics_at_threshold(y_true, probs, threshold)

    return TestEvaluation(
        roc_auc=roc_auc,
        average_precision=avg_prec,
        threshold_metrics=metrics,
        has_both_classes=bool(has_both),
        partition="test",
        data_origin=data_origin,
        synthetic_warning=synthetic_warning,
    )


# ---------------------------------------------------------------------------
# Split provenance validation
# ---------------------------------------------------------------------------


def validate_split_provenance(split_provenance: dict[str, Any] | None) -> None:
    """Require train/validation/test group lists that are present and disjoint."""
    if not split_provenance:
        raise EvaluationBlocked("split_provenance is required (train/validation/test groups).")
    sets: dict[str, set[str]] = {}
    for name in ("train", "validation", "test"):
        groups = split_provenance.get(f"{name}_groups")
        if not groups:
            raise EvaluationBlocked(f"split_provenance is missing '{name}_groups'.")
        sets[name] = {str(g) for g in groups}
    for a, b in (("train", "validation"), ("train", "test"), ("validation", "test")):
        overlap = sets[a] & sets[b]
        if overlap:
            raise EvaluationBlocked(
                f"Split groups overlap between {a} and {b}: {sorted(overlap)}; leakage risk."
            )


# ---------------------------------------------------------------------------
# Public API: save threshold provenance
# ---------------------------------------------------------------------------


def save_threshold_provenance(
    sweep: ThresholdSweep,
    test_evaluation: TestEvaluation | None,
    output_path: str | Path,
    *,
    overwrite: bool = False,
    model_identity: dict[str, Any] | None = None,
    split_provenance: dict[str, Any] | None = None,
) -> Path:
    """Write threshold selection and test evaluation provenance to a JSON file.

    Real-data records require *model_identity* (e.g. model name and artifact
    SHA-256) and *split_provenance* (disjoint train/validation/test groups).
    Raises EvaluationBlocked if the output path already exists and overwrite
    is False, a test evaluation is supplied without a matching selected
    threshold, or writing fails.
    """
    if sweep.data_origin != "synthetic_test_fixture":
        if not model_identity:
            raise EvaluationBlocked("model_identity is required to save real-data threshold provenance.")
        validate_split_provenance(split_provenance)
    elif split_provenance is not None:
        validate_split_provenance(split_provenance)
    if test_evaluation is not None:
        if sweep.selected is None:
            raise EvaluationBlocked("A test evaluation cannot be recorded when no threshold was selected.")
        if test_evaluation.threshold_metrics.threshold != sweep.selected.threshold:
            raise EvaluationBlocked("Test evaluation threshold differs from the validation-selected threshold.")
    path = Path(output_path).expanduser().resolve()
    if path.exists() and not overwrite:
        raise EvaluationBlocked(
            f"Threshold provenance file already exists: {path}. "
            "Pass overwrite=True to replace it."
        )
    record: dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "threshold_sweep": sweep.to_dict(),
        "model_identity": model_identity,
        "split_provenance": split_provenance,
        "selection_policy": sweep.selection_criterion,
        "test_evaluation": test_evaluation.to_dict() if test_evaluation else None,
        "leakage_note": (
            "Threshold selected from validation data only. "
            "Test evaluation applied the selected threshold once without feedback."
        ),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except OSError as error:
        raise EvaluationBlocked(f"Could not write threshold provenance: {error}") from error
    return path


# ---------------------------------------------------------------------------
# Public API: precision-recall curve data
# ---------------------------------------------------------------------------


def precision_recall_curve_data(
    y_true: np.ndarray,
    probabilities: np.ndarray,
    *,
    data_origin: str = "verified_cleaned_individual",
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    """Return precision, recall, and threshold arrays for a PR curve.

    Returns a dictionary with keys: ``precision``, ``recall``, ``thresholds``,
    ``average_precision``, ``data_origin``, ``synthetic_warning``.
    The arrays have shapes consistent with sklearn's precision_recall_curve
    convention (precision/recall have one more element than thresholds).
    """
    _require_sklearn()
    from sklearn.metrics import average_precision_score
    from sklearn.metrics import precision_recall_curve as _prc

    y = np.asarray(y_true, dtype=int)
    probs = np.asarray(probabilities, dtype=float)
    _validate_labels_and_probs(y, probs, partition_name="pr_curve")
    synthetic_warning = _check_data_origin(data_origin, allow_synthetic=allow_synthetic)

    precision, recall, thresholds = _prc(y, probs)
    avg_prec = float(average_precision_score(y, probs))
    return {
        "precision": precision.tolist(),
        "recall": recall.tolist(),
        "thresholds": thresholds.tolist(),
        "average_precision": avg_prec,
        "data_origin": data_origin,
        "synthetic_warning": synthetic_warning,
    }
