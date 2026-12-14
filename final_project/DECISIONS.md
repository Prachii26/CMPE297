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

## Part 6: MLOps

- MLflow runs on a local SQLite store (mlruns/mlflow.db). It is free, works offline and supports the model registry. The store is regenerated and gitignored; the run table and the registry record are exported to docs/mlops/ and committed.
- History from before tracking existed (injector iteration 1, the MLP tuning round) is backfilled as runs tagged `backfilled=true`, so it can't be mistaken for a live run.
- Promotion rule: every run registers a new version, but the `champion` alias moves only on a strictly higher held-out PR-AUC. The rerun registered v2 with an identical score and correctly kept v1.
- docs/mlops/registry.json is the committed source of truth for the incumbent, so CI can gate without the MLflow database.
- The HGB model is logged in MLflow's skops format, trusting only HGB's TreePredictor type, rather than falling back to pickle.
- The model card is generated from the metric files, so its numbers can't drift from the results.
- Monitoring uses the validation batches as a stand-in production stream and computes the drift metrics instead of only describing them. It pages on the model's alert rate, not raw PSI, because PSI alarms fire on 17% of clean batches.
- The data-validation gate checks the raw source (hash, columns, bounds, levels, nulls, key), not the injected batches. The injected batches are broken on purpose.

## Part 7: CI

- The workflow lives at the repo root (.github/workflows/datapact.yml), because GitHub only reads workflows there. It is filtered to pushes that touch final_project.
- CI runs with DATAPACT_OFFLINE=1, so no secret is needed and the run is deterministic.
- The regression gate allows 0.005 PR-AUC of slack for Windows/Linux floating-point differences. Anything bigger fails the build.
- Artifacts are uploaded even when the gate fails, so a regression can be inspected.
- requirements.txt marks pywin32 and waitress as Windows-only and pins gunicorn for Linux. That is what mlflow wants on each platform.

## Part 8: app

- Streamlit with seven pages, built around the "Break it" page. It plants the chosen defect in the live batch, reruns the whole pipeline, and reports whether the model, the contract, both or neither caught it.
- The Space bundles the trained models, so it starts in seconds. (Superseded: the app no longer trains when models are missing. See the Streamlit Cloud entry below.)
- The Space gets its own slim pinned requirements file (same versions as the main pins, without mlflow or tensorboard), to keep its build fast.
- Uploads must be batches of the same feed. The features are relative to the Adult reference, and the app says so instead of pretending to profile an arbitrary table.
- Contract edits go back through the same validator as LLM output before anything runs.

## Part 9: Colab

- The notebook is generated by notebooks/build_notebook.py, so its prose and commands stay diffable.
- Heavy steps run as `python -m ...` subprocesses. Colab's kernel may already have older numpy or scikit-learn loaded, and subprocesses always use the freshly installed pins.
- requirements-lite.txt is the pinned subset the notebook installs.
- I executed the notebook top to bottom locally with nbclient (DATAPACT_NOTEBOOK_LOCAL=1 skips only the clone/install and TensorBoard cells). A real fresh-Colab run could not be done from here; it is listed as PARTIAL.
- nbclient and ipykernel were added to the venv only for that check, and are pinned with everything else.

## Part 10: report and README

- The author line uses the name from my Medium handle (the git config only says "Prachi").
- Every citation is a DOI, an arXiv id or an official proceedings page. I checked the links I was less sure of. The MLSys data-validation paper is first-authored by Polyzotis, so it is cited that way.
- The Experiments section is organised around the three failure modes and the ablations (per-type thresholds, MLP capacity, contract vs model), not around the headline number.

## Follow-ups after the second review

- The judge's reported accuracy now comes from a second labelled set (eval/judge_set_holdout.json, 28 items). The first set is kept as development, because the judge was corrected using it.
- The held-out set was labelled, and its hash recorded (sha256 9fc9f854cd1fd4d1ec0fd40254ce6fc477d9abd3314264dc4994f272ff83bbfa), before the judge was run on it. The judge was not changed after it scored 0.714.
- Held-out labels follow the development set's conventions. One example: a null-rule explanation that quotes the two-percent sentence for a nullable column is labelled pass, as real-10 was. Changing the standard between sets would have moved the score for reasons unrelated to the judge.
- The adversarial grounding set (eval/grounding_adversarial.json) is generated by eval/build_grounding_set.py. That keeps every doctored quote and what was done to it diffable.
- One control in that set was rebuilt after its first run, because it attached a relationship sentence to an education finding, so the judge was right to reject it. The two controls the judge wrongly rejects were kept.
- grounded() now requires token boundaries and normalises curly quotes, dashes and first-letter case. v1 is kept in evaluate.py as grounded_v1, so both numbers regenerate. The current numbers are labelled development, because the fix came from the same set.
- I did not fix the offline explainer's wrong-way cause sentence for text columns that hold numbers. It is reported as a finding, because changing it now would change the explanations the judge was just scored against.
- The headline is reported both with and without duplicate explosion. Only that type's positives are dropped; every clean column-batch stays.
- The OpenRouter key was re-checked at user scope as well as in the session, and both hold the same value. OpenRouter rejects that value as expired, so the PARTIAL stays.

## Follow-ups after the third review (live run)

- The live run reads the User-scope key explicitly, because a shell opened earlier still held the expired one.
- The live evaluation is its own module (datapact/live_eval.py), so the free tier's 50-requests-a-day cap could be budgeted. It explains 20 held-out batches, not 60, and is allow-listed in the held-out guard test as a final-evaluation reader.
- Live and stand-in explanations explain the same findings, the offline contract's failures on the same batches, so the comparison is paired.
- The tool schema now lists every rule parameter. The first two live drafts were rejected in full because `params` had no properties, so the model could only send {}. lift_params() also stays as a defensive parser for top-level or string parameters.
- The live contract numbers come from the third draft. Both earlier attempts are kept in live_eval.json.
- The overloaded `max` parameter was not renamed before writing up, because no free requests were left to re-test. The report gives the cause as unknown until the renaming experiment has run.
- The grounding check was not loosened to accept the parser's table-row gloss after seeing live results. The recommended fix is in the prompt (show rows without the gloss), and the report gives the strict number.
- The LLM judge was scored once on the held-out labels. It is a different judge from the frozen keyword judge, its prompt was not changed afterwards, and the set is now spent for both.
- Judge numbers were frozen in results/judge_validation_locked.json before the explainer fix. auto_eval.json was not regenerated locally after the fix, so it still matches the frozen numbers.

## Follow-ups after the fourth review

- The offline stand-in is presented in Methods as a proxy for contract drafting only, not for explanations. The stated sample caveat is the number of live drafts, because the contracts themselves are scored on the full held-out split.
- The renaming test uses three drafts per arm, alternating control and variant, with the verdict rule fixed in code before the first draft: 3/3 against 0/3 is a finding, no improvement over the control is a rejection, and everything else is inconclusive.
- A draft counts as "producing upper bounds" only if every one of the six numeric columns gets one.
- The citation rerun classifies each rejected citation with a rule tested on the adversarial set first. Every failure is also read by hand before anything is concluded.
- Items 3, 4 and the judge note were committed before the overnight run, so they don't depend on it.
- The renaming test came out at 2/3 against 0/3, and it is reported as inconclusive under the rule fixed beforehand. The third variant draft was partly served by a fallback model. That is described, but it was not used to re-score the test or swapped for a replacement draft, because both would change the rule after seeing the result.
- The citation rerun is a fresh sample on the same batches and findings, not a recovery of the first run's eight unsaved failures. The report says this alongside the result (14 of 14 failures are glossed table rows, none invented).
- The Methods proxy claim now rests on seven scored live drafts. The one draft partly written by a 30B fallback model stays in the record, and the claim is limited to the model the client selects.

## Final items (deck, Space, Colab, tidy)

- The Hugging Face token belongs to the account `prachigupta01` (from whoami), not Prachii26, so that name was used. The token is read only from the environment, inside one command at a time. It is never written to a file or cached with login().
- Hugging Face rejected `sdk: streamlit` (it now offers only gradio, docker and static), so the Space was switched to Docker running the same Streamlit app.
- Docker and Gradio Spaces on the free CPU tier now need a PRO subscription (HTTP 402). Paying is out of scope, so the Space is marked PARTIAL with the exact error and the link stays a placeholder. While I was diagnosing this, a template static Space was created by mistake. It was deleted straight away.
- The app was not rewritten as a static stlite page to get around the paywall, because torch, pypdfium2 and the pickled scikit-learn model do not run in Pyodide. Streamlit Community Cloud is free and runs the app unchanged, but it needs the owner's GitHub sign-in, so the steps are in the README. app/requirements.txt was added for it.
- The report said the second empty-params draft proposed 94 rules. live_eval.json records 49 + 46 = 95, so the report now says 95 and the deck uses that figure.
- The Colab check stood in for Colab with WSL Ubuntu on Python 3.12, which is Colab's version, and a fresh venv. Only nbclient, nbformat and ipykernel were installed beforehand, so the notebook's own clone and pip cells did all the setup. Running against GitHub tests what a Colab user actually gets.
- The TensorBoard cell now sets TENSORBOARD_BINARY to the tensorboard next to sys.executable when that file exists. On Colab, where the binary is on PATH, this changes nothing.
- Contributions slide, as the team specified: Prachi is the DataPact implementation lead (defect injector, model training and evaluation, agentic pipeline, MLOps pipeline). Yashaswini did problem framing and data design, evaluation review, validation of the judge label sets, and presents part 1. Keerthana did the agentic workflow design review, the MLOps artifacts review and demo testing, and presents part 3. A footer says the team divided three course projects among its three members, each leading one and all three reviewing, validating and presenting. Keerthana's closing notes say the same. The title and part 2 divider notes now say Prachi "led the implementation" to match.
- The deck has 28 slides. To stay within the limit, the problem shares a slide with the architecture, layer 2 shares one with the complementarity result, the schema bug shares one with the live contract score, and MLOps shares one with the demo.
- The MLP slide follows the report's reading: wider and deeper networks did not close the gap, so it is put down to inductive bias rather than to too little capacity.
- Every number in the deck is read from the results files or asserted against report.md inside deck/build_deck.py, so a changed number stops the build.
- Presenter blocks rebalanced to equal time: Yashaswini has slides 1-9 (title through training choices), Prachi has 10-18 (the six-way comparison through the MLP), and Keerthana has 19-28 (layer 2 through contributions). Each hand-off is at a topic break, from setup to model results and from model results to the agent layer.
- Slide order and slide content are unchanged from the earlier re-split. The part 2 and part 3 dividers moved. The injector rebuild, model families and training-choices slides went from Prachi to Yashaswini, and the agent-layer results (layer 2, judge, grounding, live run, renaming test) went from Prachi to Keerthana. The blocks have 7, 8 and 9 content slides.
- Speaker notes at 150 words a minute (updated in the gap-closing pass): 831 words (5:32), 822 (5:29) and 840 (5:36), 2,493 in all (16.62 min), with the blocks 18 words apart. The earlier split was 765 / 751 / 762 (15.19 min). Content slides average 92, 90 and 81 words. Block 3 is lower per slide because it fits nine content slides into the same time. Prachi's notes are first person. Yashaswini's and Keerthana's use a neutral voice for work Prachi did, so no one is credited with work they did not do.
- Streamlit Cloud: the app's three model files (models/hgb.joblib 1.1 MB, hgb_type.joblib 7.7 MB, baselines.joblib 1 KB) are committed, with .gitignore un-ignoring just those paths. The data zip, dictionary PDF, offline contract and results were already tracked. The app no longer trains when a model is missing. It stops with an error, also on a scikit-learn version mismatch, rather than falling back. app/requirements.txt drops tensorboard, mlflow, pytest and reportlab, which only training uses.
- The app no longer installs torch. datapact.models guards its torch import and defines the MLP class only when torch is present, so the boosted-model path imports without it, and the MLP raises a clear error if used without torch. The saved mlp.joblib still loads and reproduces its validation scores exactly. requirements.txt keeps torch for retraining, and two unit tests pin both facts.
- The Hugging Face Space build now copies app/requirements.txt instead of keeping its own list, so there is one set of app pins. space/requirements.txt was removed.
- TensorBoard had only the MLP's training curves. datapact/mlops/tensorboard_eval.py adds an evaluation view for all six approaches (validation and held-out PR curves, held-out scalars, HGB per-type PR-AUC, a summary table), built from the saved scores so the held-out split is not read again. Rules, KS + PSI and IsolationForest scores are rank-transformed into [0, 1] for TensorBoard, which keeps every PR curve unchanged. It runs in run_all, CI (logs uploaded as artifacts) and the notebook.
- The report cited figures by number but embedded none. All 16 now sit next to the paragraphs that cite them, captioned with the first two sentences of their generated captions, plus one TensorBoard screenshot.
- README link placeholders are TODO_YOUTUBE_VIDEO_URL and TODO_LIVE_APP_URL in both READMEs. The Colab link is the GitHub-backed URL. tools/check_placeholders.py fails while any placeholder or broken relative link remains.
- The rubric asks each member to state their contribution on camera. Yashaswini's opening and Prachi's part 2 opening now say what each did, matching the contributions slide. Words were trimmed elsewhere in their blocks to keep the timing even.
- Running the app must leave git status clean. With an OpenRouter key set, it used to rewrite the committed results/llm_models.json, and a contract drafted from an uploaded dictionary was saved into results/contracts. Now only the live evaluations record the model ranking (record_models=True), and the app keeps contracts for uploaded dictionaries in memory.
- The cloud caveat is dropped. The rubric accepts any provider as long as the full MLOps pipeline leaves artifacts, so report 5.6 and the README list the eight CI stages on GitHub Actions' hosted runners and link a passing run instead of apologising for not using SageMaker or Vertex.
- The project is described as one LLM agent (the rule drafter) inside a fixed four-step workflow, not as multi-agent, and as RAG over a text-and-tables PDF, not as multimodal. The README's opening line, taken from the registered description, now says "four-step agent pipeline" instead of "multi-agent pipeline". PROMPTS.md keeps the original wording as a record. Slide 25's title changed to match.
- The report header lists all three authors. The report stays in Prachi's first person, with a line saying so and pointing to the contributions slide, rather than being rewritten as "we" and blurring who built what.
- Inputs, outputs and metrics got their own subsection (4.6) after the evaluation design, so no section numbers that the text already cites had to change.
- AgentOps is a separate page (docs/mlops/AGENTOPS.md) rather than a section of MONITORING.md, because most of it is about evaluation, not monitoring. The empty-params failure now has a regression test that fails if any rule parameter loses its slot in the tool schema.
- Figure 02's legend moved below the axes, and the baseline is labelled on its own line at the lower left, where every curve sits at precision 1.0. fig_pr_roc was split into fig_pr and fig_roc so figure 02 could be redrawn alone from results/test_scores.parquet. The held-out split was not read again and the ledger did not change.
- Citations: 27 in-text markers were added to the report body (from 20 to 47). 19 cite existing claims that drew on a reference without saying so, and 8 sit in the new sections. Abstract and section headings stay uncited.
- Speaker notes now cover deployment (Streamlit Community Cloud, committed model files, no training at startup), MLOps against AgentOps (slide 20), why the judge needed a fresh holdout (slide 21), the frontier model and the schema regression test (slide 23), RAG (slide 25), augmentation (slide 4), what each choice tuned on validation (slides 5 and 14) and the MLP tuning round (slide 18). The deployment line says the app is built for Streamlit Cloud, not that it is live, because the live URL is still a placeholder.
- The report now narrates as "we" (this replaces the earlier first-person decision), and the line saying it is Prachi's is gone; the pointer to the contributions slide stays. One exception to a straight pronoun swap: "My short story on agentic security" became "Prachi Gupta's short story", because the short story is Prachi's individual assignment and "our" would credit all three authors with it.
- The recording script (deck/recording_script.docx and .pdf) is generated by deck/build_recording_script.py from the notes in slides.pptx, so it cannot drift from the deck. Word does the .docx and .pdf conversion over COM, the same way export_pdf.ps1 uses PowerPoint, which avoids adding python-docx as a pinned dependency. A slide's title is its title placeholder or, failing that, its largest-font text, and every slide must carry its presenter's name.
- Live screenshots were taken from https://datapact-cmpe297.streamlit.app/ in a fresh headless Edge context (no cookies, no login), driving the app inside Streamlit Cloud's iframe. Tall pages were captured by growing the viewport to the content height, because the app frame scrolls internally. Each image was cropped below its last content and reduced to 256 colours; all are under 160 KB.
- Slide 26 already showed a Break it screenshot from a local run. It now shows the same region from the live app at the same size, so the slide is no more crowded, and the asset path is unchanged. The speaker notes say the app "runs on" Streamlit Community Cloud (block 3: 839 words, 5:36).
- The report has no separate deployment section, so the deployment paragraph and the live screenshot (Figure 17) go at the end of 5.6, after the CI pipeline. Figure 17 follows the existing 16, so nothing was renumbered.
- The root README's final-project row said "four-agent pipeline"; it now says "four-step agent pipeline", matching the decision not to describe the project as multi-agent.
- Figure 01's baseline label overlapped the chart title. It now sits in its own strip below the lowest bar (y-limit extended to -1.15). Only figure 01 was redrawn, from results/test_scores.parquet. The PR-AUCs, the bootstrap intervals (identical to metrics_extra.json), the 0.052 baseline and the caption are unchanged, and the held-out split was not read again.
- The demo video is hosted on Google Drive, not YouTube. Its link replaces TODO_YOUTUBE_VIDEO_URL in both READMEs and is in the report header. With the video recorded, the recording script (.docx, .pdf) and the script that built it were removed; the speaker notes remain in deck/slides.pptx.
