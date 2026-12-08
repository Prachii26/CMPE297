"""The six approaches: three learned model families and three non-learned baselines.

Learned (each has a binary head and a defect-type head):
  hgb      sklearn HistGradientBoostingClassifier, class_weight="balanced"
  mlp      a small PyTorch MLP with two heads, trained with a real loop and TensorBoard logging
  logreg   logistic regression, the linear floor

Baselines (no labels used, except a cutoff tuned on validation where stated):
  rules    fixed hand-set thresholds on profile features
  stats    KS and PSI only, with a cutoff tuned on validation
  iforest  IsolationForest, unsupervised, fit on training features without labels

All preprocessing sits inside sklearn Pipelines and is fit on training rows
only. The MLP is the one place where the preprocessing is fitted first and
the network trained second (it needs the transformed validation set for
early stopping); the fitted steps are then assembled into one Pipeline.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

try:
    import torch
except ImportError:  # the Streamlit app scores with the boosted model only, so it ships without torch
    torch = None

from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import QuantileTransformer

from datapact import injector
from datapact.profile import FEATURES

TYPES = [injector.CLEAN] + injector.DEFECTS            # index 0 = clean
SEED = 0


def preprocess() -> list:
    """Median imputation, then a quantile transform to a normal shape.

    The profile features are heavy-tailed (PSI runs from 0.001 to above 10), so a
    plain standard scaler would let a handful of extreme rows dominate. The
    quantile transform maps every feature to a standard normal by rank, so it is
    robust to outliers and puts all features on one scale."""
    return [("impute", SimpleImputer(strategy="median")),
            ("quantile", QuantileTransformer(n_quantiles=200, output_distribution="normal", random_state=SEED))]


# ------------------------------------------------------------------ learned
def hgb_binary() -> Pipeline:
    return Pipeline([("model", HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.06, max_leaf_nodes=31, l2_regularization=1.0,
        class_weight="balanced", early_stopping=False, random_state=SEED))])


def hgb_type() -> Pipeline:
    return Pipeline([("model", HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.06, max_leaf_nodes=31, l2_regularization=1.0,
        class_weight="balanced", early_stopping=False, random_state=SEED))])


def logreg_binary() -> Pipeline:
    return Pipeline(preprocess() + [("model", LogisticRegression(C=1.0, class_weight="balanced", max_iter=3000))])


def logreg_type() -> Pipeline:
    return Pipeline(preprocess() + [("model", LogisticRegression(C=1.0, class_weight="balanced", max_iter=3000))])


def _require_torch() -> None:
    if torch is None:
        raise ImportError("the MLP needs PyTorch: install requirements.txt (the app's requirements leave it out)")


if torch is not None:  # defined only where PyTorch is installed; the pickled MLP refers to it by this name
    class TwoHeadMLP(torch.nn.Module):
        def __init__(self, n_in: int, n_types: int, hidden=(128, 64), dropout: float = 0.2):
            super().__init__()
            layers, d = [], n_in
            for h in hidden:
                layers += [torch.nn.Linear(d, h), torch.nn.LayerNorm(h), torch.nn.ReLU(), torch.nn.Dropout(dropout)]
                d = h
            self.trunk = torch.nn.Sequential(*layers)
            self.binary = torch.nn.Linear(d, 1)
            self.types = torch.nn.Linear(d, n_types)

        def forward(self, x):
            z = self.trunk(x)
            return self.binary(z).squeeze(-1), self.types(z)


class TorchMLP(BaseEstimator, ClassifierMixin):
    """sklearn-compatible wrapper so the network can be the last step of a Pipeline.

    `fit` takes y as defect-type indices (0 = clean); the binary target is y > 0.
    Loss = BCE-with-logits on the binary head, with pos_weight = negatives/positives
    to counter the ~6% positive rate, plus 0.5 x cross-entropy on the type head with
    inverse-square-root class weights. Early stopping on validation PR-AUC.
    """

    def __init__(self, hidden=(128, 64), dropout=0.2, lr=1e-3, weight_decay=1e-4, epochs=80,
                 batch_size=512, patience=10, type_weight=0.5, log_dir: str | None = None):
        self.hidden, self.dropout, self.lr, self.weight_decay = hidden, dropout, lr, weight_decay
        self.epochs, self.batch_size, self.patience, self.type_weight = epochs, batch_size, patience, type_weight
        self.log_dir = log_dir

    def fit(self, X, y, X_val=None, y_val=None):
        _require_torch()
        torch.manual_seed(SEED)
        np.random.seed(SEED)
        X = torch.tensor(np.asarray(X, dtype=np.float32))
        yt = torch.tensor(np.asarray(y, dtype=np.int64))
        yb = (yt > 0).float()
        n_types = len(TYPES)
        self.net_ = TwoHeadMLP(X.shape[1], n_types, self.hidden, self.dropout)
        pos_weight = ((1 - yb.mean()) / yb.mean()).detach().clone()
        counts = torch.bincount(yt, minlength=n_types).float().clamp(min=1)
        class_w = (counts.sum() / counts).sqrt()
        class_w = class_w / class_w.mean()
        bce = torch.nn.BCEWithLogitsLoss(pos_weight=pos_weight)
        ce = torch.nn.CrossEntropyLoss(weight=class_w)
        opt = torch.optim.AdamW(self.net_.parameters(), lr=self.lr, weight_decay=self.weight_decay)
        writer = None
        if self.log_dir:
            from torch.utils.tensorboard import SummaryWriter
            writer = SummaryWriter(self.log_dir)
        Xv = torch.tensor(np.asarray(X_val, dtype=np.float32)) if X_val is not None else None
        yvt = torch.tensor(np.asarray(y_val, dtype=np.int64)) if y_val is not None else None
        best, best_state, wait = -1.0, None, 0
        self.history_ = []
        g = torch.Generator().manual_seed(SEED)
        for epoch in range(self.epochs):
            self.net_.train()
            perm = torch.randperm(len(X), generator=g)
            total = 0.0
            for i in range(0, len(X), self.batch_size):
                idx = perm[i:i + self.batch_size]
                lb, lt = self.net_(X[idx])
                loss = bce(lb, yb[idx]) + self.type_weight * ce(lt, yt[idx])
                opt.zero_grad()
                loss.backward()
                opt.step()
                total += loss.item() * len(idx)
            row = {"epoch": epoch, "train_loss": total / len(X)}
            if Xv is not None:
                self.net_.eval()
                with torch.no_grad():
                    lb, lt = self.net_(Xv)
                    vloss = (bce(lb, (yvt > 0).float()) + self.type_weight * ce(lt, yvt)).item()
                    pr = average_precision_score((yvt > 0).numpy(), torch.sigmoid(lb).numpy())
                row.update(val_loss=vloss, val_pr_auc=pr)
                if pr > best:
                    best, wait = pr, 0
                    best_state = {k: v.clone() for k, v in self.net_.state_dict().items()}
                else:
                    wait += 1
            self.history_.append(row)
            if writer:
                for k, v in row.items():
                    if k != "epoch":
                        writer.add_scalar(k.replace("_", "/", 1), v, epoch)
            if Xv is not None and wait >= self.patience:
                break
        if best_state is not None:
            self.net_.load_state_dict(best_state)
        if writer:
            writer.close()
        self.classes_ = np.array([0, 1])
        self.best_epoch_ = int(np.argmax([r.get("val_pr_auc", 0) for r in self.history_]))
        return self

    def _logits(self, X):
        _require_torch()
        self.net_.eval()
        with torch.no_grad():
            return self.net_(torch.tensor(np.asarray(X, dtype=np.float32)))

    def predict_proba(self, X):
        p = torch.sigmoid(self._logits(X)[0]).numpy()
        return np.column_stack([1 - p, p])

    def predict_type_proba(self, X):
        return torch.softmax(self._logits(X)[1], dim=1).numpy()


def mlp_config() -> dict:
    """The MLP settings chosen by datapact.tune_mlp on validation (falls back to the original ones)."""
    import json
    path = Path(__file__).resolve().parent.parent / "results" / "mlp_tuning.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["chosen"]["params"]
    return {}


def fit_mlp(Xtr, ytype_tr, Xva, ytype_va, log_dir: str | None = None, **params) -> Pipeline:
    pre = Pipeline(preprocess()).fit(Xtr)
    params = {**mlp_config(), **params}
    if "hidden" in params:
        params["hidden"] = tuple(params["hidden"])
    mlp = TorchMLP(log_dir=log_dir, **params).fit(pre.transform(Xtr), ytype_tr, pre.transform(Xva), ytype_va)
    return Pipeline(pre.steps + [("model", mlp)])


# ------------------------------------------------------------------ baselines
RULES = {   # feature: threshold. Hand-set once from what "looks wrong" to a person; never tuned.
    "d_null": 0.05, "type_mismatch": 0.01, "num_parse_fail": 0.01, "out_doc": 0.001, "ks": 0.2,
    "psi": 0.25, "levels_missing": 0.3, "unseen": 0.02, "batch_dup_rate": 0.02,
}


class FixedRules:
    """Score = how far the most-violated rule is past its threshold (>= 1 means flagged)."""

    name = "rules"

    def score(self, F) -> np.ndarray:
        ratios = [np.clip(np.nan_to_num(F[f].to_numpy(dtype=float)), 0, None) / t for f, t in RULES.items()
                  if f != "batch_dup_rate"]
        dup = np.nan_to_num(F["batch_dup_rate"].to_numpy(dtype=float)) * F["is_key"].to_numpy() / RULES["batch_dup_rate"]
        rename = (1 - F["name_in_ref"].to_numpy()) * 10.0
        return np.max(np.vstack(ratios + [dup, rename]), axis=0)

    threshold = 1.0


class StatTests:
    """KS and PSI only. Score = max(KS / ks_cut, PSI / psi_cut); the two cutoffs are tuned on validation."""

    name = "stats"

    def __init__(self):
        self.ks_cut, self.psi_cut = 0.2, 0.25

    def score(self, F) -> np.ndarray:
        ks = np.nan_to_num(F["ks"].to_numpy(dtype=float))
        psi = np.nan_to_num(F["psi"].to_numpy(dtype=float))
        return np.maximum(ks / self.ks_cut, psi / self.psi_cut)

    def tune(self, F_val, y_val):
        best = (-1.0, 0.2, 0.25)
        for ks_cut in np.linspace(0.05, 0.6, 23):
            for psi_cut in np.geomspace(0.02, 3.0, 25):
                self.ks_cut, self.psi_cut = ks_cut, psi_cut
                s = self.score(F_val)
                flag = s >= 1.0
                tp = (flag & (y_val == 1)).sum()
                prec = tp / max(1, flag.sum())
                rec = tp / max(1, (y_val == 1).sum())
                f1 = 2 * prec * rec / max(1e-9, prec + rec)
                if f1 > best[0]:
                    best = (f1, ks_cut, psi_cut)
        _, self.ks_cut, self.psi_cut = best
        return self

    threshold = 1.0


def iforest() -> Pipeline:
    return Pipeline(preprocess() + [("model", IsolationForest(n_estimators=300, contamination="auto",
                                                              random_state=SEED))])


def save_dir() -> Path:
    p = Path(__file__).resolve().parent.parent / "models"
    p.mkdir(exist_ok=True)
    return p


def type_index(defects) -> np.ndarray:
    return np.array([TYPES.index(d) for d in defects])


def f1_threshold(y, score) -> float:
    """Threshold that maximises F1 on the data given (validation only)."""
    order = np.argsort(-score)
    s, yy = score[order], np.asarray(y)[order]
    tp = np.cumsum(yy)
    prec = tp / np.arange(1, len(yy) + 1)
    rec = tp / max(1, yy.sum())
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-9)
    i = int(np.argmax(f1))
    return float(s[i]) if not math.isnan(s[i]) else 0.5
