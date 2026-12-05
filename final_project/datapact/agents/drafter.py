"""Rule-drafter agent: proposes a data contract using RAG over the data dictionary.

Both paths retrieve passages first, then draft from them.

offline   Bounds, types, levels and tolerances are parsed out of the retrieved
          chunks: the column-table row gives min, max, type and nullability,
          the level-table row gives the allowed levels, and the quality-rule
          paragraphs give tolerances ("up to half a percent" becomes 0.005).
          Nothing is read from schema.py, so if the PDF changes, the
          contract changes. When a tolerance can't be found in the text, the
          rule uses a default and its rationale says so.
llm       The retrieved passages and the reference statistics go to the model,
          which must answer by calling `submit_contract`. Every rule is
          validated. Invalid rules are dropped and counted, unknown citation
          ids are removed, and a column left with no valid rule gets the
          offline rules for that column, marked as a fallback.
"""
from __future__ import annotations

import re
import time

import numpy as np

import json

from datapact.agents.contract import (KINDS, RANGE_BOUND_ALIASES, Contract, Rule, kind_help, tool_schema,
                                      validate_rule)
from datapact.rag.index import Dictionary

FAMILY_QUERIES = {
    "dtype": "Type rule numeric columns must hold numbers legacy records written as text tolerated percent",
    "null": "Null rule non-nullable columns complete blank percent nullable null share percentage points reference",
    "range": "Range rule values within documented minimum maximum bounds tolerated half a percent",
    "unit": "Unit rule median moves half again falls by a third silent unit conversion",
    "level": "Level rule allowed levels level table percent outside common levels quarter missing",
    "psi": "Distribution rule population stability index 0.25 large shift",
    "schema": "Schema rule present exact name usual position renamed reordered",
    "key": "Key rule row_id unique repeated record delivery retry half a percent duplication",
}
WORD = {"half a": 0.5, "a half": 0.5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10,
        "a quarter": 0.25, "a third": 1 / 3, "half": 0.5}
DEFAULTS = {"dtype": 0.01, "null_hard": 0.02, "null_soft": 0.03, "range": 0.005, "unit_low": 2 / 3, "unit_high": 1.5,
            "level_unknown": 0.01, "level_missing": 0.25, "psi": 0.25, "key": 0.005}


def _num(word: str) -> float | None:
    w = word.strip().lower()
    if w in WORD:
        return WORD[w]
    try:
        return float(w)
    except ValueError:
        return None


def _find(text: str, pattern: str, scale: float = 1.0) -> float | None:
    m = re.search(pattern, text, re.I)
    if not m:
        return None
    v = _num(m.group(1))
    return None if v is None else v * scale



def lift_params(r: dict) -> dict:
    """Accept the shapes free models actually send for a rule's parameters.

    The first live run (2026-12-05) proposed 97 rules and every one was rejected as "missing" its
    parameters. Models put them at the top level of the rule or send `params` as a JSON string;
    both are moved into `params` here, and nothing else about the rule is changed."""
    if not isinstance(r, dict):
        return r
    p = r.get("params")
    if isinstance(p, str):
        try:
            p = json.loads(p)
        except ValueError:
            p = {}
    p = dict(p) if isinstance(p, dict) else {}
    for name in KINDS.get(r.get("kind"), {}):
        if p.get(name) in (None, "") and r.get(name) not in (None, ""):
            p[name] = r[name]
    return {**r, "params": p}


def unalias_range(r: dict) -> dict:
    """Map lower_bound / upper_bound (schema variant) back to the internal min / max, wherever the model put them."""
    p = r.get("params") if isinstance(r.get("params"), dict) else {}
    p = dict(p)
    for alias, name in RANGE_BOUND_ALIASES.items():
        for src in (p, r):
            if src.get(alias) not in (None, "") and p.get(name) in (None, ""):
                p[name] = src[alias]
        p.pop(alias, None)
    return {**{k: v for k, v in r.items() if k not in RANGE_BOUND_ALIASES}, "params": p}


class Drafter:
    name = "rule_drafter"

    def __init__(self, llm, dictionary: Dictionary, ref, distinct_bounds: bool = False):
        self.llm, self.d, self.ref = llm, dictionary, ref
        self.distinct_bounds = distinct_bounds   # schema variant: range bounds named lower_bound / upper_bound

    # ------------------------------------------------------- retrieval
    def column_facts(self) -> dict[str, dict]:
        facts, order = {}, 0
        for c in self.d.chunks:
            if c.kind == "table_row" and "Kind =" in c.text and c.column:
                kv = dict(re.findall(r"(\w+) = ([^;)]+)", c.text))
                facts[c.column] = {"kind": kv.get("Kind", "").strip(), "dtype": kv.get("Type", "").strip(),
                                   "min": _num(kv.get("Minimum", "-")), "max": _num(kv.get("Maximum", "-")),
                                   "nullable": kv.get("Nullable", "no").strip() == "yes", "position": order,
                                   "table_chunk": c.id}
                order += 1
        for c in self.d.chunks:
            if c.kind == "table_row" and "Allowed levels =" in c.text and c.column in facts:
                raw = c.text.split("Allowed levels =", 1)[1].rstrip(") ")
                facts[c.column]["levels"] = [lv.strip().replace("- ", "-") for lv in raw.split(",") if lv.strip()]
                facts[c.column]["level_chunk"] = c.id
        for col in facts:
            hits = self.d.search(f"{col} description meaning unit", k=3, column=col)
            facts[col]["context_chunks"] = [h.id for h, _ in hits]
        return facts

    def family_chunks(self) -> dict[str, tuple[str, str]]:
        out = {}
        for fam, q in FAMILY_QUERIES.items():
            hit = self.d.search(q, k=1)[0][0]
            out[fam] = (hit.id, hit.text)
        return out

    def tolerances(self, fam: dict) -> dict:
        t = {}
        t["dtype"] = (_find(fam["dtype"][1], r"up to (\w+(?: a)?) percent", 0.01), fam["dtype"][0])
        t["null_hard"] = (_find(fam["null"][1], r"more than (\w+) percent blank", 0.01), fam["null"][0])
        t["null_soft"] = (_find(fam["null"][1], r"within (\w+) percentage points", 0.01), fam["null"][0])
        t["range"] = (_find(fam["range"][1], r"up to (half a|\w+) percent", 0.01), fam["range"][0])
        hi = _find(fam["unit"][1], r"more than (half|a third|a quarter|\w+) again")
        lo = _find(fam["unit"][1], r"falls by (a third|a quarter|half|\w+)")
        t["unit_high"] = (None if hi is None else 1 + hi, fam["unit"][0])
        t["unit_low"] = (None if lo is None else 1 - lo, fam["unit"][0])
        t["level_unknown"] = (_find(fam["level"][1], r"at most (\w+) percent of values", 0.01), fam["level"][0])
        t["level_missing"] = (_find(fam["level"][1], r"more than (a quarter|a third|half|\w+) of the levels"), fam["level"][0])
        t["psi"] = (_find(fam["psi"][1], r"above ([0-9.]+)"), fam["psi"][0])
        t["key"] = (_find(fam["key"][1], r"up to (half a|\w+) percent", 0.01), fam["key"][0])
        return {k: (v if v is not None else DEFAULTS[k], cid if v is not None else None) for k, (v, cid) in t.items()}

    # ------------------------------------------------------- offline drafting
    def _offline_rules(self, col: str, f: dict, tol: dict, fam: dict) -> list[Rule]:
        def cite(*ids):
            return [i for i in ids if i]

        def why(key, text):
            return text if tol[key][1] else f"{text} (tolerance not found in the dictionary; default {tol[key][0]})"

        rules = [Rule(f"{col}:present", col, "present", {"position": f["position"]},
                      cite(f["table_chunk"], fam["schema"][0]), "Schema rule: exact name and usual position.")]
        cref = self.ref.cols.get(col)
        if f["kind"] == "key":
            rules.append(Rule(f"{col}:unique", col, "unique", {"max_duplicate_rate": tol["key"][0]},
                              cite(f["table_chunk"], tol["key"][1]), why("key", "Key rule: repeated records tolerated only up to the stated share.")))
            return rules
        rules.append(Rule(f"{col}:dtype", col, "dtype", {"dtype": f["dtype"], "max_mismatch": tol["dtype"][0]},
                          cite(f["table_chunk"], tol["dtype"][1]), why("dtype", f"Column table gives type {f['dtype']}.")))
        if f["nullable"] and cref is not None:
            mx = round(cref.null_rate + tol["null_soft"][0], 4)
            rules.append(Rule(f"{col}:nulls", col, "max_null_rate", {"max": mx}, cite(f["table_chunk"], tol["null_soft"][1]),
                              why("null_soft", f"Nullable; reference null share {cref.null_rate:.3f} plus the stated margin.")))
        else:
            rules.append(Rule(f"{col}:nulls", col, "max_null_rate", {"max": tol["null_hard"][0]},
                              cite(f["table_chunk"], tol["null_hard"][1]), why("null_hard", "Not nullable.")))
        if f["kind"] == "numeric":
            rules.append(Rule(f"{col}:range", col, "range", {"min": f["min"], "max": f["max"],
                              "max_violation_rate": tol["range"][0]}, cite(f["table_chunk"], tol["range"][1]),
                              why("range", f"Documented bounds {f['min']} to {f['max']}.")))
            med = float(np.median(cref.values)) if cref is not None and cref.values is not None else 0.0
            if med > 0:
                rules.append(Rule(f"{col}:unit", col, "median_ratio", {"low": round(tol["unit_low"][0], 4),
                                  "high": round(tol["unit_high"][0], 4)}, cite(tol["unit_high"][1], *f["context_chunks"][:1]),
                                  why("unit_high", f"Unit rule against reference median {med:g}.")))
        else:
            if f.get("levels"):
                rules.append(Rule(f"{col}:levels", col, "allowed_levels", {"levels": f["levels"],
                                  "max_unknown_rate": tol["level_unknown"][0]}, cite(f.get("level_chunk"), tol["level_unknown"][1]),
                                  why("level_unknown", "Allowed levels from the level table.")))
            rules.append(Rule(f"{col}:coverage", col, "level_coverage", {"max_missing_common": tol["level_missing"][0]},
                              cite(tol["level_missing"][1]), why("level_missing", "Level rule: keep most common levels.")))
        rules.append(Rule(f"{col}:psi", col, "psi_max", {"max": tol["psi"][0]}, cite(tol["psi"][1]),
                          why("psi", "Distribution rule.")))
        return rules

    # ------------------------------------------------------- llm drafting
    def _llm_rules(self, cols: list[str], facts: dict, fam: dict) -> tuple[list[Rule], dict]:
        lines = ["Shared quality rules from the dictionary:"]
        lines += [f"[{cid}] {text}" for cid, text in {v[0]: v[1] for v in fam.values()}.items()]
        lines.append("\nColumns to cover (passages retrieved for each, then reference statistics):")
        for col in cols:
            f = facts[col]
            ids = [f["table_chunk"]] + ([f["level_chunk"]] if f.get("level_chunk") else []) + f["context_chunks"][:2]
            lines.append(f"\n## {col} (position {f['position']})")
            for cid in dict.fromkeys(ids):
                ch = self.d.get(cid)
                text = ch.text if ch.kind == "text" or "Allowed levels" not in ch.text else \
                    ch.text[:160] + " ... (full level list in this chunk; use levels='cited')"
                lines.append(f"[{cid}] {text}")
            cref = self.ref.cols.get(col)
            if cref is not None:
                stat = f"reference null share {cref.null_rate:.3f}"
                if cref.values is not None:
                    stat += f", median {float(np.median(cref.values)):g}"
                if cref.level_p:
                    stat += f", {len(cref.level_p)} levels, top level share {max(cref.level_p.values()):.2f}"
                lines.append(f"Reference statistics: {stat}")
        system = ("You write data contracts. Draft rules only from the dictionary passages you are given, and cite "
                  "the chunk ids each rule relies on. Use the tolerances the dictionary states. Rule kinds: "
                  + "; ".join(f"{k}: {v}" for k, v in kind_help(self.distinct_bounds).items())
                  + ". Shares are fractions (0.005 means half a percent). Call submit_contract once with every rule.")
        res = self.llm.call_tool(system, "\n".join(lines), tool_schema(self.distinct_bounds), max_tokens=6000)
        stats = {"served_model": res.served_model, "seconds": res.seconds, "error": res.error, "proposed": 0,
                 "invalid": [], "dropped_citations": 0}
        rules = []
        if not res.arguments:
            return rules, stats
        raw = res.arguments.get("rules", []) if isinstance(res.arguments, dict) else []
        stats["proposed"] = len(raw)
        stats["raw_sample"] = json.dumps(raw[:3], default=str)[:1500]
        for i, r in enumerate(raw):
            if self.distinct_bounds and isinstance(r, dict) and r.get("kind") == "range":
                r = unalias_range(r)
            r = lift_params(r)
            try:
                rule = validate_rule(r, source="llm", known_columns=set(cols))
            except (ValueError, TypeError) as e:
                stats["invalid"].append(f"{r.get('column')}:{r.get('kind')}: {e}"[:200])
                continue
            good = [c for c in rule.citations if self.d.get(c)]
            stats["dropped_citations"] += len(rule.citations) - len(good)
            rule.citations = good
            if rule.kind == "allowed_levels" and rule.params["levels"] == "cited":
                lv = next((facts[rule.column].get("levels") for c in good if c == facts[rule.column].get("level_chunk")), None)
                lv = lv or facts[rule.column].get("levels")
                if not lv:
                    stats["invalid"].append(f"{rule.column}:allowed_levels: 'cited' but no level row cited")
                    continue
                rule.params["levels"] = lv
            rule.id = f"{rule.column}:{rule.kind}:{i}"
            rules.append(rule)
        return rules, stats

    # ------------------------------------------------------- entry point
    def run(self) -> Contract:
        t0 = time.time()
        facts = self.column_facts()
        fam = self.family_chunks()
        tol = self.tolerances(fam)
        meta = {"agent": self.name, "llm": self.llm.info(), "dictionary": str(self.d.pdf.name),
                "columns": list(facts), "tolerances": {k: v[0] for k, v in tol.items()},
                "tolerances_found_in_text": {k: bool(v[1]) for k, v in tol.items()}}
        rules: list[Rule] = []
        if self.llm.offline:
            for col, f in facts.items():
                rules += self._offline_rules(col, f, tol, fam)
        else:
            cols = list(facts)
            groups = [cols[: len(cols) // 2], cols[len(cols) // 2:]]
            meta["llm_calls"] = []
            fallback = []
            for g in groups:
                got, stats = self._llm_rules(g, facts, fam)
                meta["llm_calls"].append({**stats, "columns": g, "accepted": len(got)})
                covered = {r.column for r in got}
                for col in g:
                    if col not in covered:
                        fallback.append(col)
                        for r in self._offline_rules(col, facts[col], tol, fam):
                            r.source = "offline-fallback"
                            got.append(r)
                rules += got
            meta["fallback_columns"] = fallback
            meta["llm"] = self.llm.info()
        meta["n_rules"] = len(rules)
        meta["seconds"] = round(time.time() - t0, 2)
        return Contract(rules, meta)
