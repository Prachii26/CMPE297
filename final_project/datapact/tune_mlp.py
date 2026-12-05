"""One tuning round for the MLP, on validation only.

    .\.venv\Scripts\python.exe -m datapact.tune_mlp

The first run hit its 80-epoch cap with the best epoch at 71, so it may simply
have been undertrained. Every config here gets a 400-epoch cap and early
stopping on validation PR-AUC with patience 30, so each one runs until it has
converged. Config "baseline" is the original architecture with the longer cap:
it alone answers "was it undertrained?". The others test whether more capacity
or a smaller learning rate helps. The winner (highest validation PR-AUC) is
written to results/mlp_tuning.json and train.py picks it up. The test split is
never loaded here.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from datapact import dataset, models
from datapact.profile import FEATURES

ROOT = Path(__file__).resolve().parent.parent
LONG = {"epochs": 400, "patience": 30}
CONFIGS = {
    "original_80ep": {"hidden": [128, 64], "dropout": 0.2, "lr": 1e-3, "epochs": 80, "patience": 10},
    "baseline": {"hidden": [128, 64], "dropout": 0.2, "lr": 1e-3, **LONG},
    "wider": {"hidden": [256, 128], "dropout": 0.2, "lr": 1e-3, **LONG},
    "slower_lr": {"hidden": [128, 64], "dropout": 0.2, "lr": 3e-4, **LONG},
    "deeper": {"hidden": [256, 128, 64], "dropout": 0.1, "lr": 5e-4, **LONG},
}


def main() -> dict:
    tr, va = dataset.load_split("train"), dataset.load_split("val")
    ttr, tva = models.type_index(tr["defect"]), models.type_index(va["defect"])
    rows, histories = {}, []
    for name, params in CONFIGS.items():
        t0 = time.time()
        pipe = models.fit_mlp(tr[FEATURES], ttr, va[FEATURES], tva,
                              log_dir=str(ROOT / "runs" / f"mlp_tune_{name}"), **params)
        net = pipe[-1]
        hist = net.history_
        histories += [{"config": name, **h} for h in hist]
        rows[name] = {"params": params, "best_val_pr_auc": max(h["val_pr_auc"] for h in hist),
                      "best_epoch": net.best_epoch_, "epochs_run": len(hist),
                      "stopped_by": "patience" if len(hist) < params["epochs"] else "epoch cap",
                      "seconds": round(time.time() - t0, 1)}
        print(f"{name:14s} val PR-AUC {rows[name]['best_val_pr_auc']:.3f}  best epoch {net.best_epoch_:3d}"
              f"  ran {len(hist):3d} ({rows[name]['stopped_by']})  {rows[name]['seconds']}s")
    tuned = {k: v for k, v in rows.items() if k != "original_80ep"}
    best = max(tuned, key=lambda k: tuned[k]["best_val_pr_auc"])
    out = {"configs": rows, "chosen": {"name": best, "params": rows[best]["params"]},
           "note": "validation only; selection by best validation PR-AUC among converged configs"}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "mlp_tuning.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    import pandas as pd
    pd.DataFrame(histories).to_csv(ROOT / "results" / "mlp_tuning_history.csv", index=False)
    print("chosen:", best)
    return out


if __name__ == "__main__":
    main()
