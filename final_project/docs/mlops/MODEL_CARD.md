# Model card: DataPact defect detector

## Model details

- **Name and version.** `datapact-detector`, registry version 1 (champion, held-out PR-AUC 0.8558).
- **Type.** scikit-learn HistGradientBoostingClassifier with two heads, trained separately: binary defective/clean, and the 8-way defect type.
- **Input.** A 34-number profile of one column in one batch: null rate, distinct ratio, type mix, numeric summary stats, string length stats, entropy, and KS / PSI / Jensen-Shannon against a reference sample.
- **Output.** A defect score and the most likely defect type. The decision threshold is 0.842, chosen on validation to maximise F1.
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

Headline: PR-AUC **0.856** (95% batch-bootstrap interval 0.817-0.892). A random scorer gets 0.052. At the chosen threshold: precision 0.970, recall 0.767.

Without duplicate explosion: PR-AUC **0.820** (interval 0.772-0.864; random scorer 0.044). That type scores 1.00 only because the injector leaves a gap between harmless retries and real duplication, so the lower figure is the fairer one.


| approach | PR-AUC | ROC-AUC | F1 |
|---|---|---|---|
| hgb | 0.856 | 0.961 | 0.857 |
| mlp | 0.788 | 0.945 | 0.766 |
| logreg | 0.572 | 0.878 | 0.543 |
| rules | 0.678 | 0.911 | 0.502 |
| stats | 0.342 | 0.651 | 0.358 |
| iforest | 0.368 | 0.800 | 0.327 |

Per defect type, the HGB score ranked against all clean rows:

| defect type | PR-AUC | recall at threshold | cases |
|---|---|---|---|
| distribution shift | 0.473 | 0.45 | 29 |
| unit change | 0.671 | 0.61 | 31 |
| null burst | 0.692 | 0.65 | 34 |
| type drift | 0.759 | 0.74 | 38 |
| cardinality collapse | 0.783 | 0.78 | 27 |
| range violation | 0.947 | 0.95 | 19 |
| schema edit | 0.988 | 0.97 | 32 |
| duplicate explosion | 1.000 | 1.00 | 39 |

With the drafted contract: model alone recall 0.767 at 6 false alarms; model or contract recall 0.831 at 375 false alarms; model and contract precision 0.982.

## Failure modes

1. **Subtle distribution shift** (PR-AUC 0.47). A small tilt in a column's mix looks the same as a naturally skewed batch. Lowering the threshold to catch 80% of these would add about 309 false alarms on 4,551 clean held-out columns.
2. **Subtle unit change** (PR-AUC 0.67). A 1.1-1.25x rescale of a fraction of rows sits inside batch-to-batch noise.
3. **Small null bursts** (PR-AUC 0.69). A 1-3 point rise in nulls overlaps with harmless blips.

All three are ranking failures, not threshold failures: per-type thresholds recovered nothing for this model.

## Limitations

- The defects are injected, not observed. The model has learned this injector's defects, and real breakage can look different.
- Duplicate explosion scores 1.00 only because the injector leaves a gap between harmless retries (up to 0.6% of rows) and real duplication (from 0.8%). That number should not be trusted outside this setup.
- The model has been tested on one dataset. Moving it to another feed needs a new reference sample and retraining.
- The scores are over-confident in the middle range (Brier 0.016) because of class weighting. Read them as rankings, not probabilities.
- The LLM side of the pipeline was evaluated with the offline stand-in only: the API key available was expired.

## How to reproduce

`python -m datapact.run_all` (see docs/mlops/REPRODUCIBILITY.md).
