"""One command for the whole pipeline, in the order CI runs it.

    .\.venv\Scripts\python.exe -m datapact.run_all            # reuse built features if present
    .\.venv\Scripts\python.exe -m datapact.run_all --rebuild  # rebuild the labelled batches too

1 validate the raw data (the gate; stops here on failure)
2 build the labelled column-batches
3 train all six approaches, evaluate once on held-out
4 draw the figures
5 auto-evaluate the contract and the explanations
6 monitoring and drift report
7 model card
8 log to MLflow, register, promote if better
9 regression gate against the champion
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    t0 = time.time()
    timings = {}

    def step(name, fn):
        s = time.time()
        print(f"\n=== {name}")
        out = fn()
        timings[name] = round(time.time() - s, 1)
        return out

    from datapact import validate
    if step("validate", validate.main) != 0:
        print("data validation failed; stopping")
        return 1
    from datapact import dataset
    if "--rebuild" in sys.argv or not (dataset.FEATURE_DIR / "train.parquet").exists():
        step("build dataset", dataset.build)
    from datapact import evaluate, metrics, train
    step("train", train.main)
    step("figures", metrics.main)
    from datapact.mlops import tensorboard_eval
    step("tensorboard eval", tensorboard_eval.main)
    step("auto-eval", evaluate.main)
    from datapact.mlops import gate, model_card, monitoring, tracking
    step("monitoring", monitoring.compute)
    step("model card", model_card.build)
    step("mlflow", tracking.log_training)
    rc = step("regression gate", gate.main)
    print(f"\ntimings (s): {timings}\ntotal {time.time() - t0:.0f}s")
    return rc


if __name__ == "__main__":
    sys.exit(main())
