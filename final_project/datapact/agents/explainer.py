"""Explainer agent: a plain-language explanation for each failure, citing the dictionary passage it used.

Each explanation carries citations as (chunk id, page, quote). The quote is
meant to be copied word for word from the chunk. The evaluator later checks
that every quote really exists in the parsed PDF (`Dictionary.grounded`).

It explains two kinds of finding:
  rule failures   a contract rule failed (observed value vs the allowed one)
  model flags     the trained model flagged a column whose rules all passed;
                  here the evidence is statistical, and the text says so
"""
from __future__ import annotations

import re
import time

from datapact.rag.index import Dictionary

CAUSE = {
    "present": "The column was renamed or moved upstream, so anything that reads it by name or position will break.",
    "dtype": "An upstream export changed how values are written, for example numbers saved as text.",
    "max_null_rate": "Records are arriving with this field blank, which usually points at a broken join or a feed outage.",
    "range": "Some values fall outside the documented bounds; either the source changed or the values are corrupted.",
    "allowed_levels": "Values appear that are not in the documented list, often a casing change or a new code mapping.",
    "level_coverage": "Common categories have disappeared, which usually means a mapping step merged or dropped them.",
    "psi_max": "The mix of values has moved a long way from the reference, even if each value is individually legal.",
    "median_ratio": "The typical value has jumped by a large factor, the signature of a silent unit conversion.",
    "unique": "Records are repeated, which inflates counts and biases every average computed from this batch.",
}
# The type rule fails in two directions. The original template always blamed "numbers saved as text",
# which is backwards for a text column that starts holding numbers (found while labelling the held-out
# judge set; this fix postdates that evaluation, see results/judge_validation_locked.json).
DTYPE_CAUSE = {
    "numeric": "An upstream export changed how values are written, for example numbers saved as text.",
    "text": "Values that should be text labels are arriving as numbers, which usually means codes were exported "
            "in place of labels or another column's values landed here.",
}


def _cause(r: dict) -> str:
    if r["kind"] == "dtype":
        m = re.search(r"holds (\w+) values", str(r.get("expected", "")))
        return DTYPE_CAUSE["text" if m and m.group(1) == "str" else "numeric"]
    return CAUSE[r["kind"]]


TYPE_WORDS = {"type_drift": "a change in value format or type", "null_burst": "a rise in missing values",
              "unit_change": "a silent change of units", "range_violation": "values outside the documented bounds",
              "cardinality_collapse": "lost categories", "distribution_shift": "a shift in the distribution",
              "duplicate_explosion": "duplicated records", "schema_edit": "a renamed or swapped column"}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 20]


def _best_quote(text: str, keywords: list[str]) -> str:
    sents = _sentences(text) or [text[:200]]
    scored = sorted(sents, key=lambda s: -sum(k.lower() in s.lower() for k in keywords))
    return scored[0]


KEYWORDS = {"present": ["name", "position"], "dtype": ["text", "type", "percent"], "max_null_rate": ["blank", "null", "percent"],
            "range": ["bound", "outside", "percent", "minimum"], "allowed_levels": ["levels", "percent", "list"],
            "level_coverage": ["common levels", "quarter", "missing"], "psi_max": ["0.25", "large shift"],
            "median_ratio": ["median", "unit"], "unique": ["repeated", "percent", "unique"]}


class Explainer:
    name = "explainer"

    def __init__(self, llm, dictionary: Dictionary):
        self.llm, self.d = llm, dictionary

    def _citation(self, chunk_id: str, keywords: list[str]) -> dict | None:
        ch = self.d.get(chunk_id)
        if not ch:
            return None
        quote = _best_quote(ch.text, keywords) if ch.kind == "text" else ch.text.split("  (")[0]
        return {"chunk_id": ch.id, "page": ch.page, "quote": quote}

    def _offline_rule(self, r: dict) -> dict:
        cites = [c for c in (self._citation(cid, KEYWORDS[r["kind"]]) for cid in r["citations"]) if c]
        cites.sort(key=lambda c: 0 if self.d.get(c["chunk_id"]).kind == "text" else 1)   # prose rule first
        obs = r["observed"]
        obs_txt = f"{obs:.2%}" if isinstance(obs, float) and r["kind"] not in ("psi_max", "median_ratio") else str(obs)
        if r["kind"] == "median_ratio" and isinstance(obs, float):
            obs_txt = f"{obs:.2f} times the reference median"
        if r["kind"] == "psi_max" and isinstance(obs, float):
            obs_txt = f"a PSI of {obs:.2f}"
        col = r["attributed_to"]
        text = (f"Column '{col}' failed the check that {r['expected']}. In this batch the measured value is {obs_txt}. "
                f"{_cause(r)}")
        if cites:
            text += f" The data dictionary says: \"{cites[0]['quote']}\" (page {cites[0]['page']})."
        return {"finding": "rule_failure", "rule_id": r["rule_id"], "column": col, "kind": r["kind"],
                "explanation": text, "citations": cites, "written_by": "offline"}

    def _offline_flag(self, c: dict) -> dict:
        hits = self.d.search(f"{c['column']} description", k=2, column=c["column"])
        cites = [x for x in (self._citation(h.id, [c["column"]]) for h, _ in hits if h.kind == "text") if x][:1]
        f = c["features"]
        signals = sorted(((k, v) for k, v in f.items() if k in ("d_null", "psi", "type_mismatch", "out_doc", "mean_z")
                          and abs(v) > 0), key=lambda kv: -abs(kv[1]))[:2]
        sig = ", ".join(f"{k} = {v:.3f}" for k, v in signals) or "no single feature stands out"
        text = (f"No contract rule failed on '{c['column']}', but the trained model gives it a {c['p_defect']:.0%} chance "
                f"of being defective, most likely {TYPE_WORDS.get(c['predicted_type'], c['predicted_type'])}. The strongest "
                f"profile signals are {sig}. This is a statistical warning, not a rule breach, so check it before "
                "rejecting the batch.")
        if cites:
            text += f" For context, the dictionary describes the column as: \"{cites[0]['quote']}\" (page {cites[0]['page']})."
        return {"finding": "model_flag", "rule_id": None, "column": c["column"], "kind": c["predicted_type"],
                "explanation": text, "citations": cites, "written_by": "offline"}

    def _llm_batch(self, items: list[dict]) -> tuple[dict, dict]:
        tool = {"name": "submit_explanations", "description": "Submit one explanation per finding.",
                "parameters": {"type": "object", "properties": {"explanations": {"type": "array", "items": {
                    "type": "object", "properties": {
                        "finding_id": {"type": "string"},
                        "explanation": {"type": "string", "description": "2-4 plain sentences for a data owner"},
                        "citations": {"type": "array", "items": {"type": "object", "properties": {
                            "chunk_id": {"type": "string"},
                            "quote": {"type": "string", "description": "copied word for word from that chunk"}},
                            "required": ["chunk_id", "quote"]}}},
                    "required": ["finding_id", "explanation", "citations"]}}}, "required": ["explanations"]}}
        lines = []
        for i, it in enumerate(items):
            lines.append(f"\n### finding {i}\n{it['brief']}")
            for cid in it["chunks"]:
                ch = self.d.get(cid)
                if ch:
                    lines.append(f"[{ch.id}] (page {ch.page}) {ch.text[:700]}")
        system = ("You explain data-quality failures to the person who owns the data. For each finding write two to "
                  "four plain sentences: what failed, the number that shows it, and the likely cause. Support each "
                  "explanation with at least one citation whose quote is copied exactly, word for word, from one of "
                  "the passages shown for that finding. Do not invent facts that are not in the finding or passages.")
        res = self.llm.call_tool(system, "\n".join(lines), tool, max_tokens=5000)
        out = {}
        if isinstance(res.arguments, dict):
            for e in res.arguments.get("explanations", []):
                out[str(e.get("finding_id", "")).replace("finding", "").strip()] = e
        return out, {"served_model": res.served_model, "seconds": res.seconds, "error": res.error}

    def run(self, tests: dict, prof: dict | None = None, max_items: int = 12) -> dict:
        t0 = time.time()
        failed = [r for r in tests["results"] if r["passed"] is False]
        flagged_only = []
        if prof:
            failed_cols = set(tests["failed_columns"])
            flagged_only = [c for c in prof["columns"] if c["flagged"] and c["column"] not in failed_cols]
        offline = [self._offline_rule(r) for r in failed] + [self._offline_flag(c) for c in flagged_only]
        offline = offline[:max_items]
        meta = {"agent": self.name, "llm": self.llm.info()}
        if self.llm.offline or not offline:
            return {**meta, "explanations": offline, "seconds": round(time.time() - t0, 2)}
        items = []
        for e in offline:
            if e["finding"] == "rule_failure":
                r = next(x for x in failed if x["rule_id"] == e["rule_id"])
                brief = (f"Rule '{r['rule_id']}' failed on column '{e['column']}'. Expected: {r['expected']}. "
                         f"Observed: {r['observed']}.")
                chunks = r["citations"]
            else:
                c = next(x for x in flagged_only if x["column"] == e["column"])
                brief = (f"No rule failed on column '{c['column']}', but the trained model gives p={c['p_defect']:.2f} of a "
                         f"defect, most likely {c['predicted_type']}. Profile signals: {c['features']}.")
                chunks = [x["chunk_id"] for x in e["citations"]] or [h.id for h, _ in self.d.search(c["column"], k=2, column=c["column"])]
            items.append({"brief": brief, "chunks": chunks})
        got, stats = self._llm_batch(items)
        final = []
        for i, e in enumerate(offline):
            g = got.get(str(i))
            if g and g.get("explanation"):
                cites = []
                for c in g.get("citations") or []:
                    ch = self.d.get(str(c.get("chunk_id", "")))
                    cites.append({"chunk_id": str(c.get("chunk_id", "")), "page": ch.page if ch else None,
                                  "quote": str(c.get("quote", ""))})
                final.append({**e, "explanation": str(g["explanation"]), "citations": cites,
                              "written_by": stats["served_model"]})
            else:
                final.append({**e, "written_by": "offline-fallback"})
        return {**meta, "llm": self.llm.info(), "llm_call": stats, "explanations": final,
                "seconds": round(time.time() - t0, 2)}
