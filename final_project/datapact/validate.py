"""Data validation gate: the first step of the pipeline. Nothing trains on data that fails it.

    .\.venv\Scripts\python.exe -m datapact.validate      # exit code 1 if any check fails

Checks the raw source, not the injected batches:
  - the cached archive matches its pinned SHA-256
  - every documented column is present, in order, and nothing else is
  - row count is in the expected range (the two UCI files hold 48,842 rows)
  - numeric columns parse as numbers and stay inside their documented bounds
  - categorical columns use only documented levels
  - only nullable columns have nulls, and their null share is under 10%
  - row_id is unique

Writes docs/mlops/data_validation_report.json either way, so CI can publish it.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import pandas as pd

from datapact import data, schema

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "docs" / "mlops" / "data_validation_report.json"


def check(df: pd.DataFrame | None = None) -> dict:
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    raw = ROOT / "data" / "raw" / "adult.zip"
    pinned = (ROOT / "data" / "raw" / "SHA256").read_text().split()[0]
    if raw.exists():
        digest = hashlib.sha256(raw.read_bytes()).hexdigest()
        add("archive_sha256", digest == pinned, digest[:16])
    if df is None:
        df = data.load_adult()
    add("columns", list(df.columns) == schema.ORDER, list(df.columns))
    add("row_count", 48_000 <= len(df) <= 49_000, len(df))
    for c in schema.NUMERIC:
        s = pd.to_numeric(df[c], errors="coerce")
        spec = schema.BY_NAME[c]
        bad_parse = int(s.isna().sum() - df[c].isna().sum())
        out = int(((s < spec.low) | (s > spec.high)).sum())
        add(f"{c}:numeric", bad_parse == 0, f"{bad_parse} unparsable")
        add(f"{c}:bounds", out == 0, f"{out} outside [{spec.low}, {spec.high}]")
    for c in schema.CATEGORICAL:
        unknown = sorted(set(df[c].dropna().astype(str)) - set(schema.BY_NAME[c].levels))
        add(f"{c}:levels", not unknown, unknown[:5])
    for c in schema.ORDER:
        rate = float(df[c].isna().mean())
        ok = rate < 0.10 if schema.BY_NAME[c].nullable else rate == 0
        add(f"{c}:nulls", ok, round(rate, 4))
    add("row_id:unique", df[schema.KEY].is_unique, int(df[schema.KEY].duplicated().sum()))
    report = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "passed": all(c["passed"] for c in checks),
              "n_checks": len(checks), "failed": [c for c in checks if not c["passed"]], "checks": checks}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


def main() -> int:
    r = check()
    print(f"data validation: {'PASSED' if r['passed'] else 'FAILED'} ({r['n_checks']} checks)")
    for f in r["failed"]:
        print(f"  FAIL {f['check']}: {f['detail']}")
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
