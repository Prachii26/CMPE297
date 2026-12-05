"""Matplotlib charts for the app: reference vs current, per column or as a grid."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from datapact import metrics as M  # noqa: E402
from datapact import profile, schema  # noqa: E402


def _panel(ax, ref_vals, cur, title, kind, red=False):
    if kind in ("numeric", "key"):
        x = pd.to_numeric(pd.Series(cur), errors="coerce").dropna().to_numpy(dtype=float)
        r = np.asarray(ref_vals, dtype=float)
        if len(x) == 0:
            ax.text(0.5, 0.5, "no numeric values", ha="center", transform=ax.transAxes)
        else:
            both = np.concatenate([r, x])
            lo, hi = np.quantile(both, 0.002), np.quantile(both, 0.998)
            b = np.linspace(lo, hi if hi > lo else lo + 1, 30)
            ax.hist(r, bins=b, density=True, color=M.NEUTRAL, alpha=0.6, label="reference")
            ax.hist(np.clip(x, lo, hi), bins=b, density=True, histtype="step", lw=2, color="#2a78d6", label="current")
        ax.set_yticks([])
    else:
        ref_p = ref_vals
        lv = list(ref_p)[:6]
        vc = pd.Series([str(v) for v in cur if v is not None]).value_counts(normalize=True)
        xs = np.arange(len(lv))
        ax.bar(xs - 0.2, [ref_p[k] for k in lv], width=0.38, color=M.NEUTRAL, label="reference")
        ax.bar(xs + 0.2, [vc.get(k, 0.0) for k in lv], width=0.38, color="#2a78d6", label="current")
        ax.set_xticks(xs, [str(k)[:9] for k in lv], rotation=45, ha="right", fontsize=6.5)
        ax.grid(axis="x", visible=False)
    ax.set_title(title, fontsize=8.5, color="#e34948" if red else M.INK)


def drift_grid(frame: pd.DataFrame, ref: profile.Reference, highlight=()):
    M._style()
    feats = profile.batch_features(frame, ref)
    cols = [c for c in frame.columns if c != schema.KEY]
    n = len(cols)
    rows = int(np.ceil(n / 5))
    fig, axes = plt.subplots(rows, 5, figsize=(15, 2.8 * rows))
    for ax, col in zip(axes.flat, cols):
        i = list(frame.columns).index(col)
        cref, known = ref.match(col, i)
        f = feats[i]
        vals = frame[col].astype(object).where(frame[col].notna(), None).tolist()
        title = f"{col}{'' if known else ' (unknown name)'}\nPSI {f['psi']:.2f} · null {f['null_rate']:.0%}"
        _panel(ax, cref.values if cref.kind != "categorical" else cref.level_p, vals, title, cref.kind, col in highlight)
    for ax in axes.flat[n:]:
        ax.axis("off")
    axes.flat[0].legend(fontsize=7)
    fig.tight_layout()
    return fig


def drift_one(before: pd.DataFrame, after: pd.DataFrame, col: str):
    M._style()
    kind = schema.BY_NAME[col].kind
    fig, ax = plt.subplots(figsize=(6, 2.8))
    b = before[col].astype(object).where(before[col].notna(), None).tolist()
    a = after[col].astype(object).where(after[col].notna(), None).tolist()
    if kind in ("numeric", "key"):
        _panel(ax, pd.to_numeric(pd.Series(b), errors="coerce").dropna().to_numpy(), a,
               f"{col}: before (grey) vs after (blue)", kind)
    else:
        ref_p = pd.Series([str(v) for v in b if v is not None]).value_counts(normalize=True).to_dict()
        _panel(ax, ref_p, a, f"{col}: before (grey) vs after (blue)", kind)
    fig.tight_layout()
    return fig
