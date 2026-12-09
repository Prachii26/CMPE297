"""Agent layer: RAG parsing, contract validation, the four agents, and the offline pipeline."""
import pytest

from datapact import schema
from datapact.agents import pipeline
from datapact.agents.contract import validate_rule
from datapact.agents.drafter import Drafter
from datapact.agents.llm import OfflineLLM
from datapact.agents.profiler import reference
from datapact.agents.tester import Tester
from datapact.rag.index import load


@pytest.fixture(scope="module")
def d():
    return load()


@pytest.fixture(scope="module")
def contract(d):
    return Drafter(OfflineLLM(), d, reference()).run()


def test_pdf_has_text_and_table_chunks(d):
    kinds = {c.kind for c in d.chunks}
    assert kinds == {"text", "table_row"}
    assert sum(c.kind == "table_row" for c in d.chunks) == len(schema.ORDER) + len(schema.CATEGORICAL)


def test_drafter_reads_bounds_and_levels_from_the_pdf(d):
    facts = Drafter(OfflineLLM(), d, reference()).column_facts()
    for c in schema.NUMERIC:
        assert (facts[c]["min"], facts[c]["max"]) == (schema.BY_NAME[c].low, schema.BY_NAME[c].high)
    for c in schema.CATEGORICAL:
        assert facts[c]["levels"] == list(schema.BY_NAME[c].levels)


def test_every_tolerance_found_in_text_and_every_rule_cited(contract):
    assert all(contract.meta["tolerances_found_in_text"].values())
    assert all(r.citations for r in contract.rules)


def test_grounded_accepts_real_quotes_and_rejects_edited_ones(d):
    assert d.grounded("A value above 0.25 is a large shift", 4)
    assert not d.grounded("A value above 0.35 is a large shift", 4)
    assert not d.grounded("A value above 0.25 is a large shift", 1)     # right text, wrong page


@pytest.mark.parametrize("bad", [
    {"column": "age", "kind": "teleport", "params": {}},
    {"column": "age", "kind": "range", "params": {"max_violation_rate": 0.01}},            # no bounds
    {"column": "age", "kind": "max_null_rate", "params": {"max": 4}},                       # not a share
    {"column": "age", "kind": "median_ratio", "params": {"low": 1.2, "high": 2}},           # excludes 1
    {"column": "nope", "kind": "psi_max", "params": {"max": 0.25}},
])
def test_invalid_llm_rules_are_rejected(bad):
    with pytest.raises(ValueError):
        validate_rule(bad, known_columns=set(schema.ORDER))


def test_clean_batch_mostly_passes_and_defects_fail(contract):
    frame, truth = pipeline.demo_batch(defects=())
    res = Tester(reference()).run(frame, contract)
    assert res["n_failed"] <= 2                         # a skewed clean batch may trip a PSI rule
    frame, truth = pipeline.demo_batch(defects=(("age", "unit_change", "obvious"),
                                                ("occupation", "null_burst", "obvious")))
    res = Tester(reference()).run(frame, contract)
    assert {"age", "occupation"} <= set(res["failed_columns"])


def test_rename_is_attributed_to_the_new_column(contract):
    frame, _ = pipeline.demo_batch(defects=())
    frame = frame.rename(columns={"age": "AGE"})
    res = Tester(reference()).run(frame, contract)
    assert "AGE" in res["failed_columns"]


def test_offline_pipeline_end_to_end(contract):
    frame, truth = pipeline.demo_batch(defects=(("age", "unit_change", "obvious"),))
    rep = pipeline.run(frame, llm=OfflineLLM(), contract=contract, save=False)
    assert rep["llm"]["model"] == "offline-deterministic-v1"
    assert [s["step"] for s in rep["trace"]] == ["profiler", "tester", "explainer"]
    assert "age" in rep["summary"]["both"]
    ex = rep["explanations"]["explanations"]
    assert ex and all(e["citations"] for e in ex)
    d = load()
    for e in ex:
        for c in e["citations"]:
            assert d.grounded(c["quote"], c["page"]), c


def test_heuristic_judge_catches_the_planted_flaws(d):
    import json
    from pathlib import Path
    from datapact.evaluate import heuristic_judge
    items = json.loads((Path(__file__).resolve().parent.parent / "eval" / "judge_set.json").read_text(encoding="utf-8"))["items"]
    by_id = {it["id"]: heuristic_judge(it, d) for it in items}
    assert by_id["hand-fabricated-quote"]["criteria"]["supported"] is False
    assert by_id["hand-wrong-page"]["criteria"]["supported"] is False
    assert by_id["hand-wrong-number"]["criteria"]["number"] is False
    assert by_id["hand-jargon"]["criteria"]["plain"] is False
    assert by_id["hand-good-paraphrase-1"]["verdict"] == "pass"


def test_grounding_rejects_quotes_cut_inside_a_number(d):
    assert d.grounded("the largest value in the source is 4356", 3)
    assert not d.grounded("the largest value in the source is 435", 3)
    assert not d.grounded("age | numeric | int | years | 17 | 9", 1)
    assert d.grounded("age | numeric | int | years | 17 | 90 | no", 1)


def test_grounding_accepts_formatting_variants_but_not_altered_words(d):
    assert d.grounded("an upstream export has changed the column’s type.", 4)   # curly apostrophe, lower-case start
    assert not d.grounded("A value above 0.20 is a large shift", 4)
    assert not d.grounded("Private and private are the same values.", 4)


def test_dtype_cause_follows_the_expected_type():
    from datapact.agents.explainer import _cause
    text_col = {"kind": "dtype", "expected": "'native-country' holds str values (at most 1.0% of another type)"}
    num_col = {"kind": "dtype", "expected": "'age' holds int values (at most 1.0% of another type)"}
    assert "numbers saved as text" not in _cause(text_col) and "arriving as numbers" in _cause(text_col)
    assert "numbers saved as text" in _cause(num_col)


def test_judge_sets_are_disjoint_and_labelled():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "eval"
    dev = json.loads((root / "judge_set.json").read_text(encoding="utf-8"))["items"]
    held = json.loads((root / "judge_set_holdout.json").read_text(encoding="utf-8"))["items"]
    assert 25 <= len(held) <= 30
    assert not {it["explanation"] for it in dev} & {it["explanation"] for it in held}
    assert {it["label"] for it in held} == {"pass", "fail"}
    assert len({it["id"] for it in dev + held}) == len(dev) + len(held)


def test_tool_schema_gives_every_rule_parameter_a_slot():
    """Regression test for the live run's empty-params failure: with no properties under `params`,
    constrained tool-calling could only send {}, and 97 then 95 proposed rules came back unusable."""
    from datapact.agents.contract import KINDS, RANGE_BOUND_ALIASES, tool_schema
    for distinct in (False, True):
        item = tool_schema(distinct_bounds=distinct)["parameters"]["properties"]["rules"]["items"]
        props = item["properties"]["params"]["properties"]
        alias = {v: k for k, v in RANGE_BOUND_ALIASES.items()}
        for kind, params in KINDS.items():
            for name in params:
                shown = alias[name] if distinct and kind == "range" and name in alias else name
                assert shown in props, (distinct, kind, name)
