"""Inference from the command line: score every column of a batch with the trained model.

    .\.venv\Scripts\python.exe -m datapact.infer --demo
    .\.venv\Scripts\python.exe -m datapact.infer --demo --inject age:unit_change:obvious --inject occupation:null_burst:subtle
    .\.venv\Scripts\python.exe -m datapact.infer path\to\batch.csv --json out.json
    .\.venv\Scripts\python.exe -m datapact.infer --demo --full      # run all four agents, not just the model

The demo batch is drawn from the validation pool. --inject plants a defect
(column:defect:severity) before scoring, so you can see what the model does
with a break you chose.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="?", help="a batch of the census feed as CSV")
    ap.add_argument("--demo", action="store_true", help="use a batch from the validation pool")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--inject", action="append", default=[], help="column:defect:severity")
    ap.add_argument("--full", action="store_true", help="also draft/test the contract and explain failures")
    ap.add_argument("--json", help="write the result here")
    a = ap.parse_args(argv)

    from datapact import batches, data, injector
    if a.demo or not a.csv:
        b = batches.sample_batch(batches.make_pools(data.load_adult())["val"], np.random.default_rng(a.seed), "demo", "val")
        frame = b.frame.copy()
    else:
        frame = pd.read_csv(a.csv)
        frame = frame.astype(object).where(frame.notna(), None)
    for i, spec in enumerate(a.inject):
        col, defect, sev = spec.split(":")
        rng = np.random.default_rng(100 + i)
        if defect == "duplicate_explosion":
            frame = injector.duplicate_explosion(frame, col, sev, rng)["frame"]
        else:
            getattr(injector, defect)(frame, col, sev, rng)

    if a.full:
        from datapact.agents import pipeline
        rep = pipeline.run(frame, save=False)
        out = {"llm": rep["llm"], "summary": rep["summary"],
               "explanations": [e["explanation"] for e in rep["explanations"]["explanations"]]}
        prof = rep["profile"]
    else:
        from datapact.agents.profiler import Profiler
        prof = Profiler().run(frame)
        out = {}
    table = pd.DataFrame([{"column": c["column"], "score": round(c["p_defect"], 3), "flagged": c["flagged"],
                           "likely type": c["predicted_type"]} for c in prof["columns"]])
    print(f"{len(frame):,} rows; threshold {prof['threshold']:.3f}; planted: {a.inject or 'none'}")
    print(table.sort_values("score", ascending=False).to_string(index=False))
    for e in out.get("explanations", []):
        print("\n- " + e)
    out = {**out, "threshold": prof["threshold"], "columns": table.to_dict(orient="records")}
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2, default=str)
    return out


if __name__ == "__main__":
    main()
