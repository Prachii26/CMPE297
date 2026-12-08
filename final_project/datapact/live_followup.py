"""Two follow-up experiments on the live LLM path (about 32 free requests).

    .\.venv\Scripts\python.exe -m datapact.live_followup

A. Overloaded field names. In the default tool schema `max` is a value bound in range rules and a
   share in max_null_rate and psi_max. The first good live draft left the upper bound off three
   numeric columns. This drafts the contract three times with the default schema (control, since a
   free model can vary from run to run even at temperature 0) and three times with the range bounds
   renamed lower_bound / upper_bound (12 requests), and counts the drafts that give every numeric
   column an upper bound. The verdict rule is fixed in summarise() before any draft is made.

B. The unexplained citation failures. The first live run saved only 8 of its 16 rejected citations.
   This reruns the live explainer on the same 20 held-out batches and the same findings, keeps every
   item, and classifies every citation the existence check rejects.

Writes results/live_followup.json.
"""
from __future__ import annotations

import difflib
import json
import re
import time
from pathlib import Path

import pandas as pd

from datapact import dataset, schema
from datapact.agents.drafter import Drafter
from datapact.agents.explainer import Explainer
from datapact.agents.llm import OfflineLLM, check_key, get_llm
from datapact.agents.pipeline import contract_for
from datapact.agents.profiler import Profiler, reference
from datapact.agents.tester import Tester
from datapact.evaluate import evaluate_contract
from datapact.live_eval import _items
from datapact.rag import index
from datapact.rag.index import canon, occurs_whole

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "live_followup.json"
NUMERIC = [c for c in schema.ORDER if c in getattr(schema, "NUMERIC", [])] or \
    ["age", "fnlwgt", "education-num", "capital-gain", "capital-loss", "hours-per-week"]


def _save(result):
    OUT.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")


def _bounds(contract) -> dict:
    """For each numeric column: does any LLM range rule give it a lower / an upper bound?"""
    out = {}
    for col in NUMERIC:
        rr = [r for r in contract.rules if r.column == col and r.kind == "range"]
        out[col] = {"range_rules": len(rr), "has_min": any(r.params.get("min") is not None for r in rr),
                    "has_max": any(r.params.get("max") is not None for r in rr),
                    "params": [r.params for r in rr]}
    return out


def draft(llm, d, ref, distinct_bounds: bool, tag: str) -> dict:
    c = Drafter(llm, d, ref, distinct_bounds=distinct_bounds).run()
    (ROOT / "results" / "contracts" / f"experiment_{tag}.json").write_text(c.to_json(), encoding="utf-8")
    b = _bounds(c)
    o, _ = evaluate_contract(c, ref, tag)
    return {"distinct_bounds": distinct_bounds, "n_rules": len(c.rules),
            "llm_rules": sum(r.source == "llm" for r in c.rules), "fallback_columns": c.meta.get("fallback_columns"),
            "numeric_columns_with_upper_bound": sum(v["has_max"] for v in b.values()),
            "numeric_columns_with_lower_bound": sum(v["has_min"] for v in b.values()),
            "bounds": b, "overall": o["overall"]["contract"],
            "recall_by_type": o["recall_by_type"]["contract"],
            "llm_calls": [{k: v for k, v in call.items() if k != "raw_sample"} for call in c.meta.get("llm_calls", [])]}


DRAFTS_PER_ARM = 3


def summarise(arms: dict) -> dict:
    """Drafts per arm that give every numeric column an upper bound, and the verdict.

    The rule was fixed before any draft was made: 3/3 in the variant against 0/3 in the control is a
    finding; the variant doing no better than the control rejects the hypothesis; anything in between
    (2/3 against 1/3, 3/3 against 1/3, ...) is inconclusive."""
    out = {}
    for arm, drafts in arms.items():
        out[arm] = {"drafts": len(drafts),
                    "drafts_with_every_upper_bound": sum(x["numeric_columns_with_upper_bound"] == len(NUMERIC)
                                                         for x in drafts),
                    "upper_bounds_per_draft": [x["numeric_columns_with_upper_bound"] for x in drafts],
                    "llm_rules_per_draft": [x["llm_rules"] for x in drafts],
                    "precision_per_draft": [round(x["overall"]["precision"], 3) for x in drafts],
                    "recall_per_draft": [round(x["overall"]["recall"], 3) for x in drafts]}
    v = out.get("variant_distinct_bounds", {}).get("drafts_with_every_upper_bound", 0)
    c = out.get("control_default_schema", {}).get("drafts_with_every_upper_bound", 0)
    n = min(len(d) for d in arms.values())
    complete = n == DRAFTS_PER_ARM
    if not complete:
        verdict = "incomplete"
    elif v == DRAFTS_PER_ARM and c == 0:
        verdict = "finding: renaming restores the upper bounds"
    elif v <= c:
        verdict = "rejected: renaming does not restore the upper bounds"
    else:
        verdict = "inconclusive"
    out["verdict"] = verdict
    return out


def _free_requests_left(key: str):
    try:
        from datapact.agents.llm import API, _get
        q = _get(f"{API}/key", key, timeout=15)["data"]["free_model_daily_requests"]
        return int(q["limit"]) - int(q["used"])
    except Exception:
        return None


def _pages_text(d):
    texts = []
    for pg in sorted(d.page_text):
        texts.append((pg, canon(d.page_text[pg])))
        texts += [(pg, canon(r)) for r in d.page_rows.get(pg, [])]
    return texts


def classify(c: dict, d) -> dict:
    """Why a citation fails the existence check, from most to least benign."""
    q, page, ch = canon(c.get("quote", "")), c.get("page"), d.get(str(c.get("chunk_id", "")))
    info = {"chunk_id": c.get("chunk_id"), "page": page, "quote": c.get("quote", "")}
    if d.grounded(q, page or -1):
        return {**info, "class": "grounded"}
    if ch is not None and ch.kind == "table_row" and "(Column =" in q:
        row_part = q.split("  (")[0].split(" (Column =")[0]
        ok = d.grounded(row_part, ch.page)
        return {**info, "class": "table_row_with_parser_gloss" if ok else "table_row_gloss_and_edited",
                "row_part_exists": ok}
    if ch is not None and q and occurs_whole(q, canon(ch.text)):
        return {**info, "class": "verbatim_from_chunk_not_on_page"}
    for pg in d.page_text:
        if pg != page and d.grounded(q, pg):
            return {**info, "class": "real_quote_wrong_page", "found_on_page": pg}
    # nearest source sentence anywhere in the dictionary
    words = [w for w in re.findall(r"[a-z0-9.%]+", q.lower()) if len(w) > 2]
    best, best_r, best_w = "", 0.0, 0.0
    for _pg, text in _pages_text(d):
        sents = [x for x in re.split(r"(?<=[.;])\s+", text) if x]
        for i in range(len(sents)):
            for span in (sents[i], " ".join(sents[i:i + 2])):      # one sentence, or two merged
                r = difflib.SequenceMatcher(None, q.lower(), span.lower()).ratio()
                sw = set(re.findall(r"[a-z0-9.%]+", span.lower()))
                w = sum(x in sw for x in words) / max(1, len(words))
                if (r, w) > (best_r, best_w):
                    best, best_r, best_w = span, r, w
    # near-verbatim: almost the same characters; paraphrase: mostly the same words reworded;
    # otherwise no source sentence is close, which is what an invented quote looks like
    if best_r >= 0.9:
        cls = "near_verbatim_edit"
    elif best_w >= 0.6:
        cls = "paraphrase_presented_as_quote"
    else:
        cls = "no_source_found"
    return {**info, "class": cls, "char_similarity": round(best_r, 3), "word_overlap": round(best_w, 3),
            "closest_source": best[:300]}


def main(n_batches: int = 20) -> dict:
    t0 = time.time()
    llm = get_llm(record_models=True)
    if llm.offline:
        raise SystemExit(f"no live LLM: {llm.provider}")
    d, ref = index.load(), reference()
    result = {"llm_selected": llm.info(), "n_batches": n_batches, "key_check": check_key(llm.key) or "ok"}

    # A. overloaded field names: DRAFTS_PER_ARM drafts per arm, alternating so drift in the served
    # model over the run hits both arms alike
    arms = {"control_default_schema": [], "variant_distinct_bounds": []}
    for i in range(1, DRAFTS_PER_ARM + 1):
        arms["control_default_schema"].append(draft(llm, d, ref, False, f"control_{i}"))
        arms["variant_distinct_bounds"].append(draft(llm, d, ref, True, f"distinct_bounds_{i}"))
        result["schema_experiment"] = {"drafts": arms, "summary": summarise(arms)}
        _save(result)

    # stop before part B if the quota cannot cover it
    left = _free_requests_left(llm.key)
    result["free_requests_left_before_part_b"] = left
    if left is not None and left < 22:
        result["citation_rerun"] = {"skipped": f"only {left} free requests left"}
        _save(result)
        return result

    # B. every citation of a full live rerun on the same 20 batches and findings
    off_c = contract_for(OfflineLLM(), d, ref)
    prof, items = Profiler(ref), []
    for bid, frame, _labels in dataset.iter_frames("test", purpose="final_evaluation", limit=n_batches):
        tests = Tester(ref).run(frame, off_c)
        live = Explainer(llm, d).run(tests, prof.run(frame))
        if live.get("llm_call"):
            time.sleep(3)
        items += [it for it in _items(bid, live["explanations"], tests) if it["written_by"] != "offline-fallback"]
    cites = [{**c, "item": it["id"]} for it in items for c in it["citations"]]
    classes = [classify(c, d) | {"item": c["item"]} for c in cites]
    counts = pd.Series([x["class"] for x in classes]).value_counts().to_dict()
    result["citation_rerun"] = {
        "n_explanations": len(items), "n_citations": len(cites),
        "grounded_share": counts.get("grounded", 0) / max(1, len(cites)),
        "class_counts": counts, "failures": [x for x in classes if x["class"] != "grounded"], "items": items}
    result["llm_calls"] = {"n": len(llm.calls), "ok": sum(c["ok"] for c in llm.calls),
                           "by_model": pd.Series([c["served_model"] for c in llm.calls]).value_counts().to_dict()}
    result["seconds"] = round(time.time() - t0, 1)
    _save(result)
    return result


if __name__ == "__main__":
    r = main()
    print(json.dumps(r["schema_experiment"]["summary"], indent=1))
    for arm, drafts in r["schema_experiment"]["drafts"].items():
        for i, v in enumerate(drafts, 1):
            print(arm, i, {c: (b["has_min"], b["has_max"]) for c, b in v["bounds"].items()})
    cr = r["citation_rerun"]
    if "skipped" in cr:
        print("citation rerun skipped:", cr["skipped"])
    else:
        print("citations", cr["n_citations"], "grounded", round(cr["grounded_share"], 3), cr["class_counts"])
        print(r["llm_calls"], r["seconds"], "s")
