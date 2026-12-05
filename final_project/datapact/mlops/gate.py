"""Regression gate for CI: fail if the freshly trained model is worse than the registered champion.

    .\.venv\Scripts\python.exe -m datapact.mlops.gate     # exit code 1 on a regression

Reads the new held-out PR-AUC from results/metrics.json and the champion from
docs/mlops/registry.json (committed, so CI has it without the MLflow database).
A tolerance of 0.005 absorbs floating-point differences between my Windows
laptop and the Linux CI runner, where the same seeds can give a slightly
different tree. Anything bigger than that is a real regression.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOLERANCE = 0.005


def check() -> dict:
    m = json.loads((ROOT / "results" / "metrics.json").read_text(encoding="utf-8"))
    reg = json.loads((ROOT / "docs" / "mlops" / "registry.json").read_text(encoding="utf-8"))
    new = m["held_out"]["hgb"]["pr_auc"]
    champ = reg["champion"]["held_out_pr_auc"]
    ok = new >= champ - TOLERANCE
    return {"new_pr_auc": round(new, 6), "champion_pr_auc": champ, "champion_version": reg["champion"]["version"],
            "tolerance": TOLERANCE, "passed": ok, "would_promote": new > champ}


def main() -> int:
    r = check()
    verdict = "PASS" if r["passed"] else "FAIL (regression)"
    print(f"regression gate: {verdict}: new {r['new_pr_auc']:.4f} vs champion v{r['champion_version']} "
          f"{r['champion_pr_auc']:.4f} (tolerance {TOLERANCE})")
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
