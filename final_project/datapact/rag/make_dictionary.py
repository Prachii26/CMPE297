"""Write the Adult data dictionary as a PDF with prose and tables.

    .\.venv\Scripts\python.exe -m datapact.rag.make_dictionary

The UCI archive ships a plain-text adult.names file. A real team's data
dictionary is more often a PDF with a column table, so this script turns the
facts in adult.names (plus the bounds in schema.py) into one, written in my own
words. The RAG layer then has to parse it like any other PDF: running text
and tables both. Output: docs/data_dictionary/adult_data_dictionary.pdf
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from datapact import schema

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "data_dictionary" / "adult_data_dictionary.pdf"

OVERVIEW = [
    "This dictionary describes the census income extract that DataPact uses as its running example. Each row is "
    "one adult person from the 1994 US Current Population Survey, and the columns record demographics, work, and "
    "income. The extract was prepared for a classic prediction task: whether a person earns more than 50,000 dollars "
    "a year. DataPact does not care about that task. It uses the table because it is public, it mixes numeric and "
    "categorical columns, and it already has a few honest quirks.",
    "Batches of this table arrive from upstream systems. A batch is accepted when every column keeps the type, units, "
    "bounds and allowed values written here, and when its distributions stay close to the reference sample. Anything "
    "else is a contract failure and should be explained to the data owner before the batch is used.",
    "Missing values are written as a question mark in the original files and loaded as nulls. Only workclass, "
    "occupation and native-country are allowed to be missing, and in the reference sample each of them is null for "
    "roughly two to six percent of rows. A sudden rise in that share means a feed problem, not a change in the population.",
]

COLUMN_NOTES = {
    "row_id": "Surrogate key added by DataPact when the two source files are joined. Every value must be unique within "
              "a batch. A repeated row_id means the same record was delivered twice, which usually comes from a retry "
              "or a join that fanned out.",
    "age": "Age of the person in whole years at the time of the survey. The survey only covers adults, so values below "
           "17 are not expected, and the source caps the top at 90. A batch where ages suddenly look like months or "
           "days has been converted somewhere upstream.",
    "workclass": "Broad type of employer, such as private company, local government or self-employed. It is blank "
                 "for people who were not in the labour force when surveyed.",
    "fnlwgt": "Final sampling weight assigned by the Census Bureau. It says how many people in the population a row "
              "stands for. It is a count of people, so it is a positive whole number, and it is not a dollar amount "
              "even though its magnitude can look like one.",
    "education": "Highest level of schooling completed, written as a label such as Bachelors or HS-grad. It carries "
                 "the same information as education-num, so the two columns should always agree.",
    "education-num": "Highest level of schooling as an ordered code from 1 (preschool) to 16 (doctorate). It is a code, "
                     "not a count of years, so multiplying or rescaling it has no meaning.",
    "marital-status": "Marital status as reported, for example Never-married or Married-civ-spouse.",
    "occupation": "Kind of work the person does, grouped into fourteen broad classes. Blank for people outside the "
                  "labour force.",
    "relationship": "The person's relationship to the head of the household, such as Husband, Wife or Own-child.",
    "race": "Race category as recorded by the survey, using its five original groups.",
    "sex": "Sex as recorded by the survey, Male or Female.",
    "capital-gain": "Capital gains for the year in whole US dollars. Most people have none, so the column is zero for "
                    "the large majority of rows. The value 99999 is a top code used by the source for very large gains; "
                    "it is legal and should not be treated as an error.",
    "capital-loss": "Capital losses for the year in whole US dollars. Like capital-gain it is zero for most rows, and "
                    "the largest value in the source is 4356.",
    "hours-per-week": "Usual hours worked per week, in whole hours. The source caps it at 99. Values in the hundreds "
                      "or thousands mean the unit has changed, for example to minutes or to hours per year.",
    "native-country": "Country of birth. The large majority of rows are United-States. It may be blank when the "
                      "country was not reported.",
    "income": "Income class used as the original prediction target, either <=50K or >50K per year.",
}

QUALITY_NOTES = [
    "Type rule. Numeric columns must hold numbers. A few legacy records written as text are tolerated, up to one "
    "percent of a batch. Above that, or when values appear with thousands separators or decimal points, an upstream "
    "export has changed the column's type.",
    "Null rule. Non-nullable columns should be complete. An isolated blank happens when one record is damaged in "
    "transit, but more than two percent blank in a batch is a feed problem. For the three nullable columns, the null "
    "share in a batch should stay within three percentage points of the reference share.",
    "Range rule. Values must stay within the documented minimum and maximum in the column table. One or two values "
    "just outside a bound can come from a stale dictionary, so up to half a percent of a batch is tolerated. A larger "
    "share outside the bounds is a defect.",
    "Unit rule. A numeric column must keep its unit. If the median of a batch moves by more than half again, or falls "
    "by a third, compared with the reference, the most likely cause is a silent unit conversion such as dollars to "
    "cents or hours to minutes.",
    "Level rule. A categorical column must only use the allowed levels listed in the level table, with at most one "
    "percent of values outside that list. It should also keep most of its common levels: if more than a quarter of "
    "the levels that make up at least one percent of the reference are missing, a mapping step has broken.",
    "Distribution rule. Each column's distribution is compared with the reference sample using the population "
    "stability index. A value above 0.25 is a large shift and should be explained even when every value is legal.",
    "Schema rule. Every column in this dictionary must be present under its exact name and in its usual position. "
    "A renamed or reordered column breaks every consumer that reads by name or by position.",
    "Key rule. row_id should be unique within a batch. An occasional repeated record from a delivery retry is "
    "tolerated, up to half a percent of the batch; more than that is a duplication bug that inflates counts and "
    "biases every average computed from the batch.",
]


def _p(text, style):
    return Paragraph(text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), style)


def build(path: Path = OUT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    body, h1, h2 = styles["BodyText"], styles["Heading1"], styles["Heading2"]
    small = styles["BodyText"].clone("small", fontSize=8, leading=10)
    story = [_p("Census Income Extract: Data Dictionary", styles["Title"]), Spacer(1, 6),
             _p("Owner: data platform team. Version 2.0. Applies to every batch of the census income feed.", body),
             Spacer(1, 10), _p("1. Overview", h1)]
    story += [_p(t, body) for t in OVERVIEW]

    story += [_p("2. Column table", h1),
              _p("Table 1 lists every column with its type, unit, documented bounds, and whether nulls are allowed. "
                 "Bounds are inclusive.", body), Spacer(1, 6)]
    rows = [["Column", "Kind", "Type", "Unit", "Minimum", "Maximum", "Nullable"]]
    for c in schema.ORDER:
        s = schema.BY_NAME[c]
        rows.append([c, s.kind, s.dtype, s.unit or "-", "-" if s.low is None else str(int(s.low)),
                     "-" if s.high is None else str(int(s.high)), "yes" if s.nullable else "no"])
    t = Table(rows, repeatRows=1)
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (-1, -1), "Helvetica", 8),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde8f6"))]))
    story += [t, PageBreak(), _p("3. Column descriptions", h1)]
    for c in schema.ORDER:
        story += [_p(f"3.{schema.ORDER.index(c) + 1} {c}", h2), _p(COLUMN_NOTES[c], body)]

    story += [PageBreak(), _p("4. Allowed levels", h1),
              _p("Table 2 lists the allowed levels for every categorical column. Spelling and capitalisation are part "
                 "of the contract; Private and private are different values.", body), Spacer(1, 6)]
    lrows = [["Column", "Allowed levels"]]
    for c in schema.CATEGORICAL:
        lrows.append([c, _p(", ".join(schema.BY_NAME[c].levels), small)])
    lt = Table(lrows, colWidths=[1.3 * inch, 5.4 * inch], repeatRows=1)
    lt.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (0, -1), "Helvetica", 8),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde8f6"))]))
    story += [lt, Spacer(1, 12), _p("5. Quality expectations", h1)]
    story += [_p(t, body) for t in QUALITY_NOTES]
    SimpleDocTemplate(str(path), pagesize=letter, title="Census Income Extract: Data Dictionary",
                      author="DataPact", leftMargin=0.8 * inch, rightMargin=0.8 * inch, topMargin=0.6 * inch, bottomMargin=0.6 * inch).build(story)
    return path


if __name__ == "__main__":
    print(build())
