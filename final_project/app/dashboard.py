"""Metrics dashboard (Part 3). Mounted as a page of the demo app, and runnable on its own:

    .\.venv\Scripts\streamlit.exe run app\dashboard.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
FIG = RES / "figures"
LABEL = {"hgb": "HistGradientBoosting", "mlp": "PyTorch MLP", "logreg": "Logistic regression",
         "rules": "Fixed rules", "stats": "KS + PSI", "iforest": "IsolationForest"}

SECTIONS = [
    ("Headline: six approaches", ["01_model_comparison.png", "02_pr_curves.png", "03_roc_curves.png"]),
    ("Operating point", ["04_threshold_sweep.png", "05_confusion_matrix.png", "08_calibration.png"]),
    ("The three failure modes", ["06_per_type.png", "11_failure_mode_scores.png", "07_threshold_cost.png",
                                 "15_threshold_ablation.png", "12_subtle_by_batch_size.png"]),
    ("What the model looks at", ["09_permutation_importance.png"]),
    ("Training", ["10_mlp_learning_curves.png"]),
    ("Drift: reference vs current", ["13_drift_reference_vs_current.png", "14_psi_heatmap.png", "16_monitoring.png"]),
]


def render() -> None:
    if not (RES / "metrics.json").exists():
        st.error("Missing `results/metrics.json`, so there are no metrics to show. Run `python -m datapact.train` "
                 "and `python -m datapact.metrics` first.")
        return
    m = json.loads((RES / "metrics.json").read_text(encoding="utf-8"))
    caps = json.loads((FIG / "captions.json").read_text(encoding="utf-8")) if (FIG / "captions.json").exists() else {}
    base = m["positive_rate"]["test"]
    h = m["held_out"]

    st.header("Model metrics (held-out split)")
    st.caption("Every number here comes from the held-out split, which was read once after all thresholds "
               "and settings were frozen on validation.")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("HGB PR-AUC", f"{h['hgb']['pr_auc']:.3f}", f"{h['hgb']['pr_auc'] - h['rules']['pr_auc']:+.3f} vs rules")
    c2.metric("Random-scorer PR-AUC", f"{base:.3f}", help="Equal to the share of defective column-batches.")
    c3.metric("Precision at threshold", f"{h['hgb']['precision']:.3f}")
    c4.metric("Recall at threshold", f"{h['hgb']['recall']:.3f}")

    table = pd.DataFrame([{"approach": LABEL[a], "PR-AUC": h[a]["pr_auc"], "ROC-AUC": h[a]["roc_auc"],
                           "precision": h[a]["precision"], "recall": h[a]["recall"], "F1": h[a]["f1"],
                           "false alarms": h[a]["flagged"] - round(h[a]["precision"] * h[a]["flagged"])}
                          for a in LABEL]).sort_values("PR-AUC", ascending=False)
    st.dataframe(table.style.format({k: "{:.3f}" for k in ("PR-AUC", "ROC-AUC", "precision", "recall", "F1")}),
                 hide_index=True, width="stretch")

    st.subheader("Per defect type (HGB)")
    rows = []
    for t, v in h["hgb"]["pr_auc_by_type"].items():
        rows.append({"defect type": t.replace("_", " "), "PR-AUC vs clean": v["pr_auc"],
                     "recall at global threshold": h["hgb"]["recall_by_type"][t], "cases": v["n"]})
    st.dataframe(pd.DataFrame(rows).sort_values("PR-AUC vs clean").style.format(
        {"PR-AUC vs clean": "{:.3f}", "recall at global threshold": "{:.2f}"}), hide_index=True,
        width="stretch")
    st.caption("When PR-AUC and recall move together, the model cannot rank that type; a low recall with a high "
               "PR-AUC would instead mean the global threshold is wrong for it. Every type here is the first kind.")

    for title, names in SECTIONS:
        st.subheader(title)
        for name in names:
            if not (FIG / name).exists():
                st.error(f"Missing figure `results/figures/{name}`. Run `python -m datapact.metrics` to rebuild it.")
                continue
            st.image(str(FIG / name), width="stretch")
            if name in caps:
                st.caption(caps[name])


if __name__ == "__main__":
    st.set_page_config(page_title="DataPact metrics", layout="wide")
    render()
