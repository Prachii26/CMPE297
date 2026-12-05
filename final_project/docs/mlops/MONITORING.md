# Monitoring and drift detection

The numbers in this document are computed by `python -m datapact.mlops.monitoring` into [drift_report.json](drift_report.json). The validation batches, in arrival order, stand in for production traffic.

## What can go wrong after deployment

1. **The feed itself drifts.** Columns move away from the reference sample.
2. **The model's view drifts.** It starts flagging a lot more, or a lot less, than it used to.
3. **The reference goes stale.** The population genuinely changes, and every batch starts to look "shifted".

## Signals

| signal | how it's computed | where | alert when |
|---|---|---|---|
| Input drift | PSI of every column vs the reference, per batch | profiler features | logged and charted, **not paged** |
| Output drift | share of columns the model flags per batch; a 20-batch rolling mean | profiler output | rolling mean above the control limit (mean + 3 sd of the first 50 batches) |
| Score drift | PSI between the score distribution of a recent window and of validation | saved scores | PSI > 0.1 watch, > 0.25 investigate |
| Contract failures | count of failed rules per batch, by rule kind | tester output | any `present`, `range` or `unique` failure (precision 0.80-1.00 in the auto-eval) |

## Why page on the model, not on raw PSI

This is the result that shaped the design. On the validation stream, a plain PSI alarm (any column above 0.25) fires on **17%** of batches that are actually clean. Those are skewed but healthy batches, the same hard negatives the model is trained to ignore. The model raises an alert on **2%** of clean batches and on **77%** of batches that really contain a defect. Paging on PSI would wake someone up roughly once every six clean batches.

Over the 200 batches, the model's rolling alert rate never crossed its control limit (0.080). The score distribution on the held-out split is stable against validation: PSI 0.004.

## Responses

| alert | first response |
|---|---|
| Model flags a column | read the explainer's output; if a contract rule also failed, quarantine the batch |
| Output drift above the limit | check whether the feed changed (contract failures) or the population did (many moderate PSI values, few rule failures) |
| Score drift above 0.25 | compare recent batches with the reference; if the population has moved, rebuild the reference sample and retrain |
| Reference stale (score drift with no rule failures) | refresh the reference from recent accepted batches, retrain, and let the registry's promotion rule decide whether the new model replaces the champion |

## Retraining trigger

Retrain when the score PSI stays above 0.25 for a week of batches, or when the data dictionary changes (the contract hash changes). The CI pipeline retrains on every push. The registry only promotes a model whose held-out PR-AUC beats the champion's, and the CI gate fails any build that falls below it.
