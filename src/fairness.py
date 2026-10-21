"""Per-group performance metrics for a fairness assessment.

This module only computes numbers from arrays the caller supplies. It never loads data and has no
defaults that could be mistaken for results. Real use requires a verified model run, true outcomes
and approved group fields (see reports/modeling_protocol.md); until then the dashboard Fairness page
stays blocked.

Metrics are descriptive: group differences are not, by themselves, evidence of unfairness or of
clinical harm, and the label may itself be provisional.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

import numpy as np

DEFAULT_MIN_GROUP_SIZE = 30
METRICS = ("tpr", "fpr", "precision", "selection_rate")
MISSING_LABEL = "(missing)"
CAVEAT = (
    "Descriptive group metrics for the supplied labels and predictions. A gap is not proof of "
    "unfairness or clinical harm, and the outcome label may be provisional."
)


class FairnessInputError(ValueError):
    """Raised when inputs cannot be used (shape mismatch, non-binary values, bad options)."""


def _ratio(numerator: float, denominator: float) -> float | None:
    return float(numerator / denominator) if denominator > 0 else None


def _counts(y: np.ndarray, p: np.ndarray) -> tuple[int, int, int, int]:
    tp = int(np.sum((y == 1) & (p == 1)))
    fp = int(np.sum((y == 0) & (p == 1)))
    fn = int(np.sum((y == 1) & (p == 0)))
    tn = int(np.sum((y == 0) & (p == 0)))
    return tp, fp, fn, tn


def _rates(y: np.ndarray, p: np.ndarray) -> dict[str, float | None]:
    tp, fp, fn, tn = _counts(y, p)
    return {
        "tpr": _ratio(tp, tp + fn),
        "fpr": _ratio(fp, fp + tn),
        "precision": _ratio(tp, tp + fp),
        "selection_rate": _ratio(tp + fp, len(y)),
    }


def _label(value: Any) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return MISSING_LABEL
    return str(value)


def _bootstrap_ci(
    y: np.ndarray, p: np.ndarray, rng: np.random.Generator, n_bootstrap: int, ci_level: float
) -> dict[str, tuple[float, float] | None]:
    """Percentile CIs from resampling within the group. A replicate where a metric is undefined
    (e.g. no positives drawn) is skipped for that metric; too few valid replicates give None."""
    if n_bootstrap <= 0:
        return {m: None for m in METRICS}
    n = len(y)
    samples: dict[str, list[float]] = {m: [] for m in METRICS}
    for _ in range(n_bootstrap):
        idx = rng.integers(0, n, size=n)
        for metric, value in _rates(y[idx], p[idx]).items():
            if value is not None:
                samples[metric].append(value)
    alpha = (1.0 - ci_level) / 2.0
    out: dict[str, tuple[float, float] | None] = {}
    for metric, values in samples.items():
        if len(values) < max(10, n_bootstrap // 2):
            out[metric] = None
        else:
            lo, hi = np.quantile(values, [alpha, 1.0 - alpha])
            out[metric] = (float(lo), float(hi))
    return out


def _validate(y_true: Any, y_pred: Any, groups: Any) -> tuple[np.ndarray, np.ndarray, list[str]]:
    y = np.asarray(y_true)
    p = np.asarray(y_pred)
    g = list(np.asarray(groups, dtype=object))
    if not (len(y) == len(p) == len(g)):
        raise FairnessInputError("y_true, y_pred and groups must have the same length.")
    for name, arr in (("y_true", y), ("y_pred", p)):
        if arr.size and not np.isin(arr, (0, 1)).all():
            raise FairnessInputError(f"{name} must contain only 0/1 (apply the threshold first).")
    return y.astype(int), p.astype(int), [_label(v) for v in g]


def compute_group_metrics(
    y_true: Sequence[int],
    y_pred: Sequence[int],
    groups: Sequence[Any],
    *,
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
    n_bootstrap: int = 1000,
    ci_level: float = 0.95,
    seed: int = 0,
    expected_groups: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Return per-group metrics, bootstrap CIs and absolute gaps.

    y_pred must already be binary (the validation-selected threshold applied by the caller).
    Groups smaller than *min_group_size* are **suppressed**: only n and the flag are reported, with
    every metric and CI set to None, and they are excluded from the gaps. *expected_groups* lists
    groups that should be present; any with no rows appear with n=0 and ``absent=True`` rather than
    being silently dropped. A metric with a zero denominator is None, never 0.
    """
    if min_group_size < 1:
        raise FairnessInputError("min_group_size must be at least 1.")
    if not (0.0 < ci_level < 1.0):
        raise FairnessInputError("ci_level must be between 0 and 1.")
    if n_bootstrap < 0:
        raise FairnessInputError("n_bootstrap must be >= 0.")

    y, p, labels = _validate(y_true, y_pred, groups)
    labels_arr = np.asarray(labels, dtype=object)
    present = sorted(set(labels))
    wanted = [_label(v) for v in expected_groups] if expected_groups is not None else []
    all_groups = sorted(set(present) | set(wanted))

    rng = np.random.default_rng(seed)
    results: dict[str, dict[str, Any]] = {}
    for name in all_groups:
        mask = labels_arr == name
        n = int(mask.sum())
        entry: dict[str, Any] = {
            "n": n,
            "absent": n == 0,
            "suppressed": n < min_group_size,
            "positives": None,
            "tpr": None, "fpr": None, "precision": None, "selection_rate": None,
            "ci": {m: None for m in METRICS},
        }
        if n >= min_group_size:
            yg, pg = y[mask], p[mask]
            entry["positives"] = int(yg.sum())
            entry.update(_rates(yg, pg))
            entry["ci"] = _bootstrap_ci(yg, pg, rng, n_bootstrap, ci_level)
        results[name] = entry

    gaps: dict[str, float | None] = {}
    for metric in METRICS:
        values = [r[metric] for r in results.values() if not r["suppressed"] and r[metric] is not None]
        gaps[metric] = float(max(values) - min(values)) if len(values) >= 2 else None

    return {
        "groups": results,
        "absolute_gaps": gaps,
        "min_group_size": int(min_group_size),
        "n_bootstrap": int(n_bootstrap),
        "ci_level": float(ci_level),
        "n_total": int(len(y)),
        "suppressed_groups": [k for k, r in results.items() if r["suppressed"]],
        "caveat": CAVEAT,
    }
