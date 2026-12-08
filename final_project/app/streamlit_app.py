r"""DataPact demo app (Streamlit). Live inference on a batch you pick, upload, or break on purpose.

    .\.venv\Scripts\streamlit.exe run app\streamlit_app.py

Pages: Data · Break it (inject a defect) · Profile & drift · Predictions · Contract · Test results · Metrics
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app"))

st.set_page_config(page_title="DataPact", page_icon="🧾", layout="wide")

from datapact import batches, data, injector, schema  # noqa: E402

SEVERITIES = ["subtle", "moderate", "obvious"]


# ------------------------------------------------------------------ setup (cached)
# Everything the app reads at startup is committed to git, so a fresh clone runs with no training step.
# The reference profile and the dictionary index are rebuilt from the committed data and PDF in a few seconds.
REQUIRED = {
    "models/hgb.joblib": "trained binary model (HistGradientBoosting)",
    "models/hgb_type.joblib": "trained defect-type model (HistGradientBoosting)",
    "models/baselines.joblib": "decision threshold fixed on validation",
    "data/raw/adult.zip": "UCI Adult archive (reference profile and demo batches)",
    "data/raw/SHA256": "pinned hash of the archive",
    "docs/data_dictionary/adult_data_dictionary.pdf": "data dictionary the contract is drafted from",
    "results/metrics.json": "held-out metrics for the Metrics page",
}


@st.cache_resource(show_spinner="Loading the trained models...")
def artifact_problems() -> list[str]:
    """Return what is missing or unusable. Empty means the app can run on the committed models."""
    import warnings

    from sklearn.exceptions import InconsistentVersionWarning

    missing = [f"`{p}`: {what}" for p, what in REQUIRED.items() if not (ROOT / p).exists()]
    if missing:
        return [f"Missing {m}" for m in missing]
    from datapact.agents import profiler
    try:
        with warnings.catch_warnings():
            # a model pickled by another scikit-learn version can load and still score differently
            warnings.simplefilter("error", InconsistentVersionWarning)
            profiler.trained()
    except Exception as e:
        return [f"Could not load the trained models: {type(e).__name__}: {e}"]
    return []


def require_artifacts() -> None:
    problems = artifact_problems()
    if problems:
        st.error("DataPact cannot start: a required artifact is missing or unusable. The app will not fall back "
                 "to another model.\n\n- " + "\n- ".join(problems) +
                 "\n\nFrom `final_project`, run `python -m datapact.run_all` to rebuild the models, or restore "
                 "them from git with `git checkout -- models`.")
        st.stop()


@st.cache_resource
def pools():
    return batches.make_pools(data.load_adult())


@st.cache_resource
def llm_client():
    from datapact.agents.llm import get_llm
    return get_llm()


@st.cache_resource
def dictionary(pdf_bytes: bytes | None):
    from datapact.rag import index
    if pdf_bytes is None:
        return index.load()
    path = ROOT / "runs" / "uploaded_dictionary.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pdf_bytes)
    return index.Dictionary(path)


def run_pipeline():
    from datapact.agents import pipeline
    from datapact.agents.contract import Contract
    s = st.session_state
    d = dictionary(s.get("pdf_bytes"))
    if s.get("contract") is None:
        from datapact.agents.profiler import reference
        s.contract = pipeline.contract_for(llm_client(), d, reference(), save=not s.get("pdf_bytes"))
    rep = pipeline.run(s.frame, llm=llm_client(), contract=s.contract, save=False,
                       pdf=str(d.pdf) if s.get("pdf_bytes") else None)
    s.report = rep
    return rep


def new_batch(seed: int, n: int | None = None):
    rng = np.random.default_rng(seed)
    b = batches.sample_batch(pools()["val"], rng, f"demo{seed}", "val")
    frame = b.frame if n is None else b.frame.sample(n=min(n, len(b.frame)), random_state=seed).reset_index(drop=True)
    st.session_state.base = frame.copy()
    st.session_state.frame = frame.copy()
    st.session_state.injected = []
    st.session_state.report = None


# ------------------------------------------------------------------ sidebar
require_artifacts()
s = st.session_state
if "frame" not in s:
    new_batch(seed=7)
st.sidebar.title("DataPact")
st.sidebar.caption("Profile a batch, predict broken columns, draft a contract, test it, explain the failures.")
page = st.sidebar.radio("Page", ["Data", "Break it", "Profile & drift", "Predictions", "Contract", "Test results",
                                 "Metrics"])
info = llm_client().info()
st.sidebar.markdown(f"**LLM:** `{info['model']}`  \n<small>{info['provider']}</small>", unsafe_allow_html=True)
st.sidebar.markdown(f"**Batch:** {len(s.frame):,} rows · {len(s.frame.columns)} columns")
if s.get("injected"):
    st.sidebar.markdown("**Planted defects:**  \n" + "  \n".join(f"- {c}: {d} ({v})" for c, d, v in s.injected))
if s.get("report") is None:
    run_pipeline()
rep = s.report


# ------------------------------------------------------------------ pages
if page == "Data":
    st.header("Data and documentation")
    st.write("DataPact checks a batch of the census income feed against a reference sample and the feed's data "
             "dictionary. Pick a fresh batch, or upload your own batch of the same feed.")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Batch")
        seed = st.number_input("Sample a fresh batch (seed)", min_value=0, max_value=10_000, value=7, step=1)
        if st.button("Draw this batch"):
            new_batch(int(seed))
            run_pipeline()
            st.rerun()
        up = st.file_uploader("...or upload a CSV with the same 16 columns", type=["csv"])
        if up is not None and st.button("Use uploaded CSV"):
            df = pd.read_csv(up)
            missing = [c for c in schema.ORDER if c not in df.columns]
            if len(missing) > 3:
                st.error(f"This does not look like the census feed: missing {missing[:6]}")
            else:
                df = df.astype(object).where(df.notna(), None)
                s.base, s.frame, s.injected = df.copy(), df.copy(), []
                run_pipeline()
                st.rerun()
    with c2:
        st.subheader("Data dictionary")
        st.write("Bundled: `docs/data_dictionary/adult_data_dictionary.pdf` (prose plus two tables).")
        pdf = st.file_uploader("Upload a different dictionary PDF", type=["pdf"])
        if pdf is not None and st.button("Use uploaded PDF"):
            s.pdf_bytes = pdf.getvalue()
            s.contract = None
            run_pipeline()
            st.rerun()
        d = dictionary(s.get("pdf_bytes"))
        kinds = pd.Series([c.kind for c in d.chunks]).value_counts().to_dict()
        st.metric("Parsed chunks", len(d.chunks), help=f"{kinds}")
    st.subheader("Preview")
    st.dataframe(s.frame.head(50), width="stretch")

elif page == "Break it":
    st.header("Break it: inject a defect and watch DataPact catch it (or not)")
    st.write("Choose a column, a defect and a severity. The defect is planted in the current batch, and the whole "
             "pipeline runs again: profile, model, contract, explanation.")
    c1, c2, c3 = st.columns(3)
    defect = c2.selectbox("Defect", injector.DEFECTS, index=injector.DEFECTS.index("unit_change"))
    cols = [c for c in schema.ORDER if injector.applicable(defect, c) and c in s.frame.columns]
    col = c1.selectbox("Column", cols, index=min(1, len(cols) - 1))
    sev = c3.select_slider("Severity", SEVERITIES, value="moderate")
    b1, b2, _ = st.columns([1, 1, 4])
    before = {c["column"]: c for c in rep["profile"]["columns"]}
    if b1.button("Inject", type="primary"):
        rng = np.random.default_rng(len(s.injected) + 17)
        frame = s.frame.copy()
        if defect == "duplicate_explosion":
            frame = injector.duplicate_explosion(frame, col, sev, rng)["frame"]
        elif defect == "schema_edit":
            new, _ = injector.schema_edit_rename(frame, col, rng)
            frame = frame.rename(columns={col: new})
            col = new
        else:
            r = getattr(injector, defect)(frame, col, sev, rng)
            if r is None:
                st.warning("That defect does not apply to this column in this batch.")
        s.frame = frame
        s.injected = s.injected + [(col, defect, sev)]
        s.last_before = before
        run_pipeline()
        st.rerun()
    if b2.button("Reset batch"):
        s.frame, s.injected = s.base.copy(), []
        run_pipeline()
        st.rerun()

    if s.injected:
        col, defect, sev = s.injected[-1]
        now = {c["column"]: c for c in rep["profile"]["columns"]}
        prev = s.get("last_before", {}).get(col)
        cur = now.get(col)
        rule_fail = [r for r in rep["tests"]["results"] if r["attributed_to"] == col and r["passed"] is False]
        st.subheader(f"Result for '{col}' ({defect.replace('_', ' ')}, {sev})")
        k1, k2, k3, k4 = st.columns(4)
        if cur:
            k1.metric("Model score", f"{cur['p_defect']:.2f}",
                      None if not prev else f"{cur['p_defect'] - prev['p_defect']:+.2f}")
            k2.metric("Model verdict", "flagged" if cur["flagged"] else "looks clean")
            k3.metric("Predicted type", cur["predicted_type"].replace("_", " "),
                      "correct" if cur["predicted_type"] == defect and cur["flagged"] else None)
        k4.metric("Contract rules failed", len(rule_fail))
        caught_by = [n for n, ok in (("model", bool(cur and cur["flagged"])), ("contract", bool(rule_fail))) if ok]
        if caught_by:
            st.success(f"Caught by: {', '.join(caught_by)}.")
        else:
            st.error("Missed by both the model and the contract. Subtle defects often are: see the Metrics page, "
                     "'The three failure modes'.")
        for e in [e for e in rep["explanations"]["explanations"] if e["column"] == col]:
            with st.container(border=True):
                st.write(e["explanation"])
                for c in e["citations"]:
                    st.caption(f"Cited: page {c['page']}, chunk `{c['chunk_id']}`: \"{c['quote']}\"")
        if col in s.base.columns and col in s.frame.columns:
            from charts import drift_one
            st.pyplot(drift_one(s.base, s.frame, col), width="content")

elif page == "Profile & drift":
    st.header("Profile and drift against the reference")
    from charts import drift_grid
    from datapact.agents.profiler import reference
    flagged = set(rep["summary"]["model_flagged"]) | set(rep["summary"]["rule_failed_columns"])
    st.pyplot(drift_grid(s.frame, reference(), highlight=flagged), width="stretch")
    st.caption("Grey is the reference sample, blue the current batch. Red titles are columns the model or the "
               "contract flagged. PSI above 0.25 is a large shift, but a skewed healthy batch can get there too.")
    prof = pd.DataFrame([{"column": c["column"], **c["features"]} for c in rep["profile"]["columns"]])
    st.dataframe(prof.style.format({k: "{:.3f}" for k in prof.columns if k != "column"}), width="stretch",
                 hide_index=True)

elif page == "Predictions":
    st.header("Model predictions per column")
    p = pd.DataFrame([{"column": c["column"], "defect score": c["p_defect"], "flagged": c["flagged"],
                       "most likely type": c["predicted_type"].replace("_", " "),
                       "type confidence": c["type_confidence"]} for c in rep["profile"]["columns"]])
    st.caption(f"Decision threshold {rep['profile']['threshold']:.3f}, set on validation. Scores are rankings more "
               "than probabilities (see the calibration figure).")
    st.bar_chart(p.set_index("column")["defect score"], height=260)
    st.dataframe(p.sort_values("defect score", ascending=False).style.format(
        {"defect score": "{:.3f}", "type confidence": "{:.0%}"}), width="stretch", hide_index=True)

elif page == "Contract":
    st.header("Drafted data contract (editable)")
    meta = s.contract.meta
    st.caption(f"Drafted by {meta.get('llm', {}).get('model', '?')} from `{meta.get('dictionary', '?')}`: "
               f"{len(s.contract.rules)} rules, every one citing the dictionary passages it came from.")
    rows = [{"on": True, "id": r.id, "column": r.column, "kind": r.kind,
             "params": json.dumps(r.params if r.kind != "allowed_levels" else {**r.params, "levels": r.params["levels"]}),
             "citations": ", ".join(r.citations), "rationale": r.rationale} for r in s.contract.rules]
    edited = st.data_editor(pd.DataFrame(rows), width="stretch", hide_index=True, num_rows="dynamic",
                            disabled=["citations"], key="contract_editor")
    if st.button("Apply edits and re-test", type="primary"):
        from datapact.agents.contract import Contract, validate_rule
        rules, errors = [], []
        for _, r in edited.iterrows():
            if not r["on"]:
                continue
            try:
                rule = validate_rule({"id": r["id"], "column": r["column"], "kind": r["kind"],
                                      "params": json.loads(r["params"]),
                                      "citations": [c.strip() for c in str(r["citations"]).split(",") if c.strip()],
                                      "rationale": r["rationale"]}, source="user", known_columns=set(schema.ORDER))
                rules.append(rule)
            except Exception as e:  # show every bad row, keep the good ones
                errors.append(f"{r['id']}: {e}")
        if errors:
            st.error("Not applied:\n- " + "\n- ".join(errors))
        else:
            s.contract = Contract(rules, {**meta, "edited_by_user": True})
            run_pipeline()
            st.success(f"Applied {len(rules)} rules.")
    st.download_button("Download contract (JSON)", s.contract.to_json(), "datapact_contract.json", "application/json")

elif page == "Test results":
    st.header("Test results and explanations")
    t = rep["tests"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Rules run", t["n_rules"])
    c2.metric("Failed", t["n_failed"])
    c3.metric("Columns flagged by model", len(rep["summary"]["model_flagged"]))
    from datapact.rag import index
    d = dictionary(s.get("pdf_bytes"))
    for e in rep["explanations"]["explanations"]:
        icon = "🔴" if e["finding"] == "rule_failure" else "🟠"
        with st.expander(f"{icon} {e['column']}: {e['kind'].replace('_', ' ')}", expanded=True):
            st.write(e["explanation"])
            for c in e["citations"]:
                ok = d.grounded(c["quote"], c.get("page") or -1)
                st.caption(f"{'✅ grounded' if ok else '❌ not found in the PDF'} · page {c['page']} · "
                           f"`{c['chunk_id']}`: \"{c['quote']}\"")
            st.caption(f"Written by: {e['written_by']}")
    if not rep["explanations"]["explanations"]:
        st.success("Every rule passed and the model flagged nothing.")
    res = pd.DataFrame(t["results"])[["rule_id", "attributed_to", "kind", "passed", "observed", "expected"]]
    st.dataframe(res.astype(str), width="stretch", hide_index=True)

elif page == "Metrics":
    import dashboard
    dashboard.render()
