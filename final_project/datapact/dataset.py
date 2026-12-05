"""Build the labelled column-batch datasets, and guard the held-out split.

    .\.venv\Scripts\python.exe -m datapact.dataset          # writes data/features/{train,val,test}.parquet

One row per column-batch: the profile features, the binary label
(defective or clean), the defect type, its severity, and the batch it came from.

Sizes: 500 clean train batches, each injected AUGMENT_ROUNDS times with
different seeds (the augmentation), 200 validation batches and 300 test
batches, each injected once. With 16 columns per batch that is about 16,000
train, 3,200 validation and 4,800 test rows.

The held-out boundary is enforced here, not by convention. `load_split("test")`
raises unless the caller states `purpose="final_evaluation"`, and every
access to the test split is appended to docs/heldout_access.jsonl with the
caller and the time. Tuning code (thresholds, early stopping, cutoffs) only
ever calls `load_split("train")` and `load_split("val")`.
"""
from __future__ import annotations

import inspect
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from datapact import batches, data, injector, profile

ROOT = Path(__file__).resolve().parent.parent
FEATURE_DIR = ROOT / "data" / "features"
LEDGER = ROOT / "docs" / "heldout_access.jsonl"
N_BATCHES = {"train": 500, "val": 200, "test": 300}
AUGMENT_ROUNDS = 2
# Iteration 2 uses fresh seeds for every split. The iteration-1 test batches were
# scored once (the >0.95 check), so they are retired rather than reused.
INJECTOR_ITERATION = 2
SEEDS = {"train": 111, "val": 212, "test": 313}


class HeldOutAccessError(RuntimeError):
    pass


def _one(batch: batches.Batch, round_: int, seed: int, ref: profile.Reference) -> list[dict]:
    rng = np.random.default_rng(seed)
    frame, _ = injector.benign_noise(batch.frame.copy(), rng)
    out = injector.inject(frame, rng)
    feats = profile.batch_features(out.frame, ref)
    sev = {d["column"]: d["severity"] for d in out.details}
    for d in out.details:                                   # swaps label two columns with one detail
        for c in str(d["column"]).split("<->"):
            sev[c] = d["severity"]
    rows = []
    for name, f in zip(out.frame.columns, feats):
        label = out.labels.get(name, injector.CLEAN)
        rows.append({**f, "batch_id": f"{batch.batch_id}-r{round_}", "split": batch.split, "column": name,
                     "label": int(label != injector.CLEAN), "defect": label, "severity": sev.get(name, ""),
                     "skewed": batch.skew is not None, "n_rows": len(out.frame)})
    return rows


def build(n_jobs: int = -1) -> dict[str, pd.DataFrame]:
    t0 = time.time()
    df = data.load_adult()
    pools = batches.make_pools(df)
    ref = profile.Reference(batches.reference_sample(pools))
    jobs = []
    for split, n in N_BATCHES.items():
        rng = np.random.default_rng(SEEDS[split])
        rounds = AUGMENT_ROUNDS if split == "train" else 1
        for b in range(n):
            batch = batches.sample_batch(pools[split], rng, f"{split}{b:04d}", split)
            for r in range(rounds):
                jobs.append((batch, r, SEEDS[split] * 100_000 + b * 10 + r))
    results = Parallel(n_jobs=n_jobs)(delayed(_one)(b, r, s, ref) for b, r, s in jobs)
    rows = [row for chunk in results for row in chunk]
    table = pd.DataFrame(rows)
    FEATURE_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for split in N_BATCHES:
        part = table[table["split"] == split].reset_index(drop=True)
        part.to_parquet(FEATURE_DIR / f"{split}.parquet", index=False)
        out[split] = part
    print(f"built {len(table)} column-batches in {time.time() - t0:.0f}s: "
          + ", ".join(f"{k} {len(v)} rows, {v['label'].mean():.1%} defective" for k, v in out.items()))
    return out


def load_split(split: str, purpose: str = "training") -> pd.DataFrame:
    if split == "test":
        if purpose != "final_evaluation":
            raise HeldOutAccessError(
                f"the held-out test split may only be read for final evaluation (purpose={purpose!r})")
        caller = inspect.stack()[1]
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with open(LEDGER, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                 "caller": f"{Path(caller.filename).name}:{caller.function}"}) + "\n")
    path = FEATURE_DIR / f"{split}.parquet"
    if not path.exists():
        build()
    return pd.read_parquet(path)


if __name__ == "__main__":
    build()
