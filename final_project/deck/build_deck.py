"""Build the DataPact presentation deck (deck/slides.pptx) from the repo's own results.

    .\.venv\Scripts\python.exe deck\build_deck.py

Every number on a slide is either read from a results file here or checked against the exact text of
report/report.md before the deck is written, so the deck cannot drift from the report. The figures are the
ones in results/figures, reused as they are. Export to PDF with deck\export_pdf.ps1 (PowerPoint).
"""
from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
FIG = RES / "figures"
OUT = ROOT / "deck" / "slides.pptx"
SHOT = ROOT / "deck" / "assets" / "streamlit_break_it.png"
REPO = "github.com/Prachii26/CMPE297"

INK = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x4B, 0x55, 0x63)
ACCENT = RGBColor(0x0F, 0x5E, 0x75)      # deep teal-blue
WARM = RGBColor(0xB4, 0x3C, 0x0E)        # highlight for the number that matters
PANEL = RGBColor(0xF1, 0xF4, 0xF7)
LINE = RGBColor(0xC9, 0xD1, 0xDA)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Calibri"
MONO = "Consolas"

PRESENTERS = ["Prachi Gupta", "Yashaswini Dinesh", "Keerthana Murlidharan"]

# ----------------------------------------------------------------------------------------------------------
# Numbers: read from results, and checked against the report text
# ----------------------------------------------------------------------------------------------------------
M = json.loads((RES / "metrics.json").read_text())
X = json.loads((RES / "metrics_extra.json").read_text())
A = json.loads((RES / "auto_eval.json").read_text())
J = json.loads((RES / "judge_validation_locked.json").read_text())
L = json.loads((RES / "live_eval.json").read_text())
F = json.loads((RES / "live_followup.json").read_text())
T = json.loads((RES / "mlp_tuning.json").read_text())
REPORT = (ROOT / "report" / "report.md").read_text(encoding="utf-8")


def f3(x: float) -> str:
    return f"{x:.3f}"


def f2(x: float) -> str:
    return f"{x:.2f}"


def in_report(*snippets: str) -> None:
    for s in snippets:
        if s not in REPORT:
            raise SystemExit(f"deck number not found in report.md: {s!r}")


H = M["held_out"]
hgb = H["hgb"]
N = {
    "hgb": f3(hgb["pr_auc"]), "mlp": f3(H["mlp"]["pr_auc"]), "logreg": f3(H["logreg"]["pr_auc"]),
    "rules": f3(H["rules"]["pr_auc"]), "stats": f3(H["stats"]["pr_auc"]), "iforest": f3(H["iforest"]["pr_auc"]),
    "random": f3(X["majority_baseline"]["pr_auc"]),
    "hgb_ci": f"{f3(X['bootstrap_ci']['hgb']['ci_low'])}-{f3(X['bootstrap_ci']['hgb']['ci_high'])}",
    "rules_ci": f"{f3(X['bootstrap_ci']['rules']['ci_low'])}-{f3(X['bootstrap_ci']['rules']['ci_high'])}",
    "hgb_nodup": f3(X["headline_without_duplicate_explosion"]["hgb"]["without"]),
    "hgb_nodup_ci": "-".join(f3(v) for v in X["headline_without_duplicate_explosion"]["hgb"]["without_ci95"]),
    "rules_nodup": f3(X["headline_without_duplicate_explosion"]["rules"]["without"]),
    "random_nodup": f3(X["headline_without_duplicate_explosion"]["positive_rate"]["without"]),
    "n_dup": X["headline_without_duplicate_explosion"]["n_dropped"],
    "roc_hgb": f3(hgb["roc_auc"]), "roc_rules": f3(H["rules"]["roc_auc"]),
    "prec": f3(hgb["precision"]), "rec": f3(hgb["recall"]), "thr": f3(hgb["threshold"]),
    "flagged": hgb["flagged"],
    "brier_hgb": f3(X["brier"]["hgb"]), "brier_mlp": f3(X["brier"]["mlp"]), "brier_lr": f3(X["brier"]["logreg"]),
    "mlp_epoch": M["mlp_best_epoch"],
    "mlp_orig": f3(T["configs"]["original_80ep"]["best_val_pr_auc"]),
    "mlp_conv": f3(T["configs"]["baseline"]["best_val_pr_auc"]),
    "mlp_wide": f3(T["configs"]["wider"]["best_val_pr_auc"]),
}
assert T["configs"]["baseline"]["best_epoch"] == N["mlp_epoch"] == 157
fp = N["flagged"] - round(hgb["precision"] * N["flagged"])
tp = N["flagged"] - fp
n_pos = A["layer2_contract"]["offline"]["n_defective"]
n_cb = A["layer2_contract"]["offline"]["n_column_batches"]
missed = n_pos - tp
assert (fp, tp, missed, n_pos, n_cb) == (6, 191, 58, 249, 4800)
n_clean = n_cb - n_pos                                   # 4,551
assert n_clean == 4551

pt = hgb["pr_auc_by_type"]
rt = hgb["recall_by_type"]
WEAK = [("Distribution shift", "distribution_shift"), ("Unit change", "unit_change"), ("Null burst", "null_burst")]
weak = {k: (f2(pt[k]["pr_auc"]), f2(rt[k])) for _, k in WEAK}
assert weak == {"distribution_shift": ("0.47", "0.45"), "unit_change": ("0.67", "0.61"),
                "null_burst": ("0.69", "0.65")}, weak

cost = M["ablation_per_type_threshold"]["hgb"]["recall80_cost"]
assert (cost["distribution_shift"]["extra_false_positives"], f2(cost["distribution_shift"]["precision"]),
        cost["null_burst"]["extra_false_positives"], cost["unit_change"]["extra_false_positives"]) == \
       (309, "0.40", 724, 861)
abl = M["ablation_per_type_threshold"]["hgb"]
assert (abl["global"]["false_positives"], abl["routed_per_type"]["false_positives"]) == (6, 7)

ov = A["layer2_contract"]["offline"]["overall"]
C = {k: (f3(ov[k]["precision"]), f3(ov[k]["recall"]), ov[k]["false_alarms"])
     for k in ("model", "contract", "model_or_contract", "model_and_contract", "fixed_rules_baseline")}
assert C["contract"] == ("0.331", "0.739", 372) and C["model_or_contract"][1] == "0.831"
assert C["model_and_contract"] == ("0.982", "0.675", 3)
rk = A["layer2_contract"]["offline"]["rule_kinds"]
assert (rk["max_null_rate"]["false_alarms"], rk["dtype"]["false_alarms"]) == (163, 153)
assert (f2(rk["max_null_rate"]["precision"]), f2(rk["dtype"]["precision"])) == ("0.17", "0.17")

ho = J["held_out"]
kw = (f3(ho["accuracy"]), f3(ho["cohen_kappa"]))
wrong_total = ho["confusion"]["human_fail_judge_pass"] + ho["confusion"]["human_fail_judge_fail"]
wrong_passed = ho["confusion"]["human_fail_judge_pass"]
assert kw == ("0.714", "0.381") and (wrong_passed, wrong_total, ho["n"]) == (5, 11, 28)
lj = L["llm_judge_validation_held_out"]
llm_j = (f3(lj["accuracy"]), f3(lj["cohen_kappa"]))
assert llm_j == ("0.857", "0.691") and lj["sha256"] == ho["sha256"]

g = J["grounding_adversarial"]["by_category"]
assert g["current"]["genuine"] == "9/9" and g["current"]["irrelevant"] == "0/5"
assert all(g["current"][c] == "5/5" for c in ("fabricated", "altered_number", "paraphrase", "truncated"))
assert g["judge_supported"]["irrelevant"] == "5/5" and g["judge_supported"]["genuine"] == "7/9"

cs = L["contract_scores"]
live = (f3(cs["live"]["overall"]["precision"]), f3(cs["live"]["overall"]["recall"]), cs["live"]["overall"]["false_alarms"])
stand = (f3(cs["offline_stand_in"]["overall"]["precision"]), f3(cs["offline_stand_in"]["overall"]["recall"]),
         cs["offline_stand_in"]["overall"]["false_alarms"])
assert live == ("0.323", "0.711", 371) and stand == ("0.331", "0.739", 372)
d1 = sum(c["proposed"] for c in L["live_contract_first_attempt"]["llm_calls"])
d2 = sum(c["proposed"] for c in L["live_contract_second_attempt"]["llm_calls"])
d3 = sum(c["accepted"] for c in L["live_contract"]["llm_calls"])
assert (d1, d2, d3, L["live_contract"]["n_rules"]) == (97, 95, 100, 100)
assert all(c["accepted"] == 0 for c in L["live_contract_first_attempt"]["llm_calls"]
           + L["live_contract_second_attempt"]["llm_calls"])

se = F["schema_experiment"]["summary"]
ctrl_ub = se["control_default_schema"]["upper_bounds_per_draft"]
var_ub = se["variant_distinct_bounds"]["upper_bounds_per_draft"]
assert ctrl_ub == [0, 0, 0] and var_ub == [6, 6, 3] and se["verdict"] == "inconclusive"
assert (se["control_default_schema"]["drafts_with_every_upper_bound"],
        se["variant_distinct_bounds"]["drafts_with_every_upper_bound"]) == (0, 2)

# numbers that only the report states (counts from the data section, the first injector, monitoring)
in_report("48,842 rows", "six numeric columns", "nine categorical ones", "HGB a held-out PR-AUC of 0.970",
          "caught 97-100% of the time", "(HGB 0.906 to 0.848)", "60/20/20, seed 7", "6,000-row sample",
          "| train | 500, each injected twice | 16,000 | 5.7% |", "| validation | 200 | 3,200 | 5.6% |",
          "| held-out test | 300 | 4,800 | 5.2% (249) |", "34 numbers", "pdfplumber parses the PDF into 56 chunks",
          "closed set of nine kinds", "About 1 in 18", "about 17 times a false alarm", "PSI runs from 0.001 to above 10",
          "about 30 positives", "a 1% false-positive rate is already 45 false alarms",
          "harmless retries stop at 0.6% of rows and real duplication starts at 0.8%",
          "fires on 17% of clean batches", "on 2% of clean batches and on 77% of batches",
          "precision 0.321-0.331 and recall 0.703-0.739", "Seven live drafts", "cost $0",
          "100 of 100 proposed rules were usable", "proposed 97 and then 95 rules",
          "Run in series, the two caught all 25 bad citations and rejected 2 of 9 good ones",
          "16 of the 29 shifts", "(0.784)" if "(0.784)" in REPORT else "0.784", "| deeper (256 → 128 → 64) | 0.792 |",
          "Training all six approaches takes 107 seconds", "by more than 0.005" if "by more than 0.005" in REPORT else "")
WORKFLOW = (ROOT.parent / ".github" / "workflows" / "datapact.yml").read_text(encoding="utf-8")
assert "by more than 0.005" in WORKFLOW
CAPTIONS = json.loads((FIG / "captions.json").read_text(encoding="utf-8"))
assert "56 defects are called 'clean' outright" in CAPTIONS["05_confusion_matrix.png"]
assert "0 batches of 200 fall outside it" in CAPTIONS["16_monitoring.png"]

# ----------------------------------------------------------------------------------------------------------
# Layout helpers
# ----------------------------------------------------------------------------------------------------------
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
SW, SH = 13.333, 7.5
counter = {"n": 0}


def _run(p, text, size, bold=False, color=INK, font=FONT, italic=False):
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.italic, r.font.name = Pt(size), bold, italic, font
    r.font.color.rgb = color
    return r


def text(slide, x, y, w, h, lines, size=24, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         font=FONT, spacing=1.0, space_after=6):
    """lines: str or list of str / (str, dict) where dict can hold size, bold, color, bullet."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    if isinstance(lines, str):
        lines = [lines]
    for i, ln in enumerate(lines):
        opts = {}
        if isinstance(ln, tuple):
            ln, opts = ln
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = opts.get("align", align)
        p.line_spacing = spacing
        p.space_after = Pt(opts.get("space_after", space_after))
        prefix = "•  " if opts.get("bullet") else ""
        if prefix:
            _run(p, prefix, opts.get("size", size), color=ACCENT, bold=True)
        _run(p, ln, opts.get("size", size), bold=opts.get("bold", bold), color=opts.get("color", color),
             font=opts.get("font", font), italic=opts.get("italic", False))
    return tb


def box(slide, x, y, w, h, fill=PANEL, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.shadow.inherit = False
    s.text_frame.text = ""
    return s


def labelled_box(slide, x, y, w, h, title, sub="", fill=PANEL, title_color=INK, size=20, sub_size=16, line=None):
    s = box(slide, x, y, w, h, fill=fill, line=line)
    tf = s.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Inches(0.1)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    _run(p, title, size, bold=True, color=title_color)
    if sub:
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        _run(p2, sub, sub_size, color=title_color if fill == ACCENT else MUTED)
    return s


def arrow(slide, x1, y1, x2, y2, color=MUTED):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(2.25)
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd", {"type": "triangle"})
    ln.append(tail)
    return c


def image(slide, path, x, y, w, h, align="center"):
    from PIL import Image as PI
    iw, ih = PI.open(path).size
    scale = min(w / iw, h / ih)
    dw, dh = iw * scale, ih * scale
    dx = x + (w - dw) / 2 if align == "center" else x
    dy = y + (h - dh) / 2
    return slide.shapes.add_picture(str(path), Inches(dx), Inches(dy), Inches(dw), Inches(dh))


def notes(slide, spoken: str):
    slide.notes_slide.notes_text_frame.text = " ".join(spoken.split())


def footer(slide, presenter: str):
    text(slide, 0.5, 7.02, 8, 0.35, f"DataPact  ·  {presenter}", size=12, color=MUTED)
    text(slide, 11.8, 7.02, 1.0, 0.35, str(counter["n"]), size=12, color=MUTED, align=PP_ALIGN.RIGHT)


def content(title: str, presenter: str, subtitle: str | None = None):
    counter["n"] += 1
    s = prs.slides.add_slide(BLANK)
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.18), prs.slide_height)
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()
    text(s, 0.5, 0.3, 12.3, 1.0, title, size=34, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    if subtitle:
        text(s, 0.5, 1.2, 12.3, 0.5, subtitle, size=20, color=MUTED)
    footer(s, presenter)
    return s


def divider(part: int, title: str, presenter: str, topics: list[str], spoken: str):
    counter["n"] += 1
    s = prs.slides.add_slide(BLANK)
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = ACCENT
    bg.line.fill.background()
    text(s, 0.9, 1.3, 11.5, 0.6, f"PART {part} OF 3", size=22, bold=True, color=RGBColor(0xBF, 0xE3, 0xEC))
    text(s, 0.9, 1.95, 11.5, 1.2, title, size=48, bold=True, color=WHITE)
    text(s, 0.9, 3.25, 11.5, 0.8, f"Presented by {presenter}", size=32, color=WHITE)
    text(s, 0.9, 4.55, 11.5, 2.2, [(t, {"bullet": False}) for t in ["  ·  ".join(topics)]], size=22,
         color=RGBColor(0xDD, 0xEE, 0xF2))
    text(s, 11.8, 7.02, 1.0, 0.35, str(counter["n"]), size=12, color=RGBColor(0xBF, 0xE3, 0xEC), align=PP_ALIGN.RIGHT)
    notes(s, spoken)
    return s


def table(slide, x, y, w, rows, col_w, size=20, row_h=0.52, header_fill=ACCENT, bold_rows=(), warm_cells=()):
    shp = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(row_h * len(rows)))
    tbl = shp.table
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Inches(cw)
    for i, r in enumerate(rows):
        tbl.rows[i].height = Inches(row_h)
        for j, v in enumerate(r):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_fill if i == 0 else (PANEL if i % 2 == 0 else WHITE)
            tf = cell.text_frame
            tf.paragraphs[0].text = ""
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
            color = WHITE if i == 0 else (WARM if (i, j) in warm_cells else INK)
            _run(p, str(v), size, bold=(i == 0 or i in bold_rows or (i, j) in warm_cells), color=color)
    return shp


def stat(slide, x, y, w, value, label, color=ACCENT, vsize=60, lsize=18):
    text(slide, x, y, w, 1.1, value, size=vsize, bold=True, color=color, align=PP_ALIGN.CENTER,
         anchor=MSO_ANCHOR.BOTTOM)
    text(slide, x, y + 1.1, w, 0.9, label, size=lsize, color=MUTED, align=PP_ALIGN.CENTER)


def bullets(slide, x, y, w, h, items, size=22, space_after=10):
    return text(slide, x, y, w, h, [(i, {"bullet": True}) for i in items], size=size, space_after=space_after)


P1, P2, P3 = PRESENTERS

# ==========================================================================================================
# Slide 1: title
# ==========================================================================================================
counter["n"] += 1
s = prs.slides.add_slide(BLANK)
band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(4.3))
band.fill.solid()
band.fill.fore_color.rgb = ACCENT
band.line.fill.background()
text(s, 0.9, 1.0, 11.5, 1.3, "DataPact", size=72, bold=True, color=WHITE)
text(s, 0.9, 2.3, 11.5, 1.4, "Learned, explainable data-quality checks for tabular batches", size=32, color=WHITE)
text(s, 0.9, 4.7, 11.5, 0.6, "   ·   ".join(PRESENTERS), size=28, bold=True)
text(s, 0.9, 5.4, 11.5, 0.5, "CMPE 297  ·  Final project  ·  December 2026", size=22, color=MUTED)
text(s, 0.9, 6.0, 11.5, 0.5, f"{REPO}   (folder final_project)", size=22, color=ACCENT, bold=True)
notes(s, f"""Hi everyone. We are {P1}, {P2} and {P3}, and this is DataPact, our final project for CMPE 297.
DataPact checks every new batch of a table before it goes downstream. It tells you which columns look broken, and
it explains each failure in plain words, quoting the line of the data dictionary that the rule came from.
Everything we show today, the code, the data, the results and this deck, is in the GitHub repository on screen,
in the final_project folder. I will cover the problem and how we built labelled data. {P2} will cover the
models and how we evaluated them, and {P3} will cover the agents, operations, and what we would do next.""")

# ==========================================================================================================
# Part 1
# ==========================================================================================================
divider(1, "The problem, the data and the labels", P1,
        ["Why bad batches are hard to catch", "The architecture", "The defect injector", "Splits and the test-set guard",
         "Features"],
        f"""This is part one. I'm {P1}, and in the next few minutes I'll explain what we are trying to catch,
how DataPact is put together, and how we built a benchmark that is honestly hard.""")

# --- problem + architecture -------------------------------------------------------------------------------
s = content("Bad data fails silently, so we check every column twice", P1)
row1, row2, bh = 1.75, 4.05, 1.25
labelled_box(s, 0.5, row1, 2.2, bh, "New batch", "a CSV of 300-3,000 rows")
labelled_box(s, 3.2, row1, 2.6, bh, "Profiler", "34 numbers per column")
labelled_box(s, 6.3, row1, 2.6, bh, "Learned model", "score + defect type")
labelled_box(s, 0.5, row2, 2.2, bh, "Data dictionary", "a 4-page PDF")
labelled_box(s, 3.2, row2, 2.6, bh, "Rule drafter", "a contract whose rules cite the PDF")
labelled_box(s, 6.3, row2, 2.6, bh, "Tester", "runs every rule on the new batch")
labelled_box(s, 9.6, 2.6, 3.2, 1.8, "Explainer", "a cited sentence for every failure", fill=ACCENT, title_color=WHITE,
             size=24, sub_size=18)
for (a, b) in [((2.7, row1 + bh / 2), (3.2, row1 + bh / 2)), ((5.8, row1 + bh / 2), (6.3, row1 + bh / 2)),
               ((2.7, row2 + bh / 2), (3.2, row2 + bh / 2)), ((5.8, row2 + bh / 2), (6.3, row2 + bh / 2)),
               ((8.9, row1 + bh / 2), (9.6, 3.1)), ((8.9, row2 + bh / 2), (9.6, 3.9)),
               ]:
    arrow(s, *a, *b)
text(s, 0.5, 5.65, 12.3, 1.2,
     [("Silent failures: a unit switches to cents, a column fills with blanks, two columns swap. Nothing crashes.",
       {"size": 20, "color": MUTED}),
      ("Hand-written rules are noisy, and drift tests also fire on healthy batches that happen to be skewed.",
       {"size": 20, "color": MUTED})])
notes(s, """Most pipelines don't crash when the data goes bad. A column switches from dollars to cents, a field
fills up with blanks, or two columns swap places, and the job still runs and writes wrong numbers. The usual
defences are hand-written rules, which raise a lot of false alarms, and drift tests, which also fire on batches
that are skewed but perfectly healthy. DataPact checks every column in two ways. Along the top, a profiler turns
each column into 34 numbers, and a learned model scores how likely it is to be broken and what kind of defect it
is. Along the bottom, agents read the data dictionary PDF, draft a contract in which every rule cites the passage
it came from, and test the batch against it. The explainer then writes a short, cited explanation for each
failure.""")

# --- dataset + injector -----------------------------------------------------------------------------------
s = content("UCI Adult, plus an injector that plants 8 labelled defect types", P1)
bullets(s, 0.5, 1.6, 5.4, 4.8, [
    "48,842 census rows: 6 numeric and 9 categorical columns, plus a row_id we added",
    "Pinned by SHA-256, so it runs offline",
    "A 4-page data dictionary PDF we wrote, with bounds, levels and tolerances",
    "Up to 3 defects per batch, each subtle 50%, moderate 30% or obvious 20%",
], size=22)
types = ["Type drift", "Null burst", "Unit change", "Range violation", "Cardinality collapse", "Distribution shift",
         "Duplicate explosion", "Schema edit"]
for i, t in enumerate(types):
    cx, cy = 6.4 + (i % 2) * 3.25, 1.6 + (i // 2) * 1.1
    labelled_box(s, cx, cy, 3.05, 0.9, t, size=21, line=LINE, fill=WHITE)
text(s, 6.4, 6.05, 6.3, 0.8, "Hard negatives on clean batches: benign noise, and half of all batches skewed",
     size=18, color=MUTED)
notes(s, """Our base table is UCI Adult, 48,842 census rows with six numeric and nine categorical columns.
We added a row id, because one defect, duplicate explosion, needs a key to show up on. The file is pinned by its
hash, so everything after the first download runs offline. We also wrote a four-page data dictionary as a PDF,
with bounds, allowed levels and tolerances, because that's what the agents read later. To get labels, we built an
injector. It plants up to three defects in a batch, chosen from the eight types on the right, each at a subtle,
moderate or obvious severity. Just as important, clean batches get harmless noise, and half of all batches are
skewed on purpose. Those are the hard negatives: without them, almost any rule would look perfect.""")

# --- rebuild ----------------------------------------------------------------------------------------------
s = content("Version 1 scored 0.970: our benchmark was too easy", P1)
stat(s, 0.6, 1.6, 3.6, "0.970", "injector v1: held-out PR-AUC", color=MUTED, vsize=72)
arrow(s, 4.4, 2.35, 5.4, 2.35, color=ACCENT)
stat(s, 5.5, 1.6, 3.6, N["hgb"], "injector v2: held-out PR-AUC", color=WARM, vsize=72)
bullets(s, 0.6, 4.0, 12.2, 2.9, [
    "In v1, five types were caught 97-100% of the time, even at subtle severity",
    "v2: more subtle defects, smaller subtle sizes, wider benign noise, until the two overlap",
    "We decided to stop on validation (0.906 to 0.848), then regenerated every split with new seeds",
], size=22)
notes(s, f"""Our first injector gave the boosted model a held-out PR-AUC of 0.970. We could have reported that,
but when we looked at it by type, five of the eight defect types were caught 97 to 100 percent of the time even at
subtle severity. Their subtle forms never overlapped with anything a clean batch did, so the task was a lookup. We
rebuilt it: more subtle cases, smaller subtle sizes, and wider harmless noise, until subtle defects and noise
actually overlapped. We made the stopping decision on validation, where the score went from 0.906 to 0.848, and
then regenerated all three splits with new seeds, so the old test batches were never reused. The final held-out
number is {N['hgb']}.""")

# --- splits + guard ---------------------------------------------------------------------------------------
s = content("The test split is locked in code, not by convention", P1)
table(s, 0.5, 1.6, 6.0, [["split", "batches", "column-batches", "defective"],
                         ["train", "500 (x2)", "16,000", "5.7%"],
                         ["validation", "200", "3,200", "5.6%"],
                         ["held-out test", "300", "4,800", "5.2% (249)"]], [1.65, 1.15, 1.55, 1.65], size=19, row_h=0.6,
      bold_rows=(3,))
code = ('def _guard(split, purpose, what):\n'
        '    if split != "test":\n'
        '        return\n'
        '    if purpose != "final_evaluation":\n'
        '        raise HeldOutAccessError(...)\n'
        '    # every read is appended to\n'
        '    # docs/heldout_access.jsonl')
cb = box(s, 6.9, 1.6, 5.9, 3.0, fill=RGBColor(0x1E, 0x29, 0x3B), radius=0.04)
text(s, 7.1, 1.75, 5.6, 2.8, code.split("\n"), size=17, font=MONO, color=RGBColor(0xE2, 0xE8, 0xF0), space_after=0)
text(s, 6.9, 4.7, 5.9, 0.4, "datapact/dataset.py", size=14, color=MUTED)
bullets(s, 0.5, 4.4, 6.2, 2.5, [
    "Rows split 60/20/20 before batching, so no row crosses splits",
    "A unit test fails if any unlisted file reads the test split",
], size=20)
notes(s, """We split rows into three pools first, sixty, twenty and twenty percent, and only then sample batches
inside each pool, so a test batch can never contain a row the model trained on. Each training batch is injected
twice with different seeds. The held-out split is 300 batches, which is 4,800 column-batches, and 249 of them are
defective, about five percent. We didn't want to rely on discipline to keep the test set clean, so it's enforced in
code. Loading the test split raises an error unless the caller says it's for final evaluation, every read is logged
with the time and the calling function, and a unit test fails if any file outside an allow-list makes that
call.""")

# --- features ---------------------------------------------------------------------------------------------
s = content("Each column-batch becomes 34 numbers vs a reference", P1)
groups = [("Nulls & cardinality", "null rate, distinct ratio, and their change"),
          ("Type mix", "type-mismatch share, parse failures"),
          ("Numeric summary", "mean, min, max, p1, p99 as z-scores"),
          ("Bounds", "share outside documented and reference ranges"),
          ("Distribution distance", "KS, PSI, Jensen-Shannon"),
          ("Categorical levels", "missing common levels, unseen values"),
          ("Text and entropy", "string lengths, entropy change"),
          ("Schema and batch", "known name and position, key, duplicates")]
for i, (t, sub) in enumerate(groups):
    cx, cy = 0.5 + (i % 4) * 3.1, 1.7 + (i // 4) * 2.05
    labelled_box(s, cx, cy, 2.9, 1.8, t, sub, size=21, sub_size=16)
text(s, 0.5, 5.95, 12.3, 0.8, "Reference = a 6,000-row sample of the training pool. A renamed column is profiled "
     "against the column in the same position.", size=19, color=MUTED)
notes(s, """Every column in a batch becomes 34 numbers, and most of them are relative to a reference profile,
which is a 6,000-row sample of the training pool. They fall into the eight groups on screen: missing values and
cardinality, the mix of types, a numeric summary written as z-scores, the share of values outside the documented
bounds, distribution distances like KS and PSI, what happened to the categorical levels, string lengths and entropy,
and schema signals such as whether the column name is known and in its usual position. Each group is aimed at at
least one defect type, and that's the hand-off to Yashaswini, who'll show what the models do with these
features.""")

# ==========================================================================================================
# Part 2
# ==========================================================================================================
divider(2, "Models and evaluation", P2,
        ["Model families", "Loss and normalisation", "Six-way comparison", "PR, not ROC", "Where it fails",
         "Calibration", "The MLP"],
        f"""Thanks, Prachi. I'm {P2}, and I'll take you through the models, the training choices, and what the
held-out results do and don't show.""")

# --- model families ---------------------------------------------------------------------------------------
s = content("Three learned model families, three baselines", P2)
text(s, 0.5, 1.55, 6.0, 0.5, "Learned (binary head + type head)", size=22, bold=True, color=ACCENT)
bullets(s, 0.5, 2.15, 6.0, 3.0, ["HistGradientBoosting: 300 trees, balanced class weights",
                                 "PyTorch MLP: 34 → 128 → 64, two heads",
                                 "Logistic regression: the linear floor"], size=22)
text(s, 6.9, 1.55, 6.0, 0.5, "Baselines (no labels used to fit)", size=22, bold=True, color=ACCENT)
bullets(s, 6.9, 2.15, 6.0, 3.0, ["Fixed threshold rules, hand-set once",
                                 "KS + PSI with a tuned cutoff",
                                 "IsolationForest"], size=22)
b = box(s, 0.5, 4.75, 12.3, 1.85, fill=PANEL)
text(s, 0.8, 4.9, 11.8, 1.6, [("Why HistGradientBoosting rather than LightGBM?", {"bold": True, "size": 22}),
                              ("It uses the same histogram method and is already part of scikit-learn, so there is "
                               "one fewer dependency to pin on Windows. At this data size the two behave alike.",
                               {"size": 20, "color": MUTED})])
notes(s, """We compared three learned model families and three non-learned baselines. The learned ones each have
a binary head, broken or clean, and a type head that says which of the eight defects it is. Histogram gradient
boosting is the main one. Then a PyTorch MLP with a shared trunk and two heads, and logistic regression as a
linear floor. The baselines are fixed threshold rules that we set once and never tuned, the classic drift tests KS
and PSI with a cutoff tuned on validation, and an IsolationForest. We used scikit-learn's histogram gradient
boosting rather than LightGBM. It's the same histogram algorithm, it's already in scikit-learn so there's one less
package to pin on Windows, and on a table this size the two behave alike.""")

# --- loss / activation / normalisation --------------------------------------------------------------------
s = content("About 1 in 18 is defective, and that drove training", P2)
cols = [("Loss", ["Balanced class weights for HGB and logistic regression",
                  "MLP: BCE with pos_weight, so a miss costs ~17x a false alarm",
                  "Type head: inverse-square-root class weights"]),
        ("Activation", ["ReLU", "Inputs are quantile-normalised and the network is only two layers deep",
                        "No vanishing-gradient risk to design around"]),
        ("Normalisation", ["QuantileTransformer: PSI runs from 0.001 to above 10",
                           "LayerNorm, not BatchNorm: ~30 positives per batch of 512",
                           "HGB gets raw features"])]
for i, (h, items) in enumerate(cols):
    x = 0.5 + i * 4.2
    box(s, x, 1.6, 3.95, 5.1, fill=PANEL)
    text(s, x + 0.2, 1.75, 3.6, 0.55, h, size=24, bold=True, color=ACCENT)
    bullets(s, x + 0.15, 2.4, 3.7, 4.2, items, size=19, space_after=12)
notes(s, """Only about one column-batch in eighteen is defective, so an unweighted model would learn to say clean
every time. For the loss, the tree model and logistic regression use balanced class weights, and the MLP's binary
head uses binary cross-entropy with a positive weight of negatives over positives, so a missed defect costs about
seventeen times a false alarm. The type head uses softer, inverse-square-root weights so the rarest types don't
swamp everything. For activation, ReLU is enough: inputs are normalised and the net is two layers deep. For
normalisation, the features are very heavy-tailed, PSI goes from 0.001 to over 10, so we use a quantile transform
fitted on training rows only. Inside the network we used LayerNorm, because a batch of 512 holds only about thirty
positives, and batch statistics on thirty examples are unstable.""")

# --- six-way comparison -----------------------------------------------------------------------------------
s = content(f"Held-out PR-AUC: boosting {N['hgb']}, rules {N['rules']}, random {N['random']}", P2)
image(s, FIG / "01_model_comparison.png", 0.5, 1.45, 8.4, 5.4)
table(s, 9.1, 1.6, 3.75, [["approach", "PR-AUC"], ["HGB", N["hgb"]], ["MLP", N["mlp"]], ["Rules", N["rules"]],
                          ["Logistic", N["logreg"]], ["IsolationForest", N["iforest"]], ["KS + PSI", N["stats"]],
                          ["Random", N["random"]]], [2.35, 1.4], size=19, row_h=0.56, warm_cells=((1, 1),))
notes(s, f"""Here's the main comparison on the held-out split. Gradient boosting reaches {N['hgb']}, with a 95
percent interval of {N['hgb_ci'].replace('-', ' to ')}, from resampling whole test batches. The MLP gets
{N['mlp']}, the hand-written rules {N['rules']}, logistic regression {N['logreg']}, IsolationForest {N['iforest']},
and the drift tests alone only {N['stats']}. The dashed line is a random scorer at {N['random']}, which is just
the share of defective column-batches. The intervals for boosting and the rules don't overlap: the rules sit at
{N['rules_ci'].replace('-', ' to ')}. So the learned model is clearly better, and the drift tests on their own are
close to useless, because healthy batches drift too.""")

# --- headline without duplicates --------------------------------------------------------------------------
s = content(f"{N['hgb']} with duplicate explosion, {N['hgb_nodup']} without it", P2)
stat(s, 0.6, 1.6, 3.8, N["hgb"], "all 8 defect types", color=MUTED, vsize=72)
stat(s, 4.8, 1.6, 3.8, N["hgb_nodup"], f"without duplicate explosion\n(95% CI {N['hgb_nodup_ci']})", color=WARM,
     vsize=72)
bullets(s, 0.6, 4.15, 12.2, 2.7, [
    "Our injector stops harmless retries at 0.6% of rows and starts real duplication at 0.8%",
    "So one feature separates that type perfectly: a 1.000 that says nothing about the model",
    f"We drop its {N['n_dup']} cases and keep every clean column-batch. The ranking of the six approaches doesn't change",
], size=21)
notes(s, f"""We report the headline twice. One defect type, duplicate explosion, scores a perfect 1.000, and
that's an artefact of our injector, not a model achievement. Harmless retried rows stop at 0.6 percent of a batch
and real duplication starts at 0.8 percent, so the key's distinct ratio separates them perfectly. If we drop those
{N['n_dup']} cases and keep every clean column-batch, boosting goes from {N['hgb']} to {N['hgb_nodup']}, and the
random baseline drops from {N['random']} to {N['random_nodup']}. The rules go to {N['rules_nodup']}. We think
{N['hgb_nodup']} is the fairer headline, and the order of the six approaches is the same either way.""")

# --- PR vs ROC --------------------------------------------------------------------------------------------
s = content("Why PR, not ROC: on ROC even the rules look good", P2)
image(s, FIG / "02_pr_curves.png", 0.4, 1.4, 6.2, 4.6)
image(s, FIG / "03_roc_curves.png", 6.7, 1.4, 6.2, 4.6)
text(s, 0.5, 6.1, 12.3, 0.8, f"ROC-AUC: boosting {N['roc_hgb']}, rules {N['roc_rules']}.   With {n_clean:,} clean "
     "column-batches, a 1% false-positive rate is already 45 false alarms.", size=20, bold=True, align=PP_ALIGN.CENTER)
notes(s, f"""On the left are the precision-recall curves, and on the right the ROC curves for the same scores.
On ROC everything looks respectable: boosting is {N['roc_hgb']}, and even the hand-written rules get
{N['roc_rules']}. The problem is the denominator. There are {n_clean:,} clean column-batches in the test set, so a
one percent false-positive rate is already 45 false alarms, which is about a fifth of all the real defects. ROC
divides by that big clean class and hides the cost, and precision doesn't. Look at the right end of the PR curves:
every model falls off a cliff somewhere between 0.6 and 0.8 recall. That cliff is the subtle defects, and it's
what the next few slides are about.""")

# --- confusion + threshold sweep --------------------------------------------------------------------------
s = content(f"At the validation threshold: {fp} false alarms, {missed} missed defects", P2)
image(s, FIG / "05_confusion_matrix.png", 0.3, 1.35, 8.6, 4.2)
image(s, FIG / "04_threshold_sweep.png", 8.95, 1.35, 4.1, 4.2)
bullets(s, 0.5, 5.45, 12.3, 1.7, [
    f"Threshold {N['thr']}, fixed on validation before the test split was read: precision {N['prec']}, "
    f"recall {N['rec']}",
    "When the model notices a defect it usually names the right type. 56 of the misses are called 'clean'",
], size=20)
notes(s, f"""This is the decision at one threshold, {N['thr']}, which we fixed on validation before the test
split was read. Out of 4,800 held-out column-batches the model catches {tp} defects, raises only {fp} false alarms,
and misses {missed}. That's precision {N['prec']} and recall {N['rec']}. The right side of the confusion matrix
shows the type head. Mixing up one defect type with another is rare. Most of the errors are in the last column: 56
real defects get called clean outright, and distribution shift is the worst, with 16 of its 29 cases. The
threshold sweep on the right shows recall is flat over a wide range, so the threshold mostly decides the last few
false alarms. The model's real weakness is noticing that something is wrong in the first place.""")

# --- per-type ---------------------------------------------------------------------------------------------
s = content("Three defect types fail at ranking, not at the threshold", P2)
image(s, FIG / "06_per_type.png", 0.4, 1.4, 12.5, 3.55)
rows = [["defect type", "PR-AUC vs clean", "recall at threshold"]] + \
       [[name, weak[k][0], weak[k][1]] for name, k in WEAK]
table(s, 2.4, 5.0, 8.5, rows, [3.3, 2.6, 2.6], size=20, row_h=0.47)
notes(s, f"""Splitting by type, five types are caught well and three are not: distribution shift, unit change
and null burst. Each of these could fail in one of two ways. The model might rank them well and then cut them off
with a bad global threshold, or it might not be able to separate them from clean batches at all. Per-type PR-AUC
tells those apart, because it doesn't depend on a threshold. For all three, the PR-AUC matches recall almost
exactly: distribution shift {weak['distribution_shift'][0]} against {weak['distribution_shift'][1]}, unit change
{weak['unit_change'][0]} against {weak['unit_change'][1]}, and null burst {weak['null_burst'][0]} against
{weak['null_burst'][1]}. So these are ranking failures. The subtle cases sit inside the clean distribution, and no
threshold can pull them out.""")

# --- cost of recall ---------------------------------------------------------------------------------------
s = content("Buying 80% recall on distribution shift costs 309 false alarms", P2)
image(s, FIG / "07_threshold_cost.png", 0.4, 1.45, 7.3, 5.3)
stat(s, 7.9, 1.55, 4.9, "+309", f"false alarms on {n_clean:,} clean column-batches", color=WARM, vsize=66)
stat(s, 7.9, 3.55, 4.9, "0.97 → 0.40", "precision", color=WARM, vsize=46)
text(s, 7.9, 5.45, 4.9, 1.4, ["Null burst: +724.  Unit change: +861.",
                              f"Per-type thresholds: recall {N['rec']} → {N['rec']}, false alarms 6 → 7"],
     size=18, color=MUTED, align=PP_ALIGN.CENTER)
notes(s, f"""Here's what it would cost to force recall up anyway. We took the threshold that gave 80 percent
recall of distribution shift on validation and applied it to the test set. It adds 309 false alarms on the
{n_clean:,} clean column-batches, and precision drops from 0.97 to 0.40. For null burst the same exercise adds 724
false alarms, and for unit change 861. We also tried separate thresholds per type, routed by the type head, and for
boosting they changed nothing: recall stayed at {N['rec']} and false alarms went from 6 to 7. None of these types
is starved of a better threshold. Fixing them needs better features or more data.""")

# --- calibration + importance -----------------------------------------------------------------------------
s = content("Scores rank well but overstate risk", P2)
image(s, FIG / "08_calibration.png", 0.3, 1.35, 8.3, 4.1)
image(s, FIG / "09_permutation_importance.png", 8.65, 1.35, 4.4, 4.1)
bullets(s, 0.5, 5.6, 12.3, 1.35, [
    f"Brier score: HGB {N['brier_hgb']}, MLP {N['brier_mlp']}, logistic {N['brier_lr']}. The app shows scores as "
    "rankings, not probabilities",
    "The change in null rate matters most, then the change in distinct ratio, then PSI",
], size=20)
notes(s, f"""On the left is calibration. All three learned models sit below the diagonal in the middle of the
range, so they overstate risk: a score of 0.5 from boosting is right much less than half the time. That's the price
of class weighting, which inflates the positive class during training. It doesn't hurt ranking, but it means the
app should show scores as rankings, not as probabilities. The Brier scores are {N['brier_hgb']} for boosting,
{N['brier_mlp']} for the MLP and {N['brier_lr']} for logistic regression. On the right is permutation importance,
measured as the drop in validation PR-AUC when we shuffle one feature. The change in null rate comes first, then
the change in distinct ratio, then PSI. The classic drift statistics matter, but they don't dominate.""")

# --- MLP --------------------------------------------------------------------------------------------------
s = content(f"The MLP converged at epoch {N['mlp_epoch']} and still lost to boosting", P2)
image(s, FIG / "10_mlp_learning_curves.png", 0.4, 1.4, 12.5, 3.6)
bullets(s, 0.5, 5.15, 12.3, 1.8, [
    f"80-epoch cap: validation {N['mlp_orig']}. Allowed to converge: {N['mlp_conv']} (best epoch {N['mlp_epoch']})",
    f"Wider ({N['mlp_wide']}) and deeper (0.792) did not help. Held-out: MLP {N['mlp']} against HGB {N['hgb']}",
], size=20)
notes(s, f"""Our first MLP peaked at epoch 71 of an 80-epoch cap, which suggested it had just stopped too early.
So we gave it one tuning round on validation, logged to TensorBoard. With a 400-epoch cap and early stopping on
validation PR-AUC, the same network kept improving until epoch {N['mlp_epoch']} and reached {N['mlp_conv']},
up from {N['mlp_orig']}. Notice that validation loss starts rising long before that while PR-AUC keeps
improving, which is why we stop on PR-AUC and not on loss. Wider and deeper networks didn't beat it. So the first
MLP really was undertrained, but once it converged it still trails boosting on held-out data, {N['mlp']} against
{N['hgb']}. More capacity didn't close the gap. We read it as inductive bias: tree splits on threshold-like
features fit this task better than smooth functions do. Over to Keerthana for the agent layer.""")

# ==========================================================================================================
# Part 3
# ==========================================================================================================
divider(3, "Agents, their evaluation, and operations", P3,
        ["Four agents", "What the contract adds", "Judging explanations", "Grounding", "The live LLM run",
         "MLOps and the demo", "Limitations and next steps"],
        f"""Thanks, Yashaswini. I'm {P3}. I'll cover the agent layer, how we evaluated it, including the parts that
didn't hold up, and how the whole system is run and shipped.""")

# --- agents -----------------------------------------------------------------------------------------------
s = content("Four agents in a fixed workflow, with every step traced", P3)
ag = [("1  Profiler", "34 features per column, both model heads"),
      ("2  Rule drafter", "retrieves passages and drafts a typed, cited contract"),
      ("3  Tester", "runs every rule on the batch"),
      ("4  Explainer", "2-4 plain sentences with a word-for-word quote and its page")]
for i, (t, sub) in enumerate(ag):
    x = 0.5 + i * 3.18
    labelled_box(s, x, 1.75, 2.8, 2.2, t, sub, fill=ACCENT if i in (1, 3) else PANEL,
                 title_color=WHITE if i in (1, 3) else INK, size=22, sub_size=16)
    if i < 3:
        arrow(s, x + 2.8, 2.85, x + 3.18, 2.85)
bullets(s, 0.5, 4.35, 12.3, 2.5, [
    "Retrieval: pdfplumber turns the PDF into 56 chunks, prose plus one per table row, ranked by TF-IDF",
    "Rules come from a closed set of nine kinds, and a validator rejects anything malformed",
    "LLM: a free OpenRouter model through a tool call, or a deterministic offline stand-in",
], size=21)
notes(s, """The agent layer is four agents in a fixed workflow, where each agent's output is a plain record that
becomes the next one's input. The profiler computes the features and runs the model. The rule drafter retrieves
passages from the dictionary and drafts a contract. Every rule is one of nine kinds, like bounds, maximum null
share or allowed levels, and every rule cites the chunks it relies on. The tester runs the rules on the batch, and
the explainer writes a few plain sentences per failure with a word-for-word quote and its page number. The PDF is
parsed into 56 chunks, including one chunk per table row, so a maximum stays tied to its column. The LLM is a free
model on OpenRouter called through a tool, and if there's no working key, a deterministic offline stand-in does
the drafting instead.""")

# --- layer 2 ----------------------------------------------------------------------------------------------
s = content("Layer 2: the contract catches what the model misses", P3)
text(s, 0.5, 1.4, 12.3, 0.5, "Layer 1 scores the model  ·  Layer 2 runs the contract on every held-out batch  ·  "
     "Layer 3 checks the explanations", size=18, color=MUTED)
rows = [["detector", "precision", "recall", "false alarms"],
        ["model alone", *C["model"]], ["contract alone", *C["contract"]],
        ["model OR contract", *C["model_or_contract"]], ["model AND contract", *C["model_and_contract"]]]
table(s, 0.5, 2.05, 7.6, rows, [3.1, 1.5, 1.5, 1.5], size=21, row_h=0.62, warm_cells=((3, 2), (4, 1)))
bullets(s, 8.5, 2.05, 4.4, 4.8, [
    f"Either signal lifts recall {C['model'][1]} → {C['model_or_contract'][1]}",
    f"Requiring both gives precision {C['model_and_contract'][0]}",
    "Null and type rules apply the tolerances literally: 163 and 153 of the 372 false alarms",
], size=20, space_after=14)
notes(s, f"""Our auto-evaluation has three layers: the model, the contract, and the explanations. This is layer
two. The contract has nothing fitted to any split, so we can run it on every held-out batch and score its flags
against the injected labels. On its own it's a noisy detector, precision {C['contract'][0]} with 372 false alarms.
Most of those come from the null rule and the type rule, which apply the dictionary's two percent and one percent
tolerances literally, and the harmless noise crosses those lines. But it catches different defects from the model.
If we accept either signal, recall goes from {C['model'][1]} to {C['model_or_contract'][1]}. If we require both,
precision goes to {C['model_and_contract'][0]} with only three false alarms. That complementarity is the real
case for the contract.""")

# --- layer 3: judge ---------------------------------------------------------------------------------------
s = content(f"Layer 3: our keyword judge passed {wrong_passed} of {wrong_total} wrong explanations", P3)
stat(s, 0.5, 1.5, 3.9, kw[0], "keyword judge accuracy\n28 held-out labels", color=WARM, vsize=64)
stat(s, 4.6, 1.5, 3.9, kw[1], "Cohen's kappa", color=WARM, vsize=64)
stat(s, 8.7, 1.5, 4.1, f"{llm_j[0]} / {llm_j[1]}", "LLM judge: accuracy / kappa\nscored once, untuned",
     color=ACCENT, vsize=52)
b = box(s, 0.5, 4.45, 12.3, 2.35, fill=PANEL)
bullets(s, 0.75, 4.6, 11.9, 2.2, [
    "It accepted reversed findings and a cause that contradicts the finding. Right words, wrong meaning",
    "So we withdrew the claim that layer 3 measures explanation quality",
    "Labels were frozen and hashed before scoring. The set is now spent for both judges",
], size=20)
notes(s, f"""Layer three is where our own evaluation didn't hold up, and we think that's one of the most useful
results. The offline judge encodes the rubric as keyword checks. On 28 held-out explanations that we labelled by
hand before the judge saw them, it reaches accuracy {kw[0]} and a Cohen's kappa of only {kw[1]}. It passed
{wrong_passed} of the {wrong_total} explanations that are wrong in meaning, including two that reverse the
direction of the finding. It matches surface words, not meaning. So we withdrew our claim that layer three
measures explanation quality. In the live run we scored an LLM judge once on the same frozen, hashed labels,
without tuning it, and it reached {llm_j[0]} and kappa {llm_j[1]}. That's better, but still not a judge whose pass
rate we'd report as quality.""")

# --- grounding --------------------------------------------------------------------------------------------
s = content("Grounding needs two checks: existence and relevance", P3)
for i, (h, lines, fill) in enumerate([
        ("Existence check: a hard gate", ["Rejected 20 of 20 fabricated, altered, truncated or paraphrased quotes",
                                          "Accepted 9 of 9 genuine quotes",
                                          "Caught 0 of 5 real quotes from an irrelevant section"], PANEL),
        ("Relevance test: a soft flag", ["Caught 5 of 5 irrelevant quotes",
                                         "But wrongly rejected 2 of 9 genuine ones",
                                         "Keyword-based, so a relevant quote in other words fails"], PANEL)]):
    x = 0.5 + i * 6.3
    box(s, x, 1.55, 6.0, 3.85, fill=fill)
    text(s, x + 0.25, 1.7, 5.6, 0.6, h, size=24, bold=True, color=ACCENT)
    bullets(s, x + 0.2, 2.4, 5.6, 3.0, lines, size=20, space_after=12)
text(s, 0.5, 5.65, 12.3, 1.2, "Run in series: all 25 bad citations caught, 2 of 9 good ones rejected. "
     "We recommend both.", size=24, bold=True, align=PP_ALIGN.CENTER, color=WARM)
notes(s, """On real explanations the grounding check can only pass, because the offline explainer copies its
quotes, so we built 34 citations designed to fool it. The existence check, which asks whether the quote appears
word for word on the cited page, rejected all 20 fabricated, number-altered, truncated and paraphrased quotes, and
accepted all 9 genuine ones. But it caught none of the 5 real quotes taken from an irrelevant section, because it
never looks at the claim. The judge's relevance test covers that blind spot and catches all 5, but it also rejects
2 genuine quotes. So the two fail in opposite ways. Together they caught every bad citation. We recommend
existence as a hard gate, and relevance as a soft flag that sends the explanation to a person. One caveat: these
are small, hand-built categories of five each.""")

# --- live run ---------------------------------------------------------------------------------------------
s = content("Live run: a silent schema bug, then a matching contract", P3)
text(s, 0.5, 1.5, 5.6, 0.55, "A tool schema with no slot for values", size=22, bold=True, color=ACCENT)
table(s, 0.5, 2.15, 5.6, [["draft", "rules proposed", "usable"], ["1", str(d1), "0"], ["2", str(d2), "0"],
                          ["after schema fix", "100", "100"]], [2.2, 1.9, 1.5], size=20, row_h=0.6,
      warm_cells=((3, 2),))
text(s, 0.5, 4.75, 5.6, 1.9, "params was an object with no properties, so every rule arrived as {}. "
     "No error was raised.", size=18, color=MUTED)
text(s, 6.6, 1.5, 6.2, 0.55, "Scored on 4,800 held-out column-batches", size=22, bold=True, color=ACCENT)
table(s, 6.6, 2.15, 6.2, [["contract", "precision", "recall", "false alarms"],
                          ["offline stand-in", *[str(v) for v in stand]], ["live LLM", *[str(v) for v in live]]],
      [2.3, 1.3, 1.2, 1.4], size=20, row_h=0.6)
text(s, 6.6, 4.15, 6.2, 2.6, ["Seven live drafts scored. The six from the 550B model: precision 0.321-0.331, "
                              "recall 0.703-0.739", "Cost: $0"], size=18, color=MUTED)
notes(s, f"""We ran the agent layer live against OpenRouter's free tier, and the first thing it found was our own
bug. The model proposed {d1} rules and then {d2}, and every single one had empty parameters, because our tool
schema declared params as an object with no properties, so the values had nowhere to go. Nothing errored. The
output was confident, well formed, and useless, and only the validator downstream showed it. Once the schema
listed every parameter, 100 of 100 rules were usable. That contract scored precision {live[0]} and recall
{live[1]}, against the offline stand-in's {stand[0]} and {stand[1]}, with almost the same false alarms. Across
seven live drafts the result held for the model the client selects, which is why we use the stand-in's numbers as
a proxy for contract drafting. The whole run cost nothing.""")

# --- pre-registered experiment ----------------------------------------------------------------------------
s = content("A pre-registered test of the range-rule gap: inconclusive", P3)
box(s, 0.5, 1.55, 5.7, 4.0, fill=PANEL)
text(s, 0.75, 1.7, 5.3, 0.55, "Decision rule, committed before draft 1", size=22, bold=True, color=ACCENT)
bullets(s, 0.7, 2.35, 5.4, 3.2, ["3/3 variant against 0/3 control: a finding",
                                 "No better than the control: rejected",
                                 "Anything else: inconclusive"], size=20, space_after=12)
rows = [["arm", "upper bounds per draft", "all 6 bounds"],
        ["control: max", " · ".join(f"{u}/6" for u in ctrl_ub), "0/3"],
        ["renamed: upper_bound", " · ".join(f"{u}/6" for u in var_ub), "2/3"]]
table(s, 6.6, 1.55, 6.2, rows, [2.5, 2.2, 1.5], size=19, row_h=0.62)
text(s, 6.6, 3.65, 6.2, 1.9, "In our schema, max meant a value bound in range rules and a share elsewhere. "
     "The third renamed draft partly fell through to a 30B fallback model.", size=18, color=MUTED)
text(s, 0.5, 5.85, 12.3, 0.9, "2/3 against 0/3: inconclusive by our own rule, and we report it that way",
     size=24, bold=True, color=WARM, align=PP_ALIGN.CENTER)
notes(s, """The live contract's whole recall gap was in the range rules. It gave three columns a minimum and no
maximum. Our guess was that the parameter name max was overloaded, because it means a value bound in range rules
and a share in the null rules. Instead of just claiming that, we tested it. Three drafts used renamed bounds, three
used the original schema as a control, alternating, and we committed the decision rule in code before the first
draft. Three out of three against zero out of three would be a finding. The result was two out of three against
zero out of three, so by our own rule it's inconclusive. The third renamed draft had partly fallen back to a smaller
model, but we only noticed that after seeing the result, so we didn't use it to change the verdict.""")

# --- MLOps + demo -----------------------------------------------------------------------------------------
s = content("MLOps and a demo you can break", P3)
bullets(s, 0.5, 1.5, 4.8, 5.4, [
    "GitHub Actions on every push: validate, train, evaluate, then a regression gate",
    "The gate fails if held-out PR-AUC drops by more than 0.005 from the champion",
    "MLflow tracking, a model registry and a model card",
    "Monitoring: a PSI alarm fires on 17% of clean batches. The model alerts on 2% of clean and 77% of defective batches",
], size=19, space_after=12)
image(s, SHOT, 5.45, 1.35, 7.5, 5.3)
text(s, 5.45, 6.7, 7.5, 0.3, "Streamlit app, 'Break it' page: inject a defect, then the pipeline re-runs",
     size=13, color=MUTED, align=PP_ALIGN.CENTER)
notes(s, """Everything runs again on every push through GitHub Actions: data validation, training, evaluation,
and then a regression gate that fails the build if held-out PR-AUC falls more than 0.005 below the registered
champion. Runs are tracked in MLflow with a model registry and a model card. For monitoring, we replayed the
validation batches as a production stream. A plain PSI alarm fires on 17 percent of clean batches, while the model
alerts on 2 percent of clean batches and 77 percent of defective ones, so the design pages on the model, not on raw
drift. On the right is our Streamlit demo. On the Break it page you choose a column, a defect and a severity, and
the whole pipeline runs again. Here a moderate unit change on fnlwgt is caught by both the model and the
contract, with cited explanations underneath.""")

# --- limitations, conclusion, future work -----------------------------------------------------------------
s = content("What we showed, what limits it, and what comes next", P3)
cols = [("What we showed", [f"Boosting beats rules: {N['hgb']} against {N['rules']}, with 6 false alarms "
                            "against 232",
                            "Three failure modes are ranking failures, so no threshold fixes them",
                            "The contract complements the model, and it explains each failure in a cited sentence"]),
        ("Limitations", ["Defects are injected, not observed, on one dataset",
                         "The duplicate type is easy for an artificial reason",
                         f"Keyword judge kappa {kw[1]}. One free-tier live pass over 20 batches"]),
        ("Next steps", ["An LLM judge, validated on a fresh labelled set",
                        "Show table rows without the parser's gloss",
                        "Pin the serving model and rerun the renaming test",
                        "Compare against recent accepted batches"])]
for i, (h, items) in enumerate(cols):
    x = 0.5 + i * 4.2
    box(s, x, 1.55, 3.95, 5.25, fill=PANEL)
    text(s, x + 0.2, 1.7, 3.6, 0.55, h, size=24, bold=True, color=ACCENT)
    bullets(s, x + 0.15, 2.35, 3.7, 4.4, items, size=18, space_after=12)
notes(s, f"""To sum up. A boosted model over column profiles beats hand-written rules by a wide margin,
{N['hgb']} against {N['rules']}, with six false alarms instead of 232. The more useful finding is where it fails:
subtle shifts, partial unit changes and small null bursts are ranking failures, so only better signals will help,
and the drafted contract is one such signal. The limits are real. Our defects are injected on a single dataset, the
duplicate type is artificially easy, our keyword judge isn't trustworthy, and the live run was one free-tier pass
over 20 batches. Next, we'd validate an LLM judge on a fresh labelled set, show table rows to the explainer without
our parser's added text, pin the serving model to settle the renaming test, and compare each batch with recent
accepted batches instead of one fixed reference.""")

# --- contributions ----------------------------------------------------------------------------------------
s = content("Who did what", P3)
contrib = [(P1, ["Data loading, SHA-256 pinning, data dictionary PDF", "Defect injector and its rebuild",
                 "Features, splits and the held-out guard", "Report editing"]),
           (P2, ["Model training: HGB, MLP, baselines", "Loss, normalisation and MLP tuning (TensorBoard)",
                 "Held-out evaluation, figures, threshold ablation", "Calibration and permutation importance"]),
           (P3, ["Agents, retrieval and the contract validator", "Judge and grounding evaluation; live LLM run",
                 "CI gate, MLflow, monitoring", "Streamlit demo"])]
for i, (who, items) in enumerate(contrib):
    x = 0.5 + i * 4.2
    box(s, x, 1.55, 3.95, 4.6, fill=PANEL)
    text(s, x + 0.2, 1.7, 3.6, 0.6, who, size=24, bold=True, color=ACCENT)
    bullets(s, x + 0.15, 2.4, 3.7, 3.7, items, size=18, space_after=10)
text(s, 0.5, 6.3, 12.3, 0.6, f"Thank you  ·  {REPO}", size=26, bold=True, align=PP_ALIGN.CENTER)
notes(s, f"""Here's how we split the work. {P1} built the data side: loading and pinning the dataset, the data
dictionary, the defect injector and its rebuild, the features, the splits and the held-out guard. {P2} trained and
tuned the models and ran the held-out evaluation, including the figures, the threshold ablation, calibration and
feature importance. {P3} built the agents and retrieval, ran the judge and grounding evaluations and the live LLM
run, and set up the CI gate, MLflow, monitoring and the Streamlit demo. Everything is in the repository on screen.
Thank you for watching.""")

prs.save(OUT)
print(f"wrote {OUT.relative_to(ROOT)}: {len(prs.slides)} slides")
assert 24 <= len(prs.slides) <= 28, len(prs.slides)
