# AgentOps: how the agent is evaluated and operated

MLOps covers the detector: the validation gate, tracking, the registry, the regression gate and monitoring (see [README.md](README.md)). This page covers the same work for the LLM part of DataPact: what the agent is, how its output is checked, how the checks were themselves tested, and one failure the checks caught. Every number comes from a committed results file, listed at the end.

## The agent

**The agent is the LLM rule drafter.** For each column, it receives the data-dictionary chunks retrieved for that column and the column's reference statistics. It then decides which rules to propose and returns them through one `submit_contract` tool call. Each rule has:
- a kind, from a closed set of nine;
- its parameters;
- the chunk ids it relies on;
- a short rationale.

The other pipeline steps are not agents. The profiler and tester are deterministic code, and the explainer is either a template or a single LLM call per failure. The steps run in a fixed order, so DataPact is one agent inside a workflow, not a multi-agent system.

When no working key is available, a deterministic offline stand-in drafts the contract by parsing the dictionary text. Every output records which of the two produced it.

## Evaluation methodology

The agent is evaluated in four layers, from its final outcome back to the evaluator itself.

### 1. Outcome: does the drafted contract catch defects?

A contract is scored like a model. Every rule runs on all 4,800 held-out column-batches, and a column-batch counts as flagged when any rule attributed to it fails. The contract contains nothing fitted to any split, so this is a fair final test.

| contract | rules | precision | recall | false alarms |
|---|---|---|---|---|
| offline stand-in | 90 | 0.331 | 0.739 | 372 |
| live, LLM-drafted (`nvidia/nemotron-3-ultra-550b-a55b:free`) | 100 | 0.323 | 0.711 | 371 |

The whole recall gap is in the range rules: the live draft gave three numeric columns a minimum and no maximum. A pre-registered follow-up test of the likely cause, the overloaded `max` parameter, came out inconclusive (2/3 against 0/3 under a decision rule committed before the first draft). Report section 5.4.1 has the details.

### 2. Guardrail: is each proposed rule well-formed?

A validator sits between the model and the contract. It rejects:
- unknown rule kinds;
- missing required parameters;
- shares outside [0, 1];
- columns that are not in the dictionary.

It also strips citation ids that do not exist. A column left with no valid rule falls back to the offline rules, and the fallback is marked in the output. This layer caught the failure described below.

### 3. Groundedness: do the citations hold up?

- **Existence check.** Every quote must appear word for word, starting and ending on token boundaries, on the page it cites in the parsed PDF.
- **Relevance check.** The judge's "supported" criterion asks whether the quote bears on the claim.

**Testing the checks themselves.** Real offline explanations always pass the existence check, because the offline explainer copies its quotes from the chunks. So I built 34 citations designed to fool the checks: five each of fabricated sentences, real quotes with a number changed, paraphrases presented as quotes, real quotes from an irrelevant section, and real quotes cut off inside a number, plus nine genuine quotes as controls.

| check | bad citations caught | genuine quotes accepted |
|---|---|---|
| existence (current) | 20 of 20 fabricated, altered, paraphrased and truncated; **0 of 5 irrelevant** | 9 of 9 |
| relevance (judge's "supported") | 25 of 25, including all 5 irrelevant | 7 of 9 |
| both in series | 25 of 25 | 7 of 9 |

- The existence check catches truncated quotes only because of the token-boundary fix, which was made after seeing this set. Its truncation result is therefore a development number, not an independent one.
- The existence check cannot see relevance at all. That is why the recommended setup uses existence as a hard gate and relevance as a soft flag that sends an explanation to a person.

On the live run, 52 of 68 citations (76%) existed on their cited page. A rerun that kept every item found 54 of 68 (79%), and all 14 failures were the same artefact: a table row copied together with a gloss that my parser adds, which is not printed on the page. None was invented, paraphrased or edited.

### 4. The evaluator: can the judge be believed?

Explanations are scored automatically against a five-part written rubric: right finding, right number, plausible cause, supported by the dictionary, plain language. The judge is the LLM when a key works, and otherwise a keyword encoding of the same rubric. Neither judge's pass rate is reported until the judge has been scored against hand labels.

- **Development set (27 items).** These are 13 unedited explainer outputs and 14 written by hand, most with one deliberate flaw. I corrected the keyword judge after reading its mistakes on this set. Its score there moved from 0.963 accuracy (kappa 0.924) to 1.000, which shows only that the fixes work on the examples that prompted them.
- **Why a fresh holdout was needed.** Once the judge had been corrected on the development set, any score on that set was contaminated. So I labelled a second set of 28 items:
  - 13 explainer outputs from validation batches the first set did not use;
  - 15 hand-written items with flaw types the first set does not contain: a near-miss column name, a share off by ten times, a stitched quote, a run-on sentence, and a claim that contradicts the dictionary.

  I labelled the set and recorded its sha256 (`9fc9f854…83bbfa`) before the judge saw it, and did not change the judge afterwards.

| judge | set | accuracy | Cohen's kappa |
|---|---|---|---|
| keyword judge | held-out, 28 | **0.714** | **0.381** |
| LLM judge (live run, scored once, untuned) | held-out, 28 | 0.857 | 0.691 |

- **What the keyword judge gets wrong.** Its confusion matrix against the hand labels is 14 agreed passes, 6 agreed fails, 3 good explanations failed and 5 bad ones passed. Of the 11 explanations that are wrong in meaning, it passed 5. Two of those reverse the direction of the finding; they contain the right words, so a keyword check accepts them.
- **What that means for reporting.** Kappa 0.381 is too low to report the judge's pass rate as a measure of explanation quality, and the project does not report one. The LLM judge does better, but it was scored once on 28 items, and 0.691 is still not a judge whose pass rate I would quote as quality.
- **The held-out set is now spent for both judges.** Any later change to either judge needs a new labelled set before its accuracy can be reported again.

## A failure the checks caught: the empty-parameters schema bug

On the live run, the model's first two drafts proposed 97 and then 95 rules. Every rule had empty parameters. The rationales show the model knew the values ("position 0", "more than 2% blank"), but the `submit_contract` schema declared `params` as an object with no properties. Under constrained tool calling, the only thing the model could send was `{}`.

**Why it mattered:**
- **Nothing raised an error.** The output was confident, well-formed and unusable.
- **Only the validator caught it.** It rejected every rule as missing its required parameters, so no empty rule reached a contract, and its rejection count was the only sign that nothing usable had come back.

**The fix:**
- The schema now lists every parameter of every rule kind.
- The next draft had 100 of 100 rules usable, with no fallback.
- `tests/test_agents.py::test_tool_schema_gives_every_rule_parameter_a_slot` now fails the build if any rule parameter loses its slot in the schema.

## Operating the agent

- **Tracing.** Every pipeline run records each step's timing and the LLM that served it. The live evaluation also records calls per model. On the scored run the client logged 50 calls: 33 to the 550B model, and 7, 6 and 4 to three smaller free models it fell back to after errors.
- **Model selection.** The client reads OpenRouter's live model list, keeps the free models that support tool calling, and ranks them by the parameter count in the model id. The ranking used on the scored run is kept in `results/llm_models.json`: 14 candidates.
- **Fallback.** A refused or missing key drops to the offline stand-in, and the reason is written into every output that records the LLM. CI always runs offline, so its numbers are deterministic.
- **Cost and quota.** The live run used 49 requests by OpenRouter's count and cost $0. The free tier's 50 requests a day is why the live explanation sample is 20 held-out batches.

## Where the numbers live

| result | file |
|---|---|
| judge accuracy, kappa, confusion matrix, set hashes; adversarial grounding results | [results/judge_validation_locked.json](../../results/judge_validation_locked.json) |
| live contract scores, live explanations, LLM judge on the held-out labels, calls per model | [results/live_eval.json](../../results/live_eval.json) |
| renaming test and live explanation rerun | [results/live_followup.json](../../results/live_followup.json) |
| offline contract and explanation evaluation | [results/auto_eval.json](../../results/auto_eval.json) |
| rubric, labelled judge sets, adversarial citations | [eval/](../../eval/judge_rubric.md) |
