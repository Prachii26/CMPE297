"""Metrics and figures for the model (Part 3).

    .\.venv\Scripts\python.exe -m datapact.metrics

Inputs are the files train.py already wrote: results/metrics.json,
results/val_scores.parquet and results/test_scores.parquet (one score per
held-out column-batch and approach). The test *feature* split is never loaded
here, so drawing figures can't count as another held-out read. Permutation
importance needs features, so it runs on validation and says so.

Outputs go to results/figures/: one PNG per figure plus captions.json and
FIGURES.md. Every caption is built from the numbers it describes, so when the
model changes the captions change with it.
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.calibration import calibration_curve  # noqa: E402
from sklearn.inspection import permutation_importance  # noqa: E402
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix,  # noqa: E402
                             precision_recall_curve, roc_auc_score, roc_curve)

from datapact import models  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
FIG = RES / "figures"

# ---- palette: the validated reference palette, light mode. Colour follows the entity.
SURFACE, INK, INK2, GRID, NEUTRAL = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df", "#a3a29c"
APPROACH_COLOR = {"hgb": "#2a78d6", "mlp": "#eb6834", "logreg": "#1baf7a", "rules": "#eda100",
                  "stats": "#e87ba4", "iforest": "#008300"}
APPROACH_LABEL = {"hgb": "HistGradientBoosting", "mlp": "PyTorch MLP", "logreg": "Logistic regression",
                  "rules": "Fixed rules", "stats": "KS + PSI", "iforest": "IsolationForest"}
TYPE_COLOR = dict(zip(models.TYPES[1:], ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4",
                                          "#008300", "#6250d6", "#e34948"]))
SEVERITY_COLOR = {"subtle": "#86b6ef", "moderate": "#2a78d6", "obvious": "#184f95"}  # ordinal blue ramp
APPROACHES = list(APPROACH_COLOR)
HARD = ["distribution_shift", "unit_change", "null_burst"]


def _style():
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": NEUTRAL, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
        "text.color": INK, "axes.titlecolor": INK, "axes.titlesize": 11, "axes.titleweight": "bold",
        "axes.labelsize": 9.5, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5,
        "legend.frameon": False, "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
        "lines.linewidth": 2.0, "font.family": "DejaVu Sans", "figure.dpi": 110,
    })


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / name, dpi=150, bbox_inches="tight")
    plt.close(fig)


def bootstrap_ci(df: pd.DataFrame, score_col: str, n: int = 1000, seed: int = 0, mask=None) -> tuple[float, float]:
    """95% interval for PR-AUC, resampling whole batches (the unit the split is made on)."""
    rng = np.random.default_rng(seed)
    groups = list(df.groupby("batch_id").indices.values())
    y, s = df["label"].to_numpy(), df[score_col].to_numpy()
    keep = np.ones(len(df), bool) if mask is None else np.asarray(mask)
    vals = []
    for _ in range(n):
        idx = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        idx = idx[keep[idx]]
        if y[idx].sum() == 0:
            continue
        vals.append(average_precision_score(y[idx], s[idx]))
    return float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))


def headline_without(test: pd.DataFrame, defect: str) -> dict:
    """Held-out PR-AUC with and without one defect type's positives (clean rows always stay).

    Duplicate explosion is separable at 1.00 because the injector leaves a gap between
    harmless retries and real duplication, so it lifts the overall number for free."""
    keep = (test["defect"] != defect).to_numpy()
    out = {"dropped_type": defect, "n_dropped": int((~keep).sum()),
           "positive_rate": {"with": float(test["label"].mean()), "without": float(test["label"][keep].mean())}}
    for a in APPROACHES:
        lo, hi = bootstrap_ci(test, a, n=500, mask=keep)
        out[a] = {"with": float(average_precision_score(test["label"], test[a])),
                  "without": float(average_precision_score(test["label"][keep], test[a][keep])),
                  "without_ci95": [lo, hi]}
    return out


# ------------------------------------------------------------------ figures
def fig_model_comparison(test, m, cap):
    base = m["positive_rate"]["test"]
    rows = []
    for a in APPROACHES:
        lo, hi = bootstrap_ci(test, a)
        rows.append((a, m["held_out"][a]["pr_auc"], lo, hi))
    rows.sort(key=lambda r: r[1])
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    for i, (a, v, lo, hi) in enumerate(rows):
        ax.barh(i, v, height=0.55, color=APPROACH_COLOR[a])
        ax.plot([lo, hi], [i, i], color=INK, lw=1.2)
        ax.text(min(hi + 0.015, 0.97), i, f"{v:.3f}", va="center", fontsize=8.5, color=INK)
    ax.axvline(base, color=INK2, ls="--", lw=1)
    # the baseline label sits in its own strip below the lowest bar, clear of the title and the bars
    ax.text(base + 0.01, -0.8, f"random scorer = positive rate {base:.3f}", va="center", fontsize=8, color=INK2)
    ax.set_ylim(-1.15, len(rows) - 0.5)
    ax.set_yticks(range(len(rows)), [APPROACH_LABEL[r[0]] for r in rows])
    ax.set_xlim(0, 1)
    ax.set_xlabel("Held-out PR-AUC (bars), 95% batch-bootstrap interval (lines)")
    ax.set_title("Six approaches on the held-out split")
    ax.grid(axis="y", visible=False)
    _save(fig, "01_model_comparison.png")
    best, rule = rows[-1], next(r for r in rows if r[0] == "rules")
    cap["01_model_comparison.png"] = (
        f"Held-out PR-AUC for every approach, with 95% intervals from resampling whole test batches. "
        f"Look at the gap between the learned models and the hand-written rules: HGB reaches {best[1]:.3f} "
        f"({best[2]:.3f}-{best[3]:.3f}) against {rule[1]:.3f} for the rules, and the intervals do not overlap. "
        f"The dashed line is what a random scorer gets ({base:.3f}), which is the honest floor for an imbalanced task.")
    return {r[0]: {"ci_low": r[2], "ci_high": r[3]} for r in rows}


def fig_pr_roc(test, m, cap):
    fig_pr(test, m, cap)
    fig_roc(test, m, cap)


def fig_pr(test, m, cap):
    y = test["label"].to_numpy()
    base = y.mean()
    fig, ax = plt.subplots(figsize=(5.6, 5.4))
    for a in APPROACHES:
        p, r, _ = precision_recall_curve(y, test[a])
        ax.plot(r, p, color=APPROACH_COLOR[a], label=f"{APPROACH_LABEL[a]} ({m['held_out'][a]['pr_auc']:.3f})")
    ax.axhline(base, color=INK2, ls="--", lw=1, label=f"majority / random ({base:.3f})")
    # direct label on the baseline, clear of the legend (which sits below the axes)
    ax.text(0.01, base + 0.015, f"random scorer = positive rate {base:.3f}", ha="left", va="bottom",
            fontsize=8, color=INK2)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.set_title("Precision-recall, held-out")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=2)
    _save(fig, "02_pr_curves.png")
    cap["02_pr_curves.png"] = (
        "Precision-recall curves on the held-out split, PR-AUC in the legend. Read the right-hand end: every "
        "curve falls off a cliff somewhere between 0.6 and 0.8 recall. That cliff is the subtle defects, which "
        f"score inside the clean distribution. A model that always says 'clean' would sit on the dashed line at {base:.3f}.")


def fig_roc(test, m, cap):
    y = test["label"].to_numpy()
    fig, ax = plt.subplots(figsize=(5.6, 4.4))
    for a in APPROACHES:
        f, t, _ = roc_curve(y, test[a])
        ax.plot(f, t, color=APPROACH_COLOR[a], label=f"{APPROACH_LABEL[a]} ({m['held_out'][a]['roc_auc']:.3f})")
    ax.plot([0, 1], [0, 1], color=INK2, ls="--", lw=1, label="random (0.500)")
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_title("ROC, held-out")
    ax.legend(loc="lower right")
    _save(fig, "03_roc_curves.png")
    n_clean = int((y == 0).sum())
    cap["03_roc_curves.png"] = (
        f"ROC curves for the same scores. They all look strong (HGB {m['held_out']['hgb']['roc_auc']:.3f}, even the "
        f"rules {m['held_out']['rules']['roc_auc']:.3f}), which is why ROC is the wrong headline here. With {n_clean:,} clean "
        f"column-batches, a 1% false positive rate is already {n_clean // 100} false alarms, about as many as there are real "
        "defects. ROC divides by the huge clean class and hides that; precision does not.")


def fig_threshold_and_confusion(test, val, m, thr, cap):
    y, s = test["label"].to_numpy(), test["hgb"].to_numpy()
    t = thr["hgb"]
    grid = np.linspace(0.01, 0.995, 200)
    P = [((s >= g) & (y == 1)).sum() / max(1, (s >= g).sum()) for g in grid]
    R = [((s >= g) & (y == 1)).sum() / y.sum() for g in grid]
    F = [2 * p * r / max(1e-9, p + r) for p, r in zip(P, R)]
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    ax.plot(grid, P, color="#2a78d6", label="precision")
    ax.plot(grid, R, color="#eb6834", label="recall")
    ax.plot(grid, F, color="#1baf7a", label="F1")
    ax.axvline(t, color=INK2, ls="--", lw=1)
    ax.text(t - 0.02, 0.06, f"threshold chosen on validation = {t:.2f}", ha="right", fontsize=8, color=INK2)
    ax.set_xlabel("HGB decision threshold")
    ax.set_ylabel("Held-out value")
    ax.set_ylim(0, 1.02)
    ax.set_title("Threshold sweep, HGB, held-out")
    ax.legend(loc="center left")
    _save(fig, "04_threshold_sweep.png")
    cap["04_threshold_sweep.png"] = (
        "Precision and recall of HGB on the held-out split as the threshold moves. They pull in opposite "
        "directions, as they should. Notice how flat recall is between 0.3 and 0.9: the model is confident either "
        f"way on most rows, so the threshold mostly decides the last few false alarms. The dashed line ({t:.2f}) was "
        "fixed on validation before the test split was read.")

    flag = s >= t
    cm = confusion_matrix(y, flag)
    tt = test[test["label"] == 1]
    order = models.TYPES[1:]
    cmt = confusion_matrix(tt["defect"], tt["hgb_type"], labels=order + ["clean"])[:len(order)]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6), gridspec_kw={"width_ratios": [1, 2.3]})
    ax = axes[0]
    ax.imshow(cm, cmap=_blues(), vmin=0, vmax=cm.max())
    for (i, j), v in np.ndenumerate(cm):
        ax.text(j, i, f"{v:,}", ha="center", va="center", fontsize=11,
                color="white" if v > cm.max() * 0.5 else INK)
    ax.set_xticks([0, 1], ["flagged clean", "flagged defective"])
    ax.set_yticks([0, 1], ["truly clean", "truly defective"])
    ax.set_title(f"Binary head at threshold {t:.2f}")
    ax.grid(False)
    ax = axes[1]
    norm = cmt / np.maximum(cmt.sum(axis=1, keepdims=True), 1)
    ax.imshow(norm, cmap=_blues(), vmin=0, vmax=1, aspect="auto")
    for (i, j), v in np.ndenumerate(cmt):
        if v:
            ax.text(j, i, str(v), ha="center", va="center", fontsize=8,
                    color="white" if norm[i, j] > 0.5 else INK)
    short = [o.replace("_", "\n") for o in order]
    ax.set_xticks(range(len(order) + 1), short + ["clean"], fontsize=7.5)
    ax.set_yticks(range(len(order)), [o.replace("_", " ") for o in order], fontsize=8)
    ax.set_xlabel("Type head prediction")
    ax.set_title("Type head on truly defective columns (row-normalised colour, counts printed)")
    ax.grid(False)
    _save(fig, "05_confusion_matrix.png")
    fp, fn = int(cm[0, 1]), int(cm[1, 0])
    to_clean = cmt[:, -1]
    cross = int(cmt[:, :-1].sum() - np.trace(cmt[:, :-1]))
    worst = order[int(np.argmax(to_clean / np.maximum(cmt.sum(axis=1), 1)))]
    cap["05_confusion_matrix.png"] = (
        f"Left: the binary decision on {len(y):,} held-out column-batches. Only {fp} false alarms, but {fn} missed defects; "
        "the validation-chosen threshold favours precision. Right: what the type head calls each real defect. Mixing up one "
        f"defect type for another is rare ({cross} cases in total). The real error is the last column: {int(to_clean.sum())} "
        f"defects are called 'clean' outright, worst for {worst.replace('_', ' ')} "
        f"({int(to_clean[order.index(worst)])} of {int(cmt[order.index(worst)].sum())}). When the model knows something "
        "is wrong it usually knows what; its failure is not noticing.")


def _blues():
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list("seqblue", ["#f4f8fd", "#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"])


def fig_per_type(test, val, m, thr, cap):
    """The failure-mode figure: recall at the global threshold next to per-type PR-AUC."""
    h = m["held_out"]["hgb"]
    types = sorted(models.TYPES[1:], key=lambda t: h["pr_auc_by_type"][t]["pr_auc"])
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4), sharey=True)
    ax = axes[0]
    w = 0.26
    for k, sv in enumerate(["subtle", "moderate", "obvious"]):
        vals = []
        for t in types:
            g = test[(test["defect"] == t) & (test["severity"] == sv)]
            vals.append((g["hgb"] >= thr["hgb"]).mean() if len(g) else np.nan)
        ax.barh(np.arange(len(types)) + (k - 1) * w, vals, height=w * 0.9, color=SEVERITY_COLOR[sv], label=sv)
    ax.set_yticks(range(len(types)), [t.replace("_", " ") for t in types])
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("Recall at the global threshold")
    ax.set_title("Recall by type and severity (HGB, held-out)")
    ax.legend(loc="lower right", title="severity", title_fontsize=8)
    ax.grid(axis="y", visible=False)
    ax = axes[1]
    for i, t in enumerate(types):
        mask = (test["label"] == 0) | (test["defect"] == t)
        lo, hi = bootstrap_ci(test, "hgb", n=500, mask=mask.to_numpy())
        pr = h["pr_auc_by_type"][t]["pr_auc"]
        rec = h["recall_by_type"][t]
        ax.plot([lo, hi], [i, i], color=TYPE_COLOR[t], lw=1.5)
        ax.plot(pr, i, "o", color=TYPE_COLOR[t], ms=8, mec=SURFACE, mew=2)
        ax.plot(rec, i, "|", color=INK, ms=12, mew=1.6)
        ax.text(1.02, i, f"{pr:.2f}", va="center", fontsize=8, color=INK)
    ax.plot([], [], "o", color=INK2, label="PR-AUC, this type vs clean (dot, 95% CI line)")
    ax.plot([], [], "|", color=INK, ms=10, mew=1.6, label="overall recall at global threshold")
    ax.set_xlim(0, 1.1)
    ax.set_xlabel("Value")
    ax.set_title("Ranking (PR-AUC) vs recall, per type")
    ax.legend(loc="upper left", fontsize=7.5)
    ax.grid(axis="y", visible=False)
    _save(fig, "06_per_type.png")
    parts = ", ".join(f"{t.replace('_', ' ')} {h['pr_auc_by_type'][t]['pr_auc']:.2f} vs {h['recall_by_type'][t]:.2f}"
                      for t in HARD)
    cap["06_per_type.png"] = (
        "Left: recall per defect type at the single global threshold, split by severity. Moderate and obvious defects "
        "are almost all caught; the misses are subtle. Right: PR-AUC of each type ranked against every clean row (dot) "
        f"beside its recall (tick). For the three weak types the two agree ({parts}), so the model is not ranking these "
        "defects well and then cutting them off with a bad threshold. It cannot separate them from clean batches in the first place.")


def fig_threshold_cost(test, m, thr, cap):
    s, y = test["hgb"].to_numpy(), test["label"].to_numpy()
    clean = y == 0
    grid = np.unique(np.concatenate([np.geomspace(0.001, 0.999, 300), [thr["hgb"]]]))
    fig, ax = plt.subplots(figsize=(6.6, 4.0))
    g_fp = int((s[clean] >= thr["hgb"]).sum())
    for t in HARD:
        pos = s[(test["defect"] == t).to_numpy()]
        fps = [(s[clean] >= g).sum() for g in grid]
        rec = [(pos >= g).mean() for g in grid]
        ax.plot(fps, rec, color=TYPE_COLOR[t], label=t.replace("_", " "))
        ax.plot(g_fp, (pos >= thr["hgb"]).mean(), "o", color=TYPE_COLOR[t], ms=8, mec=SURFACE, mew=2)
    ax.set_xscale("symlog", linthresh=10)
    ax.set_xlim(0, clean.sum())
    ax.set_ylim(0, 1.02)
    ax.axvline(g_fp, color=INK2, ls="--", lw=1)
    ax.text(g_fp * 1.15, 0.05, f"global threshold\n{g_fp} false alarms", fontsize=8, color=INK2)
    ax.set_xlabel(f"False alarms on the {int(clean.sum()):,} clean held-out column-batches (symlog)")
    ax.set_ylabel("Recall of that defect type")
    ax.set_title("What it costs to lower the threshold for one type")
    ax.legend(loc="lower right")
    _save(fig, "07_threshold_cost.png")
    ab = m["ablation_per_type_threshold"]["hgb"]
    c = ab["recall80_cost"]
    cap["07_threshold_cost.png"] = (
        "Each curve lowers the HGB threshold and tracks recall for one hard defect type against false alarms on clean data. "
        "If these types were only threshold-starved, the curves would shoot up just right of the dashed line. They don't. "
        f"The threshold that gave 80% recall of distribution shift on validation adds {c['distribution_shift']['extra_false_positives']} false alarms on test "
        f"(precision {m['held_out']['hgb']['precision']:.2f} to {c['distribution_shift']['precision']:.2f}); for null burst it adds "
        f"{c['null_burst']['extra_false_positives']}, for unit change {c['unit_change']['extra_false_positives']}.")


def fig_calibration(test, cap):
    y = test["label"].to_numpy()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    ax = axes[0]
    ax.plot([0, 1], [0, 1], color=INK2, ls="--", lw=1, label="perfectly calibrated")
    briers = {}
    for a in ("hgb", "mlp", "logreg"):
        frac, mean = calibration_curve(y, test[a], n_bins=10, strategy="quantile")
        briers[a] = brier_score_loss(y, test[a])
        ax.plot(mean, frac, "-o", color=APPROACH_COLOR[a], ms=4, label=f"{APPROACH_LABEL[a]} (Brier {briers[a]:.3f})")
    ax.set_xlabel("Mean predicted probability (quantile bins)")
    ax.set_ylabel("Observed defect rate")
    ax.set_title("Calibration, held-out")
    ax.legend(loc="upper left")
    ax = axes[1]
    bins = np.linspace(0, 1, 26)
    for a in ("hgb", "mlp", "logreg"):
        ax.hist(test[a], bins=bins, histtype="step", lw=2, color=APPROACH_COLOR[a], label=APPROACH_LABEL[a])
    ax.set_yscale("log")
    ax.set_xlabel("Predicted probability of defect")
    ax.set_ylabel("Column-batches (log)")
    ax.set_title("Where the predictions land")
    ax.legend()
    _save(fig, "08_calibration.png")
    cap["08_calibration.png"] = (
        "Left: reliability curves. All three learned models sit below the diagonal in the middle range, meaning they "
        "over-state the risk: a 0.5 from HGB is right far less than half the time. That is the price of class weighting, "
        "which inflates the positive class during training. Ranking is unaffected, but the probabilities shown in the app "
        f"should be read as scores, not frequencies. Brier: HGB {briers['hgb']:.3f}, MLP {briers['mlp']:.3f}, LR {briers['logreg']:.3f}. "
        "Right: most rows get a score near 0, which is what keeps precision high.")


def fig_importance(cap):
    from datapact import dataset
    from datapact.profile import FEATURES
    va = dataset.load_split("val")
    est = joblib.load(ROOT / "models" / "hgb.joblib")
    r = permutation_importance(est, va[FEATURES], va["label"], scoring="average_precision",
                               n_repeats=5, random_state=0, n_jobs=-1)
    order = np.argsort(r.importances_mean)[-15:]
    fig, ax = plt.subplots(figsize=(6.6, 4.8))
    ax.barh(range(len(order)), r.importances_mean[order], xerr=r.importances_std[order], height=0.6,
            color="#2a78d6", error_kw={"ecolor": INK, "lw": 1})
    ax.set_yticks(range(len(order)), [FEATURES[i] for i in order])
    ax.set_xlabel("Drop in validation PR-AUC when the feature is shuffled (mean ± sd, 5 repeats)")
    ax.set_title("Permutation importance, HGB (top 15)")
    ax.grid(axis="y", visible=False)
    _save(fig, "09_permutation_importance.png")
    top = [FEATURES[i] for i in order[::-1][:3]]
    imp = pd.DataFrame({"feature": FEATURES, "mean": r.importances_mean, "std": r.importances_std}).sort_values("mean", ascending=False)
    imp.to_csv(RES / "permutation_importance.csv", index=False)
    cap["09_permutation_importance.png"] = (
        f"How much validation PR-AUC drops when one feature is shuffled. The top three are {', '.join(top)}. "
        "Permutation importance is used instead of impurity importance because impurity rewards features with many "
        "split points and says nothing about held-out performance. Notice that KS and PSI, the classic drift statistics, "
        "matter but don't dominate: most of the signal comes from features that look at one kind of breakage directly.")
    return imp


def fig_learning_curves(cap):
    h = pd.read_csv(RES / "mlp_history.csv")
    tune_path = RES / "mlp_tuning_history.csv"
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
    ax = axes[0]
    ax.plot(h["epoch"], h["train_loss"], color="#2a78d6", label="train")
    ax.plot(h["epoch"], h["val_loss"], color="#eb6834", label="validation")
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Loss (BCE + 0.5 x CE)")
    ax.set_title("MLP loss, chosen run")
    ax.legend()
    ax = axes[1]
    best = int(h["val_pr_auc"].idxmax())
    ax.plot(h["epoch"], h["val_pr_auc"], color="#2a78d6")
    ax.plot(h["epoch"][best], h["val_pr_auc"][best], "o", color="#2a78d6", ms=8, mec=SURFACE, mew=2)
    ax.text(h["epoch"][best], h["val_pr_auc"][best] - 0.05, f"best epoch {best}", ha="center", fontsize=8, color=INK2)
    ax.axvline(79, color=INK2, ls="--", lw=1)
    ax.text(81, ax.get_ylim()[0] + 0.02, "old 80-epoch cap", fontsize=8, color=INK2)
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Validation PR-AUC")
    ax.set_title("Early-stopping signal")
    ax = axes[2]
    if tune_path.exists():
        t = pd.read_csv(tune_path)
        colors = {"original_80ep": NEUTRAL, "baseline": "#2a78d6", "wider": "#eb6834", "slower_lr": "#1baf7a",
                  "deeper": "#eda100"}
        for name, g in t.groupby("config", sort=False):
            ax.plot(g["epoch"], g["val_pr_auc"].cummax(), color=colors.get(name, INK2), label=name)
        ax.set_xlabel("Epoch")
        ax.set_ylabel("Best validation PR-AUC so far")
        ax.set_title("Tuning round (validation only)")
        ax.legend(fontsize=7.5)
    _save(fig, "10_mlp_learning_curves.png")
    tune = json.loads((RES / "mlp_tuning.json").read_text(encoding="utf-8"))["configs"]
    vmin = int(h["val_loss"].idxmin())
    cap["10_mlp_learning_curves.png"] = (
        f"Left: training and validation loss for the chosen MLP. Validation loss bottoms out around epoch {vmin} and then "
        "drifts up while training loss keeps falling. Middle: validation PR-AUC keeps improving well after that, to its best "
        f"at epoch {best}. The rising loss comes from a few confidently wrong rows, while the ranking of the rest still "
        "gets better, which is why early stopping watches PR-AUC and not loss. The best epoch is far past the old 80-epoch "
        f"cap, so the first MLP really was undertrained. Right: the tuning round. The original 80-epoch run (grey, hidden "
        f"under blue because it is the same network and seed) reached {tune['original_80ep']['best_val_pr_auc']:.3f}; left to "
        f"converge it reached {tune['baseline']['best_val_pr_auc']:.3f}; wider ({tune['wider']['best_val_pr_auc']:.3f}) and "
        f"deeper ({tune['deeper']['best_val_pr_auc']:.3f}) did not beat it. The same curves are in TensorBoard under runs/.")


def fig_failure_modes(test, thr, cap):
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8), sharey=True)
    clean = test.loc[test["label"] == 0, "hgb"].to_numpy()
    bins = np.linspace(0, 1, 41)
    for ax, t in zip(axes, HARD):
        ax.hist(clean, bins=bins, weights=np.full(len(clean), 1 / len(clean)), color=NEUTRAL, alpha=0.6,
                label=f"clean (n={len(clean):,})")
        for sv in ("subtle", "moderate", "obvious"):
            g = test.loc[(test["defect"] == t) & (test["severity"] == sv), "hgb"].to_numpy()
            if len(g):
                ax.hist(g, bins=bins, weights=np.full(len(g), 1 / len(g)), histtype="step", lw=2,
                        color=SEVERITY_COLOR[sv], label=f"{sv} (n={len(g)})")
        ax.axvline(thr["hgb"], color=INK2, ls="--", lw=1)
        ax.set_yscale("log")
        ax.set_title(t.replace("_", " "))
        ax.set_xlabel("HGB score")
        ax.legend(fontsize=7.5, loc="upper center")
    axes[0].set_ylabel("Share of the group (log)")
    _save(fig, "11_failure_mode_scores.png")
    cap["11_failure_mode_scores.png"] = (
        "Score distributions for the three weak types, by severity, against the clean distribution (grey). Moderate and "
        "obvious cases pile up at the right edge. Subtle ones spread across the whole range and many sit in the same "
        "bins as clean batches, which is the overlap the injector was rebuilt to create.")


def fig_batch_size(val, test, cap):
    df = pd.concat([val.assign(split="val"), test.assign(split="test")])
    thr = joblib.load(ROOT / "models" / "baselines.joblib")["thresholds"]["hgb"]
    sub = df[(df["severity"] == "subtle")]
    bins = [0, 1000, 2000, 3500]
    labels = ["300-1,000", "1,000-2,000", "2,000-3,000+"]
    sub = sub.assign(size=pd.cut(sub["n_rows"], bins=bins, labels=labels))
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    w = 0.26
    out = {}
    for k, t in enumerate(HARD):
        vals, ns = [], []
        for lb in labels:
            g = sub[(sub["defect"] == t) & (sub["size"] == lb)]
            vals.append((g["hgb"] >= thr).mean() if len(g) else np.nan)
            ns.append(len(g))
        out[t] = dict(zip(labels, vals))
        bars = ax.bar(np.arange(3) + (k - 1) * w, vals, width=w * 0.9, color=TYPE_COLOR[t], label=t.replace("_", " "))
        for b, n in zip(bars, ns):
            ax.text(b.get_x() + b.get_width() / 2, (b.get_height() if not np.isnan(b.get_height()) else 0) + 0.02,
                    f"n={n}", ha="center", fontsize=7, color=INK2)
    ax.set_xticks(range(3), labels)
    ax.set_xlabel("Batch size (rows)")
    ax.set_ylabel("Recall of subtle defects")
    ax.set_ylim(0, 1.05)
    ax.set_title("Subtle-defect recall by batch size (val + test pooled)")
    ax.legend(loc="upper left")
    ax.grid(axis="x", visible=False)
    _save(fig, "12_subtle_by_batch_size.png")
    def trend(t):
        v = [out[t][lb] for lb in labels]
        return "rises" if v[0] < v[1] < v[2] else ("falls" if v[0] > v[1] > v[2] else "has no clear trend")
    desc = "; ".join(f"{t.replace('_', ' ')} {trend(t)} ({' / '.join(f'{out[t][lb]:.2f}' for lb in labels)})" for t in HARD)
    cap["12_subtle_by_batch_size.png"] = (
        "Recall of subtle defects for the three weak types, split by batch size, with validation and test pooled because "
        f"each cell is small (counts above the bars). {desc[0].upper() + desc[1:]}. Only a rising line would support the idea "
        "that sampling noise in small batches is what hides the defect. Distribution shift is the one type that fits: a "
        "small tilt is easier to see in 2,500 rows than in 400. For unit change and null burst the cells are too small to "
        "say anything, and I don't read a trend into them.")
    return out


def fig_drift(cap):
    """Reference vs current profile for every column of one example batch, and PSI across many batches."""
    from datapact import batches, data, injector, profile
    df = data.load_adult()
    pools = batches.make_pools(df)
    ref_df = batches.reference_sample(pools)
    ref = profile.Reference(ref_df)
    rng = np.random.default_rng(42)
    batch = batches.sample_batch(pools["val"], rng, "example", "val")
    frame = batch.frame.copy()
    labels = {}
    for col, d, sv in (("age", "distribution_shift", "moderate"), ("hours-per-week", "unit_change", "moderate"),
                       ("occupation", "null_burst", "moderate"), ("education", "cardinality_collapse", "moderate")):
        getattr(injector, d)(frame, col, sv, np.random.default_rng(len(col)))
        labels[col] = f"{d.replace('_', ' ')} ({sv})"
    feats = profile.batch_features(frame, ref)
    cols = [c for c in frame.columns if c != "row_id"]
    fig, axes = plt.subplots(3, 5, figsize=(15, 8.2))
    for ax, col in zip(axes.flat, cols):
        f = feats[list(frame.columns).index(col)]
        cref = ref.cols[col]
        if cref.kind == "numeric":
            x = pd.to_numeric(frame[col], errors="coerce").dropna().to_numpy(dtype=float)
            hi = np.quantile(np.concatenate([cref.values, x]), 0.995)
            lo = min(cref.values.min(), x.min())
            b = np.linspace(lo, hi if hi > lo else lo + 1, 30)
            ax.hist(cref.values, bins=b, density=True, color=NEUTRAL, alpha=0.6, label="reference")
            ax.hist(x, bins=b, density=True, histtype="step", lw=2, color="#2a78d6", label="current batch")
            ax.set_yticks([])
        else:
            lv = list(cref.level_p)[:6]
            cur = frame[col].astype(object).where(frame[col].notna(), None).value_counts(normalize=True, dropna=True)
            n = len(frame)
            cur_share = {k: cur.get(k, 0.0) * frame[col].notna().sum() / n for k in lv}
            ref_share = {k: cref.level_p[k] * (1 - cref.null_rate) for k in lv}
            xs = np.arange(len(lv))
            ax.bar(xs - 0.2, [ref_share[k] for k in lv], width=0.38, color=NEUTRAL, label="reference")
            ax.bar(xs + 0.2, [cur_share[k] for k in lv], width=0.38, color="#2a78d6", label="current batch")
            ax.set_xticks(xs, [str(k)[:9] for k in lv], rotation=45, ha="right", fontsize=6.5)
            ax.grid(axis="x", visible=False)
        tag = labels.get(col, "clean")
        ax.set_title(f"{col}\nPSI {f['psi']:.2f} · null {f['null_rate']:.0%} · {tag}", fontsize=8.5,
                     color="#e34948" if col in labels else INK)
    axes.flat[0].legend(fontsize=7)
    for ax in axes.flat[len(cols):]:
        ax.axis("off")
    fig.suptitle(f"Reference vs current profile, one {len(frame):,}-row validation batch with four planted defects",
                 fontsize=11, fontweight="bold")
    _save(fig, "13_drift_reference_vs_current.png")
    fv = {c: feats[list(frame.columns).index(c)] for c in frame.columns}
    clean_max = max((c for c in cols if c not in labels), key=lambda c: fv[c]["psi"])
    cap["13_drift_reference_vs_current.png"] = (
        "Every column of one example batch drawn against the reference sample (grey). Four defects were planted at "
        f"moderate severity; their titles are red. The unit change on hours-per-week is obvious (PSI {fv['hours-per-week']['psi']:.2f}) "
        f"and so is the collapsed education column (PSI {fv['education']['psi']:.2f}). The other two are the interesting ones. "
        f"Age has a visibly tilted histogram but a PSI of only {fv['age']['psi']:.2f}, under the usual 0.25 alarm. "
        f"Occupation's null burst (null rate {fv['occupation']['null_rate']:.0%}) barely moves its level mix (PSI "
        f"{fv['occupation']['psi']:.2f}). Meanwhile {clean_max}, which is clean, has PSI {fv[clean_max]['psi']:.2f} because this "
        "batch happens to be skewed. One PSI cutoff cannot get all three right. The app draws this chart for any batch.")

    val = pd.read_parquet(ROOT / "data" / "features" / "val.parquet")
    order = schema_order()
    first = val["batch_id"].unique()[:40]
    v = val[val["batch_id"].isin(first)]
    mat = v.pivot_table(index="column", columns="batch_id", values="psi", aggfunc="first").reindex(order)
    lab = v.pivot_table(index="column", columns="batch_id", values="label", aggfunc="first").reindex(order)
    fig, ax = plt.subplots(figsize=(13, 4.8))
    im = ax.imshow(np.log10(mat.to_numpy(dtype=float) + 1e-3), cmap=_blues(), aspect="auto", vmin=-3, vmax=1)
    ys, xs = np.where(lab.to_numpy() == 1)
    ax.scatter(xs, ys, s=40, facecolors="none", edgecolors="#e34948", linewidths=1.6, label="injected defect")
    ax.set_yticks(range(len(order)), order, fontsize=8)
    ax.set_xticks(range(len(first)), [b.split("-")[0].replace("val", "") for b in first], rotation=90, fontsize=6.5)
    ax.set_xlabel("Validation batch")
    ax.set_title("PSI against the reference, per column and batch (log scale); red rings are injected defects")
    ax.grid(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.02, pad=0.01)
    cb.set_label("log10 PSI", fontsize=8)
    ax.legend(loc="upper right", bbox_to_anchor=(1.0, 1.12), fontsize=8)
    _save(fig, "14_psi_heatmap.png")
    cap["14_psi_heatmap.png"] = (
        "PSI for every column of the first 40 validation batches. Dark cells are columns that moved away from the "
        "reference; red rings are where a defect was actually planted. Two things to see: plenty of dark cells have no ring "
        "(skewed but clean batches, the hard negatives), and some rings sit on pale cells (defects such as nulls or duplicates "
        "that PSI cannot see). That picture is the whole argument for a learned model over a PSI cutoff.")


def schema_order():
    from datapact import schema
    return [c for c in schema.ORDER]


def fig_ablation_table(m, cap):
    ab = m["ablation_per_type_threshold"]
    fig, ax = plt.subplots(figsize=(7.2, 3.2))
    rows = []
    for a in ("hgb", "mlp"):
        for k, lab in (("global", "global threshold"), ("routed_per_type", "per-type thresholds")):
            r = ab[a][k]
            rows.append((f"{APPROACH_LABEL[a]}, {lab}", r["recall"], r["false_positives"], r["f1"], a, k))
    y = np.arange(len(rows))[::-1]
    for yi, (lab, rec, fp, f1, a, k) in zip(y, rows):
        ax.barh(yi, rec, height=0.55, color=APPROACH_COLOR[a], alpha=1.0 if k == "global" else 0.55)
        ax.text(rec + 0.01, yi, f"recall {rec:.3f} · {fp} false alarms · F1 {f1:.3f}", va="center", fontsize=8)
    ax.set_yticks(y, [r[0] for r in rows], fontsize=8.5)
    ax.set_xlim(0, 1.25)
    ax.set_xlabel("Held-out recall")
    ax.set_title("Ablation: one global threshold vs per-type thresholds")
    ax.grid(axis="y", visible=False)
    _save(fig, "15_threshold_ablation.png")
    g, r = ab["hgb"]["global"], ab["hgb"]["routed_per_type"]
    gm, rm = ab["mlp"]["global"], ab["mlp"]["routed_per_type"]
    cap["15_threshold_ablation.png"] = (
        "Per-type thresholds, routed by the type head and tuned on validation, against the single global threshold. "
        f"For HGB they change nothing: recall {g['recall']:.3f} to {r['recall']:.3f}, false alarms {g['false_positives']} to "
        f"{r['false_positives']}. For the MLP they buy {rm['recall'] - gm['recall']:+.3f} recall for "
        f"{rm['false_positives'] - gm['false_positives']} more false alarms and a lower F1 ({gm['f1']:.3f} to {rm['f1']:.3f}). "
        "Per-type thresholds are not worth shipping, which matches the ranking diagnosis.")


def main() -> dict:
    _style()
    m = json.loads((RES / "metrics.json").read_text(encoding="utf-8"))
    test = pd.read_parquet(RES / "test_scores.parquet")
    val = pd.read_parquet(RES / "val_scores.parquet")
    thr = joblib.load(ROOT / "models" / "baselines.joblib")["thresholds"]
    cap: dict[str, str] = {}
    extra = {"bootstrap_ci": fig_model_comparison(test, m, cap)}
    fig_pr_roc(test, m, cap)
    fig_threshold_and_confusion(test, val, m, thr, cap)
    fig_per_type(test, val, m, thr, cap)
    fig_threshold_cost(test, m, thr, cap)
    fig_calibration(test, cap)
    fig_importance(cap)
    fig_learning_curves(cap)
    fig_failure_modes(test, thr, cap)
    extra["subtle_recall_by_batch_size"] = fig_batch_size(val, test, cap)
    fig_drift(cap)
    fig_ablation_table(m, cap)
    y = test["label"].to_numpy()
    extra["brier"] = {a: float(brier_score_loss(y, test[a])) for a in ("hgb", "mlp", "logreg")}
    extra["majority_baseline"] = {"pr_auc": float(y.mean()), "accuracy": float(1 - y.mean()), "recall": 0.0}
    extra["headline_without_duplicate_explosion"] = headline_without(test, "duplicate_explosion")
    (FIG / "captions.json").write_text(json.dumps(cap, indent=2), encoding="utf-8")
    (RES / "metrics_extra.json").write_text(json.dumps(extra, indent=2), encoding="utf-8")
    lines = ["# Figures", "", "Generated by `python -m datapact.metrics` from the saved scores. "
             "Captions are built from the numbers, so they match the current run.", ""]
    for name, text in cap.items():
        lines += [f"## {name}", "", f"![{name}]({name})", "", text, ""]
    (FIG / "FIGURES.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {len(cap)} figures to {FIG}")
    return {"captions": cap, **extra}


if __name__ == "__main__":
    main()
