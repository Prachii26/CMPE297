# DataPact

DataPact ingests a tabular dataset and its documentation, then runs a multi-agent pipeline that profiles the data, drafts a contract of quality rules, tests them, and explains failures in plain language using RAG over the data dictionary. It is evaluated by injecting known defects and measuring detection rate against false positives, so the pipeline is scored the way a model would be.

Status: Parts 1-4 are done (data, defect injector, detection models, metrics, and the four-agent layer with RAG). Auto-eval, MLOps, CI, the app, the Colab and the report come next.

**PARTIAL: live LLM calls.** The OPENROUTER_API_KEY in my environment is rejected with `HTTP 401 API key expired.`, so every agent result here comes from the deterministic offline stand-in. The online path picks its model from the live OpenRouter list (see results/llm_models.json); with a valid key, `python -m datapact.agents.pipeline` uses it.

## Run it (Windows PowerShell)

```powershell
cd final_project
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m datapact.dataset     # builds the labelled column-batches (~1 min)
.\.venv\Scripts\python.exe -m datapact.train       # trains all six approaches, scores held-out once (~1 min)
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\tensorboard.exe --logdir runs      # MLP loss and PR-AUC curves
```

The first run downloads `adult.zip` from the UCI repository if it is missing. The copy in `data/raw` is checked against its SHA-256, and after that nothing needs the network.

## How the task is set up

The unit we classify is a **column-batch**: one column of one incoming batch of rows. For each one we compute a profile (null rate, distinct ratio, type mix, numeric stats, string-length stats, entropy, and KS, PSI and JS divergence against a reference sample). Then we ask two questions: is this column broken, and if so, how?

Batches are 300 to 3,000 rows drawn from Adult. Every split draws from its own disjoint pool of rows. Each batch goes through two steps:

1. **Benign noise**, which keeps the label clean: skewed category mixes, a few legacy string values, casing slips, small null blips, retried rows, and the odd value just past a stale documented bound.
2. **The injector**, which plants 0 to 3 of eight labelled defects: type drift, null burst, unit change, range violation, cardinality collapse, distribution shift, duplicate explosion and schema edit. Each comes at a subtle, moderate or obvious severity.

| split | batches | column-batches | defective |
|---|---|---|---|
| train | 500 × 2 injection rounds | 16,000 | 5.7% |
| val | 200 | 3,200 | 5.6% |
| test (held-out) | 300 | 4,800 | 5.2% |

The test split can only be loaded with `purpose="final_evaluation"`. Every read is logged in [docs/heldout_access.jsonl](docs/heldout_access.jsonl). There are three reads: one per injector iteration, and one after the MLP was re-tuned on validation (below).

## Injector iterations

The brief said that if the first model beat 0.95 PR-AUC, the injector was too easy. It did.

**Iteration 1.** HGB hit 0.970 on held-out. The per-type recall showed why. Type drift, range violation, unit change, cardinality collapse and schema edits were caught 97-100% of the time, even at "subtle" severity. Each subtle version still sat clearly outside anything a clean batch ever did:

- 1-4% string values, against benign noise that topped out at 0.6%;
- out-of-range values when clean data never had any;
- unit factors of 1.6× or more.

**Iteration 2 changes:**

- Severity mix moved from 40/35/25 to 50/30/20 (subtle/moderate/obvious).
- Subtle sizes shrank:
  - type drift 0.5-2.5%, using the same plain-string format as the benign legacy values;
  - null burst 1.2-3.5 points;
  - unit factors 0.8-1.25× on 10-30% of rows;
  - range violations of 0.2-0.8% of rows, only just past the bound;
  - cardinality collapse merging 1-3 rare levels;
  - duplicates at 0.8-2.5%.
- Benign noise widened so it overlaps those subtle ranges: string values on 25% of numeric columns up to 1.5%, casing slips, null blips up to 2.5 points, retried rows in 20% of batches, and one or two stale-doc out-of-range values on 5% of numeric columns.
- I made the go/no-go call on **validation** (HGB 0.906 → 0.848), not test. All three splits were regenerated with new seeds, so the iteration-1 test batches were retired, not reused.

| approach | iter 1 val | iter 1 test | iter 2 val | **iter 2 test PR-AUC** | test ROC-AUC | precision | recall | F1 |
|---|---|---|---|---|---|---|---|---|
| HistGradientBoosting | 0.906 | 0.970 | 0.848 | **0.856** | 0.961 | 0.970 | 0.767 | 0.857 |
| PyTorch MLP, re-tuned* | 0.879 | 0.933 | 0.819 | **0.788** | 0.945 | 0.958 | 0.639 | 0.766 |
| Logistic regression | 0.695 | 0.776 | 0.615 | **0.572** | 0.878 | 0.557 | 0.530 | 0.543 |
| Fixed rules | 0.813 | 0.900 | 0.696 | **0.678** | 0.911 | 0.410 | 0.647 | 0.502 |
| KS + PSI (tuned cutoff) | 0.394 | 0.505 | 0.339 | **0.342** | 0.651 | 0.728 | 0.237 | 0.358 |
| IsolationForest | 0.471 | 0.634 | 0.446 | **0.368** | 0.800 | 0.570 | 0.229 | 0.327 |

\* The first iteration-2 MLP scored 0.784 on validation and 0.767 on test. It had hit its 80-epoch cap, so it was re-tuned on validation only (see below), and the row shows the re-tuned model.

A random scorer gets a PR-AUC equal to the positive rate, 0.052. Precision, recall and F1 use each approach's validation-chosen threshold. Full numbers are in [results/metrics.json](results/metrics.json), and iteration 1's are in [results/iterations/](results/iterations/).

HGB recall on held-out by severity is subtle 0.57, moderate 0.92 and obvious 0.98. By defect type:

- easiest: duplicate explosion 1.00, schema edit 0.97, range violation 0.95;
- hardest: distribution shift 0.45, unit change 0.61, null burst 0.65.

Distribution shift is the hard one by design. A subtle tilt looks a lot like a naturally skewed batch.

## Models and why

- **HGB:** binary head plus a separate multi-class head, `class_weight="balanced"`.
- **MLP:** one network with two heads, a shared trunk of 128 → 64 units, LayerNorm, ReLU and dropout 0.2.
  - Loss is BCE with `pos_weight` for the binary head plus 0.5 × weighted cross-entropy for the type head.
  - Trained with AdamW, with early stopping on validation PR-AUC. The curves are in `runs/mlp`.
- **Logistic regression:** binary and multi-class heads, `class_weight="balanced"`.
- **Baselines:**
  - hand-set threshold rules;
  - KS/PSI with cutoffs tuned on validation;
  - IsolationForest fit without labels.

Preprocessing for the scale-sensitive models is median imputation plus a quantile-to-normal transform, inside a scikit-learn Pipeline. The reasoning for the loss, activation, normalisation, augmentation and split choices is in [DECISIONS.md](DECISIONS.md).

Defect-type macro-F1 on held-out defective columns: HGB 0.833, MLP 0.840, LR 0.897. LR's type head does well once you already know a column is broken. Its weakness is the binary decision.

## Follow-ups after the 0.856 review

**Per-type PR-AUC: ranking or threshold?** I measured PR-AUC separately for each defect type against all clean rows. For distribution shift (0.47 vs recall 0.45), unit change (0.67 vs 0.61) and null burst (0.69 vs 0.65), PR-AUC tracks recall at the global threshold almost exactly. That means the model cannot rank these defects; a threshold set too high is not what's hiding them. I ran the per-type threshold ablation anyway, with thresholds set on validation, and it confirmed this:
- Routing by the type head and using one threshold per type changes HGB's recall by 0.000 and adds one false alarm.
- Forcing 80% recall on distribution shift adds 309 false alarms on 4,551 clean held-out rows. Precision falls from 0.97 to 0.40.

**MLP tuning (validation only).** Every config got a 400-epoch cap and early stopping on validation PR-AUC with patience 30.
- The original network converged at epoch 157, and validation PR-AUC went from 0.784 to 0.819. It had been undertrained.
- Wider (0.813), deeper (0.792) and a slower learning rate (0.792) did not beat it.
- Held-out PR-AUC moved from 0.767 to 0.788. After converging it still trails HGB (0.856). That gap is a capacity and inductive-bias finding, not an artefact of training it too briefly.

## Metrics and figures

`python -m datapact.metrics` draws 15 figures from the saved scores into [results/figures/](results/figures/FIGURES.md). Each one has a caption generated from the numbers it shows. The dashboard (`streamlit run app/dashboard.py`, also a page of the app) shows them with the headline table. [results/INVESTIGATIONS.md](results/INVESTIGATIONS.md) covers the numbers that looked too good and what I found. For example, duplicate explosion's 1.00 comes from a gap in my injector's ranges, not from the model.
