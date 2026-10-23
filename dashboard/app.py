"""SakhiSetu Dashboard — model evaluation status display.

This dashboard shows the current state of threshold selection and
calibration evaluation. Real metrics are only displayed when a
verified real-data model evaluation bundle exists. When prerequisites
are absent the page shows an explicit blocked-status message.

No fabricated metrics are displayed. No clinical validation is implied.
"""

import json
from pathlib import Path

import streamlit as st

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="SakhiSetu — Model Evaluation Status",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------

st.markdown(
    """
    <style>
    .status-blocked {
        background-color: #fff3cd;
        border-left: 5px solid #ffc107;
        padding: 1rem 1.2rem;
        border-radius: 4px;
        font-size: 0.97rem;
    }
    .status-ready {
        background-color: #d1e7dd;
        border-left: 5px solid #198754;
        padding: 1rem 1.2rem;
        border-radius: 4px;
    }
    .metric-label { font-size: 0.82rem; color: #6c757d; }
    .synthetic-badge {
        background-color: #6c757d;
        color: white;
        padding: 2px 8px;
        border-radius: 3px;
        font-size: 0.78rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Sidebar — navigation
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("SakhiSetu")
    st.caption("Maternal Health Risk Triage — Research Prototype")
    st.markdown("---")
    page = st.radio(
        "Navigation",
        [
            "Overview",
            "District analytics",
            "Triage / review",
            "Explainability",
            "Fairness",
            "What-if",
            "Threshold Evaluation",
            "Calibration",
        ],
        index=0,
    )
    st.markdown("---")
    st.caption(
        "⚠️ Research prototype only. Not a diagnostic tool. "
        "No real NFHS-5 data or validated model is available yet."
    )


# ---------------------------------------------------------------------------
# Helper: discover the most recent real-data evaluation bundle
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODELS_ROOT = PROJECT_ROOT / "models"


def _find_latest_real_evaluation() -> tuple[dict | None, Path | None]:
    """Return (evaluation_dict, run_dir) for the most recent verified real run, or (None, None)."""
    if not MODELS_ROOT.is_dir():
        return None, None
    runs = sorted(MODELS_ROOT.iterdir(), reverse=True)
    for run_dir in runs:
        if not run_dir.is_dir():
            continue
        evaluation_path = run_dir / "evaluation.json"
        if not evaluation_path.is_file():
            continue
        try:
            data = json.loads(evaluation_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (
            data.get("status") == "completed_verified_training"
            and data.get("data_origin") == "verified_cleaned_individual"
        ):
            return data, run_dir
    return None, None


def _find_latest_threshold_provenance(run_dir: Path | None) -> dict | None:
    if run_dir is None:
        return None
    path = run_dir / "threshold_provenance.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _find_latest_calibration_provenance(run_dir: Path | None) -> dict | None:
    if run_dir is None:
        return None
    path = run_dir / "calibration_provenance.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


# ---------------------------------------------------------------------------
# Load evaluation state once per session
# ---------------------------------------------------------------------------

evaluation, run_dir = _find_latest_real_evaluation()
threshold_prov = _find_latest_threshold_provenance(run_dir)
calibration_prov = _find_latest_calibration_provenance(run_dir)
try:
    from src.run_fairness import load_verified_fairness_report
except ImportError:  # dashboard started outside the project root
    load_verified_fairness_report = None
# Only a real audit tied to this exact run (same model and prediction checksums) is ever shown.
fairness_report = load_verified_fairness_report(run_dir, evaluation) if load_verified_fairness_report else None

BLOCKED_MSG = (
    "Threshold tuning and calibration are awaiting authorized NFHS-5 data "
    "and a validated trained model."
)

BLOCKED_PAGES = {
    "District analytics": {
        "needs": "verified individual-level NFHS-5 records with a verified district field, imported "
                 "into DuckDB (see reports/database_design.md). District fact sheets are aggregate-only "
                 "and cannot substitute for individual records.",
        "will_show": "District-level risk-indicator burden and comparisons, computed by the gated SQL "
                     "analytics in sql/.",
    },
    "Triage / review": {
        "needs": "a clinically approved target and a trained, validated model. No such model exists, "
                 "so no woman is given a risk score, band or priority here.",
        "will_show": "A reviewer-facing worklist with each case's model score, recorded danger signs "
                     "and a human decision field. Output would be a triage aid, never a diagnosis.",
    },
    "Explainability": {
        "needs": "a verified trained model bundle and authorized evaluation features. The SHAP helpers in "
                 "src/explain.py exist but no explanation has been generated or stored.",
        "will_show": "Global feature importance and per-case explanations for a real model run.",
    },
    "Fairness": {
        "needs": "a verified model run with predictions, true outcomes and approved group fields "
                 "(for example state/UT, urban/rural, wealth quintile). The computation exists in "
                 "src/fairness.py but has not been run on any real data.",
        "will_show": "Recall, precision and selection rate by group, with group sizes and gaps.",
    },
    "What-if": {
        "needs": "a verified trained model and an approved predictor set. A what-if view of a "
                 "model that does not exist would be invented output, so none is offered.",
        "will_show": "How a model score changes when one input of a single case is altered. Labelled "
                     "**scenario analysis, not causal effect**: it shows how the model responds, "
                     "not what would happen to a woman if a value changed, and it is not clinical advice.",
        "label": "Scenario analysis, not causal effect",
    },
}


def _render_blocked_page(name: str) -> None:
    info = BLOCKED_PAGES[name]
    st.title(name)
    if info.get("label"):
        st.markdown(f"**{info['label']}**")
    st.markdown(
        f'<div class="status-blocked">🔒 <strong>BLOCKED.</strong> This page needs '
        f'{info["needs"]}</div>',
        unsafe_allow_html=True,
    )
    st.markdown("### What will appear here")
    st.markdown(info["will_show"])
    st.caption(
        "No numbers, charts or example cases are shown on this page: nothing is available to "
        "report, and demonstration values would be invented."
    )
    if name == "Fairness":
        try:
            from src.fairness import DEFAULT_MIN_GROUP_SIZE
        except ImportError:  # dashboard started outside the project root
            DEFAULT_MIN_GROUP_SIZE = None
        if DEFAULT_MIN_GROUP_SIZE is not None:
            st.caption(
                "Computation module src/fairness.py is available (software-tested on synthetic "
                f"arrays only). Groups with fewer than {DEFAULT_MIN_GROUP_SIZE} women are suppressed "
                "by default. It produces no output until a verified run supplies its inputs."
            )
        if evaluation is not None:
            st.info(
                "A verified model run exists but has no valid fairness report. Run "
                "`python -m src.run_fairness models/<run_id>` (the run must have saved test "
                "predictions with approved audit group columns).",
                icon="ℹ️",
            )
        return
    if evaluation is not None:
        st.info(
            "A verified model run exists, but this page has not been implemented for it yet.",
            icon="ℹ️",
        )


def _fmt_rate(value) -> str:
    return "—" if value is None else f"{value:.3f}"


def _fmt_ci(ci) -> str:
    return "—" if not ci else f"{ci[0]:.3f}–{ci[1]:.3f}"


def _render_fairness_report(report: dict) -> None:
    st.title("Fairness")
    st.markdown(
        "**Research audit on the held-out test partition — not a certification that the model is fair.**"
    )
    st.markdown(
        f"Run `{report['run_directory']}` · model `{report.get('selected_model')}` · "
        f"validation-selected threshold {report['threshold']:.3f} · "
        f"test records {report['overall']['n']} (positives {report['overall']['positives']})"
    )
    for column, result in report["results"].items():
        st.subheader(f"By {column}")
        rows = []
        for group, r in result["groups"].items():
            rows.append({
                "group": group,
                "n": r["n"],
                "positives": "suppressed" if r["suppressed"] else r["positives"],
                "recall / TPR": _fmt_rate(r["tpr"]), "TPR CI": _fmt_ci(r["ci"]["tpr"]),
                "FPR": _fmt_rate(r["fpr"]), "FPR CI": _fmt_ci(r["ci"]["fpr"]),
                "precision": _fmt_rate(r["precision"]),
                "selection rate": _fmt_rate(r["selection_rate"]),
            })
        st.dataframe(rows, hide_index=True)
        gaps = ", ".join(f"{k} {_fmt_rate(v)}" for k, v in result["absolute_gaps"].items())
        st.markdown(f"Absolute gaps between unsuppressed groups: {gaps}")
        if result["suppressed_groups"]:
            st.caption(
                f"Suppressed (fewer than {result['min_group_size']} records): "
                + ", ".join(result["suppressed_groups"])
            )
        st.caption(result["caveat"])
    st.markdown("### Limitations")
    for item in report.get("limitations", []):
        st.markdown(f"- {item}")


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

if page == "Overview":
    st.title("SakhiSetu — Maternal Health Risk Triage")
    st.markdown(
        """
        **SakhiSetu** is a research prototype exploring responsible, evidence-based
        decision-support for community health workers prioritising follow-up care for
        pregnant women in India.

        This dashboard shows the current state of the modeling pipeline. It will display
        real evaluation results only when:

        - Authorized NFHS-5 Individual Recode data have been obtained and verified.
        - The provisional composite target has been clinically reviewed and approved.
        - A model has been trained on verified data and its evaluation bundle is present.

        Until those prerequisites are met, all metric panels show a blocked status.
        """
    )

    st.markdown("---")
    st.subheader("Current Pipeline Status")

    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Authorized NFHS-5 Data", "Not available", delta=None)
    with col2:
        st.metric("Verified Model Run", "None" if evaluation is None else "Available", delta=None)
    with col3:
        st.metric("Label Clinically Reviewed", "No", delta=None)

    if evaluation is None:
        st.markdown(
            f'<div class="status-blocked">🔒 <strong>Evaluation blocked.</strong> {BLOCKED_MSG}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="status-ready">✅ <strong>Real evaluation available.</strong> '
            f'Run: <code>{run_dir.name}</code></div>',
            unsafe_allow_html=True,
        )

    st.markdown("---")
    st.subheader("Important limitations")
    st.info(
        "SakhiSetu is a research project, not a medical diagnostic tool. "
        "Any future risk output must be reviewed by qualified health professionals "
        "and must not be used to replace clinical judgment or delay care.",
        icon="ℹ️",
    )
    st.warning(
        "The provisional composite target (`high_risk`) is an incomplete research construct. "
        "It is not a validated clinical diagnosis. Model outputs trained on this label "
        "cannot be interpreted as clinical probability of maternal complications.",
        icon="⚠️",
    )

# ---------------------------------------------------------------------------

elif page == "Fairness" and fairness_report is not None:
    _render_fairness_report(fairness_report)

elif page in BLOCKED_PAGES:
    _render_blocked_page(page)

# ---------------------------------------------------------------------------

elif page == "Threshold Evaluation":
    st.title("Threshold Evaluation")

    if evaluation is None or threshold_prov is None:
        st.markdown(
            f'<div class="status-blocked">🔒 <strong>Threshold evaluation blocked.</strong><br>{BLOCKED_MSG}</div>',
            unsafe_allow_html=True,
        )
        st.markdown("### What will appear here")
        st.markdown(
            """
            Once a verified model and threshold provenance file are available, this panel
            will display:

            - **Selected threshold** (chosen from validation data using F2-maximization
              subject to a documented precision floor)
            - **Precision / Recall / F1 / F2** at the selected threshold
            - **Confusion matrix** on the held-out test set
            - **ROC-AUC and Average Precision** (PR-AUC) on the held-out test set
            - **Precision–Recall curve** for the test partition
            - **Leakage note**: threshold was selected on validation data only;
              test set was used once for final evaluation

            A recall target (provisionally 0.70) is a configurable selection policy, not
            an achieved result. No performance figure is assumed or claimed.
            """
        )
    else:
        sweep = threshold_prov.get("threshold_sweep", {})
        selected = sweep.get("selected", {})
        test_eval = threshold_prov.get("test_evaluation")

        st.success(f"Evaluation run: `{run_dir.name}`")
        st.caption(f"Generated: {threshold_prov.get('generated_utc', 'unknown')}")

        st.subheader("Selected threshold (validation data)")
        if not selected:
            st.warning(
                f"No threshold reaches the recall target {sweep.get('min_recall_target')} "
                f"on validation data (best achievable recall at the precision floor: "
                f"{sweep.get('max_recall_at_precision_floor')}). No threshold was selected.",
                icon="⚠️",
            )
        else:
            c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
            c1.metric("Threshold", f"{selected['threshold']:.3f}")
            c2.metric("Precision", f"{selected['precision']:.3f}")
            c3.metric("Recall", f"{selected['recall']:.3f}")
            c4.metric("Specificity", f"{selected.get('specificity', 0):.3f}")
            c5.metric("Balanced acc.", f"{selected.get('balanced_accuracy', 0):.3f}")
            c6.metric("F1", f"{selected['f1']:.3f}")
            c7.metric("F2", f"{selected['f2']:.3f}")

        st.caption(
            f"Selection criterion: {sweep.get('selection_criterion', 'N/A')} | "
            f"Precision floor: {sweep.get('minimum_precision_floor', 'N/A')}"
        )

        identity = threshold_prov.get("model_identity") or {}
        st.caption(
            f"Model: {identity.get('model_name', 'unknown')} | "
            f"artifact SHA-256: {str(identity.get('artifact_sha256', 'unknown'))[:12]}"
        )
        if test_eval:
            st.subheader("Test-set evaluation (applied once)")
            tm = test_eval.get("threshold_metrics", {})
            tc1, tc2, tc3, tc4 = st.columns(4)
            tc1.metric("ROC-AUC", f"{test_eval.get('roc_auc', 'N/A'):.3f}" if test_eval.get("roc_auc") else "N/A")
            tc2.metric("Avg Precision", f"{test_eval.get('average_precision', 'N/A'):.3f}" if test_eval.get("average_precision") else "N/A")
            tc3.metric("Recall (test)", f"{tm.get('recall', 0):.3f}")
            tc4.metric("Precision (test)", f"{tm.get('precision', 0):.3f}")

            cm = [[tm.get("true_negative", 0), tm.get("false_positive", 0)],
                  [tm.get("false_negative", 0), tm.get("true_positive", 0)]]
            import pandas as pd
            cm_df = pd.DataFrame(cm, index=["Actual 0", "Actual 1"], columns=["Predicted 0", "Predicted 1"])
            st.subheader("Confusion matrix (test set)")
            st.dataframe(cm_df)

        st.info(threshold_prov.get("leakage_note", ""), icon="🔒")
        st.warning(
            "These metrics reflect the provisional research target, not a validated "
            "clinical outcome. Do not interpret them as clinical sensitivity/specificity.",
            icon="⚠️",
        )

# ---------------------------------------------------------------------------

elif page == "Calibration":
    st.title("Probability Calibration")

    if evaluation is None or calibration_prov is None:
        st.markdown(
            f'<div class="status-blocked">🔒 <strong>Calibration evaluation blocked.</strong><br>{BLOCKED_MSG}</div>',
            unsafe_allow_html=True,
        )
        st.markdown("### What will appear here")
        st.markdown(
            """
            Once a verified model and calibration provenance file are available, this panel
            will display:

            - **Brier score** (lower is better; 0 = perfect)
            - **Reliability diagram** (fraction of positives vs. mean predicted probability
              per quantile bin, with bin counts)
            - **Clinical probability warning**: a model score is not a clinically validated
              probability of maternal complications (see `src/calibration.py` for a full
              explanation)
            - **Post-hoc calibration status** (if Platt or isotonic calibration was applied
              on validation data)

            Calibration plots are generated only from `data_origin: verified_cleaned_individual`
            partitions; synthetic test outputs are never displayed here.
            """
        )
    else:
        cm = calibration_prov.get("calibration_metrics", {})
        diag = cm.get("reliability_diagram")

        st.success(f"Evaluation run: `{run_dir.name}`")
        st.caption(f"Generated: {calibration_prov.get('generated_utc', 'unknown')}")
        st.caption(f"Partition: {cm.get('partition', 'unknown')}")

        def _fmt(value):
            return f"{value:.4f}" if isinstance(value, (int, float)) else "N/A"

        st.subheader("Calibration metrics")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Brier score", _fmt(cm.get("brier_score")))
        m2.metric("ECE", _fmt(cm.get("expected_calibration_error")))
        m3.metric("Cal. slope", _fmt(cm.get("calibration_slope")))
        m4.metric("Cal. intercept", _fmt(cm.get("calibration_intercept")))
        if not calibration_prov.get("posthoc_calibrator"):
            st.caption("No post-hoc calibrator was fitted; scores are assessed, not recalibrated.")
        st.caption("Lower is better (0 = perfect, 1 = worst). "
                   "Under class imbalance, consider Brier skill score relative to a prevalence baseline.")

        if cm.get("diagram_generated") and diag:
            st.subheader("Reliability diagram")
            import pandas as pd
            diagram_df = pd.DataFrame({
                "Mean predicted probability": diag.get("mean_predicted_probability", []),
                "Fraction of positives": diag.get("fraction_of_positives", []),
                "Bin count": diag.get("bin_counts", []),
            })
            st.dataframe(diagram_df)
            st.caption(
                f"Bins: {diag.get('n_bins')} | Strategy: {diag.get('strategy')} | "
                f"Partition: {diag.get('partition')}"
            )
            st.line_chart(
                diagram_df.set_index("Mean predicted probability")[["Fraction of positives"]],
                use_container_width=True,
            )
            st.caption(
                "A well-calibrated model would follow the diagonal "
                "(mean predicted probability ≈ fraction of positives)."
            )
        else:
            insufficient = cm.get("min_samples_for_diagram", 30)
            st.info(
                f"Reliability diagram not generated: fewer than {insufficient} samples available "
                "in this partition. Brier score is still reported above.",
                icon="ℹ️",
            )

        st.warning(calibration_prov.get("clinical_warning", ""), icon="⚠️")
        st.info(calibration_prov.get("leakage_note", ""), icon="🔒")
