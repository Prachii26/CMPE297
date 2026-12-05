# Prompts

Every prompt sent for the final project, verbatim and in order.

---

## Prompt 1

```text
Final project for CMPE 297: build DataPact end to end. Nine days, due Dec 13.

## Location
Create a final_project folder at the root of the CMPE297 repo, parallel to assignment1 through assignment5, short_story and midterm. List the repo root first and match the lowercase convention.

I am on Windows PowerShell. Write every command in PowerShell syntax.

## What DataPact is
A data-quality system with a trained defect detector at its core and an agentic layer on top. It ingests a tabular dataset plus its documentation, profiles the data, predicts which columns are defective, drafts a data contract of quality rules, tests them, and explains failures in plain language grounded in the data dictionary. It is evaluated by injecting known defects and measuring detection against false positives.

Registered description, keep the implementation faithful to it:
"DataPact ingests a tabular dataset and its documentation, then runs a multi-agent pipeline that profiles the data, drafts a contract of quality rules, tests them, and explains failures in plain language using RAG over the data dictionary. It is evaluated by injecting known defects and measuring detection rate against false positives, so the pipeline is scored the way a model would be."

## The rubric this must satisfy — read it before designing
- A trained model with proper dataset splits, augmentation, and documented choices of loss function, activation, normalization
- 20% of the grade is visualizing MODEL metrics. This is called out as very important.
- Runnable Colab that can retrain and infer, heavily documented, with a section explaining why each hyperparameter and architectural choice was made
- A production demo app doing live inference
- A production pipeline on a cloud provider showing training and eval
- All MLOps artifacts from Ben Wilson's "Machine Learning Engineering in Action"
- Multi-agent, multi-step, RAG, auto-evaluation
- A formal report with weighted sections
- Turnitin is used heavily. Everything must be written from scratch.

Everything in this project must be free. No paid cloud, no paid APIs, no credits.

## Part 1 — The data and the defect injector

Build the dataset from a real public tabular source, not synthetic. Use a UCI or sklearn built-in dataset with enough columns and rows to be interesting, and say which in the README. Ship the loader so it runs offline after a first download, and pin a cached copy.

Write a defect injector that produces labelled defects, one per column-batch:
- type drift (integers become strings, dates reformat)
- null bursts (null rate jumps in one column)
- unit change (a numeric column silently scales, e.g. dollars to cents)
- range violation (values outside documented bounds)
- cardinality collapse (a categorical loses most of its levels)
- distribution shift (mean or variance moves without a schema change)
- duplicate explosion
- silent schema edit (a column renamed or reordered)

The injector is the labelling mechanism AND the augmentation story. Make the defect rate realistic — around 5 to 10 percent of column-batches — and make some defects subtle enough that a naive threshold misses them. If your first model scores above 0.95 PR-AUC, the injector is too easy. Rebuild it until the task is genuinely hard, and report the iteration in the README.

Split by batch, not by row, so a defect cannot leak across the split. Three splits: train, validation, held-out test. The held-out split is never used for any tuning. Enforce that boundary in code.

## Part 2 — The trained model (the centre of the grade)

A supervised classifier over column-profile feature vectors. Features: null rate, distinct ratio, type distribution, numeric summary stats, string length stats, entropy, and distance metrics against a reference profile (KS statistic, population stability index, Jensen-Shannon).

Two heads: binary defective/clean, and multi-class defect type.

Use ready-made libraries, as the rubric prefers. Train at least three model families and compare:
- gradient boosting (LightGBM or sklearn HistGradientBoosting)
- a small PyTorch MLP, so there is a real training loop with loss curves for TensorBoard
- logistic regression as a floor

Compare against three non-learned baselines, which is the "alternatives explored" requirement:
- fixed threshold rules
- statistical tests only (KS, PSI with a tuned cutoff)
- IsolationForest, unsupervised

Document, with reasons, in both the Colab and the report: why this loss (class imbalance), why this activation, why this normalization, why these augmentations, why this split strategy. The rubric asks for that section explicitly.

All preprocessing inside sklearn Pipelines so nothing is fit on validation or test data.

## Part 3 — Metrics and visualization (20% of the grade, treat it as such)

Build a metrics module and a dashboard page. At minimum:
- PR curve and PR-AUC as the headline metric, with the majority-class baseline stated, because the classes are imbalanced
- ROC curve, and a sentence on why PR is the better metric here
- Confusion matrix at the chosen threshold, and a threshold sweep showing precision and recall moving in opposite directions
- Per-defect-type recall, so you can say which defect types the model misses
- Calibration curve
- Feature importance (permutation, not just impurity)
- Learning curves from the PyTorch run, logged to TensorBoard
- A bar chart comparing all six approaches on held-out PR-AUC
- Drift charts: reference versus current profile per column

Every figure needs a caption saying what to look at. Any number that looks too good gets investigated before it gets reported.

## Part 4 — The agentic layer

Four agents, each a separate module, orchestrated as a multi-step workflow:
- Profiler: computes the column profiles and runs the trained model
- Rule drafter: proposes a data contract (typed rules with bounds and expected distributions), using RAG over the data dictionary
- Tester: executes the contract against a batch and records pass/fail per rule
- Explainer: writes a plain-language explanation of each failure, citing the specific data-dictionary passage it relied on

RAG: the data dictionary is a PDF with text and tables. Parse both. That is the multimodal element — say so plainly and do not overclaim it as more than it is.

For the LLM layer, route through OpenRouter using OPENROUTER_API_KEY. Prefer the strongest model available on the free tier that supports tool calling, and query the live /models endpoint rather than hardcoding an id, since the free lineup rotates. Record the model served with every agent run. Ship a deterministic offline stand-in as the default so the whole project runs and the tests pass with no key, and have every output record which was used.

## Part 5 — Auto-evaluation

Three evaluation layers, all automated:
1. The model, against injected ground truth: the metrics above.
2. The drafted rules: do LLM-drafted rules catch the injected defects? Report rule-level precision and recall against the known defect set. This is the interesting one — it measures whether the agent writes useful contracts, not just plausible ones.
3. The explanations: an LLM-as-judge with a written rubric, plus a programmatic groundedness check that every cited data-dictionary span actually exists in the source. Report judge agreement on a small hand-labelled set so the judge itself is validated rather than trusted.

## Part 6 — MLOps artifacts

From Ben Wilson's book, produce and keep in docs/mlops/:
- A project scoping document: problem statement, success criteria, non-goals, stakeholders
- Experiment tracking with MLflow: every run, its params, metrics and artifacts
- A model registry with versioned models and a promotion rule (a model is promoted only if held-out PR-AUC beats the incumbent)
- A data validation step that gates the pipeline entry
- A model card: intended use, training data, metrics, limitations, failure modes
- A monitoring and drift-detection design, with the drift metrics actually computed
- A reproducibility statement: pinned versions, fixed seeds, one-command rerun

## Part 7 — The production pipeline

GitHub Actions workflow that, on push to main:
1. validates the data
2. retrains all model families
3. evaluates on held-out
4. fails the build if PR-AUC drops below the registered incumbent
5. publishes metrics, figures and the model card as workflow artifacts
6. writes a summary to the job output

This is the "production pipeline showing training and eval" requirement. Make the workflow file readable and comment it, because it will be shown on camera.

## Part 8 — The demo app

Streamlit, deployable to Hugging Face Spaces free tier. Pages:
- Upload or pick a dataset and its data dictionary
- Profile view with the drift charts
- Model predictions per column with confidence
- The drafted data contract, editable
- Test results with plain-language explanations and their citations
- The metrics dashboard from Part 3
- An "inject a defect" control so a viewer can break the data live and watch the system catch it

That last control is the demo. Make it work well.

## Part 9 — The Colab

A single notebook that retrains and infers end to end, heavily documented in markdown cells. It must include the section the rubric names: why this loss, this activation, this normalization, this augmentation, these splits. It must run top to bottom on a fresh Colab runtime.

## Part 10 — Written deliverables

report/report.md, following the rubric's weighted structure exactly:
- Title, author
- Abstract, 300 words maximum
- Introduction (10%)
- Related Work (10%) — cite real papers on data validation, drift detection and LLM-as-judge, with links
- Data (10%)
- Methods (30%)
- Experiments and Results (30%) — including an ablation: what does the agentic layer add over the model alone, and what does the model add over rules alone
- Conclusion (5%)

Also: README.md with a mermaid architecture diagram, every artifact linked, run commands, and placeholders for YOUTUBE_VIDEO_LINK, HUGGINGFACE_SPACE_LINK and COLAB_LINK near the top.

Write all prose in plain direct student voice. Turnitin is used heavily, so every sentence must be original. No text lifted from any paper or doc.

## Rules
- Python 3.11, one .venv. Pin everything.
- Everything runs offline except the optional LLM calls.
- Full training must finish in under 10 minutes on a laptop.
- Do not ask me questions. Make a call and log one line in DECISIONS.md.
- If something is still failing after 45 minutes, mark it PARTIAL with the exact error and move on.
- Commit and push after each part.
- Grep for AIza and sk- before every push.

## Order
1. Part 1 (data and defect injector) and Part 2 (the model), then STOP and report the held-out PR-AUC for all six approaches. If the numbers look too easy, we fix the injector before anything is built on top.
2. Then metrics and visualization, the agentic layer, auto-eval, MLOps artifacts, the pipeline, the app, the Colab, and the report.
```

---

## Prompt 2

```text
0.856 approved. Three things before Part 3.

1. Report per-type PR-AUC alongside per-type recall. Right now per-type recall is measured at one global threshold, so a type whose scores cluster lower will look undetectable even if the model ranks it well. Per-type PR-AUC separates "cannot rank this type" from "the global threshold is wrong for this type". Tell me which explanation fits distribution shift, unit change and null burst.

If it turns out to be threshold starvation, add per-type thresholds as an ablation: global threshold versus per-type thresholds, with the cost in false positives. That is an ablation the rubric explicitly asks for and it comes almost free.

2. Give the MLP one tuning round on validation only. Best epoch 71 of 80 suggests it stopped early. Raise the cap, add early stopping on validation PR-AUC with patience, and report whether it moves. If it still loses to HGB after converging, that is a real capacity finding worth stating. If it was just undertrained, the comparison needed fixing. Either answer is useful; do not touch the test split to decide.

3. HistGradientBoosting over LightGBM is the right call and the reason is good. Keep it, and say so in the report's Methods section rather than only in DECISIONS.md — "one fewer dependency to pin on Windows, and already in scikit-learn" is a legitimate engineering choice and the rubric asks about alternatives considered.

Then continue with Part 3 onward. The Experiments section should be built around the three failure modes with their numbers, not around the headline 0.856.
```
