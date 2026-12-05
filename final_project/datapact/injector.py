"""The defect injector: the labelling mechanism and the augmentation story.

Given a clean batch it plants zero or more known defects and returns the
damaged batch together with the label of every column: "clean" or the defect
type that was planted in it. Eight types:

  type_drift            values change type or format (ints become strings, codes replace labels)
  null_burst            the null rate of one column jumps
  unit_change           a numeric column is silently rescaled, for all rows or one source's share
  range_violation       some values land outside the documented bounds
  cardinality_collapse  a categorical loses levels (rare ones merged away, or down to one)
  distribution_shift    the mean or mix moves while the type and bounds stay legal
  duplicate_explosion   rows are duplicated (labelled on the key column, row_id)
  schema_edit           a column is renamed, or two columns' values swap under unchanged headers

Every defect has three severities. Roughly 50% are subtle, 30% moderate and 20%
obvious. Subtle ones are sized to sit inside normal batch-to-batch noise and
inside the benign noise of `benign_noise`, for example a 1-3 point null bump,
one or two out-of-range values, or a 0.2-standard-deviation mean move. Per batch
the number of defects is 0 to 3, which puts about 6-7% of column-batches in
the defective class.

Because the injector is seeded and cheap, the training split can be injected
several times with different seeds (`augment_rounds`). The same clean batch
then yields new defect placements and severities, while validation and test
are injected once, with their own seeds.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from datapact import schema

DEFECTS = ["type_drift", "null_burst", "unit_change", "range_violation", "cardinality_collapse",
           "distribution_shift", "duplicate_explosion", "schema_edit"]
CLEAN = "clean"
SEVERITIES = ["subtle", "moderate", "obvious"]
SEVERITY_P = [0.50, 0.30, 0.20]                  # iteration 2: was 0.40 / 0.35 / 0.25
K_DEFECTS_P = [0.40, 0.35, 0.18, 0.07]           # 0, 1, 2 or 3 defects per batch
SWAP_PAIRS_SIMILAR = [("age", "hours-per-week"), ("capital-gain", "capital-loss"), ("education-num", "age")]


@dataclass
class Injected:
    frame: pd.DataFrame
    labels: dict[str, str]                         # column name as it appears in the batch -> label
    details: list[dict] = field(default_factory=list)
    renamed: dict[str, str] = field(default_factory=dict)   # new name -> original name


def _pick(rng, lo, hi):
    return float(rng.uniform(lo, hi))


def _rows(rng, n, frac):
    k = max(1, int(round(n * frac)))
    return rng.choice(n, size=min(k, n), replace=False)


def _as_object(s: pd.Series) -> pd.Series:
    return s.astype(object).where(s.notna(), None)


# ------------------------------------------------------------------ defects
def type_drift(df, col, sev, rng):
    s = _as_object(df[col])
    frac = {"subtle": _pick(rng, 0.005, 0.025), "moderate": _pick(rng, 0.06, 0.25), "obvious": _pick(rng, 0.6, 1.0)}[sev]
    idx = [i for i in _rows(rng, len(s), frac) if s.iat[i] is not None]
    if schema.BY_NAME[col].kind == "numeric":
        # subtle drift uses the same plain-string format as the benign legacy values
        style = "plain" if sev == "subtle" else str(rng.choice(["plain", "decimal", "padded", "thousands"]))
        fmt = {"plain": lambda v: str(int(v)), "decimal": lambda v: f"{float(v):.1f}",
               "padded": lambda v: f" {int(v)} ", "thousands": lambda v: f"{int(v):,}"}[style]
        for i in idx:
            s.iat[i] = fmt(s.iat[i])
    else:
        levels = list(schema.BY_NAME[col].levels)
        style = str(rng.choice(["lower", "upper", "code"])) if sev != "subtle" else str(rng.choice(["lower", "upper"]))
        for i in idx:
            v = str(s.iat[i])
            s.iat[i] = {"lower": v.lower(), "upper": v.upper(),
                        "code": levels.index(v) if v in levels else -1}[style]
    df[col] = s
    return {"fraction": round(frac, 3), "style": style}


def null_burst(df, col, sev, rng):
    s = _as_object(df[col])
    frac = {"subtle": _pick(rng, 0.012, 0.035), "moderate": _pick(rng, 0.06, 0.18), "obvious": _pick(rng, 0.3, 0.7)}[sev]
    for i in _rows(rng, len(s), frac):
        s.iat[i] = None
    df[col] = s
    return {"added_null_fraction": round(frac, 3)}


UNIT_FACTORS = {"subtle": [1.1, 1.2, 1.25, 0.8], "moderate": [1.6, 2.54, 12.0, 0.1], "obvious": [100.0, 1000.0]}


def unit_change(df, col, sev, rng):
    factor = float(rng.choice(UNIT_FACTORS[sev]))
    share = _pick(rng, 0.10, 0.30) if sev == "subtle" else (_pick(rng, 0.3, 1.0) if sev == "moderate" else 1.0)
    s = pd.to_numeric(df[col], errors="coerce")
    idx = _rows(rng, len(s), share)
    vals = s.to_numpy(dtype=float).copy()
    vals[idx] = np.round(vals[idx] * factor)
    df[col] = pd.Series(vals).where(s.notna().to_numpy(), np.nan).round().astype("Int64")
    return {"factor": factor, "share": round(share, 3)}


def range_violation(df, col, sev, rng):
    spec = schema.BY_NAME[col]
    frac = {"subtle": _pick(rng, 0.002, 0.008), "moderate": _pick(rng, 0.02, 0.06), "obvious": _pick(rng, 0.10, 0.30)}[sev]
    s = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float).copy()
    span = spec.high - spec.low
    for i in _rows(rng, len(s), frac):
        above = rng.random() < 0.6 or spec.low == 0 and sev == "subtle"
        margin = span * {"subtle": _pick(rng, 0.005, 0.03), "moderate": _pick(rng, 0.02, 0.10),
                         "obvious": _pick(rng, 0.5, 5.0)}[sev]
        s[i] = spec.high + max(1.0, margin) if above else spec.low - max(1.0, margin)
    df[col] = pd.Series(np.round(s)).astype("Int64")
    return {"fraction": round(frac, 3)}


def cardinality_collapse(df, col, sev, rng):
    s = _as_object(df[col])
    counts = pd.Series([v for v in s if v is not None]).value_counts()
    if len(counts) < 3:
        return None
    top = counts.index[0]
    if sev == "subtle":
        # merge one to three of the rare levels (under 3% of the batch) into the top level
        rare = [lv for lv in counts.index[1:] if counts[lv] / counts.sum() < 0.03]
        if not rare:
            return None
        drop = rare[-int(rng.integers(1, min(3, len(rare)) + 1)):]
    elif sev == "moderate":
        drop = list(counts.index[int(rng.integers(2, 4)):])
    else:
        drop = list(counts.index[1:])
    drop_set = set(drop)
    df[col] = s.map(lambda v: top if v in drop_set else v)
    return {"levels_before": int(len(counts)), "levels_merged": len(drop)}


def distribution_shift(df, col, sev, rng):
    """Move the column's marginal by resampling its own values with a tilt, so every value stays legal."""
    s = df[col]
    n = len(s)
    if schema.BY_NAME[col].kind == "numeric":
        x = pd.to_numeric(s, errors="coerce").to_numpy(dtype=float)
        ok = ~np.isnan(x)
        if ok.sum() < 10 or np.nanstd(x) == 0:
            return None
        z = (x - np.nanmean(x)) / np.nanstd(x)
        beta = {"subtle": _pick(rng, 0.15, 0.3), "moderate": _pick(rng, 0.4, 0.7), "obvious": _pick(rng, 1.0, 1.6)}[sev]
        beta *= 1 if rng.random() < 0.5 else -1
        okidx = np.flatnonzero(ok)
        w = np.exp(beta * z[okidx])
        new = x.copy()                                  # nulls stay exactly where they were
        new[okidx] = x[rng.choice(okidx, size=len(okidx), replace=True, p=w / w.sum())]
        df[col] = pd.Series(np.round(new)).astype("Int64")
        return {"tilt": round(beta, 3)}
    vals = _as_object(s)
    counts = pd.Series([v for v in vals if v is not None]).value_counts()
    if len(counts) < 2:
        return None
    target = counts.index[int(rng.integers(1, len(counts)))]
    boost = {"subtle": _pick(rng, 1.5, 2.0), "moderate": _pick(rng, 3.0, 5.0), "obvious": _pick(rng, 8.0, 15.0)}[sev]
    okidx = np.array([i for i in range(n) if vals.iat[i] is not None])
    w = np.array([boost if vals.iat[i] == target else 1.0 for i in okidx])
    src = rng.choice(okidx, size=len(okidx), replace=True, p=w / w.sum())
    new = vals.copy()                                   # nulls stay exactly where they were
    for i, j in zip(okidx, src):
        new.iat[i] = vals.iat[j]
    df[col] = new
    return {"boosted_level": str(target), "boost": round(boost, 2)}


def benign_noise(df: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, list[dict]]:
    """Messiness that real feeds carry and that is NOT a defect (labels stay clean).

    Iteration 2 widened this so that the subtle end of every defect overlaps
    with something a clean batch can also do:
      - about 25% of numeric columns carry legacy string-formatted values (0.1-1.5%)
      - about 15% of categorical columns carry casing slips (0.1-1.0%)
      - about 20% of columns get a null blip (0.2-2.5 points)
      - about 5% of numeric columns hold one or two values just past the documented
        bound, the way a stale data dictionary lags the source system
      - about 20% of batches carry a few retried rows (0.1-0.6% exact duplicates)
    Without this, "any non-zero type mismatch" or "any duplicate" would be a
    perfect rule, which real data never allows.
    """
    notes = []
    for col in schema.ORDER:
        spec = schema.BY_NAME[col]
        if spec.kind == "numeric" and rng.random() < 0.25:
            s = _as_object(df[col])
            for i in _rows(rng, len(s), _pick(rng, 0.001, 0.015)):
                if s.iat[i] is not None:
                    s.iat[i] = str(int(s.iat[i]))
            df[col] = s
            notes.append({"column": col, "noise": "string-formatted values"})
        if spec.kind == "categorical" and rng.random() < 0.15:
            s = _as_object(df[col])
            casing = str(rng.choice(["lower", "upper"]))
            for i in _rows(rng, len(s), _pick(rng, 0.001, 0.010)):
                if s.iat[i] is not None:
                    s.iat[i] = s.iat[i].lower() if casing == "lower" else s.iat[i].upper()
            df[col] = s
            notes.append({"column": col, "noise": "casing slips"})
        if spec.kind in ("numeric", "categorical") and rng.random() < 0.20:
            s = _as_object(df[col])
            for i in _rows(rng, len(s), _pick(rng, 0.002, 0.025)):
                s.iat[i] = None
            df[col] = s
            notes.append({"column": col, "noise": "null blip"})
        if spec.kind == "numeric" and rng.random() < 0.05:
            s = _as_object(df[col])
            span = spec.high - spec.low
            for i in rng.choice(len(s), size=int(rng.integers(1, 3)), replace=False):
                above = rng.random() < 0.7 or spec.low > 0
                s.iat[i] = int(round(spec.high + max(1.0, span * _pick(rng, 0.002, 0.02)))) if above \
                    else int(round(spec.low - max(1.0, span * _pick(rng, 0.002, 0.02))))
            df[col] = s
            notes.append({"column": col, "noise": "stale-doc bound"})
    if rng.random() < 0.20:
        dup = df.iloc[_rows(rng, len(df), _pick(rng, 0.001, 0.006))]
        df = pd.concat([df, dup], ignore_index=True)
        df = df.iloc[rng.permutation(len(df))].reset_index(drop=True)
        notes.append({"column": schema.KEY, "noise": "retried rows"})
    return df, notes


def duplicate_explosion(df, col, sev, rng):
    frac = {"subtle": _pick(rng, 0.008, 0.025), "moderate": _pick(rng, 0.05, 0.20), "obvious": _pick(rng, 0.4, 0.8)}[sev]
    dup = df.iloc[_rows(rng, len(df), frac)]
    out = pd.concat([df, dup], ignore_index=True)
    out = out.iloc[rng.permutation(len(out))].reset_index(drop=True)
    return {"duplicated_fraction": round(frac, 3), "frame": out}


def schema_edit_rename(df, col, rng):
    style = str(rng.choice(["underscore", "title", "upper", "suffix"]))
    new = {"underscore": col.replace("-", "_") if "-" in col else col + "_", "title": col.title(),
           "upper": col.upper(), "suffix": col + "_v2"}[style]
    return new, {"variant": "rename", "new_name": new}


# ------------------------------------------------------------------ driver
def applicable(defect: str, col: str) -> bool:
    kind = schema.BY_NAME[col].kind
    return {"type_drift": kind in ("numeric", "categorical"),
            "null_burst": kind in ("numeric", "categorical"),
            "unit_change": kind == "numeric" and col not in ("education-num",),
            "range_violation": kind == "numeric",
            "cardinality_collapse": kind == "categorical",
            "distribution_shift": kind in ("numeric", "categorical"),
            "duplicate_explosion": kind == "key",
            "schema_edit": kind in ("numeric", "categorical")}[defect]


def inject(frame: pd.DataFrame, rng: np.random.Generator, k: int | None = None) -> Injected:
    df = frame.copy()
    labels = {c: CLEAN for c in df.columns}
    details: list[dict] = []
    renamed: dict[str, str] = {}
    if k is None:
        k = int(rng.choice(len(K_DEFECTS_P), p=K_DEFECTS_P))
    used: set[str] = set()
    for _ in range(k):
        defect = str(rng.choice(DEFECTS))
        candidates = [c for c in schema.ORDER if c not in used and applicable(defect, c)]
        if not candidates:
            continue
        col = str(rng.choice(candidates))
        sev = str(rng.choice(SEVERITIES, p=SEVERITY_P))
        if defect == "duplicate_explosion":
            info = duplicate_explosion(df, col, sev, rng)
            df = info.pop("frame")
        elif defect == "schema_edit":
            if sev == "moderate":
                new, info = schema_edit_rename(df, col, rng)
                df = df.rename(columns={col: new})
                labels[new] = labels.pop(col)
                renamed[new] = col
                used.add(col)
                labels[new] = defect
                details.append({"column": new, "defect": defect, "severity": sev, **info})
                continue
            if sev == "subtle":
                pairs = [p for p in SWAP_PAIRS_SIMILAR if p[0] not in used and p[1] not in used and col in p]
                pair = pairs[0] if pairs else None
            else:
                others = [c for c in schema.ORDER if c not in used and c != col and applicable("schema_edit", c)
                          and schema.BY_NAME[c].kind != schema.BY_NAME[col].kind]
                pair = (col, str(rng.choice(others))) if others else None
            if not pair:
                continue
            a, b = pair
            df[a], df[b] = df[b].to_numpy(), df[a].to_numpy()
            for c in (a, b):
                labels[c] = defect
                used.add(c)
            details.append({"column": f"{a}<->{b}", "defect": defect, "severity": sev, "variant": "swap"})
            continue
        else:
            info = globals()[defect](df, col, sev, rng)
            if info is None:
                continue
        labels[col] = defect
        used.add(col)
        details.append({"column": col, "defect": defect, "severity": sev, **info})
    return Injected(df, labels, details, renamed)
