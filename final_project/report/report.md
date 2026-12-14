# DataPact: Catching Broken Columns Before They Reach Anyone, and Saying Why

**Authors:** Prachi Gupta, Yashaswini Dinesh, Keerthana Murlidharan
**Course:** CMPE 297, final project, December 2026
**Code, figures and artifacts:** the `final_project` folder of the course repository
**Demo video:** https://drive.google.com/file/d/1P8RHN3bKXZdlai_ECmJvhhROndKKc-hx/view?usp=sharing

Who did what is set out on the contributions slide of the presentation.

---

## Abstract

Data feeds break quietly. A column changes units, a join starts dropping values, a category list collapses, and nobody notices until a dashboard or a model goes wrong. DataPact is a data-quality system with a trained defect detector at its core and an LLM agent layer on top. For each column of an incoming batch it predicts whether the column is defective and how. It then drafts a data contract from the feed's PDF dictionary using retrieval, tests it, and explains each failure in plain language with a cited passage.

To score the system like a model, we built a defect injector that plants eight labelled defect types at three severities into batches of the UCI Adult census table. The first version was too easy (0.970 PR-AUC), so we rebuilt it until subtle defects overlapped with harmless noise. On a held-out split that is guarded in code, gradient boosting reaches 0.856 PR-AUC (95% interval 0.817-0.892), or 0.820 without one defect type that our injector makes trivially separable. A PyTorch MLP reaches 0.788, hand-written rules 0.678, and drift tests 0.342, against a random baseline of 0.052.

The headline hides three failure modes: subtle distribution shift (per-type PR-AUC 0.47), subtle unit change (0.67) and small null bursts (0.69). Per-type PR-AUC matches recall for each, so these are ranking failures rather than threshold failures. Per-type thresholds recover nothing. The drafted contract is noisy on its own (precision 0.33) but catches defects the model misses. Taking either signal lifts recall from 0.767 to 0.831, and requiring both raises precision to 0.982. On held-out labels the keyword judge of explanations reaches only kappa 0.38, so explanation quality is not claimed. A live free-tier LLM drafted a contract nearly as good as the offline one (recall 0.711 vs 0.739).

---

## 1. Introduction (10%)

Most of the data that machine-learning systems eat comes from somewhere else: another team's export, a vendor's API, a nightly join. When that upstream source changes, the downstream system usually keeps running. A unit conversion from dollars to cents still gives numbers, a broken join still gives rows (with blanks), and a renamed column is just "missing" to code that reads by name. The failure shows up much later as a strange metric or a slow decline in model accuracy, and by then the bad data has spread. Sculley et al. count these hidden data dependencies among the costliest kinds of technical debt in ML systems [4].

The common defences each fail in a predictable way:

- **Hand-written checks** ("age between 17 and 90") are precise when they fire, but someone has to think of them in advance. They go stale, and they miss whatever wasn't imagined. Production validation systems spend much of their design on keeping such checks cheap to maintain for exactly this reason [1][2].
- **Drift statistics** such as PSI or the KS test catch anything that moves [5], which is the problem. A batch that happens to come from one region or one week moves too, and an alarm that fires on healthy batches gets ignored.
- **A learned detector** can weigh many signals at once, but it is only as good as its labels, and it can't explain itself to the person who owns the data.

DataPact combines the three and treats the whole thing as a model to be evaluated, not as a set of rules to be trusted. Its core is a supervised classifier over column profiles. Around it, a four-step pipeline runs in a fixed order:

1. a Profiler that computes profiles and runs the classifier;
2. a Rule drafter that writes a data contract using retrieval over the feed's PDF data dictionary. This is the agent: an LLM that decides which rules to propose and submits them through a tool call;
3. a Tester that runs the contract;
4. an Explainer that turns each failure into a short explanation citing the dictionary passage it relied on.

The steps do not negotiate or hand work to each other at run time, so this is one agent inside a workflow, not a multi-agent system.

Because real labelled data-quality incidents are scarce, labels come from a defect injector, and the system is scored on detection against false alarms on a held-out split.

This report makes four contributions:

1. **A deliberately hard benchmark.** It has eight defect types, three severities, benign noise and skewed-but-clean batches. It was rebuilt once because the first version was too easy.
2. **A comparison of six detectors** on that benchmark, with batch-level confidence intervals.
3. **An analysis of where the best model fails and why.** The failures are ranking failures, not threshold failures, which tells us that more labels or better features would help and retuning the threshold would not.
4. **A measurement of what the agent layer adds** on top of the model: rule-level precision and recall of the drafted contract against known defects, a groundedness check on every citation, and a judge validated against hand labels.

---

## 2. Related Work (10%)

**Data validation in production.**

- Polyzotis, Zinkevich, Roy, Breck and Whang describe Google's data validation for machine learning [1]: schemas inferred from data, checked on every batch, and maintained by engineers. Their main lesson is that validation has to be cheap to maintain or it stops being used.
- Schelter et al. present Deequ [2], which expresses data-quality checks as declarative constraints over large datasets and suggests constraints automatically from profiles.
- Polyzotis et al.'s survey of data lifecycle challenges [3] frames validation as one stage of a longer pipeline.
- Sculley et al. [4] explain why it matters: data dependencies are a large and hard-to-see part of technical debt in ML systems.

DataPact follows this line in using profiles and explicit contracts, but it drafts the contract from the documentation, and it adds a learned detector for defects that no single rule describes.

**Detecting shift.**

- Rabanser, Günnemann and Lipton [5] study how to detect dataset shift with two-sample tests and find that simple univariate tests on the right representation are hard to beat.
- Gama et al. [6] and Lu et al. [7] survey concept drift, where the relationship between inputs and labels changes over time.

These works ask "has the distribution moved?". DataPact asks a narrower question, "is this column broken?", and the difference is exactly the hard negatives: a batch can move a lot without being wrong. That is why a KS/PSI baseline is included, and why it does poorly here.

**Imbalanced evaluation and anomaly baselines.**

- Davis and Goadrich [8] and Saito and Rehmsmeier [9] show that precision-recall curves are more informative than ROC when positives are rare. That is the reason PR-AUC is the headline metric in this project.
- Isolation Forest [10] is the standard unsupervised anomaly baseline.
- Gradient-boosted trees, in the histogram-based form popularised by LightGBM [11], are a strong default for tabular features.

**Retrieval and LLM-as-judge.**

- Retrieval-augmented generation [12] grounds a model's output in retrieved documents.
- RAGAS [13] proposes automatic checks of whether generated text is faithful to the retrieved passages, which is the idea behind DataPact's groundedness check.
- Zheng et al. [14] and Liu et al. [15] study language models as judges and report useful but imperfect agreement with humans, with biases such as favouring longer answers.
- Shankar et al. [16] argue that the judge itself has to be validated against human labels, and that the criteria often shift once people see real outputs. DataPact follows that advice: its judge is scored against hand labels before its verdicts are reported. Because we revised the judge after reading its mistakes on the first labelled set, we labelled a second set to measure it on, and both numbers are reported with their roles.

**Documentation.** The model card follows Mitchell et al. [17]. The MLOps artifacts (scoping, tracking, registry, validation gate, monitoring) follow Wilson's *Machine Learning Engineering in Action* [18].

---

## 3. Data (10%)

### 3.1 Source

The base table is UCI Adult [19]: 48,842 rows from the 1994 US Current Population Survey after joining the two published files. It has six numeric columns (age, fnlwgt, education-num, capital-gain, capital-loss, hours-per-week) and nine categorical ones, including the income label. We added a `row_id` key, because Adult has none and "duplicate explosion" needs a key to be visible on.

The table has some real quirks that make it a fair test:
- three columns have natural missing values (workclass 5.7%, occupation 5.8%, native-country 1.8%);
- capital-gain uses 99999 as a top code;
- hours-per-week is capped at 99.

The archive is committed with its SHA-256. The loader refuses a file that doesn't match, so everything after the first download runs offline against a pinned copy.

The **data dictionary** is a four-page PDF we generated from the facts in the original `adult.names` file [19]. All of its prose is our own. It contains an overview, a column table (type, unit, bounds, nullability), a description of each column, a table of allowed levels, and a section of quality expectations with stated tolerances, for example "up to half a percent of a batch is tolerated". UCI ships only a text file, and a real team's dictionary is more often a PDF with tables, which is what the retrieval layer has to handle.

### 3.2 Splits

Rows are first split into three disjoint pools (60/20/20, seed 7). Batches of 300 to 3,000 rows are then sampled inside each pool. Splitting rows before forming batches means a test batch can never contain a row that appeared in training. Splitting by batch keeps the unit of evaluation whole.

The reference profile that every feature is measured against is a 6,000-row sample of the training pool.

| split | batches | column-batches | defective |
|---|---|---|---|
| train | 500, each injected twice | 16,000 | 5.7% |
| validation | 200 | 3,200 | 5.6% |
| held-out test | 300 | 4,800 | 5.2% (249) |

**How the split is enforced.** The held-out split is protected in code, not by convention:
- `load_split("test")` in `datapact/dataset.py` raises `HeldOutAccessError` unless it is called with `purpose="final_evaluation"`;
- every read is appended to an access ledger (`docs/heldout_access.jsonl`) with time and caller;
- `tests/test_heldout_guard.py` checks that only four files make that call (model scoring, contract and explanation scoring, and the two live LLM evaluations), and that `train.py` reads the test split only after every threshold and model file has been saved.

**Why it is enforced this way.** Every choice in this project that looks at labels is made on validation: decision thresholds, MLP early stopping and its tuning round, the KS/PSI cutoffs, and the decision to stop iterating on the injector. The held-out number is only an estimate of performance on unseen batches if none of those choices could have seen it, and a rule that lives in a comment is easy to break by accident. Splitting rows before forming batches closes a second leak: batches drawn from one shared pool would overlap, and a test batch could then contain rows the model had already been trained on.

### 3.3 The defect injector

The injector is both the labelling mechanism and the **data augmentation strategy**. Real labelled data-quality incidents are too rare to train on, so every positive example is synthesised from clean rows, and the same clean rows are reused to make more of them:
- **Defect count per batch:** 0, 1, 2 or 3 defects with probabilities 0.40/0.35/0.18/0.07, at most one per column.
- **Severity mix:** subtle 50%, moderate 30%, obvious 20%. The mix leans toward subtle on purpose, because subtle defects are where the model has to learn something.
- **Training batches are injected twice** with different seeds (`AUGMENT_ROUNDS` in `datapact/dataset.py`). The same 500 clean batches therefore yield 16,000 column-batches with different defect placements, types and severities. Validation and test batches are injected once and never augmented, so every evaluated batch is seen exactly once.

The defects themselves:

| defect | subtle | obvious |
|---|---|---|
| type drift | 0.5-2.5% of values written as plain strings | 60-100%, with decimals, padding or thousands separators |
| null burst | +1.2-3.5 points of nulls | +30-70 points |
| unit change | x1.1-1.25 on 10-30% of rows | x100 or x1000 on every row |
| range violation | 0.2-0.8% of rows just past a bound | 10-30% far outside |
| cardinality collapse | 1-3 rare levels merged into the top level | one level left |
| distribution shift | tilted resampling, about 0.2 sd | about 1.3 sd |
| duplicate explosion | 0.8-2.5% of rows duplicated | 40-80% |
| schema edit | two similar numeric columns swap values | a numeric and a categorical column swap |

A moderate schema edit is a rename. A swap labels both columns. Duplicates are labelled on the key.

Two things keep the task from being a lookup:
- **Benign noise** goes on clean batches and keeps them labelled clean: a few legacy string values, casing slips, small null blips, retried rows, and once in a while a value just past a documented bound.
- **Half of all batches are skewed** by oversampling one category two to six times.

These are the hard negatives. Without them, "any type mismatch" or "any null in a non-nullable column" would be a perfect detector, which no real feed allows.

**Iteration.** The first injector gave HGB a held-out PR-AUC of 0.970. Per-type recall showed five defect types caught 97-100% of the time even at subtle severity, because their subtle forms never overlapped with anything a clean batch did. Iteration 2 shifted the severity mix toward subtle, shrank the subtle sizes, and widened the benign noise until the two overlapped. We made the decision to stop on validation (HGB 0.906 to 0.848). All three splits were regenerated with new seeds, so the iteration-1 test batches were retired, not reused.

---

## 4. Methods (30%)

### 4.1 Features

Each column-batch becomes 34 numbers, most of them relative to the reference:

- **Missing values and cardinality:** null rate and its change, distinct ratio and its log-change.
- **Type mix:** type-mismatch share and numeric parse failures.
- **Numeric summary:** mean, minimum, maximum and the 1st and 99th percentiles expressed as z-scores against the reference, the log-ratio of standard deviations, and the share of values outside the documented bounds and outside the reference's 0.5-99.5% range.
- **String lengths:** mean, change in mean, change in spread.
- **Entropy** and its change.
- **Distribution distances:** the two-sample KS statistic, PSI and Jensen-Shannon divergence against the reference distribution.
- **Categorical columns:** the share of common reference levels missing, the share of unseen values, the cardinality ratio, and the change in mode share.
- **Schema:** whether the column name is known and in its usual position.
- **Batch-level signals:** whether the column is the key, whether it is numeric, the log of the batch size, and the share of duplicate rows.

A column whose name is unknown, such as a rename, is profiled against the reference column in the same position.

### 4.2 Detectors

Three learned model families, each with a binary head (defective or clean) and a type head (which of the eight defects):

- **HistGradientBoosting (HGB).** 300 trees, learning rate 0.06, 31 leaves, L2 1.0, `class_weight="balanced"`, raw features. We chose scikit-learn's HistGradientBoosting over LightGBM because it is already in scikit-learn, which leaves one fewer dependency to pin on Windows, and on tabular data of this size the two behave alike [11]. The two heads are separate models.
- **PyTorch MLP.** One network with a shared trunk (34 → 128 → 64, each layer Linear, LayerNorm, ReLU, dropout 0.2) and two linear heads. It is trained with AdamW (learning rate 1e-3, weight decay 1e-4, batch 512), with early stopping on validation PR-AUC (patience 30, cap 400 epochs). Training loss, validation loss and validation PR-AUC are logged to TensorBoard every epoch.
- **Logistic regression.** C = 1, `class_weight="balanced"`, as the linear floor.

Three non-learned baselines, which are the "alternatives explored":

- **Fixed threshold rules.** Hand-set once and never tuned: a 5-point null jump, 1% type mismatch, any out-of-bound value, KS 0.2, PSI 0.25, 30% of common levels missing, 2% unseen values, 2% duplicate rows on the key, an unknown column name. The score is how far the most-violated rule is past its threshold.
- **Statistical tests only.** KS and PSI, with the two cutoffs grid-searched for F1 on validation. Univariate two-sample tests like these are hard to beat for detecting shift [5], so they are the fair version of the drift-only approach.
- **IsolationForest** [10]. 300 trees, fitted on training features without labels.

### 4.3 Why these choices

**Loss and class imbalance.** About 1 in 18 column-batches is defective. An unweighted loss would reward a model for saying "clean" every time.
- HGB and logistic regression use balanced class weights.
- The MLP's binary head uses `BCEWithLogitsLoss` with `pos_weight` equal to negatives over positives, so in the gradient a missed defect costs about 17 times a false alarm.
- The MLP's type head uses cross-entropy with inverse-square-root class weights; full inverse weights let the rarest types swamp the clean class.
- The total loss is the binary loss plus 0.5 times the type loss, since the binary decision is what gets reported.

We chose weighting over resampling because resampling copies whole column-batches and made early stopping noisier.

**Activation.** ReLU. The inputs are quantile-normalised and the network is two layers deep, so vanishing gradients and dead units are not real risks, and the simplest well-behaved choice is enough.

**Normalisation.** The features are heavy-tailed; PSI runs from 0.001 to above 10.
- For the MLP, logistic regression and IsolationForest, inputs go through median imputation and a QuantileTransformer to a normal shape, inside a scikit-learn `Pipeline` fitted on training rows only. A standard scaler would let a few extreme rows set the scale.
- Inside the MLP we used LayerNorm rather than BatchNorm. A mini-batch of 512 contains only about 30 positives, and batch statistics on that are unstable.
- HGB gets raw features, since trees are invariant to monotone rescaling.

**Augmentation.** The injector is the augmentation (section 3.3). Each training batch is injected twice with different seeds, so the same clean rows produce new defect placements, types and severities. The benign noise and the skewed clean batches are augmentation too: they show the model what not to flag.

**Splits.** Rows are split before batches so no row crosses splits, and batches are never cut (section 3.2). Thresholds, early stopping and the KS/PSI cutoffs use validation only. The held-out split is read through the guard after everything is saved.

**Thresholds.** Every learned model's decision threshold maximises F1 on validation. HGB's is 0.842.

### 4.4 The agent layer

Four steps run as a fixed workflow. Each one's output is a plain record that becomes the next one's input, and every run is traced with timings and the LLM that served each step.

1. **Profiler.** Computes the 34 features for every column and runs both HGB heads.
2. **Rule drafter.** Retrieves passages from the dictionary and drafts a typed contract.
   - Rules come from a closed set of nine kinds: column present at its position, value type, maximum null share, bounds, allowed levels, coverage of common levels, PSI limit, median ratio (for unit changes), and key uniqueness.
   - Each rule cites the chunk ids it relies on.
   - The **offline drafter** parses every bound, level and tolerance out of the retrieved text: "up to half a percent" becomes 0.005, and "Maximum = 90" in a table row becomes the upper bound. It never reads the code's own schema, and a test checks that what it parses from the PDF matches the schema exactly, so the retrieval is load-bearing.
   - The **LLM drafter** sends the retrieved passages and reference statistics to the model and requires an answer through a `submit_contract` tool call. A validator rejects unknown rule kinds, missing bounds, shares outside [0, 1] and unknown columns, and strips citation ids that don't exist. A column with no valid rule falls back to the offline rules, marked as such.
3. **Tester.** Runs every rule against the batch. A rename is attributed to the unexpected column found at the missing column's position.
4. **Explainer.** Writes two to four plain sentences for each failed rule: what failed, the measured value, the likely cause, and a word-for-word quote with its page. It also explains columns the model flagged but no rule caught, labelled as a statistical warning rather than a rule breach.

**Retrieval over the dictionary.** pdfplumber parses the PDF into 56 chunks: paragraphs of prose, plus one chunk per table row with its header names attached, so that "Maximum = 90" stays tied to "age". Retrieval is TF-IDF with cosine similarity and a boost for chunks that name the column. The input is a single document of text and tables with no images, and we don't describe the system as multimodal.

**The three techniques, by name.**
- **RAG (retrieval-augmented generation [12]).** The drafter and the explainer never work from the model's memory of what a census table should look like. They are given the dictionary chunks retrieved for each column, every rule and explanation must cite the chunk ids it used, and the citations are checked against the PDF.
- **Auto evaluation (LLM-as-judge [14][15]).** Explanations are scored automatically against a written five-part rubric, by an LLM judge when a key works and by a keyword encoding of the same rubric otherwise. Following Shankar et al. [16], neither judge's verdicts count until the judge has been scored against hand labels (section 4.5).
- **Frontier model (the live run).** The live path calls a large hosted model through OpenRouter. On the scored run the client chose `nvidia/nemotron-3-ultra-550b-a55b:free`, a 550B-parameter model, which ranked first of the 14 free tool-calling models listed that day by the parameter count in its id (section 5.4.1). That is the strongest model the project could reach without paying, not a claim about the strongest model available anywhere.

**LLM access.** The client asks OpenRouter's live model list for free models that support tool calling, and ranks them by the parameter count in the model id, which is a rough proxy for strength. It checks the key first. A refused key drops to a deterministic offline stand-in, and the reason is written into every output that records the LLM.

**The offline stand-in is a fair proxy for contract drafting.** Most of this report's agent-layer numbers come from the stand-in, which builds its contract by parsing the dictionary text instead of asking a model. That is defensible only if the stand-in drafts contracts about as well as a real model, and the live run (section 5.4.1) checked this directly.
- **The live model's contract matches the stand-in's.** A contract drafted by a free 550B model scored precision 0.323 and recall 0.711 on the 4,800 held-out column-batches, against the stand-in's 0.331 and 0.739, with 371 false alarms against 372.
- **So the offline contract numbers can stand in for live ones.** We treat the stand-in's contract numbers as representative of the live path, not as a best case built by hand.
- **The sample caveat is the number of drafts.** Each contract is drafted once from the dictionary and then tested on every held-out batch, so the scoring covers the full split. What is small is the number of live drafts behind the comparison, because the free tier allows 50 requests a day. Seven live drafts have now been scored in all: the first good one and the six from the renaming test in section 5.4.1.
  - **Six were written entirely by the 550B model.** They scored precision 0.321-0.331 and recall 0.703-0.739, against the stand-in's 0.331 and 0.739.
  - **The seventh is the exception.** Half its columns fell through to a 30B fallback model, and it scored recall 0.570. So the proxy claim holds for the model the client selects, not for whatever a free tier happens to serve on a bad day.
- **It does not cover explanations.** The live explanation sample was capped at 20 held-out batches by the same quota, and the live and stand-in explanations differ in ways section 5.4.1 sets out, so the stand-in is not claimed as a proxy for explanation quality.

### 4.5 Evaluation design

- **Layer 1: the model.** PR-AUC is the headline (section 4.6 argues why). ROC-AUC is reported beside it, along with precision, recall and F1 at the validation threshold, calibration, per-type and per-severity results, and 95% intervals from resampling whole test batches.
- **Layer 2: the contract.** Every rule runs on every held-out batch. A column-batch counts as flagged when any rule attributed to it fails, and the flags are scored against the injected labels. The contract contains nothing fitted to any split, so scoring it on held-out batches is a fair final test.
- **Layer 3: the explanations.** Every citation is checked to exist word for word on its cited page of the parsed PDF, a strict form of the faithfulness checks RAGAS proposes for retrieval-augmented output [13]. A judge then applies a five-part written rubric: right finding, right number, plausible cause, supported by the dictionary, plain language. The judge is the LLM when a working key is available, and otherwise a deterministic encoding of the same rubric, labelled as such. Either way it is scored against explanations we labelled by hand, as Shankar et al. recommend [16], in two sets with different jobs:
  - **Development set (27 items):** 13 unedited explainer outputs and 14 written by hand, most with one deliberate flaw, some of them subtle (an invented fact, a direction error, an overclaim). We corrected the judge after reading its mistakes here, so its score on this set is not a fair measure.
  - **Held-out set (28 items):** 13 explainer outputs from validation batches the first set did not use, and 15 written by hand with flaws the first set does not contain (a near-miss column name, a share off by ten times, a stitched quote, a run-on sentence, a claim that contradicts the dictionary). We labelled it and recorded its hash before the judge saw it, and did not change the judge afterwards. This is the judge's reported accuracy.
- **Testing the grounding check itself.** On real explanations the grounding check can only pass, because the offline explainer copies its quotes from the PDF. So we built 34 citations meant to fool it: five each of fabricated sentences, real quotes from an irrelevant section, real quotes with one number changed, real quotes cut off part-way through a number, and paraphrases presented as quotes, plus nine genuine quotes as controls.

Layers 2 and 3 are the AgentOps half of the evaluation, and the agent's own failure handling (the validator, the fallback, tracing and the empty-parameters failure of section 5.4.1) is collected in docs/mlops/AGENTOPS.md.

### 4.6 Inputs, outputs and key metrics

**Inputs.**
- **At run time** the system takes one batch of rows with the Adult columns plus the `row_id` key. Batches are 300 to 3,000 rows in the evaluation, and any size in the app. It also takes the feed's PDF data dictionary.
- **The detector's input** is one column-batch at a time: the 34-number profile of section 4.1, measured against the fixed 6,000-row reference sample. The detector never sees raw rows, which is why one model serves every column.
- **The drafter's input** is the dictionary chunks retrieved for each column and the reference statistics for that column. It never sees the batch being tested, so a contract cannot be fitted to the data it judges.

**Outputs.**
- **Per column-batch, from the detector:**
  - a defect score in [0, 1], used as a ranking rather than a probability (section 5.1, calibration);
  - a flag at the validation-chosen threshold (0.842 for HGB);
  - the type head's most likely defect, one of eight types or "clean".
- **Per batch, from the agent layer:**
  - a typed contract in JSON, each rule citing its chunk ids;
  - pass or fail for every rule, attributed to a column;
  - two to four sentences of explanation for each failure, with a quote and its page;
  - a trace of every step's timing and the LLM that served it.

**Key metrics, and why each was chosen.**

| metric | what it answers | why this one |
|---|---|---|
| PR-AUC (average precision), held-out | How well does the score rank broken column-batches above clean ones? | It does not depend on a threshold, and it stays honest when positives are rare (argued below). |
| Precision, recall and F1 at the validation threshold, plus false alarms as a count | What would the on-call person actually see? | A count of false alarms is easier to judge than a rate: 6 is a quiet week and 232 is an ignored alert. |
| PR-AUC and recall per defect type and per severity | Where does the model fail? | A pooled number averages easy types with hard ones; section 5.2 shows it hides three failure modes. |
| 95% intervals from resampling whole batches | Is a gap between two approaches real? | The 16 columns of one batch share rows and are not independent, so the batch is the unit to resample. |
| Brier score and reliability curve | Can a score be read as a probability? | Class weighting distorts probabilities, so this decides how the app shows scores. |
| Macro-F1 of the type head on defective columns | Once a column is flagged, is the named type right? | Macro averaging stops the common types from hiding the rare ones. |
| Contract precision and recall | Do the drafted rules catch injected defects without flooding? | The same scoring as the model, so the two can be combined and compared (section 5.4). |
| Citation existence rate; judge accuracy and Cohen's kappa against hand labels | Are the quotes real, and can the automatic judge be believed? | Kappa corrects for chance agreement; with 17 passes and 11 fails in the held-out labels, a judge that always says "pass" would still score 0.61 accuracy. |

**Why PR-AUC and not ROC-AUC, for this class balance.** The held-out split has 249 defective column-batches and 4,551 clean ones, a positive rate of 0.052. Plain accuracy is ruled out at once, because a detector that always says "clean" scores 0.948. The case against ROC is less obvious, so here it is in numbers:
1. **ROC's x-axis divides by the clean class.** The false-positive rate is false alarms over 4,551. HGB's 6 false alarms are an FPR of 0.13%. A model with an FPR of 1%, which still looks excellent on a ROC plot, would raise 45 false alarms. At HGB's recall of 0.767 (191 defects caught), that drops precision from 0.970 to 0.81. On the ROC plot, the two points sit about a hundredth of the axis apart.
2. **Precision divides by what was flagged,** so it counts every false alarm against the defects found. That is the cost a data owner pays, and it grows with the size of the clean class, which ROC is built to ignore.
3. **The floors differ.** A random scorer gets 0.5 ROC-AUC but only 0.052 PR-AUC. On ROC the rules (0.911) and HGB (0.961) look 0.05 apart. On PR they are 0.678 and 0.856, and that gap matches what happens at their operating points: 232 false alarms against 6.

Davis and Goadrich show that one curve dominates another in ROC space exactly when it dominates in PR space, so the two never disagree about a clear winner. The PR view is the one that shows how large the differences are when positives are rare [8]. Saito and Rehmsmeier reach the same conclusion on imbalanced data in general [9]. ROC-AUC is still reported, in table 5.1 and figure 03, so the gap between the two views can be seen.

---

## 5. Experiments and Results (30%)

All numbers are on the held-out split unless stated otherwise. The positive rate there is 0.052, which is also the PR-AUC of a random scorer.

### 5.1 Six approaches

| approach | PR-AUC (95% CI) | PR-AUC without duplicate explosion (95% CI) | ROC-AUC | precision | recall | F1 |
|---|---|---|---|---|---|---|
| HistGradientBoosting | **0.856** (0.817-0.892) | **0.820** (0.772-0.864) | 0.961 | 0.970 | 0.767 | 0.857 |
| PyTorch MLP (re-tuned) | 0.788 (0.744-0.830) | 0.747 (0.694-0.799) | 0.945 | 0.958 | 0.639 | 0.766 |
| Fixed threshold rules | 0.678 (0.627-0.730) | 0.660 (0.602-0.719) | 0.911 | 0.410 | 0.647 | 0.502 |
| Logistic regression | 0.572 (0.514-0.631) | 0.540 (0.478-0.608) | 0.878 | 0.557 | 0.530 | 0.543 |
| IsolationForest | 0.368 (0.308-0.434) | 0.360 (0.299-0.436) | 0.800 | 0.570 | 0.229 | 0.327 |
| KS + PSI, tuned cutoff | 0.342 (0.282-0.407) | 0.396 (0.335-0.469) | 0.651 | 0.728 | 0.237 | 0.358 |
| random scorer | 0.052 | 0.044 | 0.5 | | | |

Figures 01-03 show the comparison and the PR and ROC curves.

![Figure 01](../results/figures/01_model_comparison.png)
*Figure 01. Held-out PR-AUC for every approach, with 95% intervals from resampling whole test batches. Look at the gap between the learned models and the hand-written rules: HGB reaches 0.856 (0.817-0.892) against 0.678 for the rules, and the intervals do not overlap.*

![Figure 02](../results/figures/02_pr_curves.png)
*Figure 02. Precision-recall curves on the held-out split, PR-AUC in the legend. Read the right-hand end: every curve falls off a cliff somewhere between 0.6 and 0.8 recall.*

![Figure 03](../results/figures/03_roc_curves.png)
*Figure 03. ROC curves for the same scores. They all look strong (HGB 0.961, even the rules 0.911), which is why ROC is the wrong headline here.*

**The second PR-AUC column** drops the 39 duplicate-explosion cases and keeps every clean column-batch. Our injector stops harmless retries at 0.6% of rows and starts real duplication at 0.8%, so that type scores a perfect 1.00 for a reason that has nothing to do with the model (section 5.2), and the lower figure is the fairer headline. HGB loses 0.036, much more than the 0.008 fall in the random baseline. KS + PSI goes up, because duplicates were invisible to it and now no longer count against it. The ranking of the six approaches does not change.

**The model over the rules.** HGB beats the hand-written rules by 0.18 PR-AUC, and the intervals don't overlap. At its operating point it raises 6 false alarms on 4,551 clean held-out column-batches, against 232 for the rules, while catching more defects (recall 0.767 vs 0.647).

![Figure 05](../results/figures/05_confusion_matrix.png)
*Figure 05. Left: the binary decision on 4,800 held-out column-batches. Only 6 false alarms, but 58 missed defects; the validation-chosen threshold favours precision.*

![Figure 04](../results/figures/04_threshold_sweep.png)
*Figure 04. Precision and recall of HGB on the held-out split as the threshold moves. They pull in opposite directions, as they should.*

**Why PR, not ROC.** Every approach looks respectable on ROC: even the rules score 0.911. With 4,551 clean column-batches, a 1% false-positive rate is already 45 false alarms, about as many as a fifth of all real defects. ROC divides by the huge clean class and hides that cost; precision does not [8][9]. Section 4.6 works through the numbers.

**Drift tests alone fail.** KS and PSI with the best validation cutoffs reach 0.342. Tests like these are good at noticing that a distribution moved [5], but here they answer the wrong question. They cannot tell a skewed healthy batch from a broken one (figure 14), and they don't see nulls, duplicates or renames at all.

![Figure 14](../results/figures/14_psi_heatmap.png)
*Figure 14. PSI for every column of the first 40 validation batches. Dark cells are columns that moved away from the reference; red rings are where a defect was actually planted.*

![Figure 13](../results/figures/13_drift_reference_vs_current.png)
*Figure 13. Every column of one example batch drawn against the reference sample (grey). Four defects were planted at moderate severity; their titles are red.*

**Calibration.** The models over-state risk in the middle of the range (figure 08), the cost of class weighting. The Brier scores are HGB 0.016, MLP 0.055 and LR 0.111. The app therefore shows scores as rankings, not probabilities.

![Figure 08](../results/figures/08_calibration.png)
*Figure 08. Left: reliability curves. All three learned models sit below the diagonal in the middle range, meaning they over-state the risk: a 0.5 from HGB is right far less than half the time.*

**Which features matter.** Permutation importance (on validation, scored by PR-AUC, figure 09) puts the change in null rate first, then the change in distinct ratio, PSI and type mismatch.

![Figure 09](../results/figures/09_permutation_importance.png)
*Figure 09. How much validation PR-AUC drops when one feature is shuffled. The top three are d_null, d_distinct_log, psi.*

### 5.2 Where the 0.856 comes from: easy types and three failure modes

Recall by severity is 0.57 for subtle defects, 0.92 for moderate and 0.98 for obvious, so the misses are almost all subtle. By type, the picture splits in two (figure 06):

| defect type | PR-AUC vs clean | recall at threshold | held-out cases |
|---|---|---|---|
| duplicate explosion | 1.000 | 1.00 | 39 |
| schema edit | 0.988 | 0.97 | 32 |
| range violation | 0.947 | 0.95 | 19 |
| cardinality collapse | 0.783 | 0.78 | 27 |
| type drift | 0.759 | 0.74 | 38 |
| **null burst** | **0.692** | **0.65** | 34 |
| **unit change** | **0.671** | **0.61** | 31 |
| **distribution shift** | **0.473** | **0.45** | 29 |

![Figure 06](../results/figures/06_per_type.png)
*Figure 06. Left: recall per defect type at the single global threshold, split by severity. Moderate and obvious defects are almost all caught; the misses are subtle.*

The top of the table needs a warning. Duplicate explosion's 1.00 is an artefact of our injector: harmless retries stop at 0.6% of rows and real duplication starts at 0.8%, so the key's distinct ratio separates them perfectly. Schema edits are near-perfect for a more legitimate reason. A renamed column cannot match the reference, and the swapped pairs have very different ranges. Neither number should be read as a model achievement.

The three failure modes at the bottom are what the rest of this section is about.

**Failure mode 1: subtle distribution shift (PR-AUC 0.47).**
- A subtle shift tilts a column's mix by about 0.2 standard deviations while every value stays legal. Recall is 0.17 on subtle cases, 0.57 on moderate and 1.00 on obvious.
- A naturally skewed clean batch, one where a single category is oversampled, moves the same statistics. Figure 11 shows subtle-shift scores spread across the whole range, many in the same bins as clean batches.
- The type head calls 16 of the 29 shifts "clean" outright (figure 05).
- This is the one type where batch size helps. Subtle-shift recall rises from 0.12 in batches under 1,000 rows to 0.22 and then 0.27 in larger ones (figure 12), which fits a sampling-noise explanation: a small tilt is easier to see in 2,500 rows than in 400.

![Figure 11](../results/figures/11_failure_mode_scores.png)
*Figure 11. Score distributions for the three weak types, by severity, against the clean distribution (grey). Moderate and obvious cases pile up at the right edge.*

![Figure 12](../results/figures/12_subtle_by_batch_size.png)
*Figure 12. Recall of subtle defects for the three weak types, split by batch size, with validation and test pooled because each cell is small (counts above the bars). Distribution shift rises (0.12 / 0.22 / 0.27); unit change falls (0.40 / 0.31 / 0.25); null burst has no clear trend (0.30 / 0.12 / 0.38).*

**Failure mode 2: subtle unit change (PR-AUC 0.67).**
- A subtle unit change multiplies 10-30% of a column's rows by 1.1-1.25, which moves the mean by a few percent, inside normal batch-to-batch variation.
- Recall is 0.40 on subtle cases and 1.00 on moderate and obvious.
- Batch size does not help here. Subtle recall goes 0.40, 0.31, 0.25 across the size bins, but each cell holds about ten cases, and we don't read a trend into it.

**Failure mode 3: small null bursts (PR-AUC 0.69).**
- A subtle burst adds 1.2-3.5 points of nulls, and the benign noise adds blips of up to 2.5 points, so the two overlap by design. Recall is 0.25 on subtle cases.

**Ranking or threshold?** A type whose scores cluster below a single global threshold could look undetectable even if the model ranks it well. Per-type PR-AUC separates the two cases. For all three types it matches recall at the global threshold almost exactly (0.47 vs 0.45, 0.67 vs 0.61, 0.69 vs 0.65), on test and on validation (0.45, 0.50, 0.73). The model is not ranking these defects well and then cutting them off; it cannot separate them from clean batches.

**Ablation: global vs per-type thresholds.** We tested this directly (figures 07 and 15). Per-type thresholds were set on validation by routing each column through the type head's most likely defect, then applied once on test.

| setting | recall | false alarms | F1 |
|---|---|---|---|
| HGB, one global threshold | 0.767 | 6 | 0.857 |
| HGB, per-type thresholds | 0.767 | 7 | 0.855 |
| MLP, one global threshold | 0.639 | 7 | 0.766 |
| MLP, per-type thresholds | 0.679 | 59 | 0.709 |

For HGB, per-type thresholds change nothing. For the MLP they buy 4 points of recall for 52 extra false alarms and a lower F1.

![Figure 15](../results/figures/15_threshold_ablation.png)
*Figure 15. Per-type thresholds, routed by the type head and tuned on validation, against the single global threshold. For HGB they change nothing: recall 0.767 to 0.767, false alarms 6 to 7.*

The cost curve makes the same point from the other side. We took the threshold that gave 80% recall of each type on validation and applied it on test:
- for distribution shift it adds 309 false alarms, and precision falls from 0.97 to 0.40;
- for null burst it adds 724;
- for unit change it adds 861.

None of the three is threshold-starved. Improving them needs better features or more data, not a different cutoff.

![Figure 07](../results/figures/07_threshold_cost.png)
*Figure 07. Each curve lowers the HGB threshold and tracks recall for one hard defect type against false alarms on clean data. If these types were only threshold-starved, the curves would shoot up just right of the dashed line.*

### 5.3 Is the MLP undertrained, or smaller in capacity?

The first MLP reached its best validation PR-AUC at epoch 71 of an 80-epoch cap, which suggested it had simply stopped too early. We gave it one tuning round on validation only: a 400-epoch cap, early stopping on validation PR-AUC with patience 30, and five configurations.

| configuration | validation PR-AUC | best epoch |
|---|---|---|
| original (80-epoch cap) | 0.784 | 71 (cap) |
| same network, allowed to converge | **0.819** | 157 |
| wider (256 → 128) | 0.813 | 185 |
| slower learning rate (3e-4) | 0.792 | 219 |
| deeper (256 → 128 → 64) | 0.792 | 45 |

The first network was undertrained. Allowed to converge, it gained 0.035 on validation and 0.021 on held-out (0.767 to 0.788). More width or depth did not help.

After converging, it still trails HGB by 0.068 PR-AUC on held-out. Validation loss starts rising around epoch 40 while PR-AUC keeps improving (figure 10), so the network is not short of capacity to fit the data. It is short of the right inductive bias. Tree splits on a few threshold-like features (null change above some value, any out-of-bound value) match this task better than smooth functions of quantile-normalised inputs.

![Figure 10](../results/figures/10_mlp_learning_curves.png)
*Figure 10. Left: training and validation loss for the chosen MLP. Validation loss bottoms out around epoch 32 and then drifts up while training loss keeps falling.*

TensorBoard holds the same learning curves (run `mlp`). It also holds an evaluation view for all six approaches, written by `python -m datapact.mlops.tensorboard_eval` from the scores training already saved: PR curves on validation and on the held-out split, the held-out metrics as scalars, and HGB's PR-AUC per defect type.

![TensorBoard evaluation view](../docs/mlops/tensorboard_eval_pr_curves.png)
*TensorBoard, PR Curves tab: held-out PR curves for the six approaches, the same curves as figure 02.*

The type heads are a different story. Macro-F1 on defective columns is HGB 0.833, MLP 0.840 and logistic regression 0.897. Once a column is known to be broken, telling the type is easy even for a linear model. The hard part is noticing.

### 5.4 What the agent layer adds

The drafted contract has 90 rules, all derived from the dictionary text, and all 10 tolerances were found in the text. Scored on the held-out column-batches:

| detector | precision | recall | false alarms |
|---|---|---|---|
| model alone (HGB) | 0.970 | 0.767 | 6 |
| contract alone | 0.331 | 0.739 | 372 |
| fixed-rules baseline | 0.410 | 0.647 | 232 |
| model **or** contract | 0.356 | **0.831** | 375 |
| model **and** contract | **0.982** | 0.675 | 3 |

**The contract alone is a noisy detector.** Two rule kinds account for most of its 372 false alarms:
- the null rule fires 196 times with precision 0.17, raising a false alarm on 163 clean column-batches;
- the type rule fires 185 times with precision 0.17, raising a false alarm on 153.

Both apply the dictionary's tolerances literally (2% nulls, 1% text values), and the benign noise crosses those lines. The structural rules are precise:
- presence, level coverage and median ratio: precision 1.00;
- bounds: 0.97;
- allowed levels: 0.83;
- key uniqueness: 0.80.

**But it catches different things.** The contract catches 16 defects the model misses, mostly small null bursts (6) and subtle type drift (5). The model catches 23 the contract misses, mostly unit changes (9) and distribution shifts (6). On the three failure modes:
- for null burst, the contract (0.82 recall) beats the model (0.65);
- the union lifts distribution shift from 0.45 to 0.55 and unit change from 0.61 to 0.65;
- subtle-defect recall rises from 0.57 to 0.70.

So the answer to "what does the agentic layer add over the model alone" has two parts:
1. **As a detector, used either way.** Requiring both signals cuts false alarms from 6 to 3 at precision 0.982. Accepting either signal lifts recall by 6.4 points, at a large false-alarm cost unless the noisy null and type rules are loosened. A deployment would page on the model and on the high-precision rule kinds, and log the rest.
2. **What the model cannot give.** For every failure, the contract and explainer produce a sentence a data owner can act on, with a measured number and a cited passage. In a 60-batch held-out sample the explainer wrote 135 explanations, and 100% of their citations were found word for word on the cited page.

The second number is guaranteed by construction for the offline explainer, which copies its quotes from the chunks. It shows the plumbing works, not the quality of the writing. The adversarial test below is what shows whether the check can fail.

**The explanation judge is not trustworthy as built.** The offline judge encodes the rubric as keyword checks: whether the column name appears, whether a number in the text matches the observed value, whether a cause word is present, and whether the quote exists. On 28 held-out labels it reaches **Cohen's kappa 0.381** (accuracy 0.714). It passed 5 of 11 explanations that are wrong in meaning:
- two reverse the direction of the finding: one says common categories were added when they went missing, and one blames "numbers saved as text" for a text column that now holds numbers;
- one calls the legal top code 99999 corrupt;
- one "proves" a recode from a 1.1% breach;
- one gives no cause at all, but contains the word "list", which the cause check accepts.

It also failed 3 of 17 correct explanations for surface reasons: "half" instead of 50%, "Male and Female" instead of the column name, and a renamed column, `marital_status`, read as jargon.

This undercuts one of the project's own claims. Section 4.5 sets out a three-layer auto-evaluation, and the third layer was supposed to score explanation quality. As built, that layer does not stand up. The 100% judge pass rate on the offline explanations comes from a judge that misses almost half of bad explanations, so we do not quote it as evidence of quality. What the auto-evaluation can support are its component checks: the citation existence check (tested against adversarial quotes below) and the number check. "Is this explanation right?" stays a question for a person or for a better-validated judge [16].

The failure is a familiar one. An evaluator that matches surface features passes text that has the right words and the wrong meaning. Prachi Gupta's short story on agentic security made a similar point about defenses that read only the surface of an input, such as a regex table that rates shell commands by their text and misses aliases and quoting tricks. The analogy stops there: nothing in DataPact is adversarial, and the bad explanations here are honest mistakes, not attacks built to slip past the judge.

How the 0.381 was measured, and why the earlier numbers are not used:

| set | role | n | accuracy | kappa |
|---|---|---|---|---|
| development, judge v1 | the judge was corrected using this set | 27 | 0.963 | 0.924 |
| development, current judge | same set, after the corrections | 27 | 1.000 | 1.000 |
| **held-out, current judge** | **reported** | **28** | **0.714** | **0.381** |
| held-out, LLM judge (live run, section 5.4.1) | scored once, untuned | 28 | 0.857 | 0.691 |

- **Why the first set can't be used.** We corrected the judge after reading its mistakes on the first set, so its 1.000 there shows only that the fixes work on the examples that prompted them.
- **How the second set was kept clean.** It was labelled and its hash recorded before the judge saw it, and the judge has not changed since. These numbers are frozen in results/judge_validation_locked.json.
- **What the LLM judge row adds.** It comes from the live run below: the same rubric given to an LLM, in the LLM-as-judge style of [14] and [15].
  - **It was scored once on the held-out set, untuned.** Its prompt was written before the run and not changed afterwards.
  - **The labels it was scored against were frozen and hashed beforehand,** the same 28 labels, with the same sha256, that the keyword judge was scored on.
  - **The held-out set is now spent for both judges.** Any later change to either judge needs a fresh labelled set before its accuracy can be reported again.
  - It caught all five semantic errors the keyword judge missed.
  - It let through three that the keyword judge caught: a "roughly doubled" for a 7.7-fold change, a quote stitched together from two sentences, and an 80-word run-on.
  - It also failed one correct explanation.
  - Kappa 0.69 is better, but still not a judge whose pass rate we would report as quality.

**A fix that postdates the evaluation.** While labelling the held-out set we found the reversed cause sentence above in one of the 13 real explainer outputs. We have since fixed the template, so a text column that receives numbers now gets a cause that fits. The fix came after the judge was scored. Every judge number in this section describes the explainer before the fix, and none was re-run on the fixed outputs, because the held-out set is spent for this judge.

**Testing the grounding check.** On the 34 adversarial citations:

| category | grounding check v1 | grounding check, current | judge's "supported" criterion |
|---|---|---|---|
| fabricated sentence | 5/5 | 5/5 | 5/5 |
| real quote, number changed | 5/5 | 5/5 | 5/5 |
| paraphrase shown as a quote | 5/5 | 5/5 | 5/5 |
| real quote, irrelevant section | **0/5** | **0/5** | 5/5 |
| real quote cut off inside a number | **0/5** | 5/5 | 5/5 |
| genuine quote accepted | 7/9 | 9/9 | 7/9 |

- **Altered numbers are caught.** The check catches every changed digit, number word and fraction word, because any edit breaks the exact match.
- **Truncation was a real hole.** "the largest value in the source is 435" passed v1, because it is a substring of "...is 4356". The current check requires a quote to start and end on a token boundary.
  - The same revision stopped rejecting genuine quotes that differ only by a curly apostrophe or a lower-cased first letter.
  - Both changes were made after seeing this set, so the current column is a development number, not an independent one.
- **Irrelevant quotes are out of reach by design.** An existence check cannot see relevance at all, and here it misses all five irrelevant quotes. The judge's relevance test catches them, but that test is also keyword-based: it wrongly rejects two genuine, relevant quotes ("the source caps it at 99." for an hours-per-week range failure, and the casing sentence for a level failure).

The grounding check proves a quote exists. It does not prove the quote supports the claim.

#### 5.4.1 The live LLM run

On 5 December 2026, with a fresh key, we ran the agent layer once against OpenRouter's free tier (`python -m datapact.live_eval`, results in results/live_eval.json). The client ranked 14 free tool-calling models and picked `nvidia/nemotron-3-ultra-550b-a55b:free`. That model served every drafting call and most of the rest. Some explainer and judge calls fell through to three other free models after errors (Nemotron Nano 30B, Particle-1, Tinsel Alpha). The run used 49 requests by OpenRouter's count and cost $0. The free tier allows 50 requests a day, which is why the explanation sample is 20 batches and not 60.

**A tool schema with no slot for a value fails silently.** A capable model proposed 97 and then 95 rules, and every one had empty parameters, because the tool schema declared `params` as an object with no properties and so gave the values nowhere to go. Its rationales show it knew them ("position 0", "more than 2% blank"). Once the schema listed every parameter, 100 of 100 proposed rules were usable, with no fallback. The schema gap produced confident, well-formed, useless output rather than an error. Only the validator downstream showed that nothing usable had come back.

Scored on the same 4,800 held-out column-batches:

| contract | rules | precision | recall | false alarms |
|---|---|---|---|---|
| offline stand-in | 90 | 0.331 | 0.739 | 372 |
| live, LLM-drafted | 100 | 0.323 | 0.711 | 371 |

The two contracts agree almost everywhere: the same tolerances for nulls, types, levels and PSI, and the same false alarms from the noisy null and type rules. The whole recall gap is in the range rules.
- **Missing upper bounds:** the LLM gave capital-gain, capital-loss and hours-per-week a minimum and no maximum.
- **Split rules:** it split three other columns' bounds into separate min and max rules.
- **The effect:** range-violation recall falls from 0.84 to 0.58 and unit-change recall from 0.35 to 0.29.
- **The cause: tested, and the result is inconclusive.** In our schema `max` means a value bound in range rules and a share in the null and PSI rules. The test (datapact/live_followup.py, results/live_followup.json) drafted three contracts with the range bounds renamed `lower_bound`/`upper_bound` and three with the unchanged schema as a control, alternating between them.
  - **The decision rule was fixed in code and committed before the first draft:**
    - every numeric column getting an upper bound in 3/3 variant drafts against 0/3 control drafts would be a finding;
    - no improvement over the control would reject the idea;
    - anything else is inconclusive.
  - **The count was 2/3 against 0/3, which the rule calls inconclusive,** so we report it that way.

  The raw counts, without interpretation:

  | draft | numeric columns with an upper bound | precision | recall |
  |---|---|---|---|
  | control 1, 2, 3 | 0/6, 0/6, 0/6 | 0.321 each | 0.703 each |
  | renamed 1, 2 | 6/6, 6/6 | 0.331 each | 0.739 each |
  | renamed 3 | 3/6 | 0.372 | 0.570 |

  - **The third renamed draft failed differently.** Its call for the first half of the columns fell through to a smaller model (Nemotron Nano 30B) after the 550B model failed. That model left out tolerance values, so age, fnlwgt and education-num got no range rule at all, not a range rule without a maximum.
  - **Why the verdict stands anyway.** Treating that draft as a different failure is a reading we arrived at after seeing the result, so it does not change the verdict.
  - **What would settle it.** A larger run with the serving model pinned would decide it.

**Live explanations against the stand-in.** Both explainers wrote explanations for the same 50 rule failures in the first 20 held-out batches, so the comparison is paired:

| | stand-in | live |
|---|---|---|
| citations that exist on the cited page | 87/87 (100%) | 52/68 (76%) |
| explanations whose every citation exists | 100% | 68% |
| keyword judge pass rate | 1.00 | 0.66 |
| LLM judge pass rate | 50/50 | 38/38 (12 verdicts lost to failed calls) |

The stand-in's 100% was never a test, because it copies quotes out of the chunks. The live 76% is the first real one, and it is lower than it should be for a reason of our own making.
- **Where the failures come from:** every rejected citation we recorded (8 of the 16) is a table row copied exactly as our parser presents it, with an added `(Column = ...; Maximum = ...)` gloss. That gloss is not printed on the PDF page, so the existence check is right to reject it. But the prompt told the model to copy word for word from the chunk, and it did.
- **The other 8 cannot be recovered,** because the first run did not save them. So we reran the live explainer on the same 20 batches and the same 50 findings, saved every item, and classified every rejected citation. The classifier separates invented quotes, paraphrases, edits, wrong pages and gloss copies, and it was checked on the adversarial set first.
  - **Result:** in the rerun, 54 of 68 citations (79%) exist on their page.
  - **All 14 failures are the same artefact:** a full table row copied with the parser's gloss, whose row text does appear word for word on the page. We read all 14.
  - **Nothing else failed.** None is invented, paraphrased, edited or cited to the wrong page.
- **The judge pass rates:** the keyword judge's drop to 0.66 is almost entirely its "supported" criterion (0.68), which is the same failure. Its number check missed once. The LLM judge passed everything from both explainers, because it is shown the chunk text, gloss included.

So on the automated measures the live explanations are not better than the stand-in. They are 21-24 points worse on citation existence across the two runs. In the run where every failure was kept, all of that gap comes from our chunk format and none from fabrication. The rerun is a fresh sample of the same model on the same findings, not a recovery of the first run's missing eight, so this is strong evidence about the model's behaviour but not a direct account of those eight.

On a reading, the live explanations are more useful. In the end-to-end demo run, the live explainer quoted the nullable-column rule ("within three percentage points of the reference share") for an occupation null burst. The stand-in quotes the two-percent sentence in that situation, the weakness noted in the judge section above.

Two changes would make the next live run measure what it should:
- show table rows to the explainer without the gloss;
- pin the serving model and repeat the renaming test with more drafts, since three per arm with one fall-through was not enough to decide it.

We made neither before writing this up, so the numbers above describe the system as it ran.

**End to end.** One full run of the live pipeline on the demo batch, with an obvious unit change on age, a moderate null burst on occupation and a subtle shift on hours-per-week. The LLM-drafted contract failed on age and occupation, the model flagged the same two columns, and the live explainer wrote four explanations. The subtle hours-per-week shift was missed by both, the first failure mode of section 5.2.

### 5.5 Monitoring

Treating the validation batches as a production stream (figure 16):
- a plain PSI alarm (any column above 0.25) fires on 17% of clean batches;
- the model raises an alert on 2% of clean batches and on 77% of batches that contain a defect;
- the model's rolling alert rate stays inside its control band for all 200 batches;
- the score distribution on the held-out split matches validation (PSI 0.004).

This is why the monitoring design pages on the model's output and on the high-precision rule kinds, not on raw drift. The full design, in the form Wilson recommends (signals, thresholds, responses and a retraining trigger) [18], is in docs/mlops/MONITORING.md.

![Figure 16](../results/figures/16_monitoring.png)
*Figure 16. The monitoring signals computed over the validation stream. Top: a plain PSI alarm (any column above 0.25) fires on 17% of clean batches, because skewed but healthy batches move PSI too.*

### 5.6 Cost, reproducibility and the MLOps pipeline

- Training all six approaches takes 107 seconds on a laptop CPU.
- The whole pipeline runs in about six minutes with one command (`python -m datapact.run_all --rebuild`), and reproduced every number exactly on a second run.

**The pipeline in CI.** The same pipeline runs end to end on GitHub Actions' hosted runners on every push that touches the project (`.github/workflows/datapact.yml`), with the agents in offline mode so the run is deterministic and needs no key. The stages, in order:
1. **Data validation gate.** The pinned archive is hash-checked and the raw table is validated against the schema. Any failed check stops the job.
2. **Dataset build.** Row pools, batches and injection are rebuilt from scratch.
3. **Training and held-out evaluation.** All six approaches are retrained, thresholds are set on validation, and the held-out split is read once through the guard.
4. **Figures, TensorBoard evaluation logs, auto-evaluation** (contract and explanation layers), **monitoring report and model card** [17].
5. **Unit tests**, including the held-out guard tests.
6. **Regression gate.** The build fails if held-out PR-AUC falls more than 0.005 below the registered champion in `docs/mlops/registry.json`.
7. **MLflow tracking and registry.** The run, its parameters, metrics and artifacts are logged, and the promotion rule is applied.
8. **Artifact upload and job summary.** Metrics, figures, the model card, the validation and drift reports, the registry, the MLflow store and the TensorBoard logs are kept as a downloadable artifact of every run, even a failed one.

This follows the pipeline Wilson describes for production ML [18]: every stage leaves an artifact, and a model reaches the registry only by passing a gate. A passing run on this repository, with its artifacts attached: https://github.com/Prachii26/CMPE297/actions/runs/48199450192.

**Deployment.** The Streamlit app is deployed on Streamlit Community Cloud at https://datapact-cmpe297.streamlit.app/. Cloud installs only `app/requirements.txt`, and the app loads the three committed model files, so it never trains on startup. If a model file is missing or was saved by a different scikit-learn version, the app stops with an error instead of falling back. With no API key set on the server, it runs the offline stand-in, and the sidebar says so. Figure 17 shows the live app catching a moderate unit change.

![Figure 17](../docs/screenshots/live_02_break_it.png)
*Figure 17. The 'Break it' page, captured from the live app at datapact-cmpe297.streamlit.app on 8 December 2026. A moderate unit change on fnlwgt is caught by both the model (score 1.00, type unit change) and the contract (3 rules failed), and each failure is explained with a quote from the dictionary.*

---

## 6. Conclusion (5%)

DataPact shows that data-quality checking can be built and scored like a model. On a deliberately hard benchmark, a gradient-boosted detector over column profiles beats hand-written rules by a wide margin (0.856 vs 0.678 PR-AUC, or 0.820 vs 0.660 without the artificially easy duplicate type) with 6 false alarms instead of 232. Drift tests on their own are close to useless, because healthy batches drift too.

The more useful finding is where it fails. Subtle distribution shifts, partial unit changes and small null bursts are ranking failures. No threshold rescues them, and only better signals will. The drafted contract is one such signal: noisy alone, but complementary to the model, and the only part of the system that can tell a data owner in a sentence what broke and where the rule came from.

### 6.1 Grounding needs two checks, not one

The adversarial citations (section 5.4) show that the two grounding checks fail in opposite ways, so neither should be used alone.

- **The existence check is a high-precision hard gate.** It rejected all 20 fabricated, number-altered, truncated and fake-paraphrase citations and accepted all 9 genuine quotes. When it says a quote is not in the dictionary, it is right, so a failure can block an explanation outright.
  - One caveat: catching truncated quotes needed the token-boundary fix, which was made after seeing this set.
- **It is structurally blind to relevance.** It asks only whether the words appear on the page, so a real sentence about the wrong rule passes every time: 0 of 5 irrelevant quotes were caught. No tuning fixes this, because the check never looks at the claim.
- **The judge's relevance test covers that blind spot, at a cost.** It caught all 5 irrelevant quotes but rejected 2 of the 9 genuine ones, because it matches keywords and a relevant quote can use different words.

Run in series, the two caught all 25 bad citations and rejected 2 of 9 good ones (22%), and both of those false rejections came from the relevance test. We recommend that combination with the roles split by precision:
- **Existence** as a hard gate that blocks;
- **Relevance** as a soft flag that sends the explanation to a person instead of discarding it, until a better relevance test (an LLM or an entailment model, validated on the held-out labels, along the lines of RAGAS's faithfulness scoring [13]) brings its false-rejection rate down.

Each category has only five examples, so these are rates on a small, hand-built set, not population estimates.

### 6.2 Limitations and next steps

The main limitations are that the defects are injected rather than observed, that one dataset was used, that duplicate detection is easy for an artificial reason, that the offline judge is weak on held-out labels (kappa 0.38), and that the live LLM run was a single free-tier pass over 20 batches. The obvious next steps:
- build an explanation judge that earns a reported number. The LLM judge's kappa of 0.69 on the held-out labels is a start; pairing it with the existence check would cover its blind spot for stitched quotes. It then needs a fresh labelled set, because this one is now spent for both judges;
- rerun the live layer with table rows shown without the parser's gloss, over more than 20 batches;
- close the duplicate gap in the injector;
- add features aimed at the three failure modes, such as comparing a batch with recent accepted batches rather than one fixed reference, the sliding-window idea from the concept-drift literature [6][7], which should help tell a real shift from ordinary skew.

---

## References

1. N. Polyzotis, M. Zinkevich, S. Roy, E. Breck, S. Whang. *Data Validation for Machine Learning.* MLSys 2019. https://proceedings.mlsys.org/paper_files/paper/2019/hash/928f1160e52192e3e0017fb63ab65391-Abstract.html
2. S. Schelter, D. Lange, P. Schmidt, M. Celikel, F. Biessmann, A. Grafberger. *Automating Large-Scale Data Quality Verification.* PVLDB 11(12), 2018. https://www.vldb.org/pvldb/vol11/p1781-schelter.pdf
3. N. Polyzotis, S. Roy, S. Whang, M. Zinkevich. *Data Lifecycle Challenges in Production Machine Learning: A Survey.* SIGMOD Record 47(2), 2018. https://doi.org/10.1145/3299887.3299891
4. D. Sculley et al. *Hidden Technical Debt in Machine Learning Systems.* NeurIPS 2015. https://papers.nips.cc/paper/2015/hash/86df7dcfd896fcaf2674f757a2463eba-Abstract.html
5. S. Rabanser, S. Günnemann, Z. Lipton. *Failing Loudly: An Empirical Study of Methods for Detecting Dataset Shift.* NeurIPS 2019. https://arxiv.org/abs/1810.11953
6. J. Gama, I. Žliobaitė, A. Bifet, M. Pechenizkiy, A. Bouchachia. *A Survey on Concept Drift Adaptation.* ACM Computing Surveys 46(4), 2014. https://doi.org/10.1145/2523813
7. J. Lu, A. Liu, F. Dong, F. Gu, J. Gama, G. Zhang. *Learning under Concept Drift: A Review.* IEEE TKDE, 2019. https://arxiv.org/abs/2004.05785
8. J. Davis, M. Goadrich. *The Relationship Between Precision-Recall and ROC Curves.* ICML 2006. https://doi.org/10.1145/1143844.1143874
9. T. Saito, M. Rehmsmeier. *The Precision-Recall Plot Is More Informative than the ROC Plot When Evaluating Binary Classifiers on Imbalanced Datasets.* PLoS ONE, 2015. https://doi.org/10.1371/journal.pone.0118432
10. F. T. Liu, K. M. Ting, Z.-H. Zhou. *Isolation Forest.* ICDM 2008. https://doi.org/10.1109/ICDM.2008.17
11. G. Ke et al. *LightGBM: A Highly Efficient Gradient Boosting Decision Tree.* NeurIPS 2017. https://papers.nips.cc/paper/2017/hash/6449f44a102fde848669bdd9eb6b76fa-Abstract.html
12. P. Lewis et al. *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.* NeurIPS 2020. https://arxiv.org/abs/2005.11401
13. S. Es, J. James, L. Espinosa-Anke, S. Schockaert. *RAGAS: Automated Evaluation of Retrieval Augmented Generation.* 2023. https://arxiv.org/abs/2309.15217
14. L. Zheng et al. *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena.* NeurIPS 2023. https://arxiv.org/abs/2306.05685
15. Y. Liu et al. *G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment.* EMNLP 2023. https://arxiv.org/abs/2303.16634
16. S. Shankar, J. D. Zamfirescu-Pereira, B. Hartmann, A. Parameswaran, I. Arawjo. *Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences.* UIST 2024. https://arxiv.org/abs/2404.12272
17. M. Mitchell et al. *Model Cards for Model Reporting.* FAT* 2019. https://arxiv.org/abs/1810.03993
18. B. Wilson. *Machine Learning Engineering in Action.* Manning, 2022. https://www.manning.com/books/machine-learning-engineering-in-action
19. B. Becker, R. Kohavi. *Adult* (Census Income) dataset. UCI Machine Learning Repository, 1996. https://doi.org/10.24432/C5XW20
