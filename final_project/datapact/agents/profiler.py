"""Profiler agent: profiles every column of a batch and runs the trained model on it."""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from datapact import batches, data, models, profile
from datapact.profile import FEATURES

ROOT = Path(__file__).resolve().parents[2]
SHOWN = ["null_rate", "d_null", "type_mismatch", "out_doc", "psi", "ks", "levels_missing", "unseen",
         "mean_z", "batch_dup_rate", "name_in_ref"]


@lru_cache(maxsize=1)
def reference() -> profile.Reference:
    pools = batches.make_pools(data.load_adult())
    return profile.Reference(batches.reference_sample(pools))


@lru_cache(maxsize=1)
def trained():
    d = ROOT / "models"
    if not (d / "hgb.joblib").exists():
        raise FileNotFoundError("no trained model: run `python -m datapact.train` first")
    return (joblib.load(d / "hgb.joblib"), joblib.load(d / "hgb_type.joblib"),
            joblib.load(d / "baselines.joblib")["thresholds"]["hgb"])


class Profiler:
    name = "profiler"

    def __init__(self, ref: profile.Reference | None = None):
        self.ref = ref or reference()

    def run(self, frame: pd.DataFrame) -> dict:
        t0 = time.time()
        hgb, hgb_type, thr = trained()
        feats = profile.batch_features(frame, self.ref)
        X = pd.DataFrame(feats)[FEATURES]
        p = hgb.predict_proba(X)[:, 1]
        tp = hgb_type.predict_proba(X)
        cols = []
        for i, name in enumerate(frame.columns):
            defect_p = tp[i, 1:]
            k = int(np.argmax(defect_p)) + 1
            cols.append({"column": name, "position": i, "p_defect": float(p[i]), "flagged": bool(p[i] >= thr),
                         "predicted_type": models.TYPES[k], "type_confidence": float(tp[i, k] / max(1e-9, defect_p.sum())),
                         "features": {f: float(feats[i][f]) for f in SHOWN}})
        return {"agent": self.name, "n_rows": int(len(frame)), "threshold": float(thr), "columns": cols,
                "flagged": [c["column"] for c in cols if c["flagged"]], "seconds": round(time.time() - t0, 2)}
