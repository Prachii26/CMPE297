# Decisions

One line per call I made without asking. Newest part at the bottom.

## Part 1: data and injector

- Dataset is UCI Adult (48,842 rows after joining adult.data and adult.test). It is public, small enough for a laptop, and has a real data dictionary (adult.names) to do RAG over later.
- The raw zip is committed under data/raw with its SHA-256. The loader checks the hash, so after the first download everything runs offline against a pinned copy.
- Added a `row_id` key column. Adult has no natural key, and without one "duplicate explosion" has no column to be labelled on.
- Duplicate explosion is labelled on `row_id` only. Duplicating rows barely moves any other column's profile, so labelling all 16 columns would teach the model noise.
- Adult has no date column, so the "type drift" defect uses int-to-string formats (plain, decimal, padded, thousands separators) and label casing or integer codes instead of date reformatting.
- Documented bounds (age 17-90, hours 1-99, etc.) come from adult.names and the observed data. They live in `schema.py` so the profiler and the later rule drafter share one source.
- Splits are made on rows first (60/20/20 disjoint pools, seed 7), then batches are sampled inside each pool. No row ever appears in two splits, so a test batch can't contain values the model saw in training.
- The reference profile is 6,000 rows from the train pool only.
- Batch sizes are drawn from 300-3,000 rows so the model sees both noisy small batches and stable large ones.
- Half of all batches are skewed (one categorical level oversampled 2-6x) but stay labelled clean. These are the hard negatives: real batches from one region or one week look like this.
- Benign noise is added to clean batches (legacy string values, casing slips, null blips, retried rows, a rare value just past a stale documented bound). Real feeds have this, and without it "any type mismatch" is a perfect detector.
- Defects per batch are 0-3 with probabilities 0.40/0.35/0.18/0.07, which gives about 5.5% defective column-batches, inside the required 5-10%.
- A schema swap labels both swapped columns, because both now hold the wrong values.
- Unit change skips education-num. Multiplying an ordinal code by 2.54 is not a unit change anyone would make.
- Training batches are injected twice with different seeds (augmentation). Val and test are injected once.
- The test split is guarded in code: `load_split("test")` raises unless `purpose="final_evaluation"`, and every read is logged to docs/heldout_access.jsonl. A test checks that only train.py makes that call, and only after thresholds are saved.
- Iteration 1 HGB scored 0.970 held-out PR-AUC, over the 0.95 line, so I rebuilt the injector (see README). For iteration 2 I made the go/no-go call on validation only, and drew fresh seeds for all three splits so the iteration-1 test batches were never reused.

## Part 2: models

- HistGradientBoosting instead of LightGBM. It is already in scikit-learn, so there is one less pinned dependency and no compiler issue on Windows. Performance is close on tabular data of this size.
- Imbalance (about 1 in 18 positive) is handled with class weights, not resampling: `class_weight="balanced"` for HGB and LR, `pos_weight = neg/pos` in the MLP's BCE loss. Resampling would duplicate whole column-batches and make early stopping noisier.
- The MLP's type head uses cross-entropy with inverse-square-root class weights. Full inverse weights made the rare defect types swamp the clean class.
- MLP activation is ReLU. The inputs are already quantile-normalised and the net is only two layers deep, so there is no real case for anything fancier.
- MLP normalisation is LayerNorm after each linear layer, not BatchNorm. Batches are 512 rows with about 30 positives, and BatchNorm statistics on that are jumpy.
- Preprocessing for MLP, LR and IsolationForest is median imputation then a QuantileTransformer to a normal shape, inside a Pipeline. PSI and KS are heavy-tailed, and a standard scaler would let a few huge values dominate. HGB gets raw features because trees don't care about scale.
- The MLP Pipeline is assembled from a fitted preprocessing Pipeline plus the trained network, because early stopping needs the transformed validation set during training.
- MLP early stopping is on validation PR-AUC, with patience 10 and an 80-epoch cap. Validation loss kept dropping after PR-AUC peaked, and PR-AUC is the metric we report.
- Every decision threshold is chosen to maximise F1 on validation. Rules use their fixed 1.0 cutoff, and the stats baseline's KS/PSI cutoffs are grid-searched on validation F1.
- The rules baseline is never tuned. Its thresholds are what I would write by hand on day one (5-point null jump, any out-of-bound value, PSI above 0.25, and so on).
- IsolationForest is fit on train features without labels, and its anomaly score is used as-is. It is the "no labels at all" reference point.
- Seeds are fixed everywhere (numpy, torch, sklearn `random_state`). Full train and evaluation takes about 65 s on my laptop.
- Generated features, models and TensorBoard runs are gitignored, since `python -m datapact.dataset` and `python -m datapact.train` rebuild them exactly. Metrics and per-batch test scores are committed.

## Part 2 follow-ups

- Per-type PR-AUC is computed as one type against all clean rows, so each type's ranking is judged on the same negatives the deployed model faces.
- The per-type threshold ablation routes by the type head's most likely defect type. The true type is unknown at inference, so an oracle per-type threshold could not be deployed.
- The "cost of 80% recall" threshold for each type is read off validation scores and then applied on test, so the false-alarm cost is a held-out number.
- MLP tuning was one round of five configs, picked on validation PR-AUC, with every config given a 400-epoch cap and patience 30. Picking on the same validation set that drives early stopping makes the validation number a little optimistic, so the README quotes the held-out change.
- The re-tuned MLP needed a third held-out read. It is logged in the ledger and stated in the README rather than hidden.
- I kept HistGradientBoosting over LightGBM: one fewer dependency to pin on Windows, and it is already in scikit-learn. The report's Methods section says so too.

## Part 3: metrics and figures

- Figures are built only from saved scores and validation features, so drawing them never counts as another held-out read. Permutation importance runs on validation for that reason.
- Confidence intervals resample whole batches, not rows, because columns of one batch share their rows and are not independent.
- Permutation importance uses PR-AUC as the score, so "important" means "matters for the headline metric".
- Captions are generated from the numbers. When an interpretation didn't hold up (the batch-size trend for unit change and null burst), the caption says so instead of forcing a story.
- Colours follow the entity across every figure (HGB is always blue, and so on), using a palette checked for colour-blind separation.
- The duplicate-explosion 1.00 is reported as an injector limitation and left unchanged, so the approved splits are not regenerated and the held-out set is not read again.
- mlflow downgraded python-dateutil from 4.0 to 2.9 on install. pandas supports 2.9 and `pip check` is clean, so I kept the pin mlflow wants.

## Part 4: agentic layer

- The data dictionary PDF is generated from adult.names facts, with prose written by me, because UCI ships only a plain-text file. It has a column table, a level table and prose sections, so the parser has to handle both text and tables.
- The dictionary states tolerances (for example "up to half a percent of a batch"), as real dictionaries usually do. A contract with zero tolerance would fire on every harmless retry or null blip.
- pdfplumber parses the PDF. Table rows are kept with their header names, so "Maximum = 90" stays attached to "age".
- Retrieval is TF-IDF with a column-name boost, not embeddings. The dictionary is four pages, queries are column names, and it runs offline in milliseconds with no model download.
- The offline drafter parses every bound, level and tolerance out of the retrieved text rather than reading schema.py. A test checks that what it parses matches the schema exactly, so the RAG path is load-bearing.
- LLM rules go through a closed set of rule kinds and a validator. Unknown kinds, missing bounds, shares outside [0, 1] and unknown columns are rejected, not executed.
- The LLM can write `levels: "cited"` to take a level list from the cited table row, instead of copying 41 country names and risking typos.
- The OpenRouter model is picked from the live /models list: free, lists "tools", ranked by the parameter count in its id (context length as a fallback). That is a rough proxy for "strongest" and is stated as one.
- The API key is checked first (GET /key). A refused key drops to the offline stand-in, and the reason is written into every output that records the LLM.
- PARTIAL: the OPENROUTER_API_KEY in my environment returns `HTTP 401 API key expired.` from every model. All agent results in this repo come from the offline stand-in. Model selection did run against the live list (results/llm_models.json); the generation calls themselves were never reached.
- The contract is cached per dictionary hash and per LLM mode, because it doesn't depend on the batch. One drafting run serves any number of batches.
- When the model flags a column that no rule caught, the explainer still reports it, labelled as a statistical warning rather than a rule breach.

## Part 5: auto-evaluation

- The contract is scored on the held-out batches because nothing in it was fitted to any split: bounds and tolerances come from the dictionary text. The held-out frames are replayed from the same seeds through the same guard and ledger.
- A column-batch counts as flagged by the contract if any rule attributed to it fails. A rename is attributed to the unexpected column sitting at the missing column's position.
- "Model + contract" is scored two ways: flag when either fires (recall-first) or only when both fire (precision-first). The two show what the agent layer adds on each side.
- The explanation layer is scored on the first 60 held-out batches, which keeps the run near a minute and, with a working key, inside the free tier's daily request limit.
- The judge set mixes 13 unedited explainer outputs with 14 items I wrote by hand, most with one deliberate flaw, and I labelled each item against the written rubric. Some flaws are subtle on purpose: an invented fact that contradicts the dictionary, a direction error, an overclaim.
- Without a working key the judge is a heuristic encoding of the same rubric, named as such everywhere it appears. It is not presented as an LLM judge.
- The heuristic judge went from v1 to v2 after I read its mistakes. Both agreement numbers are reported, and v1's is the one quoted.
- After the contract eval was first run I made no changes to the contract. Only the judge changed between evaluation runs, so the contract's held-out numbers were not tuned on test.
