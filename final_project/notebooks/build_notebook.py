"""Builds notebooks/DataPact_Colab.ipynb from the cells below.

    .\.venv\Scripts\python.exe notebooks\build_notebook.py

Keeping the notebook as code makes it diffable and lets the prose live next to
the commands it explains.
"""
import json
from pathlib import Path

CELLS = []


def md(text):
    CELLS.append({"cell_type": "markdown", "metadata": {}, "source": text.strip("\n")})


def code(text):
    CELLS.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": text.strip("\n")})


md(r"""
# DataPact: retrain and run inference end to end

DataPact checks incoming batches of a tabular feed. For every column of a batch it does four things:
- predicts whether the column is broken, and how;
- drafts a data contract from the feed's data dictionary (RAG over a PDF);
- tests the contract;
- explains each failure in plain language, citing the dictionary.

This notebook rebuilds the whole thing from the raw data on a fresh Colab runtime: data, defect injector, the six detectors, the figures, the agents and the automated evaluation. Run it top to bottom with **Runtime → Run all**. On the free CPU runtime it takes about 10 minutes, most of it installing packages.

**What you need:** nothing. The LLM layer has a deterministic offline mode, which is used unless you add an `OPENROUTER_API_KEY` in Colab's Secrets panel (section 9).

**Contents**
1. Setup
2. The data and the defect injector
3. Why each choice was made (loss, activation, normalisation, augmentation, splits, hyperparameters)
4. Train all six approaches
5. Learning curves (TensorBoard)
6. Metrics and figures
7. The three failure modes
8. Inference on a batch you break yourself
9. The agents: profile, contract, test, explain
10. Automated evaluation
11. MLOps: monitoring, model card, registry, regression gate
""")

md(r"""
## 1. Setup

This clones the repository and installs the pinned packages. The heavy steps run as `python -m ...` subprocesses, so they always use the freshly installed versions, even if Colab already had other versions loaded.

If the repository is private, upload `final_project` as a zip and point `PROJECT` at the unzipped folder instead.
""")

code(r"""
import json, os, subprocess, sys
from pathlib import Path

LOCAL = os.environ.get("DATAPACT_NOTEBOOK_LOCAL") == "1"   # set when the notebook is checked on a laptop
REPO_URL = "https://github.com/Prachii26/CMPE297.git"

def run(cmd, check=True):
    # Run a command and stream its output into the notebook.
    print(f"$ {cmd}")
    p = subprocess.run(cmd, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(p.stdout[-6000:])
    if check and p.returncode != 0:
        raise RuntimeError(f"command failed with exit code {p.returncode}")
    return p

if LOCAL:
    PROJECT = Path(os.environ.get("DATAPACT_PROJECT", Path.cwd().parent)).resolve()
else:
    if not Path("/content/CMPE297").exists():
        run(f"git clone --depth 1 {REPO_URL} /content/CMPE297")
    PROJECT = Path("/content/CMPE297/final_project")
os.chdir(PROJECT)
PY = sys.executable
if not LOCAL:
    run(f"{PY} -m pip install -q -r requirements-lite.txt")
print("project:", PROJECT)
""")

md(r"""
## 2. The data and the defect injector

**Dataset.** UCI Adult (Census Income): 48,842 people from the 1994 US census, with 15 columns that mix numbers and categories, plus a `row_id` key that DataPact adds. It is real, public and small. Its documentation exists, and it has some honest quirks: missing values coded as "?", a top-coded 99999 in capital-gain, and hours capped at 99. The archive is committed with its SHA-256, so the loader works offline and refuses a changed file.

**The unit we classify** is a *column-batch*: one column of one incoming batch of rows. Batches are 300 to 3,000 rows.

**The injector** is how labels are made, and it doubles as the augmentation. It plants 0 to 3 of eight defects per batch, each at a subtle, moderate or obvious severity:

| defect | what it does |
|---|---|
| type drift | numbers start arriving as text, or category labels change case or turn into codes |
| null burst | one column's null rate jumps |
| unit change | a numeric column is silently rescaled, for all rows or one source's share |
| range violation | values land outside the documented bounds |
| cardinality collapse | a categorical loses levels |
| distribution shift | the mix moves while every value stays legal |
| duplicate explosion | rows are duplicated (labelled on the key) |
| schema edit | a column is renamed, or two columns' values swap |

About 5.5% of column-batches end up defective. Clean batches also get **benign noise** (a few legacy text values, casing slips, small null blips, retried rows, a rare value just past a stale bound), and half of all batches are **skewed** without being broken. Those are the hard negatives. Without them, "any type mismatch" would be a perfect detector.

**Iteration.** The first injector was too easy: the best model scored 0.970 PR-AUC. It was rebuilt with smaller subtle defects and benign noise that overlaps them, and the best model now scores 0.856. The README has the before and after numbers.
""")

code(r"""
run(f"{PY} -m datapact.validate")        # the data-validation gate: stops here if the raw data is wrong
run(f"{PY} -m datapact.dataset")         # builds train / val / test column-batches (~1 minute)
""")

code(r"""
import pandas as pd
tr = pd.read_parquet("data/features/train.parquet")
print(f"{len(tr):,} training column-batches, {tr['label'].mean():.1%} defective")
display(tr.groupby(["defect", "severity"]).size().unstack(fill_value=0))
display(tr[["batch_id", "column", "defect", "severity", "null_rate", "type_mismatch", "psi", "ks", "out_doc"]].head(8))
""")

md(r"""
## 3. Why each choice was made

This is the section the rubric asks for. Each choice below says what was picked, why, and what it would cost to choose differently.

### Split strategy: by batch, after splitting rows
Rows are first split into three **disjoint pools** (60 / 20 / 20, seed 7). Each split's batches are then drawn only from its own pool. Two consequences:
- No row appears in both a training batch and a test batch. Otherwise a test batch could contain the very values the model saw in training, a leak a row-level split would hide.
- The unit of evaluation, the batch, is never cut in half. Batch-level confidence intervals resample whole batches for the same reason.

The **held-out split is guarded in code**. `load_split("test")` raises unless it is called with `purpose="final_evaluation"`, every read is written to `docs/heldout_access.jsonl`, and a unit test checks that only the final-evaluation code makes that call, after every threshold is frozen.

### Loss: weighted, because only about 1 in 18 column-batches is defective
With 5.5% positives, an unweighted loss lets a model get 94.5% accuracy by always saying "clean".
- **HGB and logistic regression** use `class_weight="balanced"`.
- **The MLP** uses `BCEWithLogitsLoss(pos_weight = negatives / positives)` on the binary head, so a missed defect costs about 17 times a false alarm in the gradient.
- **The MLP's type head** uses cross-entropy with *inverse-square-root* class weights. Full inverse weights made the rarest defect types swamp the clean class.
- **Total loss** = binary loss + 0.5 × type loss. The binary head is the headline metric, so it gets the larger share.

I weighted instead of resampling because resampling would copy whole column-batches, and that makes early stopping noisier.

### Activation: ReLU
The inputs are already quantile-normalised and the network is only two layers deep. Vanishing gradients and dead units are not real risks at that depth, so the simplest well-behaved choice wins.

### Normalisation: quantile transform on the inputs, LayerNorm inside the MLP
- **Inputs.** The profile features are very heavy-tailed: PSI runs from 0.001 to above 10. A standard scaler would let a handful of extreme rows set the scale for everyone. A `QuantileTransformer` to a normal shape maps each feature by rank, so outliers cannot dominate. It sits inside an sklearn `Pipeline` after median imputation, fitted on training rows only. HGB gets raw features, since trees don't care about scale.
- **Inside the MLP.** LayerNorm, not BatchNorm. A mini-batch of 512 holds only about 30 positives, so BatchNorm's batch statistics would jump around from step to step. LayerNorm normalises each row on its own.

### Augmentation: the injector, run more than once on training data
Each training batch is injected **twice with different seeds**. The same clean rows yield new defect placements, types and severities, which doubles the labelled training set at no cost. Validation and test batches are injected once, with their own seeds. The benign noise and the skewed clean batches are augmentation too: they teach the model what *not* to flag.

### Hyperparameters
| model | setting | value | why |
|---|---|---|---|
| HGB | iterations / learning rate | 300 / 0.06 | small steps over enough trees for 16k rows; set once, not tuned, because HGB already led on validation |
| HGB | max leaf nodes | 31 | sklearn default; enough to learn interactions like "high PSI on a categorical" |
| HGB | L2 regularisation | 1.0 | mild shrinkage against the few rows with extreme PSI |
| MLP | hidden layers | 128 → 64 | 34 inputs; wider (256 → 128) and deeper (256 → 128 → 64) did not beat it on validation (0.813, 0.792 vs 0.819) |
| MLP | dropout | 0.2 | light regularisation; validation loss starts rising around epoch 40 |
| MLP | optimiser | AdamW, lr 1e-3, weight decay 1e-4 | standard; a slower 3e-4 converged lower (0.792) |
| MLP | batch size | 512 | about 30 positives per step, enough for a stable weighted gradient |
| MLP | epochs / early stopping | cap 400, patience 30 on **validation PR-AUC** | the first run hit an 80-epoch cap at its best epoch; given room, it converged at epoch 157 |
| LR | C | 1.0 | the linear floor; not tuned on purpose |
| all | decision threshold | max F1 on validation | fixed before the test split is read |
| KS + PSI | cutoffs | grid-searched on validation F1 | the brief's "tuned cutoff" baseline |
| IsolationForest | trees | 300, no labels | the "no labels at all" reference point |

**Why HistGradientBoosting and not LightGBM.** It is already in scikit-learn, so there is one fewer dependency to pin and no compiler issue on Windows. On tabular data this size the two perform about the same.
""")

md(r"""
## 4. Train all six approaches

`datapact.train` fits HGB, the PyTorch MLP and logistic regression (each with a binary and a type head), plus the three baselines. It picks every threshold on validation, saves the models, and only *then* reads the held-out split once. It takes about 100 seconds on a laptop CPU.
""")

code(r"""
run(f"{PY} -W ignore -m datapact.train")
m = json.loads(Path("results/metrics.json").read_text())
table = pd.DataFrame({a: {k: round(v, 3) for k, v in m["held_out"][a].items() if k in ("pr_auc", "roc_auc", "precision", "recall", "f1")}
                      for a in ["hgb", "mlp", "logreg", "rules", "stats", "iforest"]}).T
print(f"random-scorer PR-AUC (= share of defective column-batches): {m['positive_rate']['test']:.3f}")
display(table.sort_values("pr_auc", ascending=False))
""")

md(r"""
## 5. Learning curves and evaluation dashboards

The MLP logs its training loss, validation loss and validation PR-AUC to TensorBoard every epoch (run `mlp`). The cell below also writes the evaluation side for all six approaches (runs `eval/*`): PR curves on validation and on the held-out split in the **PR Curves** tab, held-out PR-AUC, ROC-AUC, precision, recall and F1 under **Scalars**, HGB's PR-AUC per defect type, and a summary table under **Text**. It reads the scores training already saved, so the held-out split is not loaded again. In Colab the dashboard opens inline below. The learning curves are also drawn as a static figure in the next section.
""")

code(r"""
run(f"{PY} -W ignore -m datapact.mlops.tensorboard_eval")   # PR curves and held-out metrics for all six approaches
if not LOCAL:
    # point the magic at the tensorboard next to this Python, in case its bin folder is not on PATH
    tb = Path(sys.executable).with_name("tensorboard")
    if tb.exists():
        os.environ["TENSORBOARD_BINARY"] = str(tb)
    %load_ext tensorboard
    %tensorboard --logdir runs
else:
    print("TensorBoard skipped in the local check; see results/figures/10_mlp_learning_curves.png")
""")

md(r"""
## 6. Metrics and figures

Each figure comes with a caption saying what to look at. The captions are generated from the numbers, so they match this run. PR-AUC is the headline metric because the classes are imbalanced. ROC is shown too, along with the reason it flatters every model here.
""")

code(r"""
from IPython.display import Image, Markdown
run(f"{PY} -W ignore -m datapact.metrics")
caps = json.loads(Path("results/figures/captions.json").read_text())
for name, caption in caps.items():
    display(Markdown(f"**{name}**"))
    display(Image(filename=f"results/figures/{name}", width=900))
    display(Markdown(caption))
""")

md(r"""
## 7. The three failure modes

The headline 0.856 hides where the model fails. Three defect types carry almost all the misses:

| type | PR-AUC vs clean | what the misses are |
|---|---|---|
| distribution shift | about 0.47 | a small tilt in the mix, which looks like a naturally skewed batch |
| unit change | about 0.67 | a 1.1-1.25× rescale of part of the rows, inside batch-to-batch noise |
| null burst | about 0.69 | a 1-3 point rise in nulls, overlapping harmless blips |

For each of these types the per-type PR-AUC roughly equals its recall at the global threshold. So the model is **not** ranking these defects well and then cutting them off with a bad threshold; it cannot separate them from clean batches. The per-type threshold ablation confirms it. Forcing 80% recall on distribution shift costs about 300 extra false alarms on 4,551 clean held-out columns, and precision falls from 0.97 to 0.40.
""")

code(r"""
h = m["held_out"]["hgb"]
display(pd.DataFrame({t: {"pr_auc_vs_clean": round(v["pr_auc"], 3), "recall_at_threshold": round(h["recall_by_type"][t], 3), "cases": v["n"]}
                      for t, v in h["pr_auc_by_type"].items()}).T.sort_values("pr_auc_vs_clean"))
ab = m["ablation_per_type_threshold"]["hgb"]
print("global threshold:    recall", round(ab["global"]["recall"], 3), "false alarms", ab["global"]["false_positives"])
print("per-type thresholds: recall", round(ab["routed_per_type"]["recall"], 3), "false alarms", ab["routed_per_type"]["false_positives"])
""")

md(r"""
## 8. Inference on a batch you break yourself

`datapact.infer` scores every column of a batch. `--inject column:defect:severity` plants a defect first. Try changing the defects and severities below: obvious ones get caught, and many subtle ones don't.
""")

code(r"""
run(f"{PY} -W ignore -m datapact.infer --demo --inject age:unit_change:obvious --inject occupation:null_burst:moderate --inject hours-per-week:distribution_shift:subtle")
""")

md(r"""
## 9. The agents: profile, contract, test, explain

Four agents run as a fixed multi-step workflow (`datapact/agents/pipeline.py`):

1. **Profiler.** Computes the column profiles and runs the trained model.
2. **Rule drafter.** Retrieves passages from the data-dictionary PDF and drafts a typed contract: types, null limits, bounds, allowed levels, distribution limits, uniqueness.
   - Offline, it parses every bound, level and tolerance out of the retrieved text and table rows.
   - With an LLM, the model answers through a `submit_contract` tool call, and a validator rejects any rule outside the closed schema.
3. **Tester.** Runs every rule against the batch.
4. **Explainer.** Writes a plain-language explanation of each failure, and of each column the model flagged that no rule caught. It quotes the dictionary passage it relied on, with the page number.

**RAG and the "multimodal" part, stated plainly.** The dictionary is a PDF with running text and two tables. pdfplumber parses both into chunks, and table rows keep their headers. Retrieval is TF-IDF with a column-name boost. There are no images: the multimodality is text plus tables, nothing more.

**Live LLM (optional).** Add `OPENROUTER_API_KEY` in Colab's Secrets panel (the key icon on the left) and run the next cell. The model is chosen from OpenRouter's live list of free models that support tool calling, and every output records which model served it. Without a key, or with a key OpenRouter rejects, everything runs on the offline stand-in, and the outputs say so.
""")

code(r"""
try:
    from google.colab import userdata
    key = userdata.get("OPENROUTER_API_KEY")
    if key:
        os.environ["OPENROUTER_API_KEY"] = key
        print("OpenRouter key loaded from Colab secrets")
except Exception:
    print("no Colab secret found; agents run offline")
if "OPENROUTER_API_KEY" not in os.environ:
    os.environ["DATAPACT_OFFLINE"] = "1"
run(f"{PY} -W ignore -m datapact.infer --demo --full --inject age:unit_change:obvious --inject workclass:cardinality_collapse:moderate")
""")

md(r"""
## 10. Automated evaluation

Three layers, all automatic:

1. **The model** against injected ground truth: the metrics above.
2. **The drafted contract.** Every rule runs on every held-out batch and is scored against the injected labels. The results are shown next to the model alone and the model and contract combined, which answers "what does the agent layer add?".
3. **The explanations.**
   - A groundedness check: every quote must exist word for word on its cited page.
   - A judge applying a written rubric (`eval/judge_rubric.md`). The judge is validated against hand-labelled explanations before its verdicts are reported. The first labelled set (27 items) was used to correct the judge, so the reported accuracy comes from a second set of 28 that the judge never saw while it was being changed.
   - The grounding check is tested on citations built to fool it: fabricated, irrelevant, number-altered, truncated and paraphrased.
""")

code(r"""
run(f"{PY} -W ignore -m datapact.evaluate")
ae = json.loads(Path("results/auto_eval.json").read_text())
display(pd.DataFrame(ae["layer2_contract"]["offline"]["overall"]).T[["precision", "recall", "f1", "false_alarms"]].round(3))
for key in ("judge_validation", "judge_validation_dev"):
    jv = ae[key]
    print(f"judge {jv['judge']} on the {jv['role']} set: accuracy {jv['accuracy']:.3f}, Cohen's kappa {jv['cohen_kappa']:.3f}, n={jv['n']}")
ga = ae["grounding_adversarial"]
display(pd.DataFrame(ga["by_category"]))
""")

md(r"""
## 11. MLOps: monitoring, model card, registry, regression gate

- **Monitoring** treats the validation batches as a production stream and computes input drift (PSI per column), output drift (the model's alert rate against a control band) and score drift.
- **The model card** is generated from the current metrics.
- **MLflow** logs every run, registers the model, and gives it the `champion` alias only if its held-out PR-AUC beats the current champion's.
- **The regression gate** is what CI uses to fail a build.
""")

code(r"""
run(f"{PY} -W ignore -m datapact.mlops.monitoring")
run(f"{PY} -m datapact.mlops.model_card")
run(f"{PY} -W ignore -m datapact.mlops.tracking", check=False)
run(f"{PY} -m datapact.mlops.gate", check=False)
display(Markdown(Path("docs/mlops/MODEL_CARD.md").read_text()))
""")

nb = {"cells": CELLS, "metadata": {"colab": {"provenance": []}, "kernelspec": {"display_name": "Python 3", "name": "python3"},
                                   "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
for i, c in enumerate(nb["cells"]):
    c["id"] = f"cell-{i:02d}"
out = Path(__file__).with_name("DataPact_Colab.ipynb")
out.write_text(json.dumps(nb, indent=1), encoding="utf-8")
print(out, len(CELLS), "cells")
