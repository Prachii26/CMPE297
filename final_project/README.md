# DataPact

DataPact ingests a tabular dataset and its documentation, then runs a four-step agent pipeline that profiles the data, drafts a contract of quality rules, tests them, and explains failures in plain language using RAG over the data dictionary. It is evaluated by injecting known defects and measuring detection rate against false positives, so the pipeline is scored the way a model would be.

- **Video walkthrough:** [https://drive.google.com/file/d/1P8RHN3bKXZdlai_ECmJvhhROndKKc-hx/view?usp=sharing](https://drive.google.com/file/d/1P8RHN3bKXZdlai_ECmJvhhROndKKc-hx/view?usp=sharing)
- **Live demo (Streamlit Community Cloud):** [https://datapact-cmpe297.streamlit.app/](https://datapact-cmpe297.streamlit.app/)
- **Colab notebook (retrain + infer):** [https://colab.research.google.com/github/Prachii26/CMPE297/blob/main/final_project/notebooks/DataPact_Colab.ipynb](https://colab.research.google.com/github/Prachii26/CMPE297/blob/main/final_project/notebooks/DataPact_Colab.ipynb)
- **Report:** [report/report.md](report/report.md)
- **Slides:** [deck/slides.pdf](deck/slides.pdf) ([PowerPoint](deck/slides.pptx))

## Live demo

The app runs on Streamlit Community Cloud at [https://datapact-cmpe297.streamlit.app/](https://datapact-cmpe297.streamlit.app/). It needs no login or key: with no key set on the server it uses the offline stand-in, as the sidebar shows. These screenshots were taken from the live app on 2026-12-08.

![Live app, Data page](docs/screenshots/live_01_landing.png)
*The landing page: a 2,852-row batch, the bundled data dictionary parsed into 56 chunks, and the seven pages in the sidebar.*

![Live app, Break it page](docs/screenshots/live_02_break_it.png)
*Break it: a moderate unit change on fnlwgt is caught by the model (score 1.00, type "unit change") and by three contract rules, and each failure is explained with a cited dictionary passage.*

![Live app, Metrics page](docs/screenshots/live_05_metrics.png)
*Metrics: the held-out numbers for all six approaches, the per-type table, and the first two of the 16 figures.*

## Results at a glance

On a held-out split that is guarded in code (4,800 column-batches, 5.2% defective, so a random scorer gets 0.052):

| approach | PR-AUC (95% CI) | PR-AUC without duplicate explosion | precision | recall | false alarms |
|---|---|---|---|---|---|
| **HistGradientBoosting** | **0.856** (0.817-0.892) | **0.820** (0.772-0.864) | 0.970 | 0.767 | 6 |
| PyTorch MLP | 0.788 (0.744-0.830) | 0.747 | 0.958 | 0.639 | 7 |
| Fixed threshold rules | 0.678 (0.627-0.730) | 0.660 | 0.410 | 0.647 | 232 |
| Logistic regression | 0.572 (0.514-0.631) | 0.540 | 0.557 | 0.530 | 105 |
| IsolationForest | 0.368 (0.308-0.434) | 0.360 | 0.570 | 0.229 | 43 |
| KS + PSI (tuned cutoff) | 0.342 (0.282-0.407) | 0.396 | 0.728 | 0.237 | 22 |

Duplicate explosion scores a perfect 1.00 only because my injector leaves a gap between harmless retries (up to 0.6% of rows) and real duplication (from 0.8%), so the second column, with those 39 cases removed, is the fairer headline. The random scorer falls only from 0.052 to 0.044.

The headline hides **three failure modes**, all of them subtle defects that the model can't rank above clean batches:
- distribution shift, per-type PR-AUC 0.47;
- unit change, 0.67;
- null burst, 0.69.

Per-type thresholds recover nothing for HGB (recall 0.767 to 0.767). Forcing 80% recall on distribution shift would cost 309 extra false alarms. The drafted contract is noisy on its own, but it catches different defects from the model:
- **either signal:** recall 0.831;
- **both signals:** precision 0.982.

**Checking the checkers:**
- **The explanation judge is not trustworthy as built.** The keyword judge scores kappa 0.381 on 28 held-out labels. It passed 5 of 11 explanations that are wrong in meaning, including two that reverse the direction of the finding. So the auto-evaluation does not claim an explanation-quality number. The first labelled set (27 items) is reported only as development, because the judge was corrected using it. The judge numbers are frozen in [results/judge_validation_locked.json](results/judge_validation_locked.json). They describe the offline explainer before its reversed type-rule sentence was fixed.
- **The grounding check.** On 34 citations built to fool it, it rejects every fabricated, number-altered, truncated and paraphrased quote and accepts all 9 genuine ones. It cannot tell a real quote that is irrelevant from one that is relevant, so relevance is left to the judge. Catching truncated quotes required a fix; the first version missed all five.

The full story is in [report/report.md](report/report.md), section 5.

## Live LLM run

A single run against OpenRouter's free tier on 2026-12-05 ([datapact/live_eval.py](datapact/live_eval.py), [results/live_eval.json](results/live_eval.json)). The client picked `nvidia/nemotron-3-ultra-550b-a55b:free` from 14 free tool-calling models. The run used 49 requests and cost $0.

| | offline stand-in | live LLM |
|---|---|---|
| contract precision / recall / false alarms (4,800 held-out column-batches) | 0.331 / 0.739 / 372 | 0.323 / 0.711 / 371 |
| citations that exist on the cited page (50 paired explanations) | 100% | 76% |
| keyword judge pass rate | 1.00 | 0.66 |
| LLM judge pass rate | 50/50 | 38/38 |

- **The contract.** The live draft is entirely LLM-written: 100 rules, no offline fallback. It loses recall only because it left out the upper bound on three numeric columns. I tested whether the overloaded `max` field caused this by renaming the range bounds, with three drafts per arm and the decision rule fixed in advance. The renamed schema gave every numeric column an upper bound in 2 of 3 drafts and the control in 0 of 3. The pre-set rule calls that inconclusive. The third renamed draft was partly served by a smaller fallback model.
  - The first two drafts produced no usable rules, because my tool schema gave `params` no properties, so the model could only send `{}`. The schema now lists every parameter.
- **The explanations.** Live explanations are worse on citation existence. In a full rerun on the same 50 findings, where every item was kept, 54 of 68 citations existed on their page. All 14 failures were table rows copied with a gloss my parser adds, which isn't printed on the page. None was invented or paraphrased.
  - Neither judge can show they are better. On a reading, they pick more fitting quotes.
- **The LLM judge** scores kappa 0.691 on the held-out labels, against 0.381 for the keyword judge.

Details and caveats are in the report, section 5.4.1.

## Inputs, outputs and metrics

- **Input:** one incoming batch of rows (UCI Adult columns plus a `row_id` key) and the feed's PDF data dictionary. The detector sees each column as a 34-number profile against a fixed reference sample; the rule drafter sees the dictionary chunks retrieved for that column.
- **Output, per column:** a defect score (a ranking, not a probability), a flag at the validation-chosen threshold (0.842), and the most likely of eight defect types. **Per batch:** a typed contract with cited rules, pass or fail for each rule, and a plain-language explanation of each failure with a quoted passage and its page.
- **Headline metric: PR-AUC on the held-out split.** With 249 defective and 4,551 clean column-batches, an always-"clean" detector scores 0.948 accuracy, and a 1% false-positive rate, which looks excellent on ROC, would still mean 45 false alarms. Precision counts every false alarm, so PR-AUC shows the gap between HGB (6 false alarms) and the rules (232) that ROC-AUC (0.961 vs 0.911) hides. A random scorer gets 0.052 PR-AUC against 0.5 ROC-AUC.
- **Also reported:** precision, recall, F1 and false alarms as a count at the threshold; per-type and per-severity results; 95% intervals from resampling whole batches; calibration; type-head macro-F1; contract precision and recall; citation existence; and the judge's accuracy and Cohen's kappa against hand labels.

Report section 4.6 explains why each metric was chosen.

## RAG, auto evaluation and the frontier model

- **RAG.** The rule drafter and the explainer work from data-dictionary chunks retrieved per column (pdfplumber parses text and table rows; TF-IDF retrieval with a column-name boost). Every rule and explanation cites the chunk ids it used, and every quote is checked against the PDF page. The dictionary is text and tables only, and the project is not multimodal.
- **Auto evaluation (LLM-as-judge).** Explanations are scored against a five-part rubric by an LLM judge, or by a keyword version of the same rubric offline. Both judges were scored against 28 held-out hand labels before any verdict was used: keyword judge kappa 0.381, LLM judge 0.691. Neither is good enough for its pass rate to be reported as explanation quality.
- **Frontier model.** The live run used `nvidia/nemotron-3-ultra-550b-a55b:free`, a 550B-parameter model that the client ranked first of 14 free tool-calling models on OpenRouter. It drafted every live contract rule.

There is one agent, the rule drafter, inside a fixed four-step workflow. The project is not a multi-agent system.

## MLOps and AgentOps pipeline

The whole pipeline runs on GitHub Actions' hosted runners on every push ([workflow](../.github/workflows/datapact.yml)). The stages:
1. data validation gate;
2. dataset build with the injector;
3. retraining all six approaches, with the held-out split read once;
4. figures, TensorBoard evaluation logs, the auto-evaluation, the monitoring report and the model card;
5. unit tests;
6. regression gate against the registered champion;
7. MLflow tracking and registry;
8. artifact upload and job summary.

The uploaded artifacts are the metrics, figures, model card, validation and drift reports, registry, MLflow store and TensorBoard logs. Latest passing run: [actions/runs/48199450192](https://github.com/Prachii26/CMPE297/actions/runs/48199450192).

The AgentOps side (agent evaluation layers, the judge holdout, the grounding checks and a caught schema failure) is in [docs/mlops/AGENTOPS.md](docs/mlops/AGENTOPS.md).

## PARTIAL items

- **Fresh-Colab run (pre-verified, not yet run on Colab itself).** On 2026-12-06 every cell ran without error in a Colab stand-in: WSL Ubuntu, Python 3.12 (Colab's version), a fresh venv with only the notebook runner installed, and `DATAPACT_NOTEBOOK_LOCAL` unset. So the notebook's own clone-from-GitHub and `pip install -r requirements-lite.txt` cells did all the setup. The full run took 862 seconds on 8 CPU cores, and training is the longest cell (357 s). Expect longer on Colab's free 2-core runtime. The one problem found was the TensorBoard cell, which could not find the `tensorboard` binary when the interpreter's bin folder was not on PATH. It now points the magic at the binary next to the interpreter, and that was re-checked. Three things can only be tested on Colab: pip resolving the pins against Colab's preinstalled packages (which may ask for a runtime restart), the inline TensorBoard frame through Colab's proxy, and loading the key from Colab secrets.
- **Hugging Face Space (blocked by a paywall, not by the code).** `tools\make_space.ps1` builds the folder and `space/Dockerfile` runs the app. Publishing failed on 2026-12-06 for two reasons. First, Hugging Face no longer accepts `sdk: streamlit` for new Spaces (`400: Invalid option: expected one of "gradio"|"docker"|"static"`). Second, the Docker fallback was refused with `402: Static Spaces are free for everyone, but hosting Gradio and Docker Spaces on free cpu-basic requires a PRO subscription.` The project must not use paid services, so the live demo goes on Streamlit Community Cloud instead, which is free: sign in with GitHub at share.streamlit.io, choose this repository, branch `main`, main file `final_project/app/streamlit_app.py`, Python 3.11. Streamlit Cloud installs only `final_project/app/requirements.txt`. The app loads the three committed model files in `final_project/models` and never trains on startup. If one is missing or was saved by a different scikit-learn, the app stops with an error and does not fall back to another model.

## Architecture

```mermaid
flowchart LR
    subgraph data["Data and labels"]
        RAW["UCI Adult<br/>pinned zip + SHA-256"] --> GATE{"Data validation<br/>gate"}
        GATE --> POOLS["Disjoint row pools<br/>train / val / test"]
        POOLS --> INJ["Defect injector<br/>8 types x 3 severities<br/>+ benign noise"]
        INJ --> FEAT["Column profiles<br/>34 features vs reference"]
    end
    subgraph model["Trained detector"]
        FEAT --> HGB["HGB / MLP / LR<br/>binary + type heads"]
        FEAT --> BASE["Rules / KS+PSI /<br/>IsolationForest"]
        HGB --> EVAL["Held-out eval<br/>(guarded, logged)"]
        BASE --> EVAL
    end
    subgraph agents["Agent pipeline (per batch)"]
        BATCH["Incoming batch"] --> PROF["1 Profiler<br/>profiles + model"]
        PDF["Data dictionary PDF<br/>text + tables"] --> RAG["pdfplumber chunks<br/>TF-IDF retrieval"]
        RAG --> DRAFT["2 Rule drafter<br/>typed contract + citations"]
        PROF --> TEST["3 Tester"]
        DRAFT --> TEST
        TEST --> EXPL["4 Explainer<br/>plain language + quotes"]
        RAG --> EXPL
        LLM["OpenRouter free model<br/>or offline stand-in"] -.-> DRAFT
        LLM -.-> EXPL
    end
    HGB --> PROF
    EVAL --> AUTO["Auto-eval<br/>model / rules / explanations"]
    EXPL --> AUTO
    AUTO --> OPS["MLflow tracking + registry<br/>model card, drift report"]
    OPS --> CI["GitHub Actions<br/>regression gate"]
    PROF --> APP["Streamlit app<br/>(break it live)"]
    EXPL --> APP
```

## Run it (Windows PowerShell)

```powershell
cd final_project
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# everything, in the order CI runs it (about 6 minutes)
.\.venv\Scripts\python.exe -m datapact.run_all --rebuild

# or step by step
.\.venv\Scripts\python.exe -m datapact.validate          # data validation gate
.\.venv\Scripts\python.exe -m datapact.dataset           # labelled column-batches (~1 min)
.\.venv\Scripts\python.exe -m datapact.tune_mlp          # optional: the MLP tuning round, validation only
.\.venv\Scripts\python.exe -m datapact.train             # six approaches, held-out read once (~2 min)
.\.venv\Scripts\python.exe -m datapact.metrics           # 15 figures + captions
.\.venv\Scripts\python.exe -m datapact.mlops.tensorboard_eval   # PR curves + held-out metrics for TensorBoard
.\.venv\Scripts\python.exe -m datapact.evaluate          # contract + explanation evaluation
.\.venv\Scripts\python.exe -m datapact.mlops.tracking    # MLflow runs, registry, promotion

# inference and the agents
.\.venv\Scripts\python.exe -m datapact.infer --demo --inject age:unit_change:obvious
.\.venv\Scripts\python.exe -m datapact.agents.pipeline --offline

# app, dashboard, curves, tests
.\.venv\Scripts\streamlit.exe run app\streamlit_app.py
.\.venv\Scripts\tensorboard.exe --logdir runs
.\.venv\Scripts\mlflow.exe ui --backend-store-uri sqlite:///mlruns/mlflow.db
.\.venv\Scripts\python.exe -m pytest -q tests
```

The first run downloads `adult.zip` from UCI if it is missing. The committed copy in `data/raw` is checked against its SHA-256, and after that nothing needs the network except the optional LLM calls. Set `DATAPACT_OFFLINE=1` to force the offline agents.

## What's where

| part | what | where |
|---|---|---|
| 1 | Data loader, documented schema, row pools, batches | [datapact/data.py](datapact/data.py), [schema.py](datapact/schema.py), [batches.py](datapact/batches.py) |
| 1 | Defect injector (8 types, 3 severities, benign noise) | [datapact/injector.py](datapact/injector.py) |
| 1 | Feature build and held-out guard | [datapact/dataset.py](datapact/dataset.py), ledger [docs/heldout_access.jsonl](docs/heldout_access.jsonl) |
| 2 | Profiles (34 features) | [datapact/profile.py](datapact/profile.py) |
| 2 | Six approaches, training, MLP tuning | [datapact/models.py](datapact/models.py), [train.py](datapact/train.py), [tune_mlp.py](datapact/tune_mlp.py) |
| 3 | Metrics and figures, with captions | [datapact/metrics.py](datapact/metrics.py), [results/figures/FIGURES.md](results/figures/FIGURES.md) |
| 3 | Dashboard | [app/dashboard.py](app/dashboard.py) |
| 3 | TensorBoard: MLP learning curves (`runs/mlp`) and evaluation PR curves for all six approaches (`runs/eval`) | [datapact/models.py](datapact/models.py), [datapact/mlops/tensorboard_eval.py](datapact/mlops/tensorboard_eval.py), [screenshot](docs/mlops/tensorboard_eval_pr_curves.png) |
| 3 | Numbers I checked before reporting | [results/INVESTIGATIONS.md](results/INVESTIGATIONS.md) |
| 4 | Data dictionary PDF and its generator | [docs/data_dictionary/adult_data_dictionary.pdf](docs/data_dictionary/adult_data_dictionary.pdf), [datapact/rag/make_dictionary.py](datapact/rag/make_dictionary.py) |
| 4 | PDF parsing (text + tables), retrieval, groundedness | [datapact/rag/index.py](datapact/rag/index.py) |
| 4 | Agents: profiler, drafter, tester, explainer, orchestrator | [datapact/agents/](datapact/agents/) |
| 4 | LLM client (live free-model selection, offline stand-in) | [datapact/agents/llm.py](datapact/agents/llm.py) |
| 4 | Drafted contract | [results/contracts/](results/contracts/) |
| 5 | Auto-evaluation, judge rubric, hand-labelled judge set | [datapact/evaluate.py](datapact/evaluate.py), [eval/judge_rubric.md](eval/judge_rubric.md), [eval/judge_set.json](eval/judge_set.json) (development), [eval/judge_set_holdout.json](eval/judge_set_holdout.json) (held-out), [eval/grounding_adversarial.json](eval/grounding_adversarial.json), [results/auto_eval.json](results/auto_eval.json) |
| 6 | MLOps artifacts (scoping, tracking, registry, validation, model card, monitoring, reproducibility) | [docs/mlops/](docs/mlops/README.md) |
| 7 | CI pipeline | [../.github/workflows/datapact.yml](../.github/workflows/datapact.yml) |
| 8 | Streamlit app and Space packaging | [app/streamlit_app.py](app/streamlit_app.py), [space/](space/), [tools/make_space.ps1](tools/make_space.ps1) |
| 9 | Colab notebook | [notebooks/DataPact_Colab.ipynb](notebooks/DataPact_Colab.ipynb) (built by [build_notebook.py](notebooks/build_notebook.py)) |
| 10 | Report | [report/report.md](report/report.md) |
| — | Every judgement call, one line each | [DECISIONS.md](DECISIONS.md) |
| — | Prompts for this project | [PROMPTS.md](PROMPTS.md) |

## How the task is set up

The unit we classify is a **column-batch**: one column of one incoming batch of rows. Batches are 300 to 3,000 rows drawn from UCI Adult. Every split draws from its own disjoint pool of rows. Each batch goes through two steps:

1. **Benign noise**, which keeps the label clean: skewed category mixes, a few legacy string values, casing slips, small null blips, retried rows, and the odd value just past a stale documented bound.
2. **The injector**, which plants 0 to 3 of eight labelled defects at a subtle, moderate or obvious severity.

| split | batches | column-batches | defective |
|---|---|---|---|
| train | 500 × 2 injection rounds | 16,000 | 5.7% |
| val | 200 | 3,200 | 5.6% |
| test (held-out) | 300 | 4,800 | 5.2% |

The test split can only be loaded with `purpose="final_evaluation"`, and every read is logged in [docs/heldout_access.jsonl](docs/heldout_access.jsonl). The ledger records:
- one model read per injector iteration;
- one after the MLP was re-tuned on validation;
- the reruns of the frozen pipeline (one-command check, notebook check);
- the contract and explanation evaluation.

No read fed back into a model setting.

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

\* The first iteration-2 MLP scored 0.784 on validation and 0.767 on test. It had hit its 80-epoch cap, so it was re-tuned on validation only, and the row shows the re-tuned model.

## Follow-ups after the 0.856 review

**Per-type PR-AUC: ranking or threshold?** For distribution shift (0.47 vs recall 0.45), unit change (0.67 vs 0.61) and null burst (0.69 vs 0.65), per-type PR-AUC tracks recall at the global threshold almost exactly. So the model cannot rank these defects; a threshold set too high is not what's hiding them. The per-type threshold ablation confirms it:
- thresholds set on validation, one per type, change HGB's recall by 0.000;
- forcing 80% recall on distribution shift adds 309 false alarms.

**MLP tuning (validation only).** With a 400-epoch cap and patience 30, the original network converged at epoch 157, and validation PR-AUC went from 0.784 to 0.819. Wider and deeper networks did no better. Held-out PR-AUC rose from 0.767 to 0.788, and the model still trails HGB. That gap is an inductive-bias finding, not undertraining.

**HistGradientBoosting over LightGBM.** HGB is already in scikit-learn, which leaves one fewer dependency to pin on Windows, and on tabular data of this size the two perform alike. The report's Methods section says the same.
