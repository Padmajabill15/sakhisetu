"""Run the subgroup fairness audit on a saved training run.

Reads ``evaluation.json`` and ``test_predictions.csv`` written by ``src/train.py``, checks that the
predictions are the exact file recorded at training time and agree with the validation-selected
threshold, then calls ``src.fairness.compute_group_metrics`` for each approved audit group column.

Synthetic software-test runs are refused unless ``--allow-synthetic`` is given, and their reports are
stamped SYNTHETIC. Nothing here is a fairness finding until a verified real run exists.

Usage:  python -m src.run_fairness models/<run_id> [--allow-synthetic] [--min-group-size 30]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.fairness import DEFAULT_MIN_GROUP_SIZE, compute_group_metrics

REPORT_NAME = "fairness_report.json"
REAL_TRAINING_STATUS = "completed_verified_training"
REAL_AUDIT_STATUS = "completed_verified_fairness_audit"
SYNTHETIC_STATUS = "synthetic_software_test"
REAL_ORIGIN = "verified_cleaned_individual"
SYNTHETIC_ORIGIN = "synthetic_test_fixture"
SYNTHETIC_STAMP = (
    "SYNTHETIC - software test only; not a fairness finding about any model, population or NFHS-5 data."
)
LIMITATIONS = [
    "Research audit on the held-out test partition; not a certification that the model is fair.",
    "Fairness metrics can conflict; no single metric or gap proves fairness or unfairness.",
    "Groups below the minimum size are suppressed; small groups give unstable estimates.",
    "The outcome label may be provisional; group gaps are not evidence of clinical harm by themselves.",
    "Group-specific thresholds must not be deployed without legal, clinical, ethical and operational review.",
]


class FairnessBlocked(RuntimeError):
    """Raised when a run cannot be audited; the message says why."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_run(run_dir: str | Path, *, allow_synthetic: bool) -> dict[str, Any]:
    run_path = Path(run_dir).expanduser().resolve()
    evaluation_path = run_path / "evaluation.json"
    if not evaluation_path.is_file():
        raise FairnessBlocked(f"No evaluation.json in {run_path}; there is no training run to audit.")
    try:
        evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FairnessBlocked(f"evaluation.json could not be read: {error}") from error

    status, origin = evaluation.get("status"), evaluation.get("data_origin")
    if status == SYNTHETIC_STATUS or origin == SYNTHETIC_ORIGIN:
        if not allow_synthetic:
            raise FairnessBlocked(
                "This run is a synthetic software test. Pass --allow-synthetic to audit it as a software test only."
            )
        synthetic = True
    elif status == REAL_TRAINING_STATUS and origin == REAL_ORIGIN:
        synthetic = False
    else:
        raise FairnessBlocked("The run is not a completed verified training run; nothing to audit.")

    info = evaluation.get("test_predictions")
    if not isinstance(info, dict) or not info.get("file"):
        raise FairnessBlocked(
            "This run saved no test predictions (it predates the fairness wiring); retrain to audit it."
        )
    predictions_path = (run_path / str(info["file"])).resolve()
    if predictions_path.parent != run_path or not predictions_path.is_file():
        raise FairnessBlocked("The recorded test-predictions file is missing from the run folder.")
    digest = _sha256(predictions_path)
    if digest != info.get("sha256"):
        raise FairnessBlocked("test_predictions.csv does not match the checksum recorded at training time.")

    columns = [str(c) for c in (info.get("audit_group_columns") or [])]
    if not columns:
        raise FairnessBlocked("The approved manifest listed no audit group columns; there is nothing to audit.")
    audit_fields = [f"audit__{c}" for c in columns]
    frame = pd.read_csv(predictions_path, dtype={f: str for f in audit_fields}, keep_default_na=False)
    missing = {"y_true", "score", "prediction", *audit_fields} - set(frame.columns)
    if missing:
        raise FairnessBlocked(f"test_predictions.csv lacks columns: {', '.join(sorted(missing))}")
    if len(frame) != info.get("rows"):
        raise FairnessBlocked("test_predictions.csv row count differs from the training record.")

    threshold = (evaluation.get("test_metrics") or {}).get("threshold")
    if threshold is None:
        raise FairnessBlocked("The run records no validation-selected threshold.")
    expected = (frame["score"].to_numpy(dtype=float) >= float(threshold)).astype(int)
    if not np.array_equal(expected, frame["prediction"].to_numpy(dtype=int)):
        raise FairnessBlocked("Saved predictions do not match the validation-selected threshold.")

    return {
        "run_path": run_path,
        "evaluation": evaluation,
        "frame": frame,
        "columns": columns,
        "synthetic": synthetic,
        "digest": digest,
        "threshold": float(threshold),
    }


def run_fairness(
    run_dir: str | Path,
    *,
    allow_synthetic: bool = False,
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
    n_bootstrap: int = 1000,
    seed: int = 0,
    write: bool = True,
) -> dict[str, Any]:
    """Audit one run and (by default) write ``fairness_report.json`` into its folder."""
    run = _load_run(run_dir, allow_synthetic=allow_synthetic)
    frame, evaluation = run["frame"], run["evaluation"]
    y = frame["y_true"].to_numpy(dtype=int)
    p = frame["prediction"].to_numpy(dtype=int)
    results = {
        column: compute_group_metrics(
            y,
            p,
            frame[f"audit__{column}"].tolist(),
            min_group_size=min_group_size,
            n_bootstrap=n_bootstrap,
            seed=seed,
        )
        for column in run["columns"]
    }
    overall = compute_group_metrics(y, p, ["all"] * len(y), min_group_size=1, n_bootstrap=0)["groups"]["all"]
    report = {
        "status": SYNTHETIC_STATUS if run["synthetic"] else REAL_AUDIT_STATUS,
        "synthetic_warning": SYNTHETIC_STAMP if run["synthetic"] else None,
        "data_origin": evaluation.get("data_origin"),
        "partition": "test",
        "run_directory": run["run_path"].name,
        "selected_model": evaluation.get("selected_model"),
        "model_artifact_sha256": evaluation.get("artifact_sha256"),
        "threshold": run["threshold"],
        "test_predictions_sha256": run["digest"],
        "audit_group_columns": run["columns"],
        "overall": {k: overall[k] for k in ("n", "positives", "tpr", "fpr", "precision", "selection_rate")},
        "results": results,
        "settings": {"min_group_size": int(min_group_size), "n_bootstrap": int(n_bootstrap), "seed": int(seed)},
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "limitations": LIMITATIONS,
    }
    if write:
        (run["run_path"] / REPORT_NAME).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def load_verified_fairness_report(run_dir: str | Path | None, evaluation: dict | None) -> dict | None:
    """Return the run's fairness report only if it is a real audit tied to this exact run, else None.

    Used by the dashboard: a synthetic, stale (different model or predictions) or unreadable report
    is never shown.
    """
    if run_dir is None or evaluation is None:
        return None
    if evaluation.get("status") != REAL_TRAINING_STATUS or evaluation.get("data_origin") != REAL_ORIGIN:
        return None
    path = Path(run_dir) / REPORT_NAME
    if not path.is_file():
        return None
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if report.get("status") != REAL_AUDIT_STATUS or report.get("data_origin") != REAL_ORIGIN:
        return None
    if report.get("model_artifact_sha256") != evaluation.get("artifact_sha256"):
        return None
    if report.get("test_predictions_sha256") != (evaluation.get("test_predictions") or {}).get("sha256"):
        return None
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Subgroup fairness audit for a saved SakhiSetu training run.")
    parser.add_argument("run_dir", help="Run folder containing evaluation.json and test_predictions.csv")
    parser.add_argument("--allow-synthetic", action="store_true", help="Audit a synthetic software-test run")
    parser.add_argument("--min-group-size", type=int, default=DEFAULT_MIN_GROUP_SIZE)
    parser.add_argument("--n-bootstrap", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        report = run_fairness(
            args.run_dir,
            allow_synthetic=args.allow_synthetic,
            min_group_size=args.min_group_size,
            n_bootstrap=args.n_bootstrap,
            seed=args.seed,
        )
    except FairnessBlocked as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    if report["synthetic_warning"]:
        print(report["synthetic_warning"])
    print(f"Fairness report written: {Path(args.run_dir) / REPORT_NAME}")
    for column, result in report["results"].items():
        print(f"  {column}: {len(result['groups'])} groups, suppressed: {result['suppressed_groups'] or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
