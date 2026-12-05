"""Write docs/mlops/MODEL_CARD.md from the current metrics, so the card never disagrees with the results.

    .\.venv\Scripts\python.exe -m datapact.mlops.model_card
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(rel):
    p = ROOT / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def build() -> Path:
    m = _load("results/metrics.json")
    ex = _load("results/metrics_extra.json")
    ae = _load("results/auto_eval.json")
    reg = _load("docs/mlops/registry.json")
    h = m["held_out"]["hgb"]
    ci = ex.get("bootstrap_ci", {}).get("hgb", {})
    types = sorted(h["pr_auc_by_type"].items(), key=lambda kv: kv[1]["pr_auc"])
    rows = "\n".join(f"| {t.replace('_', ' ')} | {v['pr_auc']:.3f} | {h['recall_by_type'][t]:.2f} | {v['n']} |" for t, v in types)
    approaches = "\n".join(f"| {a} | {m['held_out'][a]['pr_auc']:.3f} | {m['held_out'][a]['roc_auc']:.3f} | "
                           f"{m['held_out'][a]['f1']:.3f} |" for a in ("hgb", "mlp", "logreg", "rules", "stats", "iforest"))
    c = ae.get("layer2_contract", {}).get("offline", {}).get("overall", {})
    combo = ""
    if c:
        combo = (f"\nWith the drafted contract: model alone recall {c['model']['recall']:.3f} at {c['model']['false_alarms']} "
                 f"false alarms; model or contract recall {c['model_or_contract']['recall']:.3f} at "
                 f"{c['model_or_contract']['false_alarms']} false alarms; model and contract precision "
                 f"{c['model_and_contract']['precision']:.3f}.\n")
    nd = ex.get("headline_without_duplicate_explosion", {})
    nodup = ""
    if nd:
        nodup = (f"\nWithout duplicate explosion: PR-AUC **{nd['hgb']['without']:.3f}** (interval "
                 f"{nd['hgb']['without_ci95'][0]:.3f}-{nd['hgb']['without_ci95'][1]:.3f}; random scorer "
                 f"{nd['positive_rate']['without']:.3f}). That type scores 1.00 only because the injector leaves a gap "
                 f"between harmless retries and real duplication, so the lower figure is the fairer one.\n")
    champ = reg.get("champion", {})
    text = f"""# Model card: DataPact defect detector

## Model details

- **Name and version.** `datapact-detector`, registry version {champ.get('version', '?')} (champion, held-out PR-AUC {champ.get('held_out_pr_auc', float('nan')):.4f}).
- **Type.** scikit-learn HistGradientBoostingClassifier with two heads, trained separately: binary defective/clean, and the 8-way defect type.
- **Input.** A 34-number profile of one column in one batch: null rate, distinct ratio, type mix, numeric summary stats, string length stats, entropy, and KS / PSI / Jensen-Shannon against a reference sample.
- **Output.** A defect score and the most likely defect type. The decision threshold is {h['threshold']:.3f}, chosen on validation to maximise F1.
- **Alternatives compared.** A PyTorch MLP, logistic regression, fixed threshold rules, KS+PSI with a tuned cutoff, and IsolationForest (table below). LightGBM was not used: HistGradientBoosting is already in scikit-learn, which leaves one fewer dependency to pin on Windows.

## Intended use

- Screening incoming batches of a known tabular feed before they are used, to point a data owner at columns that look broken.
- Used together with the data contract and the explainer in the DataPact pipeline, which say *why* a column failed.

## Out of scope

- Any decision about people. The example table (UCI Adult) contains race, sex and income. DataPact profiles those columns for data quality only, and its scores say nothing about any person.
- Feeds whose schema is not described by a reference sample and a dictionary. The features are all relative to a reference.
- Fixing data. The model flags; it does not repair.

## Training and evaluation data

- **Source.** UCI Adult (48,842 rows), split by row into disjoint pools (60/20/20). Batches of 300-3,000 rows are drawn inside each pool.
- **Labels.** Labels come from a defect injector: 8 defect types at 3 severities, about 5.5% of column-batches defective, plus benign noise and skewed-but-clean batches as hard negatives.
- **Splits.** Train 500 batches (each injected twice), validation 200, held-out test 300. The held-out split is guarded in code and every read is logged.

## Metrics (held-out)

Headline: PR-AUC **{h['pr_auc']:.3f}** (95% batch-bootstrap interval {ci.get('ci_low', float('nan')):.3f}-{ci.get('ci_high', float('nan')):.3f}). A random scorer gets {m['positive_rate']['test']:.3f}. At the chosen threshold: precision {h['precision']:.3f}, recall {h['recall']:.3f}.
{nodup}

| approach | PR-AUC | ROC-AUC | F1 |
|---|---|---|---|
{approaches}

Per defect type, the HGB score ranked against all clean rows:

| defect type | PR-AUC | recall at threshold | cases |
|---|---|---|---|
{rows}
{combo}
## Failure modes

1. **Subtle distribution shift** (PR-AUC {h['pr_auc_by_type']['distribution_shift']['pr_auc']:.2f}). A small tilt in a column's mix looks the same as a naturally skewed batch. Lowering the threshold to catch 80% of these would add about {m['ablation_per_type_threshold']['hgb']['recall80_cost']['distribution_shift']['extra_false_positives']} false alarms on 4,551 clean held-out columns.
2. **Subtle unit change** (PR-AUC {h['pr_auc_by_type']['unit_change']['pr_auc']:.2f}). A 1.1-1.25x rescale of a fraction of rows sits inside batch-to-batch noise.
3. **Small null bursts** (PR-AUC {h['pr_auc_by_type']['null_burst']['pr_auc']:.2f}). A 1-3 point rise in nulls overlaps with harmless blips.

All three are ranking failures, not threshold failures: per-type thresholds recovered nothing for this model.

## Limitations

- The defects are injected, not observed. The model has learned this injector's defects, and real breakage can look different.
- Duplicate explosion scores 1.00 only because the injector leaves a gap between harmless retries (up to 0.6% of rows) and real duplication (from 0.8%). That number should not be trusted outside this setup.
- The model has been tested on one dataset. Moving it to another feed needs a new reference sample and retraining.
- The scores are over-confident in the middle range (Brier {ex.get('brier', {}).get('hgb', float('nan')):.3f}) because of class weighting. Read them as rankings, not probabilities.
- The LLM side of the pipeline was evaluated with the offline stand-in only: the API key available was expired.

## How to reproduce

`python -m datapact.run_all` (see docs/mlops/REPRODUCIBILITY.md).
"""
    out = ROOT / "docs" / "mlops" / "MODEL_CARD.md"
    out.write_text(text, encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build())
