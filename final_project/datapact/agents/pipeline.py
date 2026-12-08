"""Orchestrator: the multi-step workflow that runs the four agents in order.

    .\.venv\Scripts\python.exe -m datapact.agents.pipeline            # demo batch, offline unless a key is set
    .\.venv\Scripts\python.exe -m datapact.agents.pipeline --offline  # force the offline stand-in

Steps:
  1. Profiler    profile every column and score it with the trained model
  2. Drafter     draft the contract from the dictionary (cached per dictionary and LLM, since it
                 doesn't depend on the batch)
  3. Tester      run every rule against the batch
  4. Explainer   explain each failed rule, and each column the model flagged that no rule caught

Each step's output is a plain dict that becomes the next step's input, and the
whole run is written to runs/agents/<run_id>.json with timings and the LLM
that served each step.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import uuid
from pathlib import Path

import pandas as pd

from datapact.agents.contract import Contract
from datapact.agents.drafter import Drafter
from datapact.agents.explainer import Explainer
from datapact.agents.llm import OfflineLLM, get_llm
from datapact.agents.profiler import Profiler, reference
from datapact.agents.tester import Tester
from datapact.rag import index

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs" / "agents"
CONTRACTS = ROOT / "results" / "contracts"


def contract_for(llm, dictionary, ref, refresh: bool = False, save: bool = True) -> Contract:
    """The contract for this dictionary, from results/contracts if already drafted. save=False keeps a new draft
    in memory only (the app does this for uploaded dictionaries, so running it never adds files to the repo)."""
    digest = hashlib.sha256(dictionary.pdf.read_bytes()).hexdigest()[:12]
    tag = "offline" if llm.offline else "llm"
    path = CONTRACTS / f"contract_{tag}_{digest}.json"
    if path.exists() and not refresh:
        return Contract.from_json(path.read_text(encoding="utf-8"))
    contract = Drafter(llm, dictionary, ref).run()
    contract.meta["dictionary_sha256_12"] = digest
    if save:
        CONTRACTS.mkdir(parents=True, exist_ok=True)
        path.write_text(contract.to_json(), encoding="utf-8")
    return contract


def run(frame: pd.DataFrame, llm=None, contract: Contract | None = None, pdf: str | None = None,
        save: bool = True) -> dict:
    t0 = time.time()
    llm = llm or get_llm()
    dictionary = index.load(pdf)
    ref = reference()
    trace = []

    def step(name, fn):
        s = time.time()
        out = fn()
        trace.append({"step": name, "seconds": round(time.time() - s, 2), "llm": llm.info()["model"]
                      if name in ("rule_drafter", "explainer") else "none"})
        return out

    prof = step("profiler", lambda: Profiler(ref).run(frame))
    contract = contract or step("rule_drafter", lambda: contract_for(llm, dictionary, ref))
    tests = step("tester", lambda: Tester(ref).run(frame, contract))
    expl = step("explainer", lambda: Explainer(llm, dictionary).run(tests, prof))
    report = {"run_id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6], "llm": llm.info(),
              "n_rows": len(frame), "columns": list(frame.columns), "profile": prof,
              "contract": json.loads(contract.to_json()), "tests": tests, "explanations": expl, "trace": trace,
              "seconds": round(time.time() - t0, 2),
              "summary": {"model_flagged": prof["flagged"], "rule_failed_columns": tests["failed_columns"],
                          "both": sorted(set(prof["flagged"]) & set(tests["failed_columns"])),
                          "n_explanations": len(expl["explanations"])}}
    if save:
        RUNS.mkdir(parents=True, exist_ok=True)
        (RUNS / f"{report['run_id']}.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


def demo_batch(seed: int = 3, defects: tuple = (("age", "unit_change", "obvious"),
                                                ("occupation", "null_burst", "moderate"),
                                                ("hours-per-week", "distribution_shift", "subtle"))) -> tuple[pd.DataFrame, dict]:
    """A validation-pool batch with a few known defects planted, for demos and smoke tests."""
    import numpy as np
    from datapact import batches, data, injector
    pools = batches.make_pools(data.load_adult())
    batch = batches.sample_batch(pools["val"], np.random.default_rng(seed), "demo", "val")
    frame = batch.frame.copy()
    truth = {}
    for col, d, sv in defects:
        getattr(injector, d)(frame, col, sv, np.random.default_rng(seed))
        truth[col] = d
    return frame, truth


if __name__ == "__main__":
    frame, truth = demo_batch()
    llm = OfflineLLM() if "--offline" in sys.argv else get_llm()
    rep = run(frame, llm=llm)
    print(f"llm: {rep['llm']}")
    print(f"planted: {truth}")
    print(f"model flagged: {rep['summary']['model_flagged']}")
    print(f"rules failed on: {rep['summary']['rule_failed_columns']}")
    for e in rep["explanations"]["explanations"][:6]:
        print(f"- [{e['written_by']}] {e['explanation'][:400]}")
    print("trace:", rep["trace"])
