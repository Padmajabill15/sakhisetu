"""Train baseline Logistic Regression and XGBoost only from approved inputs.

The real-data workflow is deliberately blocked until a separately reviewed
approval manifest defines the target, prediction-time predictors, and geographic
split group. Synthetic runs are software tests, never SakhiSetu performance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src import config
from src.features import (
    FeatureError,
    FeatureSpec,
    VerifiedCleanedData,
    build_predictive_features,
    load_verified_cleaned_data,
)


class TrainingBlocked(RuntimeError):
    """Training prerequisites are missing, unapproved, or contradicted by data."""


@dataclass(frozen=True)
class TrainingPlan:
    approval_status: str
    approval_reference: str
    approved_by: str
    prediction_time: str
    target_column: str
    positive_label: str
    negative_label: str
    label_definition_reference: str
    label_is_complete: bool
    label_is_clinically_reviewed: bool
    group_column: str
    group_type: str
    group_definition_reference: str
    features: tuple[FeatureSpec, ...]
    min_precision_for_threshold: float
    random_seed: int
    test_fraction: float = 0.20
    validation_fraction_of_remaining: float = 0.25
    allow_synthetic_test: bool = False
    # Optional recall target (e.g. 0.70, provisional). When set, the threshold is the
    # highest-precision one reaching this validation recall; otherwise F2 is maximized.
    min_recall_target: float | None = None
    # Optional approved audit-only group fields (e.g. urban/rural, wealth quintile). They are saved
    # with the test predictions for the fairness audit (src/run_fairness.py) and never used as predictors.
    audit_group_columns: tuple[str, ...] = ()


def load_training_plan(path: str | Path) -> TrainingPlan:
    plan_path = Path(path).expanduser().resolve()
    if not plan_path.is_file():
        raise TrainingBlocked(
            f"Training approval manifest not found: {plan_path}. The feature/label specification "
            "has not been approved; no model was trained."
        )
    try:
        raw = json.loads(plan_path.read_text(encoding="utf-8"))
        features = tuple(FeatureSpec(**item) for item in raw.pop("features"))
        if "audit_group_columns" in raw:
            if not isinstance(raw["audit_group_columns"], list):
                raise TypeError("audit_group_columns must be a list of column names")
            raw["audit_group_columns"] = tuple(raw["audit_group_columns"])
        plan = TrainingPlan(features=features, **raw)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise TrainingBlocked(f"Invalid training approval manifest: {error}") from error
    _validate_plan(plan)
    return plan


def _validate_plan(plan: TrainingPlan) -> None:
    required_text = {
        "approval_reference": plan.approval_reference,
        "approved_by": plan.approved_by,
        "prediction_time": plan.prediction_time,
        "target_column": plan.target_column,
        "label_definition_reference": plan.label_definition_reference,
        "group_column": plan.group_column,
        "group_definition_reference": plan.group_definition_reference,
    }
    if plan.approval_status != "approved":
        raise TrainingBlocked("Training plan is not explicitly approved; no model was trained.")
    if not plan.label_is_complete or not plan.label_is_clinically_reviewed:
        raise TrainingBlocked(
            "Training requires a complete, clinically reviewed target definition. "
            "The current provisional label is incomplete and unvalidated."
        )
    if any(not str(value).strip() for value in required_text.values()):
        raise TrainingBlocked("Training approval manifest has blank approval, target, prediction-time, or split evidence.")
    if plan.group_type not in {"state", "union_territory"}:
        raise TrainingBlocked("Split group must be a verified state/union-territory identifier.")
    if not plan.features:
        raise TrainingBlocked("No approved predictors are specified; refusing to train.")
    if plan.target_column == plan.group_column:
        raise TrainingBlocked("Target and geographic split-group columns must differ.")
    if not (0 <= plan.min_precision_for_threshold <= 1):
        raise TrainingBlocked("min_precision_for_threshold must be between 0 and 1.")
    if plan.min_recall_target is not None and not (0 <= plan.min_recall_target <= 1):
        raise TrainingBlocked("min_recall_target must be between 0 and 1.")
    if not (0 < plan.test_fraction < 0.5 and 0 < plan.validation_fraction_of_remaining < 0.5):
        raise TrainingBlocked("Train/validation/test fractions are invalid.")
    feature_names = {feature.source_column for feature in plan.features}
    if plan.target_column in feature_names or plan.group_column in feature_names:
        raise TrainingBlocked("Target and geographic split group must not be included as predictors.")
    audit = tuple(plan.audit_group_columns)
    if any(not isinstance(column, str) or not column.strip() for column in audit) or len(set(audit)) != len(audit):
        raise TrainingBlocked("audit_group_columns must be distinct, non-blank column names.")
    if plan.target_column in audit:
        raise TrainingBlocked("The target must not be an audit group column.")
    if feature_names & set(audit):
        raise TrainingBlocked("Audit group columns are for the fairness audit only and must not be predictors.")
    if any(feature.provenance_status != "verified" for feature in plan.features):
        if not plan.allow_synthetic_test:
            raise TrainingBlocked("Unverified or synthetic feature definitions are not allowed for real training.")


def _label_target(series: pd.Series, plan: TrainingPlan) -> pd.Series:
    labels: list[float] = []
    unknown_values: set[str] = set()
    for value in series:
        if pd.isna(value):
            labels.append(np.nan)
        elif _canonical_label(value) == _canonical_label(plan.positive_label):
            labels.append(1.0)
        elif _canonical_label(value) == _canonical_label(plan.negative_label):
            labels.append(0.0)
        else:
            unknown_values.add(str(value))
            labels.append(np.nan)
    if unknown_values:
        raise TrainingBlocked(
            "Target contains undocumented values; no coercion performed: "
            + ", ".join(sorted(unknown_values)[:10])
        )
    return pd.Series(labels, index=series.index, dtype="float64")


def _canonical_label(value: Any) -> str:
    if isinstance(value, (int, float, np.integer, np.floating)) and not pd.isna(value):
        numeric = float(value)
        return str(int(numeric)) if numeric.is_integer() else format(numeric, ".15g")
    return str(value).strip()


def _split_by_group(
    labels: pd.Series,
    groups: pd.Series,
    *,
    random_seed: int,
    test_fraction: float,
    validation_fraction_of_remaining: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    try:
        from sklearn.model_selection import GroupShuffleSplit
    except ImportError as error:
        raise TrainingBlocked("scikit-learn is required for group-based splitting.") from error

    if groups.isna().any():
        raise TrainingBlocked("Geographic split group contains missing values; no rows were silently dropped.")
    if groups.nunique() < 3:
        raise TrainingBlocked("At least three distinct state/UT groups are required for train/validation/test splits.")
    indices = np.arange(len(labels))
    groups_array = groups.astype(str).to_numpy()
    y = labels.to_numpy(dtype=int)
    test_splitter = GroupShuffleSplit(n_splits=100, test_size=test_fraction, random_state=random_seed)
    for candidate_seed, (train_validation_indices, test_indices) in enumerate(
        test_splitter.split(indices, y, groups_array)
    ):
        train_validation_groups = groups_array[train_validation_indices]
        validation_splitter = GroupShuffleSplit(
            n_splits=50,
            test_size=validation_fraction_of_remaining,
            random_state=random_seed + candidate_seed + 1,
        )
        for train_relative, validation_relative in validation_splitter.split(
            train_validation_indices,
            y[train_validation_indices],
            train_validation_groups,
        ):
            train_indices = train_validation_indices[train_relative]
            validation_indices = train_validation_indices[validation_relative]
            if all(np.unique(y[split]).size == 2 for split in (train_indices, validation_indices, test_indices)):
                train_groups = set(groups_array[train_indices])
                validation_groups = set(groups_array[validation_indices])
                test_groups = set(groups_array[test_indices])
                if not (train_groups & validation_groups or train_groups & test_groups or validation_groups & test_groups):
                    return train_indices, validation_indices, test_indices, random_seed
    raise TrainingBlocked(
        "Could not create deterministic state/UT-disjoint train/validation/test partitions with both classes "
        "in every partition. Review group counts and label prevalence; no fallback row-random split is used."
    )


def _build_preprocessor(feature_specs: tuple[FeatureSpec, ...], transformed_columns: list[str]):
    try:
        from sklearn.compose import ColumnTransformer
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except ImportError as error:
        raise TrainingBlocked("scikit-learn is required for preprocessing.") from error

    numeric_columns = [spec.source_column for spec in feature_specs if spec.kind == "numeric"]
    numeric_set = set(numeric_columns)
    categorical_indicator_columns = [name for name in transformed_columns if name not in numeric_set]
    transformers: list[tuple[str, Any, list[str]]] = []
    if numeric_columns:
        numeric_pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
                ("scaler", StandardScaler()),
            ]
        )
        transformers.append(("numeric", numeric_pipeline, numeric_columns))
    if categorical_indicator_columns:
        indicator_pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="most_frequent", add_indicator=True)),
            ]
        )
        transformers.append(("categorical_indicators", indicator_pipeline, categorical_indicator_columns))
    if not transformers:
        raise TrainingBlocked("No supported predictor transformations were specified.")
    return ColumnTransformer(transformers=transformers, remainder="drop")


def _select_threshold(
    y_validation: np.ndarray,
    probabilities: np.ndarray,
    *,
    minimum_precision: float,
    minimum_recall: float | None = None,
) -> dict[str, float]:
    """Select a validation threshold: F2-maximizing under the precision floor, or the
    highest-precision threshold reaching *minimum_recall* when a recall target is set."""
    if minimum_recall is not None:
        from src.evaluate_threshold import EvaluationBlocked, sweep_thresholds

        try:
            sweep = sweep_thresholds(
                y_validation,
                probabilities,
                minimum_precision=minimum_precision,
                min_recall=minimum_recall,
                data_origin="verified_cleaned_individual",
            )
        except EvaluationBlocked as error:
            raise TrainingBlocked(f"Threshold selection blocked: {error}") from error
        if sweep.selected is None:
            raise TrainingBlocked(
                f"No validation threshold reaches the recall target {minimum_recall:.2f} "
                f"(best achievable {sweep.max_recall_at_precision_floor:.3f}); "
                "trade-off review is required and no model was selected."
            )
        chosen = sweep.selected
        return {
            "threshold": chosen.threshold,
            "validation_f2": chosen.f2,
            "validation_recall": chosen.recall,
            "validation_precision": chosen.precision,
        }
    try:
        from sklearn.metrics import fbeta_score, precision_score, recall_score
    except ImportError as error:
        raise TrainingBlocked("scikit-learn is required for threshold selection.") from error
    candidates = np.unique(np.concatenate(([0.0, 1.0], probabilities)))
    valid: list[tuple[float, float, float, float]] = []
    for threshold in candidates:
        predictions = probabilities >= threshold
        precision = precision_score(y_validation, predictions, zero_division=0)
        recall = recall_score(y_validation, predictions, zero_division=0)
        f2 = fbeta_score(y_validation, predictions, beta=2, zero_division=0)
        if precision >= minimum_precision:
            valid.append((f2, recall, precision, float(threshold)))
    if not valid:
        raise TrainingBlocked(
            "No validation threshold meets the approved precision floor; no model can be selected without trade-off review."
        )
    best = max(valid, key=lambda item: (item[0], item[1], item[2], item[3]))
    return {"threshold": best[3], "validation_f2": best[0], "validation_recall": best[1], "validation_precision": best[2]}


def _evaluate_test(y_test: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict[str, Any]:
    from sklearn.calibration import calibration_curve
    from sklearn.metrics import (
        average_precision_score,
        brier_score_loss,
        confusion_matrix,
        f1_score,
        precision_score,
        recall_score,
        roc_auc_score,
    )

    prediction = probabilities >= threshold
    has_both = np.unique(y_test).size == 2
    calibration_actual, calibration_predicted = calibration_curve(
        y_test, probabilities, n_bins=min(5, max(2, len(y_test) // 5)), strategy="quantile"
    ) if np.unique(y_test).size == 2 else (np.array([]), np.array([]))
    return {
        "roc_auc": float(roc_auc_score(y_test, probabilities)) if has_both else None,
        "average_precision": float(average_precision_score(y_test, probabilities)) if has_both else None,
        "recall": float(recall_score(y_test, prediction, zero_division=0)),
        "precision": float(precision_score(y_test, prediction, zero_division=0)),
        "f1": float(f1_score(y_test, prediction, zero_division=0)),
        "brier_score": float(brier_score_loss(y_test, probabilities)),
        "calibration_curve_quantile_bins": {
            "fraction_positive": calibration_actual.tolist(),
            "mean_predicted_probability": calibration_predicted.tolist(),
        },
        "confusion_matrix_labels_0_1": confusion_matrix(y_test, prediction, labels=[0, 1]).tolist(),
        "threshold": float(threshold),
        "test_has_both_classes": bool(has_both),
    }


def train_baselines(
    data_path: str | Path,
    approval_path: str | Path,
    *,
    output_root: str | Path | None = None,
    project_root: str | Path = config.PROJECT_ROOT,
    allow_synthetic_test: bool = False,
) -> dict[str, Any]:
    """Fit Logistic Regression and XGBoost after approval/data readiness gates.

    Model selection and threshold choice use validation data only. The test set is
    evaluated once after selection. Fitted estimators and JSON metadata are written
    to a new ignored models/ run folder only after successful evaluation.
    """
    plan = load_training_plan(approval_path)
    root = Path(project_root).expanduser().resolve()
    if plan.allow_synthetic_test and not allow_synthetic_test:
        raise TrainingBlocked("The approval manifest describes a synthetic test; explicit test opt-in is required.")
    if allow_synthetic_test and not plan.allow_synthetic_test:
        raise TrainingBlocked("Test opt-in requires a manifest explicitly labelled synthetic_test.")
    if not plan.allow_synthetic_test and not plan.label_is_clinically_reviewed:
        raise TrainingBlocked("Real-data training requires clinical label review.")

    columns = list(dict.fromkeys(
        [plan.target_column, plan.group_column, *plan.audit_group_columns, *(spec.source_column for spec in plan.features)]
    ))
    try:
        verified = load_verified_cleaned_data(
            data_path,
            columns=columns,
            project_root=root,
            allow_test_fixtures=allow_synthetic_test,
        )
    except FeatureError as error:
        raise TrainingBlocked(f"Verified training input unavailable: {error}") from error
    if verified.data_origin == "synthetic_test_fixture" and not allow_synthetic_test:
        raise TrainingBlocked("Real-data training refuses synthetic fixtures.")
    if verified.data_origin == "verified_cleaned_individual" and plan.allow_synthetic_test:
        raise TrainingBlocked("Synthetic test manifest cannot authorize training on a real data origin.")

    frame = verified.frame
    if plan.target_column not in frame or plan.group_column not in frame:
        raise TrainingBlocked("Approved target or geographic group column is missing.")
    missing_audit = [column for column in plan.audit_group_columns if column not in frame]
    if missing_audit:
        raise TrainingBlocked(f"Approved audit group columns are missing: {', '.join(missing_audit)}")
    y_all = _label_target(frame[plan.target_column], plan)
    known = y_all.notna()
    excluded_unknown_labels = int((~known).sum())
    if known.sum() == 0:
        raise TrainingBlocked("No known target labels are available; no model was trained.")
    labelled_frame = frame.loc[known].copy()
    labels = y_all.loc[known].astype(int)
    groups = labelled_frame[plan.group_column]
    if set(labels.unique()) != {0, 1}:
        raise TrainingBlocked("A complete target with both approved classes is required; no model was trained.")

    feature_data = VerifiedCleanedData(
        frame=labelled_frame,
        source_path=verified.source_path,
        source_sha256=verified.source_sha256,
        expected_v000_value=verified.expected_v000_value,
        data_origin=verified.data_origin,
    )
    try:
        features = build_predictive_features(
            feature_data,
            plan.features,
            allow_test_fixtures=allow_synthetic_test,
        )
    except FeatureError as error:
        raise TrainingBlocked(f"Predictor specification is not ready: {error}") from error
    if features.columns.empty:
        raise TrainingBlocked("Feature matrix has no columns; no model was trained.")

    train_indices, validation_indices, test_indices, split_seed = _split_by_group(
        labels,
        groups,
        random_seed=plan.random_seed,
        test_fraction=plan.test_fraction,
        validation_fraction_of_remaining=plan.validation_fraction_of_remaining,
    )
    y_train = labels.iloc[train_indices].to_numpy(dtype=int)
    y_validation = labels.iloc[validation_indices].to_numpy(dtype=int)
    y_test = labels.iloc[test_indices].to_numpy(dtype=int)
    x_train = features.iloc[train_indices]
    x_validation = features.iloc[validation_indices]
    x_test = features.iloc[test_indices]
    empty_training_columns = [name for name in x_train.columns if x_train[name].isna().all()]
    if empty_training_columns:
        raise TrainingBlocked(
            "Predictors are entirely missing in the training partition: "
            + ", ".join(empty_training_columns)
        )

    try:
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import Pipeline
        from xgboost import XGBClassifier
    except ImportError as error:
        raise TrainingBlocked(f"Model dependencies unavailable in this environment: {error}") from error

    positive = int((y_train == 1).sum())
    negative = int((y_train == 0).sum())
    if positive == 0 or negative == 0:
        raise TrainingBlocked("Training partition must contain both classes for training-only imbalance handling.")
    scale_pos_weight = negative / positive
    model_factories = {
        "logistic_regression": lambda: LogisticRegression(
            class_weight="balanced", max_iter=2000, random_state=plan.random_seed
        ),
        "xgboost": lambda: XGBClassifier(
            objective="binary:logistic",
            eval_metric="logloss",
            n_estimators=300,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            scale_pos_weight=scale_pos_weight,
            random_state=plan.random_seed,
            n_jobs=1,
        ),
    }
    fitted: dict[str, Any] = {}
    validation_results: dict[str, dict[str, float]] = {}
    for model_name, factory in model_factories.items():
        model = Pipeline(
            [
                ("preprocess", _build_preprocessor(plan.features, list(features.columns))),
                ("classifier", factory()),
            ]
        )
        model.fit(x_train, y_train)
        probabilities = model.predict_proba(x_validation)[:, 1]
        selected_threshold = _select_threshold(
            y_validation,
            probabilities,
            minimum_precision=plan.min_precision_for_threshold,
            **({"minimum_recall": plan.min_recall_target} if plan.min_recall_target is not None else {}),
        )
        fitted[model_name] = model
        validation_results[model_name] = selected_threshold

    selected_name = max(
        validation_results,
        key=lambda name: (
            validation_results[name]["validation_f2"],
            validation_results[name]["validation_recall"],
            validation_results[name]["validation_precision"],
        ),
    )
    selected_model = fitted[selected_name]
    selected_threshold = validation_results[selected_name]["threshold"]
    test_probabilities = selected_model.predict_proba(x_test)[:, 1]
    test_metrics = _evaluate_test(y_test, test_probabilities, selected_threshold)

    group_values = labelled_frame[plan.group_column].astype(str)
    group_split = {
        "method": "two-stage GroupShuffleSplit with disjoint state/UT groups",
        "group_column": plan.group_column,
        "group_type": plan.group_type,
        "group_definition_reference": plan.group_definition_reference,
        "train_groups": sorted(set(group_values.iloc[train_indices])),
        "validation_groups": sorted(set(group_values.iloc[validation_indices])),
        "test_groups": sorted(set(group_values.iloc[test_indices])),
        "seed": split_seed,
        "limitations": (
            "Holding out states/UTs tests geographic distribution shift but does not prove absence of all geographic leakage. "
            "Nearby or related places, survey clusters, weighting design, and unmeasured transportability remain concerns."
        ),
    }
    model = fitted[selected_name]
    try:
        import joblib
    except ImportError as error:
        raise TrainingBlocked("joblib is required to save fitted scikit-learn pipelines.") from error

    if verified.data_origin == "synthetic_test_fixture":
        destination_root = Path(output_root).expanduser().resolve() if output_root else root / "test_artifacts"
        if not allow_synthetic_test:
            raise TrainingBlocked("Synthetic training is test-only and requires explicit opt-in.")
        if destination_root.is_relative_to((root / "models").resolve()) or destination_root.is_relative_to((root / "reports").resolve()):
            raise TrainingBlocked("Synthetic training artifacts must not be written under production models/ or reports/.")
        data_origin = "synthetic_test_fixture"
    else:
        destination_root = Path(output_root).expanduser().resolve() if output_root else root / "models"
        if not destination_root.is_relative_to((root / "models").resolve()):
            raise TrainingBlocked("Real model artifacts must remain under the ignored project models/ directory.")
        data_origin = "verified_cleaned_individual"
    destination_root.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%S%fZ")
    run_directory = destination_root / run_id
    run_directory.mkdir(parents=False, exist_ok=False)
    model_path = run_directory / f"{selected_name}.joblib"
    joblib.dump(model, model_path)

    # Per-record test predictions for the fairness audit. Positions only (no survey identifiers);
    # audit fields are sensitive and stay in the ignored local run folder.
    predictions_path = run_directory / "test_predictions.csv"
    test_rows = labelled_frame.iloc[test_indices]
    predictions_frame = pd.DataFrame(
        {
            "test_position": np.arange(len(test_indices)),
            "y_true": np.asarray(y_test, dtype=int),
            "score": np.asarray(test_probabilities, dtype=float),
            "prediction": (np.asarray(test_probabilities) >= selected_threshold).astype(int),
        }
    )
    for column in plan.audit_group_columns:
        predictions_frame[f"audit__{column}"] = [
            "(missing)" if pd.isna(value) else str(value) for value in test_rows[column]
        ]
    predictions_frame.to_csv(predictions_path, index=False)

    report = {
        "status": "synthetic_software_test" if data_origin == "synthetic_test_fixture" else "completed_verified_training",
        "data_origin": data_origin,
        "synthetic_warning": "Synthetic software test only; metrics are not SakhiSetu/NFHS findings." if data_origin == "synthetic_test_fixture" else None,
        "source_filename": verified.source_path.name,
        "source_sha256": verified.source_sha256,
        "raw_source_filename": verified.raw_source_filename,
        "raw_source_sha256": verified.raw_source_sha256,
        "expected_v000_value": verified.expected_v000_value,
        "approval_reference": plan.approval_reference,
        "approved_by": plan.approved_by,
        "prediction_time": plan.prediction_time,
        "label_definition_reference": plan.label_definition_reference,
        "label_is_provisional_research_target": True,
        "label_prevalence_known_records": float(labels.mean()),
        "known_label_record_count": int(len(labels)),
        "unknown_label_exclusions": excluded_unknown_labels,
        "split_record_counts": {
            "train": int(len(train_indices)),
            "validation": int(len(validation_indices)),
            "test": int(len(test_indices)),
        },
        "split_method": group_split,
        "model_configurations": {
            "logistic_regression": {"class_weight": "balanced", "max_iter": 2000, "random_seed": plan.random_seed},
            "xgboost": {"n_estimators": 300, "max_depth": 3, "learning_rate": 0.05, "scale_pos_weight_train_only": scale_pos_weight, "random_seed": plan.random_seed},
        },
        "validation_model_selection": validation_results,
        "selected_model": selected_name,
        "selected_threshold_source": "validation data only; F2 maximized subject to approved minimum precision",
        "test_metrics": test_metrics,
        "feature_schema": {
            "specifications": [asdict(spec) for spec in plan.features],
            "transformed_columns": list(features.columns),
            "preprocessing_fit_scope": "training partition only",
        },
        "artifact_path": str(model_path.relative_to(destination_root)),
        "artifact_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
        "test_predictions": {
            "file": predictions_path.name,
            "sha256": hashlib.sha256(predictions_path.read_bytes()).hexdigest(),
            "rows": int(len(predictions_frame)),
            "audit_group_columns": list(plan.audit_group_columns),
            "contents": "test-partition position, true label, model score, thresholded prediction and audit-only group fields; no survey identifiers",
            "sensitivity": "per-record audit attributes; keep in the ignored local run folder and do not share",
        },
        "training_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "software_versions": {
            "python": sys.version.split()[0],
            "pandas": pd.__version__,
            "scikit_learn": _package_version("scikit-learn"),
            "xgboost": _package_version("xgboost"),
        },
        "limitations": [
            "Provisional risk target is not a diagnosis or validated clinical standard.",
            "This model does not predict maternal death or establish causal effects.",
            "A state/UT holdout does not eliminate every source of geographic leakage or distribution shift.",
            "External clinical, data-governance, calibration, and transportability review remain necessary.",
        ],
    }
    report_path = run_directory / "evaluation.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _write_threshold_and_calibration_artifacts(
        run_directory,
        report=report,
        plan=plan,
        group_split=group_split,
        y_validation=y_validation,
        validation_probabilities=selected_model.predict_proba(x_validation)[:, 1],
        y_test=y_test,
        test_probabilities=test_probabilities,
        allow_synthetic=allow_synthetic_test,
    )
    return report


def _write_threshold_and_calibration_artifacts(
    run_directory: Path,
    *,
    report: dict[str, Any],
    plan: TrainingPlan,
    group_split: dict[str, Any],
    y_validation: np.ndarray,
    validation_probabilities: np.ndarray,
    y_test: np.ndarray,
    test_probabilities: np.ndarray,
    allow_synthetic: bool,
) -> None:
    """Write threshold_provenance.json and calibration_provenance.json (Step 8).

    The threshold is re-derived from validation data only and must equal the one
    chosen during training; the test set is evaluated once at that threshold.
    No post-hoc calibrator is fitted here: this workflow has no dedicated
    calibration partition, so scores are assessed but not recalibrated.
    """
    from src.calibration import CalibrationBlocked, assess_calibration, check_partition_separation, save_calibration_provenance
    from src.evaluate_threshold import EvaluationBlocked, evaluate_on_test, save_threshold_provenance, sweep_thresholds

    origin = report["data_origin"]
    identity = {
        "model_name": report["selected_model"],
        "artifact_path": report["artifact_path"],
        "artifact_sha256": report["artifact_sha256"],
        "source_sha256": report["source_sha256"],
        "training_timestamp_utc": report["training_timestamp_utc"],
    }
    split_provenance = {
        "train_groups": group_split["train_groups"],
        "validation_groups": group_split["validation_groups"],
        "test_groups": group_split["test_groups"],
        "method": group_split["method"],
        "seed": group_split["seed"],
    }
    check_partition_separation(calibrator_fit=None, threshold_selection="validation")
    try:
        sweep = sweep_thresholds(
            y_validation,
            validation_probabilities,
            minimum_precision=plan.min_precision_for_threshold,
            min_recall=plan.min_recall_target,
            data_origin=origin,
            allow_synthetic=allow_synthetic,
        )
        test_eval = None
        if sweep.selected is not None:
            try:
                test_eval = evaluate_on_test(
                    y_test, test_probabilities, threshold=sweep.selected.threshold,
                    data_origin=origin, allow_synthetic=allow_synthetic,
                )
            except EvaluationBlocked:
                test_eval = None  # e.g. single-class test partition; reported as absent
        save_threshold_provenance(
            sweep, test_eval, run_directory / "threshold_provenance.json",
            model_identity=identity, split_provenance=split_provenance,
        )
    except EvaluationBlocked as error:
        raise TrainingBlocked(f"Could not write threshold provenance: {error}") from error

    kwargs = {"data_origin": origin, "allow_synthetic": allow_synthetic}
    validation_metrics = assess_calibration(y_validation, validation_probabilities, partition="validation", **kwargs)
    try:
        primary = assess_calibration(y_test, test_probabilities, partition="test", **kwargs)
    except CalibrationBlocked:
        primary = validation_metrics  # test partition unusable (single class)
    save_calibration_provenance(
        primary, run_directory / "calibration_provenance.json",
        validation_metrics=validation_metrics, model_identity=identity,
    )


def _package_version(package_name: str) -> str:
    from importlib import metadata

    try:
        return metadata.version(package_name)
    except metadata.PackageNotFoundError:
        return "not installed"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="Verified cleaned .dta file under data/processed/")
    parser.add_argument("--approval", type=Path, required=True, help="Reviewed training approval manifest JSON")
    parser.add_argument("--output-root", type=Path, help="Real outputs must be under models/; tests must use an external temp directory")
    arguments = parser.parse_args()
    try:
        report = train_baselines(
            arguments.data,
            arguments.approval,
            output_root=arguments.output_root,
        )
        print(json.dumps({"status": report["status"], "selected_model": report["selected_model"], "artifact": report["artifact_path"]}, indent=2))
        return 0
    except TrainingBlocked as error:
        print(f"BLOCKED: {error}")
        print("No training run or performance report was created.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
