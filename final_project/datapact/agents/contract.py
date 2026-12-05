"""The data contract: typed rules with bounds, tolerances and citations.

A rule has a kind from a closed set, parameters checked against that kind,
and the ids of the data-dictionary chunks that justify it. Anything an LLM
proposes passes through `validate_rule` before the Tester sees it, so a
hallucinated rule kind or a missing bound is rejected, not executed.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

KINDS: dict[str, dict] = {
    # kind: {param: (type, required)}
    "present": {"position": (int, True)},
    "dtype": {"dtype": (str, True), "max_mismatch": (float, True)},
    "max_null_rate": {"max": (float, True)},
    "range": {"min": (float, False), "max": (float, False), "max_violation_rate": (float, True)},
    "allowed_levels": {"levels": (list, True), "max_unknown_rate": (float, True)},
    "level_coverage": {"max_missing_common": (float, True)},
    "psi_max": {"max": (float, True)},
    "median_ratio": {"low": (float, True), "high": (float, True)},
    "unique": {"max_duplicate_rate": (float, True)},
}

SHARES = {"dtype": "max_mismatch", "max_null_rate": "max", "range": "max_violation_rate",
          "allowed_levels": "max_unknown_rate", "level_coverage": "max_missing_common", "unique": "max_duplicate_rate"}

KIND_HELP = {
    "present": "the column exists under this exact name at this 0-based position",
    "dtype": "share of non-null values of the wrong type ('int' or 'str') is at most max_mismatch",
    "max_null_rate": "share of nulls is at most max",
    "range": "share of numeric values outside [min, max] is at most max_violation_rate",
    "allowed_levels": "share of non-null values outside levels is at most max_unknown_rate; levels may be the string "
                      "'cited' to take them from the cited level-table row",
    "level_coverage": "share of common reference levels (>=1% of reference) missing from the batch is at most max_missing_common",
    "psi_max": "population stability index against the reference is at most max",
    "median_ratio": "batch median / reference median lies within [low, high]",
    "unique": "share of rows whose value repeats an earlier row is at most max_duplicate_rate (key columns)",
}


@dataclass
class Rule:
    id: str
    column: str
    kind: str
    params: dict
    citations: list[str] = field(default_factory=list)
    rationale: str = ""
    source: str = "offline"          # "offline", "llm" or "user"

    def describe(self) -> str:
        p = self.params
        return {
            "present": lambda: f"'{self.column}' is present at position {p['position']}",
            "dtype": lambda: f"'{self.column}' holds {p['dtype']} values (at most {p['max_mismatch']:.1%} of another type)",
            "max_null_rate": lambda: f"'{self.column}' is at most {p['max']:.1%} null",
            "range": lambda: f"'{self.column}' stays within [{p.get('min')}, {p.get('max')}] "
                             f"(at most {p['max_violation_rate']:.1%} outside)",
            "allowed_levels": lambda: f"'{self.column}' uses only its {len(p['levels'])} allowed levels "
                                      f"(at most {p['max_unknown_rate']:.1%} other)",
            "level_coverage": lambda: f"'{self.column}' keeps its common levels (at most {p['max_missing_common']:.0%} missing)",
            "psi_max": lambda: f"'{self.column}' has PSI at most {p['max']} against the reference",
            "median_ratio": lambda: f"'{self.column}' median stays within {p['low']:.2f}x-{p['high']:.2f}x of the reference",
            "unique": lambda: f"'{self.column}' repeats at most {p['max_duplicate_rate']:.1%} of rows",
        }[self.kind]()


@dataclass
class Contract:
    rules: list[Rule]
    meta: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps({"meta": self.meta, "rules": [asdict(r) for r in self.rules]}, indent=2)

    @staticmethod
    def from_json(text: str) -> "Contract":
        d = json.loads(text)
        return Contract([validate_rule(r, source=r.get("source", "user")) for r in d["rules"]], d.get("meta", {}))

    def by_column(self) -> dict[str, list[Rule]]:
        out: dict[str, list[Rule]] = {}
        for r in self.rules:
            out.setdefault(r.column, []).append(r)
        return out


def validate_rule(d: dict, source: str = "llm", known_columns: set | None = None) -> Rule:
    kind = d.get("kind")
    if kind not in KINDS:
        raise ValueError(f"unknown rule kind {kind!r}")
    col = d.get("column")
    if not isinstance(col, str) or not col:
        raise ValueError("rule has no column")
    if known_columns is not None and col not in known_columns:
        raise ValueError(f"column {col!r} is not in the dictionary")
    params = dict(d.get("params") or {})
    clean = {}
    for name, (typ, required) in KINDS[kind].items():
        v = params.get(name)
        if v is None or v == "":
            if required:
                raise ValueError(f"{kind} rule on {col} is missing {name}")
            clean[name] = None
            continue
        if typ is float:
            v = float(v)
            if SHARES.get(kind) == name and not 0 <= v <= 1:
                raise ValueError(f"{name}={v} is not a share between 0 and 1")
        elif typ is int:
            v = int(v)
        elif typ is list:
            if v == "cited":
                clean[name] = "cited"
                continue
            if not isinstance(v, list) or not v:
                raise ValueError(f"{name} must be a non-empty list")
            v = [str(x) for x in v]
        elif typ is str:
            v = str(v)
        clean[name] = v
    if kind == "range" and clean.get("min") is None and clean.get("max") is None:
        raise ValueError("range rule needs min or max")
    if kind == "median_ratio" and not clean["low"] < 1 < clean["high"]:
        raise ValueError("median_ratio needs low < 1 < high")
    if kind == "dtype" and clean["dtype"] not in ("int", "str"):
        raise ValueError("dtype must be 'int' or 'str'")
    rid = str(d.get("id") or f"{col}:{kind}")
    cites = [str(c) for c in (d.get("citations") or [])]
    return Rule(rid, col, kind, clean, cites, str(d.get("rationale", ""))[:500], source)


# Schema variant for the overloaded-name experiment: in the default schema `max` is a value bound in
# range rules but a share in max_null_rate and psi_max. With distinct_bounds=True the model sees the
# range bounds as lower_bound / upper_bound, and they are mapped back to min / max before validation.
RANGE_BOUND_ALIASES = {"lower_bound": "min", "upper_bound": "max"}


def kind_help(distinct_bounds: bool = False) -> dict:
    if not distinct_bounds:
        return KIND_HELP
    return {**KIND_HELP, "range": "share of numeric values outside [lower_bound, upper_bound] is at most max_violation_rate"}


def _param_properties(distinct_bounds: bool = False) -> dict:
    """JSON-schema properties for every parameter of every rule kind, with the kinds that use each."""
    json_type = {int: "integer", float: "number", str: "string"}
    to_alias = {v: k for k, v in RANGE_BOUND_ALIASES.items()}
    props: dict[str, dict] = {}
    for kind, params in KINDS.items():
        for name, (typ, _req) in params.items():
            if distinct_bounds and kind == "range" and name in to_alias:
                name = to_alias[name]
            p = props.setdefault(name, {"used_by": []})
            p["used_by"].append(kind)
            if typ is list:
                p["anyOf"] = [{"type": "array", "items": {"type": "string"}}, {"type": "string", "enum": ["cited"]}]
            else:
                p["type"] = json_type[typ]
    return {name: {**{k: v for k, v in p.items() if k != "used_by"},
                   "description": f"used by: {', '.join(p['used_by'])}"} for name, p in props.items()}


def tool_schema(distinct_bounds: bool = False) -> dict:
    """JSON schema of the submit_contract tool the LLM drafter must call."""
    return {
        "name": "submit_contract",
        "description": "Submit the data-contract rules for the given columns. Every rule must cite the chunk ids "
                       "it relies on.",
        "parameters": {
            "type": "object",
            "properties": {"rules": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "column": {"type": "string"},
                    "kind": {"type": "string", "enum": list(KINDS)},
                    # Every parameter name is listed. With no properties declared, constrained tool-calling
                    # can only emit {} here, which is what the first live run got for all 97 rules.
                    "params": {"type": "object",
                               "description": "; ".join(f"{k}: {v}" for k, v in kind_help(distinct_bounds).items()),
                               "properties": _param_properties(distinct_bounds)},
                    "citations": {"type": "array", "items": {"type": "string"}},
                    "rationale": {"type": "string"},
                },
                "required": ["column", "kind", "params", "citations"],
            }}},
            "required": ["rules"],
        },
    }
