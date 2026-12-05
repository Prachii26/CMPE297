"""Monitoring and drift detection, computed (the design is in docs/mlops/MONITORING.md).

    .\.venv\Scripts\python.exe -m datapact.mlops.monitoring

Treats the 200 validation batches, in order, as a stream of incoming
production batches and computes the three signals the design calls for:

  1. input drift      PSI of every column against the reference, per batch
  2. output drift     the model's alert rate per batch, against a control band
                      set from the first 50 batches (mean + 3 sd of a rolling mean)
  3. score drift      PSI between the HGB score distribution on validation and on
                      the held-out split, from saved scores (no new held-out read)

It also measures how often a pure input-drift alarm (any column PSI > 0.25)
fires on batches that are actually clean. That number is why the design
alerts on the model's output, not on raw PSI.

Writes docs/mlops/drift_report.json and results/figures/16_monitoring.png.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def _psi(a: np.ndarray, b: np.ndarray, bins: int = 10) -> float:
    edges = np.unique(np.quantile(a, np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    p = np.histogram(a, edges)[0] / len(a) + 1e-4
    q = np.histogram(b, edges)[0] / len(b) + 1e-4
    p, q = p / p.sum(), q / q.sum()
    return float(((q - p) * np.log(q / p)).sum())


def compute() -> dict:
    import joblib
    feats = pd.read_parquet(ROOT / "data" / "features" / "val.parquet")
    scores = pd.read_parquet(ROOT / "results" / "val_scores.parquet")
    test_scores = pd.read_parquet(ROOT / "results" / "test_scores.parquet")
    thr = joblib.load(ROOT / "models" / "baselines.joblib")["thresholds"]["hgb"]
    v = feats[["batch_id", "column", "psi", "label"]].merge(scores[["batch_id", "column", "hgb"]], on=["batch_id", "column"])
    order = list(dict.fromkeys(v["batch_id"]))
    per_batch = v.groupby("batch_id", sort=False).agg(
        max_psi=("psi", "max"), alert_rate=("hgb", lambda s: float((s >= thr).mean())),
        n_alerts=("hgb", lambda s: int((s >= thr).sum())), any_defect=("label", "max")).reindex(order).reset_index()
    per_batch["psi_alarm"] = per_batch["max_psi"] > 0.25
    roll = per_batch["alert_rate"].rolling(20, min_periods=5).mean()
    base = roll.iloc[:50].dropna()
    upper = float(base.mean() + 3 * base.std())
    per_batch["rolling_alert_rate"] = roll
    per_batch["out_of_band"] = roll > upper
    clean = per_batch["any_defect"] == 0
    from datapact import schema
    col_drift = (v[v["column"].isin(schema.ORDER)].assign(alarm=lambda d: d["psi"] > 0.25)
                 .groupby("column")["alarm"].mean().sort_values(ascending=False))
    score_psi = _psi(scores["hgb"].to_numpy(), test_scores["hgb"].to_numpy())
    report = {
        "stream": "validation batches in order, standing in for production",
        "n_batches": len(per_batch), "model_threshold": thr,
        "input_drift": {"psi_alarm_rate_all_batches": float(per_batch["psi_alarm"].mean()),
                        "psi_alarm_rate_on_clean_batches": float(per_batch.loc[clean, "psi_alarm"].mean()),
                        "psi_alarm_rate_by_column": col_drift.round(4).to_dict()},
        "output_drift": {"mean_alert_rate": float(per_batch["alert_rate"].mean()), "control_upper": upper,
                         "batches_out_of_band": int(per_batch["out_of_band"].sum()),
                         "model_alert_rate_on_clean_batches": float((per_batch.loc[clean, "n_alerts"] > 0).mean()),
                         "model_alert_rate_on_defective_batches": float((per_batch.loc[~clean, "n_alerts"] > 0).mean())},
        "score_drift": {"psi_val_vs_test_scores": score_psi,
                        "status": "stable" if score_psi < 0.1 else ("watch" if score_psi < 0.25 else "drifted")},
    }
    out = ROOT / "docs" / "mlops" / "drift_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    _figure(per_batch, upper, report)
    return report


def _figure(pb: pd.DataFrame, upper: float, rep: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from datapact import metrics as M
    M._style()
    fig, axes = plt.subplots(2, 1, figsize=(11, 5.8), sharex=True)
    x = np.arange(len(pb))
    ax = axes[0]
    ax.plot(x, pb["max_psi"].clip(upper=5), color=M.NEUTRAL, lw=1.2, label="max column PSI in batch (clipped at 5)")
    hit = pb["any_defect"] == 1
    ax.scatter(x[hit], pb.loc[hit, "max_psi"].clip(upper=5), s=14, color="#e34948", zorder=3, label="batch has a planted defect")
    ax.axhline(0.25, color=M.INK2, ls="--", lw=1)
    ax.text(1, 0.3, "PSI alarm 0.25", fontsize=8, color=M.INK2)
    ax.set_yscale("symlog", linthresh=0.1)
    ax.set_ylim(0, 6)
    ax.set_ylabel("PSI")
    share_clean = rep["input_drift"]["psi_alarm_rate_on_clean_batches"]
    ax.set_title(f"Input drift: a PSI alarm also fires on {share_clean:.0%} of clean batches")
    ax.legend(loc="upper right", fontsize=8)
    ax = axes[1]
    ax.bar(x, pb["alert_rate"], color="#86b6ef", width=0.9, label="model alert rate per batch")
    ax.plot(x, pb["rolling_alert_rate"], color="#2a78d6", label="rolling mean (20 batches)")
    ax.axhline(upper, color=M.INK2, ls="--", lw=1)
    ax.text(1, upper * 1.08, f"control limit {upper:.3f}", fontsize=8, color=M.INK2)
    ax.set_xlabel("Batch in arrival order (validation stream)")
    ax.set_ylabel("Share of columns flagged")
    ax.set_title("Output drift: the model's alert rate stays inside its band")
    ax.legend(loc="upper right", fontsize=8)
    M._save(fig, "16_monitoring.png")
    caps_path = M.FIG / "captions.json"
    caps = json.loads(caps_path.read_text(encoding="utf-8")) if caps_path.exists() else {}
    i = rep["input_drift"]
    o = rep["output_drift"]
    caps["16_monitoring.png"] = (
        f"The monitoring signals computed over the validation stream. Top: a plain PSI alarm (any column above 0.25) fires on "
        f"{i['psi_alarm_rate_on_clean_batches']:.0%} of clean batches, because skewed but healthy batches move PSI too. Bottom: "
        f"the model's alert rate, with a control limit set from the first 50 batches; {o['batches_out_of_band']} batches of "
        f"{rep['n_batches']} fall outside it. The model raises an alert on {o['model_alert_rate_on_clean_batches']:.0%} of clean "
        f"batches and {o['model_alert_rate_on_defective_batches']:.0%} of defective ones, so it is the signal the design pages on.")
    caps_path.write_text(json.dumps(caps, indent=2), encoding="utf-8")


if __name__ == "__main__":
    print(json.dumps(compute(), indent=2)[:1500])
