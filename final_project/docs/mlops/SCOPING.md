# Project scoping: DataPact

## Problem statement

Teams that receive tabular data from other teams usually find out a feed has broken after the damage is done: a dashboard shows a strange number, or a model's accuracy drops. The usual defence is hand-written checks. They are slow to write, they go stale, and they miss anything nobody thought of in advance. Pure drift statistics swing the other way: they fire on every batch that is skewed but healthy.

DataPact checks each incoming batch before it is used. It answers three questions for every column: is it broken, what kind of break is it, and why do we think so, in words a data owner can act on, with the line of the data dictionary that backs it up.

## Success criteria

Decided before building, and checked at the end:

| criterion | target | result |
|---|---|---|
| Detector beats hand-written threshold rules on held-out PR-AUC | clear gap, intervals not overlapping | 0.856 vs 0.678, intervals 0.817-0.892 vs 0.627-0.730 |
| Task is not trivially easy | best model below 0.95 PR-AUC | 0.856 after one injector rebuild (iteration 1 was 0.970) |
| Few false alarms at the operating point | precision of at least 0.9 | 0.970 |
| Every explanation cites a dictionary passage that exists | 100% of citations grounded | 100% offline (grounded by construction); 76% live: **not met**, at least half of the misses are table rows quoted with the parser's gloss |
| The grounding check can actually fail | rejects fabricated, altered, truncated and paraphrased quotes | 20/20, and 9/9 genuine quotes accepted; it cannot judge relevance (0/5 irrelevant quotes caught, left to the judge) |
| Explanation judge validated, not trusted | agreement with hand labels it was not tuned on | keyword judge: accuracy 0.714, kappa 0.381 on 28 held-out items: **not met**, it misses semantic errors. LLM judge (live, scored once): 0.857 / 0.691 |
| Full training on a laptop | under 10 minutes | about 100 seconds |
| Costs nothing | free tools, free tier only | met |

## Non-goals

- Repairing data. DataPact flags and explains; it does not change any value.
- Row-level anomaly detection. The unit is a column of a batch, not a single record.
- A general data catalogue. One feed, one dictionary, one reference sample.
- Judging people. The example data contains sensitive attributes; DataPact treats them only as columns whose quality can break.

## Stakeholders

| who | what they need from DataPact |
|---|---|
| Data owner (upstream team) | a short, specific explanation of what broke, with evidence they can check |
| Data consumer (analyst, ML engineer) | a go / no-go per batch before it reaches their work |
| Platform / on-call engineer | few false pages; an alert they can trust at 3 a.m. |
| Course staff | evidence that the model is trained, evaluated and documented properly |

## Risks considered at the start

- **Injected defects might be too easy**, giving numbers that mean nothing. Mitigation: the 0.95 rule, plus per-type and per-severity breakdowns.
- **The held-out set might leak into tuning.** Mitigation: a guard in code, an access ledger, and tests.
- **The LLM might invent rules or citations.** Mitigation: a closed rule schema, a validator, and a groundedness check.
- **The free LLM tier might be unavailable.** Mitigation: a deterministic offline path for every agent. This risk did happen: the key was expired.
