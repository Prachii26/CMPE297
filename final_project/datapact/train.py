"""Train all six approaches, tune on validation, evaluate once on the held-out split.

    .\.venv\Scripts\python.exe -m datapact.train

Order of operations, and where each split is used:
  1. train   fits every learned model and the IsolationForest (labels unused there)
  2. val     picks each approach's decision threshold (max F1), tunes the KS/PSI
             cutoffs, and drives the MLP's early stopping
  3. test    read once, through load_split("test", purpose="final_evaluation"),
             after everything is frozen; nothing computed on it feeds back

Writes results/metrics.json, results/test_scores.parquet (every approach's
score per held-out column-batch, for the figures) and the fitted models to models/.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (average_precision_score, f1_score, precision_score, recall_score,
                             roc_auc_score)

from datapact import dataset, models
from datapact.profile import FEATURES

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def _binary_metrics(y, score, thr) -> dict:
    flag = score >= thr
    return {"pr_auc": float(average_precision_score(y, score)), "roc_auc": float(roc_auc_score(y, score)),
            "precision": float(precision_score(y, flag, zero_division=0)),
            "recall": float(recall_score(y, flag, zero_division=0)),
            "f1": float(f1_score(y, flag, zero_division=0)), "threshold": float(thr),
            "flagged": int(flag.sum())}


def main(evaluate_test: bool = True) -> dict:
    t0 = time.time()
    tr, va = dataset.load_split("train"), dataset.load_split("val")
    Xtr, Xva = tr[FEATURES], va[FEATURES]
    ytr, yva = tr["label"].to_numpy(), va["label"].to_numpy()
    ttr, tva = models.type_index(tr["defect"]), models.type_index(va["defect"])
    out_dir = models.save_dir()
    fitted, thresholds, timings = {}, {}, {}

    def timed(name, fn):
        s = time.time()
        r = fn()
        timings[name] = round(time.time() - s, 1)
        return r

    fitted["hgb"] = timed("hgb", lambda: models.hgb_binary().fit(Xtr, ytr))
    fitted["hgb_type"] = timed("hgb_type", lambda: models.hgb_type().fit(Xtr, ttr))
    fitted["logreg"] = timed("logreg", lambda: models.logreg_binary().fit(Xtr, ytr))
    fitted["logreg_type"] = timed("logreg_type", lambda: models.logreg_type().fit(Xtr, ttr))
    fitted["mlp"] = timed("mlp", lambda: models.fit_mlp(Xtr, ttr, Xva, tva, log_dir=str(ROOT / "runs" / "mlp")))
    fitted["iforest"] = timed("iforest", lambda: models.iforest().fit(Xtr))
    rules, stats = models.FixedRules(), models.StatTests().tune(va, yva)

    def score(name, F):
        if name in ("hgb", "logreg", "mlp"):
            return fitted[name].predict_proba(F[FEATURES])[:, 1]
        if name == "iforest":
            return -fitted["iforest"].score_samples(F[FEATURES])
        return {"rules": rules, "stats": stats}[name].score(F)

    approaches = ["hgb", "mlp", "logreg", "rules", "stats", "iforest"]
    val_scores = {a: score(a, va) for a in approaches}
    for a in approaches:            # thresholds come from validation only
        thresholds[a] = 1.0 if a in ("rules", "stats") else models.f1_threshold(yva, val_scores[a])

    for name, est in fitted.items():
        joblib.dump(est, out_dir / f"{name}.joblib")
    joblib.dump({"rules": models.RULES, "stats": {"ks_cut": stats.ks_cut, "psi_cut": stats.psi_cut},
                 "thresholds": thresholds}, out_dir / "baselines.joblib")
    train_seconds = time.time() - t0

    if not evaluate_test:           # injector-hardness check: validation numbers only, test untouched
        print(f"validation only ({train_seconds:.0f}s); positive rate {yva.mean():.3f}")
        for a in approaches:
            m = _binary_metrics(yva, val_scores[a], thresholds[a])
            print(f"{a:10s} val PR-AUC {m['pr_auc']:.3f}  F1 {m['f1']:.3f}")
        return {"validation": {a: _binary_metrics(yva, val_scores[a], thresholds[a]) for a in approaches}}

    # ---------------- held-out: read once, after everything above is frozen
    te = dataset.load_split("test", purpose="final_evaluation")
    yte = te["label"].to_numpy()
    tte = models.type_index(te["defect"])
    results = {"held_out": {}, "validation": {}, "positive_rate": {"train": float(ytr.mean()),
               "val": float(yva.mean()), "test": float(yte.mean())}}
    scores = pd.DataFrame({"batch_id": te["batch_id"], "column": te["column"], "label": yte,
                           "defect": te["defect"], "severity": te["severity"]})
    for a in approaches:
        s = score(a, te)
        scores[a] = s
        results["held_out"][a] = _binary_metrics(yte, s, thresholds[a])
        results["validation"][a] = _binary_metrics(yva, val_scores[a], thresholds[a])

    for a, key in (("hgb", "hgb_type"), ("logreg", "logreg_type"), ("mlp", "mlp")):
        est = fitted[key]
        proba = (est[-1].predict_type_proba(est[:-1].transform(te[FEATURES])) if a == "mlp"
                 else est.predict_proba(te[FEATURES]))
        pred = proba.argmax(axis=1)
        defective = tte > 0
        results["held_out"][a]["type_macro_f1_on_defective"] = float(
            f1_score(tte[defective], pred[defective], average="macro", labels=list(range(1, len(models.TYPES)))))
        flagged = scores[a].to_numpy() >= thresholds[a]
        results["held_out"][a]["recall_by_type"] = {
            t: float(flagged[(tte == i)].mean()) for i, t in enumerate(models.TYPES) if i > 0 and (tte == i).any()}
        results["held_out"][a]["recall_by_severity"] = {
            sv: float(flagged[(te["severity"] == sv).to_numpy() & (yte == 1)].mean())
            for sv in ("subtle", "moderate", "obvious")}
        scores[f"{a}_type"] = [models.TYPES[i] for i in pred]

    results["timings_seconds"] = {**timings, "train_and_tune_total": round(train_seconds, 1),
                                  "end_to_end": round(time.time() - t0, 1)}
    results["mlp_best_epoch"] = fitted["mlp"][-1].best_epoch_
    results["stats_cutoffs"] = {"ks": stats.ks_cut, "psi": stats.psi_cut}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "metrics.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    scores.to_parquet(RESULTS / "test_scores.parquet", index=False)
    pd.DataFrame(fitted["mlp"][-1].history_).to_csv(RESULTS / "mlp_history.csv", index=False)

    print(f"held-out positive rate {yte.mean():.3f} (PR-AUC of a random scorer)")
    print(f"{'approach':10s} {'PR-AUC':>7s} {'ROC-AUC':>8s} {'prec':>6s} {'recall':>6s} {'F1':>6s}")
    for a in approaches:
        m = results["held_out"][a]
        print(f"{a:10s} {m['pr_auc']:7.3f} {m['roc_auc']:8.3f} {m['precision']:6.3f} {m['recall']:6.3f} {m['f1']:6.3f}")
    print("timings (s):", results["timings_seconds"])
    return results


if __name__ == "__main__":
    import sys
    main(evaluate_test="--val-only" not in sys.argv)
