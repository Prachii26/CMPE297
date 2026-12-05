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
