"""Auto-evaluation (Part 5): three layers, all automated.

    .\.venv\Scripts\python.exe -m datapact.evaluate

1. The model against injected ground truth. Done by train.py and metrics.py;
   this module reads their numbers so the report has one place to look.
2. The drafted contract. Every rule runs on every held-out batch, and a
   column-batch counts as "flagged by the contract" when any rule attributed
   to it fails. Precision, recall and false alarms are scored against the
   injected labels, overall, per defect type and per rule kind, next to the
   model alone, the hand-set rules baseline, and model + contract combined.
   The contract is drafted from the dictionary alone; nothing in it was tuned
   on any split, so scoring it on the held-out batches is a fair final test.
3. The explanations. A programmatic groundedness check (every cited quote must
   exist word for word on its cited page of the parsed PDF), plus a judge that
   applies eval/judge_rubric.md. The judge is the LLM when a working key is
   available. Otherwise it is a deterministic heuristic version of the same
   rubric, labelled as such. Either way, the judge is first scored against
   hand-labelled explanations (accuracy and Cohen's kappa), so it is validated
   before its verdicts are reported. There are two labelled sets:
     eval/judge_set.json          development. The heuristic judge was corrected
                                  after reading its mistakes on this set, so its
                                  score here is optimistic.
     eval/judge_set_holdout.json  held-out. Labelled before the judge ever saw it,
                                  and the judge was not changed afterwards. This is
                                  the judge's reported accuracy.
   The grounding check is also tested on eval/grounding_adversarial.json:
   fabricated, irrelevant, number-altered, truncated and paraphrased citations,
   plus genuine controls, scored for both the current check and v1.

Writes results/auto_eval.json.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.metrics import cohen_kappa_score

from datapact import dataset, models, schema
from datapact.agents.explainer import Explainer
from datapact.agents.llm import OfflineLLM, get_llm
from datapact.agents.pipeline import contract_for
from datapact.agents.profiler import Profiler, reference
from datapact.agents.tester import Tester
from datapact.rag import index

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
RUBRIC = (ROOT / "eval" / "judge_rubric.md")
JUDGE_SET = ROOT / "eval" / "judge_set.json"
JUDGE_HOLDOUT = ROOT / "eval" / "judge_set_holdout.json"
GROUNDING_SET = ROOT / "eval" / "grounding_adversarial.json"

CAUSE_WORDS = {"present": ["renam", "moved", "missing", "position"], "dtype": ["text", "format", "type", "string"],
               "max_null_rate": ["blank", "missing", "null", "no "], "range": ["outside", "bound", "range"],
               "allowed_levels": ["level", "categor", "list", "casing", "code"],
               "level_coverage": ["categor", "level", "merg", "dropp"],
               "psi_max": ["distribution", "mix", "shift", "moved"],
               "median_ratio": ["unit", "conversion", "scale", "factor"], "unique": ["repeat", "duplicat", "twice"]}
QUOTE_WORDS = {"present": ["name", "position"], "dtype": ["text", "type"], "max_null_rate": ["blank", "null"],
               "range": ["bound", "outside", "minimum"], "allowed_levels": ["levels", "list"],
               "level_coverage": ["common levels", "missing"], "psi_max": ["stability", "shift", "0.25"],
               "median_ratio": ["median", "unit"], "unique": ["repeated", "unique", "duplicat"]}


# ------------------------------------------------------------------ layer 2
def _test_batch(bid, frame, labels, contract, ref):
    res = Tester(ref).run(frame, contract)
    failed = {}
    for r in res["results"]:
        if r["passed"] is False:
            failed.setdefault(r["attributed_to"], []).append(r["kind"])
    return [{"batch_id": bid, "column": c, "defect": labels.get(c, "clean"), "contract_kinds": failed.get(c, [])}
            for c in frame.columns]


def _scores(y, flag) -> dict:
    tp = int((flag & y).sum())
    fp = int((flag & ~y).sum())
    fn = int((~flag & y).sum())
    p = tp / max(1, tp + fp)
    r = tp / max(1, tp + fn)
    return {"precision": p, "recall": r, "f1": 2 * p * r / max(1e-9, p + r), "flagged": int(flag.sum()),
            "true_positives": tp, "false_alarms": fp, "missed": fn}


def evaluate_contract(contract, ref, tag: str) -> tuple[dict, pd.DataFrame]:
    frames = list(dataset.iter_frames("test", purpose="final_evaluation"))
    rows = Parallel(n_jobs=-1)(delayed(_test_batch)(b, f, lab, contract, ref) for b, f, lab in frames)
    df = pd.DataFrame([r for chunk in rows for r in chunk])
    scores = pd.read_parquet(RES / "test_scores.parquet")
    thr = __import__("joblib").load(ROOT / "models" / "baselines.joblib")["thresholds"]
    df = df.merge(scores[["batch_id", "column", "severity", "hgb", "rules"]], on=["batch_id", "column"], how="left")
    assert df["hgb"].notna().all(), "replayed test batches do not line up with the saved scores"
    y = (df["defect"] != "clean").to_numpy()
    flags = {"contract": df["contract_kinds"].map(bool).to_numpy(), "model": (df["hgb"] >= thr["hgb"]).to_numpy(),
             "fixed_rules_baseline": (df["rules"] >= 1.0).to_numpy()}
    flags["model_or_contract"] = flags["model"] | flags["contract"]
    flags["model_and_contract"] = flags["model"] & flags["contract"]
    out = {"contract": tag, "n_column_batches": len(df), "n_defective": int(y.sum()),
           "overall": {k: _scores(y, v) for k, v in flags.items()}, "recall_by_type": {}, "recall_by_severity": {},
           "rule_kinds": {}}
    for k, v in flags.items():
        out["recall_by_type"][k] = {t: float(v[(df["defect"] == t).to_numpy()].mean())
                                    for t in models.TYPES[1:] if (df["defect"] == t).any()}
        out["recall_by_severity"][k] = {s: float(v[(df["severity"] == s).to_numpy() & y].mean())
                                        for s in ("subtle", "moderate", "obvious")}
    kinds = sorted({k for ks in df["contract_kinds"] for k in ks})
    for kind in kinds:
        fired = df["contract_kinds"].map(lambda ks, kind=kind: kind in ks).to_numpy()
        caught = df.loc[fired & y, "defect"].value_counts().to_dict()
        out["rule_kinds"][kind] = {"fired": int(fired.sum()), "precision": float((fired & y).sum() / max(1, fired.sum())),
                                   "false_alarms": int((fired & ~y).sum()), "defects_caught": caught}
    only_contract = flags["contract"] & ~flags["model"] & y
    only_model = flags["model"] & ~flags["contract"] & y
    out["complementarity"] = {"caught_only_by_contract": int(only_contract.sum()),
                              "caught_only_by_model": int(only_model.sum()),
                              "only_contract_types": df.loc[only_contract, "defect"].value_counts().to_dict(),
                              "only_model_types": df.loc[only_model, "defect"].value_counts().to_dict()}
    return out, df


# ------------------------------------------------------------------ layer 3: judge
def _numbers(text: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", text)]


def heuristic_judge(item: dict, d: index.Dictionary) -> dict:
    """A rule-based reading of the rubric, used when no LLM judge is available.

    v2 fixes three bugs found by reading v1's verdicts: a column name inside a longer one
    ('education' in 'education-num') counted as naming another column; the key column name
    'row_id' counted as jargon; and a share was compared with every number in the text using
    an absolute tolerance, so the '0' of a range '[0, 99999]' matched a 3.9% share."""
    f, text = item["finding"], item["explanation"]
    kind, col, obs = f["kind"], f["column"], f["observed"]
    low = text.lower()

    def names(c):
        return re.search(rf"(?<![\w-]){re.escape(c)}(?![\w-])", text, re.I)

    others = [c for c in schema.ORDER if c.lower() != col.lower() and names(c)]
    c1 = bool(names(col)) and not others
    c2 = True
    if isinstance(obs, (int, float)):
        if kind in ("psi_max", "median_ratio"):
            c2 = any(abs(n - obs) <= max(0.01, 0.02 * abs(obs)) for n in _numbers(text))
        else:
            pct = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)]
            c2 = any(abs(n - obs * 100) <= max(0.06, 0.02 * obs * 100) for n in pct)
    c3 = any(w in low for w in CAUSE_WORDS.get(kind, []))
    cites = item.get("citations") or []
    grounded = [d.grounded(c.get("quote", ""), c.get("page") or -1) for c in cites]
    relevant = any(any(w in c.get("quote", "").lower() for w in QUOTE_WORDS.get(kind, [])) or col in c.get("quote", "")
                   for c in cites)
    c4 = bool(cites) and all(grounded) and relevant
    prose = text
    for c in schema.ORDER:
        prose = prose.replace(c, "COLUMN")
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    c5 = not re.search(r"\b[a-z]+_[a-z_]+\b|\bp\d+-[a-z]\d+", prose) and \
        (np.mean([len(s.split()) for s in sentences]) <= 35 if sentences else False)
    crit = {"right_finding": c1, "number": c2, "cause": c3, "supported": c4, "plain": bool(c5)}
    return {"criteria": crit, "verdict": "pass" if all(crit.values()) else "fail", "judge": "heuristic-rubric-v2"}


def llm_judge(items: list[dict], llm) -> dict[str, dict]:
    tool = {"name": "submit_verdicts", "description": "One verdict per explanation.",
            "parameters": {"type": "object", "properties": {"verdicts": {"type": "array", "items": {
                "type": "object", "properties": {
                    "id": {"type": "string"},
                    "criteria": {"type": "object", "properties": {k: {"type": "boolean"} for k in
                                 ("right_finding", "number", "cause", "supported", "plain")}},
                    "verdict": {"type": "string", "enum": ["pass", "fail"]}},
                "required": ["id", "criteria", "verdict"]}}}, "required": ["verdicts"]}}
    d = index.load()
    lines = []
    for it in items:
        lines.append(f"\n### {it['id']}\nFinding: column {it['finding']['column']}, check {it['finding']['expected']}, "
                     f"observed {it['finding']['observed']}.\nExplanation: {it['explanation']}\nCitations:")
        for c in it.get("citations") or []:
            ch = d.get(c.get("chunk_id", ""))
            lines.append(f"- quote {c.get('quote')!r} cited from page {c.get('page')}; the actual text of chunk "
                         f"{c.get('chunk_id')} (page {ch.page if ch else '?'}) is: {ch.text if ch else 'NO SUCH CHUNK'}")
    system = ("You are a strict grader. Apply this rubric to every explanation and return one verdict each.\n\n"
              + RUBRIC.read_text(encoding="utf-8"))
    res = llm.call_tool(system, "\n".join(lines), tool, max_tokens=4000)
    out = {}
    if isinstance(res.arguments, dict):
        for v in res.arguments.get("verdicts", []):
            out[str(v.get("id"))] = {"criteria": v.get("criteria", {}), "verdict": v.get("verdict"),
                                     "judge": res.served_model}
    return out


def judge_items(items, llm, d):
    if llm.offline:
        return {it["id"]: heuristic_judge(it, d) for it in items}, "heuristic-rubric-v2"
    got = {}
    for i in range(0, len(items), 10):
        got.update(llm_judge(items[i:i + 10], llm))
    missing = [it for it in items if it["id"] not in got]
    for it in missing:
        got[it["id"]] = {**heuristic_judge(it, d), "judge": "heuristic-rubric-v2 (llm verdict missing)"}
    return got, llm.info()["model"]


def validate_judge(llm, d, path: Path = JUDGE_HOLDOUT) -> dict:
    raw = path.read_bytes()
    items = json.loads(raw.decode("utf-8"))["items"]
    verdicts, name = judge_items(items, llm, d)
    human = [it["label"] for it in items]
    judge = [verdicts[it["id"]]["verdict"] for it in items]
    agree = [h == j for h, j in zip(human, judge)]
    disagreements = [{"id": it["id"], "human": h, "judge": j, "criteria": verdicts[it["id"]]["criteria"],
                      "why_human": it["reason"]} for it, h, j in zip(items, human, judge) if h != j]
    role = "held-out" if path == JUDGE_HOLDOUT else "development"
    fallback = sum("missing" in str(verdicts[it["id"]].get("judge", "")) for it in items)
    return {"set": path.name, "role": role, "sha256": __import__("hashlib").sha256(raw).hexdigest(),
            "judge": name, "n": len(items), "n_heuristic_fallback": fallback, "accuracy": float(np.mean(agree)),
            "cohen_kappa": float(cohen_kappa_score(human, judge)),
            "confusion": {"human_pass_judge_pass": sum(h == j == "pass" for h, j in zip(human, judge)),
                          "human_pass_judge_fail": sum(h == "pass" and j == "fail" for h, j in zip(human, judge)),
                          "human_fail_judge_pass": sum(h == "fail" and j == "pass" for h, j in zip(human, judge)),
                          "human_fail_judge_fail": sum(h == j == "fail" for h, j in zip(human, judge))},
            "disagreements": disagreements}


def grounded_v1(d: index.Dictionary, quote: str, page: int) -> bool:
    """The grounding check as first shipped: plain substring after collapsing whitespace."""
    q = index.norm(quote)
    if len(q) < 8:
        return False
    return q in d.page_text.get(page, "") or any(q in r for r in d.page_rows.get(page, []))


def evaluate_grounding(d: index.Dictionary) -> dict:
    """Detection rate of the grounding check on citations built to fool it.

    'correct' means a non-genuine citation was rejected, or a genuine one accepted.
    Reported for the existence check alone (v1 and current) and for the judge's
    'supported' criterion, which adds a relevance test on top of existence."""
    items = json.loads(GROUNDING_SET.read_text(encoding="utf-8"))["items"]
    rows = []
    for it in items:
        c = it["citations"][0]
        rows.append({"id": it["id"], "category": it["category"], "should_ground": it["should_ground"],
                     "v1": grounded_v1(d, c["quote"], c["page"]), "current": d.grounded(c["quote"], c["page"]),
                     "judge_supported": heuristic_judge(it, d)["criteria"]["supported"]})
    df = pd.DataFrame(rows)
    out = {"n": len(df), "by_category": {}, "missed": {}}
    for check in ("v1", "current", "judge_supported"):
        correct = df[check] == df["should_ground"]
        out["by_category"][check] = {cat: f"{int(g.sum())}/{len(g)}" for cat, g in correct.groupby(df["category"])}
        bad = ~df["should_ground"]
        out[f"{check}_detection_rate"] = float(correct[bad].mean())
        out[f"{check}_false_alarm_rate"] = float((~correct[~bad]).mean())
        out["missed"][check] = df.loc[~correct, "id"].tolist()
    return out


def evaluate_explanations(contract, ref, llm, d, n_batches: int = 60) -> dict:
    """Explain the failures in the first n held-out batches, then check grounding and judge them."""
    prof, items = Profiler(ref), []
    for k, (bid, frame, labels) in enumerate(dataset.iter_frames("test", purpose="final_evaluation", limit=n_batches)):
        tests = Tester(ref).run(frame, contract)
        p = prof.run(frame)
        ex = Explainer(llm, d).run(tests, p)
        for j, e in enumerate(ex["explanations"]):
            r = next((x for x in tests["results"] if x["rule_id"] == e["rule_id"]), None)
            obs = r["observed"] if r else None
            items.append({"id": f"{bid}-{j}", "finding": {"column": e["column"], "kind": e["kind"],
                          "observed": obs if isinstance(obs, (int, float)) else None,
                          "expected": r["expected"] if r else f"model flag ({e['kind']})"},
                          "finding_type": e["finding"], "truth": labels.get(e["column"], "clean"),
                          "explanation": e["explanation"], "citations": e["citations"], "written_by": e["written_by"]})
    cites = [c for it in items for c in it["citations"]]
    grounded = [d.grounded(c["quote"], c.get("page") or -1) for c in cites]
    rule_items = [it for it in items if it["finding_type"] == "rule_failure"]
    verdicts, name = judge_items(rule_items, llm, d)
    passed = [verdicts[it["id"]]["verdict"] == "pass" for it in rule_items]
    crit = pd.DataFrame([verdicts[it["id"]]["criteria"] for it in rule_items]).mean().to_dict() if rule_items else {}
    return {"n_batches": n_batches, "n_explanations": len(items), "n_rule_failures": len(rule_items),
            "n_model_flags": len(items) - len(rule_items), "n_citations": len(cites),
            "grounded_share": float(np.mean(grounded)) if grounded else None,
            "explanations_with_citation": float(np.mean([bool(it["citations"]) for it in items])) if items else None,
            "judge": name, "judge_pass_rate": float(np.mean(passed)) if passed else None,
            "criteria_pass_rates": crit, "written_by": pd.Series([it["written_by"] for it in items]).value_counts().to_dict(),
            "explained_columns_truly_defective": float(np.mean([it["truth"] != "clean" for it in items])) if items else None,
            "examples": items[:5]}


def main() -> dict:
    t0 = time.time()
    llm = get_llm()
    d = index.load()
    ref = reference()
    contracts = {"offline": contract_for(OfflineLLM(), d, ref)}
    if not llm.offline:
        contracts["llm"] = contract_for(llm, d, ref)
    model_metrics = json.loads((RES / "metrics.json").read_text(encoding="utf-8"))
    result = {"llm": llm.info(),
              "layer1_model": {a: model_metrics["held_out"][a]["pr_auc"] for a in model_metrics["held_out"]},
              "layer2_contract": {}, "layer3_explanations": {}}
    for tag, c in contracts.items():
        out, df = evaluate_contract(c, ref, tag)
        result["layer2_contract"][tag] = out
        df.assign(contract_kinds=df["contract_kinds"].map(",".join)).to_parquet(RES / f"contract_eval_{tag}.parquet",
                                                                             index=False)
    result["judge_validation"] = validate_judge(llm, d, JUDGE_HOLDOUT)
    result["judge_validation_dev"] = validate_judge(llm, d, JUDGE_SET)
    if not llm.offline:
        result["judge_validation_heuristic"] = validate_judge(OfflineLLM(), d, JUDGE_HOLDOUT)
    result["grounding_adversarial"] = evaluate_grounding(d)
    result["layer3_explanations"] = evaluate_explanations(contracts.get("llm", contracts["offline"]), ref, llm, d)
    result["seconds"] = round(time.time() - t0, 1)
    (RES / "auto_eval.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")

    o = result["layer2_contract"]["offline"]["overall"]
    print(f"llm: {result['llm']['provider']}")
    print(f"{'detector':22s} {'prec':>6s} {'recall':>6s} {'F1':>6s} {'false alarms':>12s}")
    for k, v in o.items():
        print(f"{k:22s} {v['precision']:6.3f} {v['recall']:6.3f} {v['f1']:6.3f} {v['false_alarms']:12d}")
    for key in ("judge_validation", "judge_validation_dev"):
        jv = result[key]
        print(f"judge ({jv['judge']}) on the {jv['role']} set: accuracy {jv['accuracy']:.3f}, "
              f"kappa {jv['cohen_kappa']:.3f}, n={jv['n']}")
    ga = result["grounding_adversarial"]
    print(f"grounding check on adversarial citations: detection {ga['current_detection_rate']:.2f} "
          f"(v1 {ga['v1_detection_rate']:.2f}), false alarms on genuine {ga['current_false_alarm_rate']:.2f}")
    ex = result["layer3_explanations"]
    print(f"explanations: {ex['n_explanations']}, grounded citations {ex['grounded_share']}, judge pass {ex['judge_pass_rate']}")
    print(f"{result['seconds']}s")
    return result


if __name__ == "__main__":
    main()
