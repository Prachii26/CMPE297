"""Tester agent: executes a contract against a batch and records pass or fail per rule."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from datapact import profile
from datapact.agents.contract import Contract, Rule


def _values(s: pd.Series) -> list:
    return profile._nonnull(s.astype(object).where(s.notna(), None))


class Tester:
    __test__ = False            # not a pytest class, despite the name
    name = "tester"

    def __init__(self, ref: profile.Reference):
        self.ref = ref

    def _observe(self, frame: pd.DataFrame, rule: Rule) -> float:
        col, p = rule.column, rule.params
        s = frame[col]
        vals = _values(s)
        if rule.kind == "dtype":
            return profile._type_mismatch(vals, p["dtype"])
        if rule.kind == "max_null_rate":
            return 1 - len(vals) / max(1, len(s))
        if rule.kind == "range":
            x = profile._to_num(vals)
            x = x[~np.isnan(x)]
            if not len(x):
                return 0.0
            lo = -np.inf if p.get("min") is None else p["min"]
            hi = np.inf if p.get("max") is None else p["max"]
            return float(((x < lo) | (x > hi)).mean())
        if rule.kind == "allowed_levels":
            allowed = set(p["levels"])
            return sum(1 for v in vals if str(v) not in allowed) / max(1, len(vals))
        if rule.kind in ("level_coverage", "psi_max"):
            f = profile.column_features(frame, col, list(frame.columns).index(col), self.ref, 0.0)
            return f["levels_missing"] if rule.kind == "level_coverage" else f["psi"]
        if rule.kind == "median_ratio":
            x = profile._to_num(vals)
            x = x[~np.isnan(x)]
            ref_med = float(np.median(self.ref.cols[col].values))
            return float(np.median(x) / ref_med) if len(x) and ref_med else 1.0
        if rule.kind == "unique":
            return float(pd.Series([str(v) for v in s]).duplicated().mean())
        raise ValueError(rule.kind)

    @staticmethod
    def _passes(rule: Rule, v: float) -> bool:
        p = rule.params
        limit = {"dtype": "max_mismatch", "max_null_rate": "max", "range": "max_violation_rate",
                 "allowed_levels": "max_unknown_rate", "level_coverage": "max_missing_common", "psi_max": "max",
                 "unique": "max_duplicate_rate"}
        if rule.kind == "median_ratio":
            return p["low"] <= v <= p["high"]
        return v <= p[limit[rule.kind]] + 1e-12

    def run(self, frame: pd.DataFrame, contract: Contract) -> dict:
        t0 = time.time()
        present = list(frame.columns)
        expected = {r.column: r.params["position"] for r in contract.rules if r.kind == "present"}
        unexpected = [c for c in present if c not in expected]
        results = []
        for rule in contract.rules:
            if rule.kind == "present":
                ok = rule.column in present and present.index(rule.column) == rule.params["position"]
                attributed = rule.column
                if rule.column not in present:
                    pos = rule.params["position"]
                    near = [c for c in unexpected if present.index(c) == pos]
                    attributed = near[0] if near else (unexpected[0] if unexpected else rule.column)
                    observed = f"missing (found {attributed!r} at position {pos})" if near else "missing"
                else:
                    observed = f"position {present.index(rule.column)}"
                results.append({"rule_id": rule.id, "column": rule.column, "attributed_to": attributed,
                                "kind": rule.kind, "passed": ok, "observed": observed, "expected": rule.describe(),
                                "citations": rule.citations, "source": rule.source})
                continue
            if rule.column not in present:
                results.append({"rule_id": rule.id, "column": rule.column, "attributed_to": rule.column,
                                "kind": rule.kind, "passed": None, "observed": "not evaluated: column missing",
                                "expected": rule.describe(), "citations": rule.citations, "source": rule.source})
                continue
            v = self._observe(frame, rule)
            results.append({"rule_id": rule.id, "column": rule.column, "attributed_to": rule.column, "kind": rule.kind,
                            "passed": bool(self._passes(rule, v)), "observed": round(float(v), 5),
                            "expected": rule.describe(), "citations": rule.citations, "source": rule.source})
        failed = [r for r in results if r["passed"] is False]
        return {"agent": self.name, "results": results, "n_rules": len(results), "n_failed": len(failed),
                "failed_columns": sorted({r["attributed_to"] for r in failed}), "unexpected_columns": unexpected,
                "seconds": round(time.time() - t0, 2)}
