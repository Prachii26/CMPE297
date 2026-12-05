"""Column profiles and the feature vector the model learns from.

`Reference` summarises each column of the reference sample (train rows
only). `column_features` profiles one column of one batch and expresses it as
numbers, most of them relative to the reference: how far the null rate moved,
the KS statistic, PSI and Jensen-Shannon divergence against the reference
distribution, how many reference levels disappeared, and so on.

A column is matched to its reference by name. A column whose name is not in
the reference (a rename) falls back to the reference column in the same
position, and the feature `name_in_ref` records that the name was unknown.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from datapact import schema

EPS = 1e-4

FEATURES = [
    "null_rate", "d_null", "distinct_ratio", "d_distinct_log", "type_mismatch", "d_type_mismatch",
    "num_parse_fail", "mean_z", "std_log_ratio", "min_z", "max_z", "p01_z", "p99_z", "out_doc", "out_ref",
    "strlen_mean", "strlen_ratio", "strlen_std_ratio", "entropy", "d_entropy", "ks", "psi", "js",
    "levels_missing", "unseen", "card_ratio", "mode_frac", "d_mode", "name_in_ref", "pos_match",
    "is_key", "is_numeric", "log_rows", "batch_dup_rate",
]


def _is_num(v) -> bool:
    return isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool)


def _nonnull(s: pd.Series) -> list:
    return [v for v in s.tolist() if v is not None and not (isinstance(v, float) and math.isnan(v))
            and v is not pd.NA]


def _to_num(values: list) -> np.ndarray:
    out = np.full(len(values), np.nan)
    for i, v in enumerate(values):
        if _is_num(v):
            out[i] = float(v)
        elif isinstance(v, str):
            try:
                out[i] = float(v.strip())
            except ValueError:
                pass
    return out


def _entropy(values: list) -> float:
    if not values:
        return 0.0
    _, counts = np.unique(np.array([str(v) for v in values]), return_counts=True)
    p = counts / counts.sum()
    return float(-(p * np.log2(p)).sum())


def _psi_js(p: np.ndarray, q: np.ndarray) -> tuple[float, float]:
    p = (p + EPS) / (p + EPS).sum()
    q = (q + EPS) / (q + EPS).sum()
    psi = float(((p - q) * np.log(p / q)).sum())
    m = 0.5 * (p + q)
    js = float(0.5 * (p * np.log2(p / m)).sum() + 0.5 * (q * np.log2(q / m)).sum())
    return psi, js


@dataclass
class ColumnRef:
    name: str
    kind: str
    null_rate: float
    distinct_ratio: float
    type_mismatch: float
    mean: float = 0.0
    std: float = 1.0
    p005: float = 0.0
    p995: float = 0.0
    edges: np.ndarray | None = None
    bin_p: np.ndarray | None = None
    values: np.ndarray | None = None
    level_p: dict = field(default_factory=dict)
    entropy: float = 0.0
    strlen_mean: float = 0.0
    strlen_std: float = 1.0
    n_distinct: int = 1
    mode_frac: float = 0.0


def _type_mismatch(values: list, dtype: str) -> float:
    if not values:
        return 0.0
    if dtype == "int":
        bad = sum(1 for v in values if not _is_num(v))
    else:
        bad = sum(1 for v in values if not isinstance(v, str))
    return bad / len(values)


class Reference:
    def __init__(self, ref: pd.DataFrame):
        self.order = list(ref.columns)
        self.cols: dict[str, ColumnRef] = {}
        for name in self.order:
            spec = schema.BY_NAME[name]
            s = ref[name].astype(object).where(ref[name].notna(), None)
            vals = _nonnull(s)
            n = len(s)
            strs = [str(v) for v in vals]
            lens = np.array([len(x) for x in strs]) if strs else np.array([0])
            vc = pd.Series(strs).value_counts(normalize=True)
            c = ColumnRef(name, spec.kind, 1 - len(vals) / n, len(set(strs)) / max(1, len(vals)),
                          _type_mismatch(vals, spec.dtype), entropy=_entropy(vals),
                          strlen_mean=float(lens.mean()), strlen_std=float(lens.std() + 1e-6),
                          n_distinct=int(len(vc)), mode_frac=float(vc.iloc[0]) if len(vc) else 0.0)
            if spec.kind in ("numeric", "key"):
                x = _to_num(vals)
                x = x[~np.isnan(x)]
                c.mean, c.std = float(x.mean()), float(x.std() + 1e-9)
                c.p005, c.p995 = float(np.quantile(x, 0.005)), float(np.quantile(x, 0.995))
                edges = np.unique(np.quantile(x, np.linspace(0, 1, 11)))
                c.edges = edges
                c.bin_p = self._bin(x, edges)
                c.values = x
            else:
                c.level_p = vc.to_dict()
            self.cols[name] = c

    @staticmethod
    def _bin(x: np.ndarray, edges: np.ndarray) -> np.ndarray:
        if len(edges) < 2:
            return np.array([1.0])
        idx = np.clip(np.searchsorted(edges[1:-1], x, side="right"), 0, len(edges) - 2)
        counts = np.bincount(idx, minlength=len(edges) - 1).astype(float)
        under, over = (x < edges[0]).sum(), (x > edges[-1]).sum()
        return np.concatenate([[under], counts, [over]]) / max(1, len(x))

    def match(self, name: str, position: int) -> tuple[ColumnRef, bool]:
        if name in self.cols:
            return self.cols[name], True
        fallback = self.order[min(position, len(self.order) - 1)]
        return self.cols[fallback], False


def column_features(frame: pd.DataFrame, name: str, position: int, ref: Reference,
                    batch_dup_rate: float) -> dict:
    cref, name_known = ref.match(name, position)
    spec = schema.BY_NAME[cref.name]
    s = frame[name].astype(object).where(frame[name].notna(), None)
    n = len(s)
    vals = _nonnull(s)
    strs = [str(v) for v in vals]
    f = dict.fromkeys(FEATURES, 0.0)
    f["null_rate"] = 1 - len(vals) / max(1, n)
    f["d_null"] = f["null_rate"] - cref.null_rate
    f["distinct_ratio"] = len(set(strs)) / max(1, len(vals))
    f["d_distinct_log"] = math.log((f["distinct_ratio"] + 1e-3) / (cref.distinct_ratio + 1e-3))
    f["type_mismatch"] = _type_mismatch(vals, spec.dtype)
    f["d_type_mismatch"] = f["type_mismatch"] - cref.type_mismatch
    lens = np.array([len(x) for x in strs]) if strs else np.array([0])
    f["strlen_mean"] = float(lens.mean())
    f["strlen_ratio"] = f["strlen_mean"] / (cref.strlen_mean + 1e-6) - 1
    f["strlen_std_ratio"] = math.log((lens.std() + 1e-6) / cref.strlen_std)
    f["entropy"] = _entropy(vals)
    f["d_entropy"] = f["entropy"] - cref.entropy
    vc = pd.Series(strs).value_counts(normalize=True) if strs else pd.Series(dtype=float)
    f["card_ratio"] = len(vc) / max(1, cref.n_distinct)
    f["mode_frac"] = float(vc.iloc[0]) if len(vc) else 0.0
    f["d_mode"] = f["mode_frac"] - cref.mode_frac
    f["name_in_ref"] = float(name_known)
    f["pos_match"] = float(position < len(ref.order) and ref.order[position] == name)
    f["is_key"] = float(cref.kind == "key")
    f["is_numeric"] = float(cref.kind in ("numeric", "key"))
    f["log_rows"] = math.log(max(1, n))
    f["batch_dup_rate"] = batch_dup_rate

    if cref.kind in ("numeric", "key"):
        x = _to_num(vals)
        f["num_parse_fail"] = float(np.isnan(x).mean()) if len(x) else 0.0
        x = x[~np.isnan(x)]
        if len(x) >= 2:
            sd = cref.std
            f["mean_z"] = (x.mean() - cref.mean) / sd
            f["std_log_ratio"] = math.log((x.std() + 1e-9) / sd)
            f["min_z"] = (x.min() - cref.p005) / sd
            f["max_z"] = (x.max() - cref.p995) / sd
            f["p01_z"] = (np.quantile(x, 0.01) - cref.p005) / sd
            f["p99_z"] = (np.quantile(x, 0.99) - cref.p995) / sd
            lo = spec.low if spec.low is not None else -np.inf
            hi = spec.high if spec.high is not None else np.inf
            f["out_doc"] = float(((x < lo) | (x > hi)).mean())
            f["out_ref"] = float(((x < cref.p005) | (x > cref.p995)).mean())
            if cref.kind == "numeric":
                f["ks"] = float(stats.ks_2samp(x, cref.values).statistic)
                f["psi"], f["js"] = _psi_js(Reference._bin(x, cref.edges), cref.bin_p)
    else:
        levels = list(cref.level_p)
        p = np.array([vc.get(lv, 0.0) for lv in levels] + [float(vc[~vc.index.isin(levels)].sum())])
        q = np.array([cref.level_p[lv] for lv in levels] + [0.0])
        f["psi"], f["js"] = _psi_js(p, q)
        common = [lv for lv, pr in cref.level_p.items() if pr >= 0.01]
        present = set(vc.index)
        f["levels_missing"] = sum(1 for lv in common if lv not in present) / max(1, len(common))
        f["unseen"] = float(vc[~vc.index.isin(levels)].sum()) if len(vc) else 0.0
    return f


def batch_features(frame: pd.DataFrame, ref: Reference) -> list[dict]:
    dup = float(frame.astype(str).duplicated().mean()) if len(frame) else 0.0
    return [column_features(frame, name, i, ref, dup) for i, name in enumerate(frame.columns)]
