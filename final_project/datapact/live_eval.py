"""One live run of the agent layer against OpenRouter, scored next to the offline stand-in.

    .\.venv\Scripts\python.exe -m datapact.live_eval

Needs OPENROUTER_API_KEY. The free tier caps daily requests, so the run has a fixed budget
of about 35 calls:
  - the rule drafter: 2 calls (half the columns each);
  - explanations for the failures in the first N held-out batches: up to N calls;
  - the LLM judge on live and on stand-in explanations: one call per 10 items;
  - the LLM judge on the held-out labelled set: 3 calls, once;
  - one end-to-end pipeline run on the demo batch.

Explanations are paired: the live explainer and the stand-in explain exactly the same findings
(the failures of the offline contract on the same batches), so their scores compare like for like.
The heuristic judge used here is the frozen one (results/judge_validation_locked.json).

Writes results/live_eval.json.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from datapact import dataset
from datapact.agents import pipeline
from datapact.agents.contract import Contract
from datapact.agents.explainer import Explainer
from datapact.agents.llm import OfflineLLM, get_llm
from datapact.agents.pipeline import contract_for
from datapact.agents.profiler import Profiler, reference
from datapact.agents.tester import Tester
from datapact.evaluate import (JUDGE_HOLDOUT, evaluate_contract, grounded_v1, heuristic_judge, llm_judge,
                               validate_judge)
from datapact.rag import index

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "live_eval.json"


def _items(bid, explanations, tests):
    out = []
    for j, e in enumerate(explanations):
        if e["finding"] != "rule_failure":
            continue
        r = next(x for x in tests["results"] if x["rule_id"] == e["rule_id"])
        obs = r["observed"]
        out.append({"id": f"{bid}-{j}", "pair": f"{bid}-{e['rule_id']}",
                    "finding": {"column": e["column"], "kind": e["kind"],
                                "observed": obs if isinstance(obs, (int, float)) else None, "expected": r["expected"]},
                    "explanation": e["explanation"], "citations": e["citations"], "written_by": e["written_by"]})
    return out


def _score(items, d, llm, tag):
    cites = [c for it in items for c in it["citations"]]
    grounded = [d.grounded(c["quote"], c.get("page") or -1) for c in cites]
    v1 = [grounded_v1(d, c["quote"], c.get("page") or -1) for c in cites]
    heur = [heuristic_judge(it, d) for it in items]
    llm_v = {}
    for i in range(0, len(items), 10):
        llm_v.update(llm_judge(items[i:i + 10], llm))
        time.sleep(3)
    got = [llm_v[it["id"]]["verdict"] == "pass" for it in items if it["id"] in llm_v]
    crit = pd.DataFrame([h["criteria"] for h in heur]).mean().round(3).to_dict() if heur else {}
    return {"explainer": tag, "n_explanations": len(items), "n_citations": len(cites),
            "explanations_with_citation": float(np.mean([bool(it["citations"]) for it in items])) if items else None,
            "grounded_share": float(np.mean(grounded)) if grounded else None,
            "grounded_share_v1_check": float(np.mean(v1)) if v1 else None,
            "explanations_all_cites_grounded": float(np.mean([all(d.grounded(c["quote"], c.get("page") or -1)
                                                                 for c in it["citations"]) and bool(it["citations"])
                                                             for it in items])) if items else None,
            "heuristic_judge_pass_rate": float(np.mean([h["verdict"] == "pass" for h in heur])) if heur else None,
            "heuristic_criteria_pass_rates": crit,
            "llm_judge_pass_rate": float(np.mean(got)) if got else None, "llm_judge_n": len(got),
            "ungrounded_examples": [{"id": it["id"], "quote": c["quote"], "page": c.get("page")}
                                    for it in items for c in it["citations"]
                                    if not d.grounded(c["quote"], c.get("page") or -1)][:8]}


def main(n_batches: int = 20) -> dict:
    t0 = time.time()
    llm = get_llm(record_models=True)
    if llm.offline:
        raise SystemExit(f"no live LLM: {llm.provider}")
    d, ref = index.load(), reference()
    result = {"llm_selected": llm.info(), "n_batches": n_batches}

    # contracts
    off_c = contract_for(OfflineLLM(), d, ref)
    live_c = contract_for(llm, d, ref, refresh=True)
    llm_rules = [r for r in live_c.rules if r.source == "llm"]
    result["live_contract"] = {"n_rules": len(live_c.rules), "llm_rules": len(llm_rules),
                               "fallback_columns": live_c.meta.get("fallback_columns", []),
                               "llm_calls": live_c.meta.get("llm_calls", [])}
    result["contract_scores"] = {}
    for tag, c in (("offline_stand_in", off_c), ("live", live_c), ("live_llm_rules_only", Contract(llm_rules, live_c.meta))):
        out, _ = evaluate_contract(c, ref, tag)
        result["contract_scores"][tag] = {"overall": out["overall"]["contract"], "rule_kinds": out["rule_kinds"],
                                          "recall_by_type": out["recall_by_type"]["contract"]}

    OUT.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")

    # paired explanations
    prof, live_items, off_items, fallbacks = Profiler(ref), [], [], 0
    for bid, frame, _labels in dataset.iter_frames("test", purpose="final_evaluation", limit=n_batches):
        tests = Tester(ref).run(frame, off_c)
        p = prof.run(frame)
        off = Explainer(OfflineLLM(), d).run(tests, p)
        live = Explainer(llm, d).run(tests, p)
        if live.get("llm_call"):
            time.sleep(3)
        li = _items(bid, live["explanations"], tests)
        fallbacks += sum(it["written_by"] == "offline-fallback" for it in li)
        keep = {it["pair"] for it in li if it["written_by"] != "offline-fallback"}
        live_items += [it for it in li if it["pair"] in keep]
        off_items += [it for it in _items(bid, off["explanations"], tests) if it["pair"] in keep]
    result["explanations"] = {"paired_rule_failures": len(live_items), "live_fell_back_to_stand_in": fallbacks,
                              "live": _score(live_items, d, llm, "live"),
                              "stand_in": _score(off_items, d, llm, "offline stand-in"),
                              "live_items": live_items, "stand_in_items": off_items}

    OUT.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")

    # the LLM judge, scored once on the held-out labels (a different judge from the frozen heuristic)
    jv = validate_judge(llm, d, JUDGE_HOLDOUT)
    jv["note"] = "first and only scoring of the LLM judge on the held-out set; its prompt was not changed afterwards"
    result["llm_judge_validation_held_out"] = jv

    OUT.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")

    # one end-to-end pipeline run on the demo batch
    frame, _ = pipeline.demo_batch()
    run = pipeline.run(frame, llm=llm, save=False)
    (ROOT / "results" / "live_demo_run.json").write_text(json.dumps(run, indent=2, default=str), encoding="utf-8")
    result["end_to_end_demo"] = {"trace": run["trace"], "summary": run["summary"], "llm": run["llm"],
                                 "explanations": [{k: e[k] for k in ("column", "explanation", "citations", "written_by")}
                                                  for e in run["explanations"]["explanations"]]}

    result["llm_served"] = llm.info()
    result["llm_calls"] = {"n": len(llm.calls), "ok": sum(c["ok"] for c in llm.calls),
                           "by_model": pd.Series([c["served_model"] for c in llm.calls]).value_counts().to_dict()}
    result["seconds"] = round(time.time() - t0, 1)
    OUT.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return result


if __name__ == "__main__":
    r = main()
    print("served:", r["llm_served"])
    for k, v in r["contract_scores"].items():
        o = v["overall"]
        print(f"{k:22s} precision {o['precision']:.3f} recall {o['recall']:.3f} false alarms {o['false_alarms']}")
    for k in ("live", "stand_in"):
        e = r["explanations"][k]
        print(f"{k:9s} n={e['n_explanations']} grounded {e['grounded_share']} heuristic pass {e['heuristic_judge_pass_rate']} "
              f"llm-judge pass {e['llm_judge_pass_rate']}")
    jv = r["llm_judge_validation_held_out"]
    print(f"LLM judge on held-out labels: accuracy {jv['accuracy']:.3f} kappa {jv['cohen_kappa']:.3f}")
    print(r["llm_calls"], r["seconds"], "s")
