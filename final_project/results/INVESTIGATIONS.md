# Numbers I checked before reporting them

The brief says any number that looks too good gets investigated first. These are the ones I checked, what I found, and what I did about it.

## 1. Iteration 1: HGB at 0.970 held-out PR-AUC

**Finding.** Per-type recall showed five defect types caught 97-100% of the time even at "subtle" severity, because the subtle versions never overlapped with anything a clean batch did.

**Action.** I rebuilt the injector (README, "Injector iterations") and retired the iteration-1 test batches.

## 2. Iteration 1: test 0.970 vs validation 0.906

**Finding.** A 0.06 gap between validation and test is large for two splits drawn the same way. It was most likely the mix of defect types in 300 test batches, since a few easy types are worth a lot of PR-AUC. In iteration 2 the two agree (validation 0.848, test 0.856). I take that as a sign the gap was sampling, not leakage.

## 3. Duplicate explosion at PR-AUC 1.00

**Finding.** The model separates duplicated batches using `row_id`'s distinct ratio.
- Benign retried rows stop at 0.6% of a batch, giving a distinct ratio of 0.994 or above.
- Subtle duplicate explosions start at 0.8%, giving 0.992 or below.

There is a small gap between the two ranges, so the task is separable by construction. In train and val only 4 of 129 explosions have a full-row duplicate rate inside the clean range, and those are cases where a second defect edited one of the copies. The key's distinct ratio still catches them.

**Conclusion.** The 1.00 is a property of my injector, not something the model achieved. A real feed would not leave a gap between harmless retries and a duplication bug. I have not changed it, because doing so would mean regenerating the approved splits and reading the held-out set again. It is listed as a limitation in the report and the model card.

## 4. Schema edit at PR-AUC 0.99

**Finding.**
- Renames (22% of schema edits) set `name_in_ref = 0`. No clean column ever has that, so renames are found by a single feature.
- Swaps put one column's values under another's header, and in Adult every swap pair has visibly different ranges (age vs hours-per-week, capital-gain vs capital-loss, education-num vs age).

**Conclusion.** This is realistic rather than an artefact. A renamed column really is detectable with certainty, and a contract check would catch it just as reliably.

## 5. Range violation at PR-AUC 0.95

**Finding.** This one is high but not perfect, because the benign "stale documented bound" noise puts one or two out-of-range values into about 5% of clean numeric columns. The misses are subtle violations of one or two rows, which are indistinguishable from that benign case. The result behaves the way the overlap was designed to make it behave.

## 6. MLP improvement after tuning

**Finding.** Validation PR-AUC went from 0.784 to 0.819 and held-out from 0.767 to 0.788. The configuration was chosen on validation only, and early stopping also uses validation, so the validation number is slightly optimistic. The held-out gain (+0.021) is the one to quote.

## 7. Judge agreement of 1.000 (Part 5)

**Version 1.** The first version of the offline judge agreed with my hand labels on 26 of 27 items (accuracy 0.963, Cohen's kappa 0.924). The one miss was "wrong number": the judge compared the true share (0.039) with every number in the text using an absolute tolerance, so the "0" in "[0, 99999]" counted as a match.

**Version 2.** Reading v1's verdicts on validation batches turned up two more bugs:
- "education" inside "education-num" counted as naming a different column;
- "row_id" counted as jargon.

Version 2 fixes all three and agrees on 27 of 27.

**Which number to quote.** These fixes were made after seeing where v1 went wrong, partly on this same labelled set, so v2's 1.000 is optimistic. 0.963 / 0.924 is a number for v1, a judge no longer in use.

**The fresh set.** So I labelled a second set of 28 items (eval/judge_set_holdout.json): 13 explainer outputs from validation batches 100-199 and 15 hand-written items with flaws the first set does not have. I labelled it and recorded its hash (sha256 9fc9f854...) before the judge saw it, and the judge was not changed afterwards.
- **The judge scored accuracy 0.714, kappa 0.381.** That is the number to quote.
- **It passes 5 of 11 bad explanations.** All five are wrong in meaning: two direction errors, a contradiction of the dictionary, an overclaim, and one with no cause at all.
- **It fails 3 of 17 good ones,** on form: "half" for 50%, "Male and Female" for the column name, and a renamed snake_case column read as jargon.
- **The first set did not cover these failures.** Each of its semantic flaws had one example, and v2's fixes happened to fit those examples.

## 8. Explanation pass rate of 1.000 and groundedness of 1.000 (Part 5)

**Finding.** Both numbers are true but say little. The offline explainer fills a template and copies its quotes straight out of the parsed chunks, so its citations are grounded by construction.

**Where the check matters.** The groundedness check and the judge become informative for LLM-written explanations. With the key expired, no LLM explanations could be scored (PARTIAL).

**Making the check falsifiable.** eval/grounding_adversarial.json holds 34 citations built to fool it.
- **Caught by v1:** fabricated sentences, changed numbers (digits, number words, fraction words) and paraphrases shown as quotes, 15/15.
- **Missed by v1:**
  - all five real-but-irrelevant quotes;
  - all five quotes cut off part-way through a number ("...the largest value in the source is 435" is a substring of "...4356");
  - two genuine quotes, one with a curly apostrophe and one with a lower-cased first letter.
- **The fix:** the current check requires token boundaries and normalises typographic quotes and first-letter case. It catches 5/5 truncations and accepts 9/9 genuine quotes.
  - Those numbers come from the same set that prompted the fix, so they are development numbers.
- **Relevance stays out of reach for an existence check.** The judge's keyword relevance test catches the five irrelevant quotes, but it also rejects two relevant genuine ones.
