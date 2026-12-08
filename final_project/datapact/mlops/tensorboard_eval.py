"""Evaluation dashboards in TensorBoard for all six approaches.

    .\.venv\Scripts\python.exe -m datapact.mlops.tensorboard_eval
    .\.venv\Scripts\tensorboard.exe --logdir runs

The MLP's training curves are logged while it trains (runs/mlp). This module adds the evaluation side
under runs/eval/<approach>: PR curves on validation and on the held-out split, the held-out metrics as
scalars, HGB's PR-AUC per defect type, and a summary table in the Text tab.

It reads the scores that datapact.train already saved (results/val_scores.parquet and
results/test_scores.parquet), so it never loads the held-out split again and adds no ledger entry.
TensorBoard's PR curve needs scores in [0, 1]. The rules, KS + PSI and IsolationForest scores are not
probabilities, so they are rank-transformed first. That keeps their order, and a PR curve depends only on
the order of the scores.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"
OUT = ROOT / "runs" / "eval"
APPROACHES = ["hgb", "mlp", "logreg", "rules", "stats", "iforest"]
PROBABILISTIC = {"hgb", "mlp", "logreg"}
THRESHOLDS = 201


def _unit(scores: pd.Series, name: str) -> np.ndarray:
    s = scores.to_numpy(dtype=float)
    if name in PROBABILISTIC:
        return np.clip(s, 0.0, 1.0)
    return scores.rank(pct=True, method="average").to_numpy(dtype=float)


def main() -> Path:
    from torch.utils.tensorboard import SummaryWriter

    m = json.loads((RES / "metrics.json").read_text(encoding="utf-8"))
    held = m["held_out"]
    frames = {"validation": pd.read_parquet(RES / "val_scores.parquet"),
              "held_out": pd.read_parquet(RES / "test_scores.parquet")}
    if OUT.exists():
        shutil.rmtree(OUT)   # one clean set of event files per run, so TensorBoard never shows stale curves
    rows = []
    for a in APPROACHES:
        w = SummaryWriter(str(OUT / a))
        for split, f in frames.items():
            if a in f.columns:
                w.add_pr_curve(f"{split}/pr_curve", f["label"].to_numpy(dtype=int), _unit(f[a], a), 0,
                               num_thresholds=THRESHOLDS)
        for k in ("pr_auc", "roc_auc", "precision", "recall", "f1"):
            w.add_scalar(f"held_out/{k}", held[a][k], 0)
        if a == "hgb":
            for t, v in held[a]["pr_auc_by_type"].items():
                w.add_scalar(f"held_out_pr_auc_by_type/{t}", v["pr_auc"], 0)
        rows.append(f"| {a} | {held[a]['pr_auc']:.3f} | {held[a]['roc_auc']:.3f} | {held[a]['precision']:.3f} | "
                    f"{held[a]['recall']:.3f} | {held[a]['f1']:.3f} |")
        w.close()
    w = SummaryWriter(str(OUT / "summary"))
    w.add_text("held_out_metrics", "\n".join(
        [f"Held-out split, positive rate {m['positive_rate']['test']:.3f} (the PR-AUC of a random scorer).", "",
         "| approach | PR-AUC | ROC-AUC | precision | recall | F1 |", "|---|---|---|---|---|---|", *rows]), 0)
    w.close()
    print(f"wrote TensorBoard evaluation logs to {OUT.relative_to(ROOT)}")
    return OUT


if __name__ == "__main__":
    main()
