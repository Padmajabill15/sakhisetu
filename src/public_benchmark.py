"""Public-benchmark track: train and evaluate on the UCI "Maternal Health Risk" dataset.

This is an *alternative* to the blocked NFHS-5 track, not a substitute for it:

* Source: UCI Machine Learning Repository, dataset 863 (CC BY 4.0), collected in rural Bangladesh with an
  IoT-based monitoring system. It is not Indian, not NFHS-5 and not a SakhiSetu field population.
* Label: the dataset's own ``RiskLevel``. SakhiSetu did not define or clinically review it. The binary
  target used here is ``RiskLevel == "high risk"`` (positive) versus low/mid risk.
* Every output is stamped ``public_benchmark`` and states these limits. Results show that the pipeline works
  on real data; they are not evidence that SakhiSetu is clinically valid for ASHA workers in India.

Usage:  python -m src.public_benchmark            # finds the CSV in data/raw/public/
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

from src import config
from src.fairness import compute_group_metrics
from src.train import _evaluate_test, _package_version, _select_threshold

SOURCE = {
    "name": "Maternal Health Risk",
    "publisher": "UCI Machine Learning Repository (dataset 863)",
    "url": "https://archive.ics.uci.edu/dataset/863/maternal+health+risk",
    "licence": "CC BY 4.0",
    "origin": "Rural Bangladesh hospitals, community clinics and maternal health care providers; IoT-based risk monitoring system",
}
PUBLIC_DIR = config.RAW_DATA_DIR / "public"
OUTPUT_DIR = config.PROJECT_ROOT / "models" / "public_benchmark"
FEATURES = ("Age", "SystolicBP", "DiastolicBP", "BS", "BodyTemp", "HeartRate")
TARGET = "RiskLevel"
LABELS = ("low risk", "mid risk", "high risk")
POSITIVE = "high risk"
UNITS = {
    "Age": "years", "SystolicBP": "mmHg", "DiastolicBP": "mmHg", "BS": "mmol/L (blood glucose)",
    "BodyTemp": "°F", "HeartRate": "beats/min",
}
# Values outside these ranges are counted for review, never removed or altered.
PLAUSIBLE = {
    "Age": (10, 70), "SystolicBP": (60, 220), "DiastolicBP": (30, 140), "BS": (2, 30),
    "BodyTemp": (90, 110), "HeartRate": (30, 200),
}
AGE_BANDS = ((0, 20, "<20"), (20, 35, "20-34"), (35, 200, "35+"))
MIN_PRECISION = 0.25
RECALL_GOAL = 0.70  # provisional project goal (guide §20), reported, not tuned on test
SEED = 20261024
PUBLIC_ORIGIN = "public_benchmark_uci"
SYNTHETIC_ORIGIN = "synthetic_test_fixture"
LIMITATIONS = [
    "Public benchmark from rural Bangladesh (UCI dataset 863); not NFHS-5, not India, not SakhiSetu users.",
    "The RiskLevel label is the dataset's own; SakhiSetu has not defined or clinically reviewed it.",
    "Small dataset; exact duplicate rows were removed before splitting, which shrinks it further.",
    "Results demonstrate the pipeline on real data. They are not clinical validation and must not be used for care.",
    "Fairness is audited by age band only; the dataset has no residence, wealth or caste fields.",
    "SHAP shows how the model used its inputs, not why any outcome occurs.",
]


class BenchmarkBlocked(RuntimeError):
    """The benchmark cannot run safely; the message says why."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find_dataset(directory: Path = PUBLIC_DIR) -> Path:
    """Return the single CSV in *directory* (or its subfolders) whose header matches the UCI schema."""
    candidates = sorted(directory.rglob("*.csv")) if directory.is_dir() else []  # includes unzipped subfolders
    matches = []
    for path in candidates:
        try:
            header = pd.read_csv(path, nrows=0).columns.str.strip().tolist()
        except Exception:  # unreadable files are simply not candidates
            continue
        if header == [*FEATURES, TARGET]:
            matches.append(path)
    if not matches:
        raise BenchmarkBlocked(
            f"No UCI Maternal Health Risk CSV found in {directory}. Download it from {SOURCE['url']} "
            f"and place the CSV there (expected columns: {', '.join([*FEATURES, TARGET])})."
        )
    if len(matches) > 1:
        raise BenchmarkBlocked("More than one matching CSV in data/raw/public/; keep exactly one.")
    return matches[0]


def record_provenance(path: Path) -> dict[str, Any]:
    """Write (or check) a provenance record beside the CSV; refuse a file that changed since recorded."""
    prov_path = path.with_name(path.name + ".provenance.json")
    digest = _sha256(path)
    if prov_path.is_file():
        record = json.loads(prov_path.read_text(encoding="utf-8"))
        if record.get("sha256") != digest:
            raise BenchmarkBlocked(
                f"{path.name} changed since its provenance was recorded; delete {prov_path.name} only if the new file is intended."
            )
        return record
    record = {
        **SOURCE,
        "file_name": path.name,
        "file_size_bytes": path.stat().st_size,
        "sha256": digest,
        "first_recorded_utc": datetime.now(timezone.utc).isoformat(),
        "acquisition": "Downloaded manually by the project owner from the UCI page; checksum recorded on first use, not compared with a publisher checksum.",
    }
    prov_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return record


def load_and_validate(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Strict schema check; returns the de-duplicated frame and a data-quality summary."""
    frame = pd.read_csv(path)
    frame.columns = frame.columns.str.strip()
    if list(frame.columns) != [*FEATURES, TARGET]:
        raise BenchmarkBlocked(f"Unexpected columns {list(frame.columns)}; expected {[*FEATURES, TARGET]}.")
    if frame.empty:
        raise BenchmarkBlocked("The dataset is empty.")
    for column in FEATURES:
        converted = pd.to_numeric(frame[column], errors="coerce")
        if converted.isna().any():
            raise BenchmarkBlocked(f"Column {column} has {int(converted.isna().sum())} missing or non-numeric values.")
        frame[column] = converted.astype(float)
    frame[TARGET] = frame[TARGET].astype(str).str.strip()
    unknown = sorted(set(frame[TARGET]) - set(LABELS))
    if unknown:
        raise BenchmarkBlocked(f"Unknown RiskLevel values: {unknown}; expected {list(LABELS)}.")
    rows_in = len(frame)
    duplicates = int(frame.duplicated().sum())
    deduped = frame.drop_duplicates().reset_index(drop=True)
    out_of_range = {
        c: int(((deduped[c] < lo) | (deduped[c] > hi)).sum()) for c, (lo, hi) in PLAUSIBLE.items()
    }
    summary = {
        "rows_in_file": rows_in,
        "exact_duplicate_rows_removed": duplicates,
        "rows_used": len(deduped),
        "label_counts_after_dedup": {k: int(v) for k, v in deduped[TARGET].value_counts().reindex(LABELS, fill_value=0).items()},
        "positive_definition": f"{TARGET} == '{POSITIVE}'",
        "values_outside_plausible_range_retained": out_of_range,
        "plausible_ranges_used_for_counting_only": {c: list(r) for c, r in PLAUSIBLE.items()},
        "feature_summary": {
            c: {"min": float(deduped[c].min()), "median": float(deduped[c].median()), "max": float(deduped[c].max()), "unit": UNITS[c]}
            for c in FEATURES
        },
    }
    if deduped[TARGET].eq(POSITIVE).sum() == 0 or deduped[TARGET].ne(POSITIVE).sum() == 0:
        raise BenchmarkBlocked("Both the positive and the negative class are needed.")
    return deduped, summary


def age_band(age: float) -> str:
    for low, high, name in AGE_BANDS:
        if low <= age < high:
            return name
    return "(missing)"


def _split(y: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    from sklearn.model_selection import train_test_split

    index = np.arange(len(y))
    train_val, test = train_test_split(index, test_size=0.2, stratify=y, random_state=seed)
    train, val = train_test_split(train_val, test_size=0.25, stratify=y[train_val], random_state=seed)
    return train, val, test


def _models(y_train: np.ndarray, seed: int) -> dict[str, Any]:
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBClassifier

    positive, negative = int((y_train == 1).sum()), int((y_train == 0).sum())
    return {
        "logistic_regression": Pipeline([
            ("scale", StandardScaler()),
            ("model", LogisticRegression(class_weight="balanced", max_iter=2000, random_state=seed)),
        ]),
        "xgboost": XGBClassifier(
            objective="binary:logistic", eval_metric="logloss", n_estimators=300, max_depth=3,
            learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
            scale_pos_weight=negative / positive, random_state=seed, n_jobs=1,
        ),
    }


def _shap(model_name: str, model: Any, x_train: pd.DataFrame, x_test: pd.DataFrame) -> np.ndarray:
    """Per-record SHAP values for the test rows (one column per feature)."""
    if model_name == "xgboost":
        # XGBoost's built-in exact TreeSHAP (log-odds scale). Used instead of shap.TreeExplainer, which fails
        # to read the model metadata of recent XGBoost releases. The last column is the bias term.
        import xgboost

        contribs = model.get_booster().predict(xgboost.DMatrix(x_test), pred_contribs=True)
        return np.asarray(contribs, dtype=float)[:, :-1]
    import shap

    scaler, linear = model.named_steps["scale"], model.named_steps["model"]
    explainer = shap.LinearExplainer(linear, scaler.transform(x_train))
    values = np.asarray(explainer.shap_values(scaler.transform(x_test)), dtype=float)
    if values.ndim == 3:  # some versions return one array per class
        values = values[..., -1]
    return values


def run_benchmark(
    csv_path: str | Path | None = None,
    *,
    output_root: str | Path | None = None,
    allow_synthetic: bool = False,
    seed: int = SEED,
) -> dict[str, Any]:
    """Train, select a threshold on validation, evaluate once on test, explain and audit by age band."""
    if allow_synthetic:
        if csv_path is None or output_root is None:
            raise BenchmarkBlocked("Synthetic runs need an explicit fixture path and an output folder outside models/.")
        path = Path(csv_path).resolve()
        destination_root = Path(output_root).resolve()
        if destination_root.is_relative_to(OUTPUT_DIR.parent.resolve()):
            raise BenchmarkBlocked("Synthetic benchmark output must not be written under models/.")
        origin, provenance = SYNTHETIC_ORIGIN, {"file_name": path.name, "sha256": _sha256(path), "note": "synthetic test fixture"}
    else:
        path = Path(csv_path).resolve() if csv_path else find_dataset()
        destination_root = Path(output_root).resolve() if output_root else OUTPUT_DIR
        if not destination_root.is_relative_to(OUTPUT_DIR.parent.resolve()):
            raise BenchmarkBlocked("Benchmark artifacts must stay under the ignored models/ folder.")
        origin, provenance = PUBLIC_ORIGIN, record_provenance(path)

    try:
        import joblib  # noqa: F401
        import shap  # noqa: F401
        import sklearn  # noqa: F401
        import xgboost  # noqa: F401
    except ImportError as error:
        raise BenchmarkBlocked(f"Model dependencies unavailable: {error}") from error
    import joblib

    frame, quality = load_and_validate(path)
    x = frame[list(FEATURES)]
    y = frame[TARGET].eq(POSITIVE).astype(int).to_numpy()
    train, val, test = _split(y, seed)
    models = _models(y[train], seed)
    validation: dict[str, dict[str, float]] = {}
    for name, model in models.items():
        model.fit(x.iloc[train], y[train])
        chosen = _select_threshold(y[val], model.predict_proba(x.iloc[val])[:, 1], minimum_precision=MIN_PRECISION)
        validation[name] = chosen
    # Same ordering as src/train.py: F2, then recall, then precision (validation only).
    selected = max(validation, key=lambda n: (validation[n]["validation_f2"], validation[n]["validation_recall"], validation[n]["validation_precision"]))
    model, threshold = models[selected], validation[selected]["threshold"]
    scores = model.predict_proba(x.iloc[test])[:, 1]
    test_metrics = _evaluate_test(y[test], scores, threshold)
    challenger = {
        name: _evaluate_test(y[test], m.predict_proba(x.iloc[test])[:, 1], validation[name]["threshold"])
        for name, m in models.items() if name != selected
    }
    prediction = (scores >= threshold).astype(int)
    ages = x.iloc[test]["Age"].to_numpy()
    fairness = compute_group_metrics(
        y[test], prediction, [age_band(a) for a in ages], min_group_size=30, n_bootstrap=1000, seed=seed,
        expected_groups=[name for _, _, name in AGE_BANDS],
    )
    shap_values = _shap(selected, model, x.iloc[train], x.iloc[test])
    importance = dict(sorted(
        {f: float(np.abs(shap_values[:, i]).mean()) for i, f in enumerate(FEATURES)}.items(),
        key=lambda kv: -kv[1],
    ))

    destination_root.mkdir(parents=True, exist_ok=True)
    run_dir = destination_root / datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%S%fZ")
    run_dir.mkdir(parents=False, exist_ok=False)
    model_path = run_dir / f"{selected}.joblib"
    joblib.dump(model, model_path)
    test_frame = x.iloc[test].reset_index(drop=True).copy()
    test_frame.insert(0, "test_position", np.arange(len(test)))
    test_frame["y_true"] = y[test]
    test_frame["score"] = scores
    test_frame["prediction"] = prediction
    test_frame["age_band"] = [age_band(a) for a in ages]
    for i, feature in enumerate(FEATURES):
        test_frame[f"shap__{feature}"] = shap_values[:, i]
    predictions_path = run_dir / "test_predictions_with_shap.csv"
    test_frame.to_csv(predictions_path, index=False)

    report = {
        "status": "synthetic_software_test" if origin == SYNTHETIC_ORIGIN else "completed_public_benchmark",
        "data_origin": origin,
        "banner": (
            "SYNTHETIC software test only." if origin == SYNTHETIC_ORIGIN else
            "PUBLIC BENCHMARK (UCI, rural Bangladesh) — not NFHS-5, not clinically validated, not for care decisions."
        ),
        "source": provenance,
        "data_quality": quality,
        "split": {
            "method": "stratified random split after removing exact duplicates: 60% train / 20% validation / 20% test",
            "seed": seed,
            "counts": {"train": len(train), "validation": len(val), "test": len(test)},
            "positives": {"train": int(y[train].sum()), "validation": int(y[val].sum()), "test": int(y[test].sum())},
        },
        "features": list(FEATURES),
        "feature_units": UNITS,
        "models": {
            "logistic_regression": "StandardScaler + LogisticRegression(class_weight=balanced)",
            "xgboost": "XGBClassifier(n_estimators=300, max_depth=3, learning_rate=0.05, scale_pos_weight from train only)",
        },
        "validation_model_selection": validation,
        "selected_model": selected,
        "threshold_policy": f"validation only; F2 maximised subject to precision >= {MIN_PRECISION}; ties -> higher threshold (same as src/train.py)",
        "recall_goal": {"value": RECALL_GOAL, "status": "provisional project goal, not a clinical standard",
                        "met_on_validation": validation[selected]["validation_recall"] >= RECALL_GOAL,
                        "met_on_test": test_metrics["recall"] >= RECALL_GOAL},
        "test_metrics": test_metrics,
        "challenger_test_metrics": challenger,
        "calibration": "No post-hoc calibrator fitted; Brier score and quantile calibration curve reported on test.",
        "shap_global_mean_abs": importance,
        "fairness_by_age_band": fairness,
        "artifact_path": model_path.name,
        "artifact_sha256": _sha256(model_path),
        "test_predictions": {"file": predictions_path.name, "sha256": _sha256(predictions_path), "rows": len(test)},
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "software_versions": {
            "python": sys.version.split()[0], "pandas": pd.__version__,
            "scikit_learn": _package_version("scikit-learn"), "xgboost": _package_version("xgboost"),
            "shap": _package_version("shap"),
        },
        "limitations": LIMITATIONS,
    }
    (run_dir / "benchmark_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {**report, "run_directory": str(run_dir)}


def load_latest_benchmark(root: Path = OUTPUT_DIR) -> tuple[dict | None, Path | None]:
    """For the dashboard: newest completed public-benchmark run whose model and predictions match their checksums."""
    if not root.is_dir():
        return None, None
    for run_dir in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True):
        report_path = run_dir / "benchmark_report.json"
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if report.get("status") != "completed_public_benchmark" or report.get("data_origin") != PUBLIC_ORIGIN:
            continue
        model_path = run_dir / str(report.get("artifact_path", ""))
        pred_path = run_dir / str((report.get("test_predictions") or {}).get("file", ""))
        if not (model_path.is_file() and pred_path.is_file()):
            continue
        if _sha256(model_path) != report.get("artifact_sha256") or _sha256(pred_path) != report["test_predictions"].get("sha256"):
            continue
        return report, run_dir
    return None, None


def summary_markdown(report: dict[str, Any]) -> str:
    """Human-readable results, generated from the saved report so no number is transcribed by hand."""
    q, s, m = report["data_quality"], report["split"], report["test_metrics"]
    (tn, fp), (fn, tp) = m["confusion_matrix_labels_0_1"]
    f = lambda v: "n/a" if v is None else f"{v:.3f}"  # noqa: E731
    lines = [
        "# Public benchmark results (UCI Maternal Health Risk)",
        "",
        f"> **{report['banner']}**",
        "",
        "Generated by `python -m src.public_benchmark` from `benchmark_report.json`; do not edit numbers by hand.",
        "",
        f"- Run: `{Path(report.get('run_directory', '')).name}`, trained {report['trained_at_utc'][:19]} UTC, seed {s['seed']}",
        f"- Data: `{report['source'].get('file_name')}` (sha256 `{str(report['source'].get('sha256'))[:16]}…`), "
        f"licence {report['source'].get('licence', '?')}",
        f"- Rows: {q['rows_in_file']} in file, **{q['exact_duplicate_rows_removed']} exact duplicates removed**, {q['rows_used']} used",
        f"- Positive class: {q['positive_definition']} (the dataset's own label); counts {q['label_counts_after_dedup']}",
        f"- Split (stratified): train {s['counts']['train']} / validation {s['counts']['validation']} / test {s['counts']['test']}; "
        f"test positives {s['positives']['test']}",
        "",
        "## Model selection (validation data only)",
        "",
        "| Model | Threshold | Recall | Precision | F2 |",
        "|---|---|---|---|---|",
    ]
    for name, v in report["validation_model_selection"].items():
        lines.append(f"| {name}{' (selected)' if name == report['selected_model'] else ''} | {v['threshold']:.3f} | "
                     f"{v['validation_recall']:.3f} | {v['validation_precision']:.3f} | {v['validation_f2']:.3f} |")
    lines += [
        "",
        f"## Test set (used once) — {report['selected_model']}",
        "",
        "| Recall | Precision | F1 | ROC-AUC | Average precision | Brier |",
        "|---|---|---|---|---|---|",
        f"| {f(m['recall'])} | {f(m['precision'])} | {f(m['f1'])} | {f(m['roc_auc'])} | {f(m['average_precision'])} | {f(m['brier_score'])} |",
        "",
        f"Confusion matrix: TP {tp}, FN {fn}, FP {fp}, TN {tn}. Recall goal {report['recall_goal']['value']:.2f} "
        f"({report['recall_goal']['status']}): {'met' if report['recall_goal']['met_on_test'] else 'not met'} on test.",
        f"With only {s['positives']['test']} positive test cases, these estimates are uncertain.",
        "",
        "Challenger on the same test set: " + "; ".join(
            f"{n} recall {f(v['recall'])}, precision {f(v['precision'])}, ROC-AUC {f(v['roc_auc'])}"
            for n, v in report["challenger_test_metrics"].items()),
        "",
        "## SHAP global importance (mean |SHAP|, test set)",
        "",
        ", ".join(f"{k} {v:.3f}" for k, v in report["shap_global_mean_abs"].items()),
        "",
        "## Fairness by age band (test set)",
        "",
        "| Age band | n | Positives | Recall | FPR | Precision |",
        "|---|---|---|---|---|---|",
    ]
    for g, v in report["fairness_by_age_band"]["groups"].items():
        lines.append(f"| {g} | {v['n']} | {'suppressed' if v['suppressed'] else v['positives']} | {f(v['tpr'])} | {f(v['fpr'])} | {f(v['precision'])} |")
    lines += ["", report["fairness_by_age_band"]["caveat"], "", "## Limitations", ""]
    lines += [f"- {item}" for item in report["limitations"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", nargs="?", type=Path, help="UCI CSV (default: the one in data/raw/public/)")
    args = parser.parse_args(argv)
    try:
        report = run_benchmark(args.csv)
    except BenchmarkBlocked as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    m = report["test_metrics"]
    print(report["banner"])
    print(f"Rows used {report['data_quality']['rows_used']} (duplicates removed {report['data_quality']['exact_duplicate_rows_removed']})")
    print(f"Selected {report['selected_model']} | threshold {m['threshold']:.3f} | test recall {m['recall']:.3f} "
          f"precision {m['precision']:.3f} ROC-AUC {m['roc_auc']:.3f} Brier {m['brier_score']:.3f}")
    print(f"Run folder: {report['run_directory']}")
    summary = config.REPORTS_DIR / "public_benchmark_results.md"
    summary.write_text(summary_markdown(report), encoding="utf-8")
    print(f"Summary: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
