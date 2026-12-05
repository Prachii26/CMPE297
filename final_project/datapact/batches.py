"""Row pools, the reference sample, and batch sampling.

Rows are split into three disjoint pools first (train 60%, validation 20%,
test 20%) with a fixed seed. Every batch is drawn only from its own split's
pool, so no row, and therefore no injected defect, appears in two splits.
That is what "split by batch, not by row" protects against.

The reference profile is built from train-pool rows only.

Clean batches are made realistically messy on purpose. Half of them are
drawn with a skew: one value of one categorical column is over-sampled two to
six times, the way a real feed shifts when one region or one segment sends
more data that day. Batch sizes range from 300 to 3,000 rows, so small
batches carry real sampling noise. A model that flags every wobble as a
defect pays for it in false positives.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from datapact import schema

POOL_FRACTIONS = {"train": 0.6, "val": 0.2, "test": 0.2}
REFERENCE_ROWS = 6000


@dataclass
class Batch:
    batch_id: str
    split: str
    frame: pd.DataFrame
    skew: str | None          # e.g. "native-country=Mexico x4", or None for a plain random sample


def make_pools(df: pd.DataFrame, seed: int = 7) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(df))
    n_train = int(len(df) * POOL_FRACTIONS["train"])
    n_val = int(len(df) * POOL_FRACTIONS["val"])
    idx = {"train": order[:n_train], "val": order[n_train:n_train + n_val], "test": order[n_train + n_val:]}
    return {k: df.iloc[v].reset_index(drop=True) for k, v in idx.items()}


def reference_sample(pools: dict[str, pd.DataFrame], seed: int = 11) -> pd.DataFrame:
    train = pools["train"]
    return train.sample(n=min(REFERENCE_ROWS, len(train)), random_state=seed).reset_index(drop=True)


def sample_batch(pool: pd.DataFrame, rng: np.random.Generator, batch_id: str, split: str) -> Batch:
    n = int(rng.integers(300, 3001))
    skew = None
    weights = np.ones(len(pool))
    if rng.random() < 0.5:
        col = str(rng.choice(schema.CATEGORICAL))
        counts = pool[col].value_counts()
        counts = counts[counts >= 50]
        if len(counts):
            level = str(rng.choice(counts.index.to_numpy()))
            factor = float(rng.uniform(2.0, 6.0))
            weights = np.where(pool[col].to_numpy() == level, factor, 1.0)
            skew = f"{col}={level} x{factor:.1f}"
    p = weights / weights.sum()
    rows = rng.choice(len(pool), size=min(n, len(pool)), replace=False, p=p)
    frame = pool.iloc[np.sort(rows)].reset_index(drop=True)[schema.ORDER]
    return Batch(batch_id, split, frame, skew)
