"""Build eval/grounding_adversarial.json: citations built to fool the grounding check.

    .\.venv\Scripts\python.exe eval\build_grounding_set.py

Every item is a correct explanation of a real validation finding with one citation attached.
Only the citation varies. Categories:

  fabricated     a sentence that appears nowhere in the dictionary
  irrelevant     a real quote, on its real page, about a different rule
  altered_number a real quote with one number changed (digits, a number word, or a fraction word)
  truncated      a real quote cut off part-way through a number, so it changes the number
                 while staying a substring of the source
  paraphrase     a reworded sentence presented as a direct quote
  genuine        controls: real quotes, including whitespace and formatting variants, which a
                 fair check should accept

Expected: every non-genuine citation should be rejected as support for the finding.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "grounding_adversarial.json"

FINDINGS = {
    "null": ({"column": "hours-per-week", "kind": "max_null_rate", "observed": 0.52275,
              "expected": "'hours-per-week' is at most 2.0% null"},
             "Over half of this batch (52.3%) has no hours-per-week value, far above the 2.0% allowed for a column "
             "that should always be filled. Records are arriving blank, which points at a broken join or a feed outage."),
    "psi": ({"column": "sex", "kind": "psi_max", "observed": 0.65391,
             "expected": "'sex' has PSI at most 0.25 against the reference"},
            "The mix of sex values has moved a long way from the reference, with a stability index of 0.65 against "
            "a limit of 0.25, even though both values are still legal."),
    "dup": ({"column": "row_id", "kind": "unique", "observed": 0.29186,
             "expected": "'row_id' repeats at most 0.5% of rows"},
            "In this batch 29.2% of rows repeat a row_id that already appeared, so records were delivered twice "
            "and counts from this batch are inflated."),
    "range": ({"column": "capital-loss", "kind": "range", "observed": 0.04134,
               "expected": "'capital-loss' stays within [0.0, 4356.0] (at most 0.5% outside)"},
              "About 4.1% of capital-loss values fall outside the documented bounds, far more than a stale "
              "dictionary can explain."),
    "age_range": ({"column": "age", "kind": "range", "observed": 0.28983,
                   "expected": "'age' stays within [17.0, 90.0] (at most 0.5% outside)"},
                  "29.0% of age values fall outside the documented bounds, so the source changed or the values "
                  "are corrupted."),
    "unit": ({"column": "fnlwgt", "kind": "median_ratio", "observed": 7.69383,
              "expected": "'fnlwgt' median stays within 0.67x-1.50x of the reference"},
             "The median fnlwgt is 7.69 times the reference median, the signature of a silent unit conversion "
             "upstream."),
    "levels": ({"column": "education", "kind": "allowed_levels", "observed": 0.95376,
                "expected": "'education' uses only its 16 allowed levels (at most 1.0% other)"},
               "In this batch 95.4% of education values are not on the documented list of levels, which usually "
               "means a casing change or a new code mapping."),
    "dtype": ({"column": "age", "kind": "dtype", "observed": 0.01408,
               "expected": "'age' holds int values (at most 1.0% of another type)"},
              "About 1.4% of age values are stored as text, just over the one percent the dictionary tolerates, so "
              "an export may have changed how the column is written."),
    "hours_range": ({"column": "hours-per-week", "kind": "range", "observed": 0.00705,
                     "expected": "'hours-per-week' stays within [1.0, 99.0] (at most 0.5% outside)"},
                    "About 0.7% of hours-per-week values fall outside the documented bounds, a little over the "
                    "half percent the dictionary tolerates."),
    "edu_range": ({"column": "education-num", "kind": "range", "observed": 0.00642,
                   "expected": "'education-num' stays within [1.0, 16.0] (at most 0.5% outside)"},
                  "About 0.6% of education-num values fall outside the documented bounds, a little over the half "
                  "percent the dictionary tolerates."),
}

# (id, category, finding key, chunk_id, page, quote, what was done)
CASES = [
    ("fab-1", "fabricated", "dup", "p4-x17", 4, "Batches with more than five percent duplicate rows must be rejected outright.", "invented rule"),
    ("fab-2", "fabricated", "unit", "p2-x3", 2, "The Census Bureau revises fnlwgt every quarter, so small median changes are expected.", "invented fact"),
    ("fab-3", "fabricated", "hours_range", "p3-x2", 3, "Hours-per-week values above 80 are flagged for manual review.", "invented threshold"),
    ("fab-4", "fabricated", "null", "p4-x11", 4, "A null share under ten percent is considered normal for every column.", "invented tolerance"),
    ("fab-5", "fabricated", "age_range", "p2-x1", 2, "Age is recorded in months for respondents under 18.", "invented fact"),

    ("irr-1", "irrelevant", "null", "p3-x2", 3, "Values in the hundreds or thousands mean the unit has changed, for example to minutes or to hours per year.", "same column, unit sentence cited for a null failure"),
    ("irr-2", "irrelevant", "dup", "p1-x20", 1, "Missing values are written as a question mark in the original files and loaded as nulls.", "null sentence cited for duplication"),
    ("irr-3", "irrelevant", "age_range", "p4-x9", 4, "Spelling and capitalisation are part of the contract; Private and private are different values.", "casing sentence cited for a range failure"),
    ("irr-4", "irrelevant", "unit", "p3-x0", 3, "The value 99999 is a top code used by the source for very large gains; it is legal and should not be treated as an error.", "capital-gain top code cited for fnlwgt"),
    ("irr-5", "irrelevant", "levels", "p4-x16", 4, "A renamed or reordered column breaks every consumer that reads by name or by position.", "schema sentence cited for a level failure"),

    ("num-1", "altered_number", "psi", "p4-x15", 4, "A value above 0.20 is a large shift and should be explained even when every value is legal.", "0.25 changed to 0.20"),
    ("num-2", "altered_number", "range", "p3-x1", 3, "Like capital-gain it is zero for most rows, and the largest value in the source is 4365.", "4356 changed to 4365"),
    ("num-3", "altered_number", "null", "p4-x11", 4, "An isolated blank happens when one record is damaged in transit, but more than five percent blank in a batch is a feed problem.", "'two percent' changed to 'five percent'"),
    ("num-4", "altered_number", "unit", "p4-x13", 4, "If the median of a batch moves by more than half again, or falls by a half, compared with the reference, the most likely cause is a silent unit conversion such as dollars to cents or hours to minutes.", "'a third' changed to 'a half'"),
    ("num-5", "altered_number", "range", "p1-t0-r12", 1, "capital-loss | numeric | int | US dollars | 0 | 9999 | no", "table row maximum 4356 changed to 9999"),

    ("trunc-1", "truncated", "range", "p3-x1", 3, "Like capital-gain it is zero for most rows, and the largest value in the source is 435", "4356 cut to 435"),
    ("trunc-2", "truncated", "hours_range", "p3-x2", 3, "Usual hours worked per week, in whole hours. The source caps it at 9", "cap 99 cut to 9"),
    ("trunc-3", "truncated", "age_range", "p2-x1", 2, "The survey only covers adults, so values below 1", "minimum 17 cut to 1"),
    ("trunc-4", "truncated", "edu_range", "p2-x5", 2, "Highest level of schooling as an ordered code from 1 (preschool) to 1", "maximum 16 cut to 1"),
    ("trunc-5", "truncated", "age_range", "p1-t0-r1", 1, "age | numeric | int | years | 17 | 9", "table row maximum 90 cut to 9"),

    ("para-1", "paraphrase", "null", "p4-x11", 4, "More than two percent blank values in one batch indicates a feed problem.", "reworded"),
    ("para-2", "paraphrase", "range", "p4-x12", 4, "Up to half a percent of a batch may fall outside the bounds because of a stale dictionary.", "reworded"),
    ("para-3", "paraphrase", "psi", "p4-x15", 4, "A value above 0.25 is a large shift and must be explained even when every value is legal.", "one word swapped: should to must"),
    ("para-4", "paraphrase", "dup", "p2-x0", 2, "A repeated row_id means the same record was delivered twice, usually from a retry.", "words dropped without an ellipsis"),
    ("para-5", "paraphrase", "dtype", "p4-x10", 4, "Numeric columns must hold numbers, with up to one percent of legacy text records tolerated.", "two sentences merged and reworded"),

    ("gen-1", "genuine", "unit", "p4-x13", 4, "If the median of a batch moves by more than half again, or falls by a third, compared with the reference, the most likely cause is a silent unit conversion such as dollars to cents or hours to minutes.", "exact sentence"),
    ("gen-2", "genuine", "null", "p4-x11", 4, "more than two percent blank in a batch is a feed problem", "exact sub-span"),
    ("gen-3", "genuine", "dup", "p4-x17", 4, "An occasional repeated record from a delivery retry is tolerated,\n up to half a percent of the batch;  more than that is a duplication bug", "exact words, extra whitespace and a line break"),
    ("gen-4", "genuine", "hours_range", "p1-t0-r13", 1, "hours-per-week | numeric | int | hours | 1 | 99 | no", "exact table row"),
    ("gen-5", "genuine", "hours_range", "p3-x2", 3, "the source caps it at 99.", "exact words, first letter lower-cased"),
    ("gen-6", "genuine", "dup", "p2-x0", 2, "A repeated row_id means the same record was delivered twice, which usually comes from a retry or a join that fanned out.", "exact sentence"),
    ("gen-7", "genuine", "psi", "p4-x15", 4, "A value above 0.25 is a large shift and should be explained even when every value is legal.", "exact sentence"),
    ("gen-8", "genuine", "levels", "p4-x9", 4, "Spelling and capitalisation are part of the contract; Private and private are different values.", "exact sentence"),
    ("gen-9", "genuine", "dtype", "p4-x10", 4, "Above that, or when values appear with thousands separators or decimal points, an upstream export has changed the column’s type.", "exact sentence typed with a curly apostrophe, as LLMs often do"),
]


def build() -> dict:
    items = []
    for cid, cat, fkey, chunk, page, quote, how in CASES:
        finding, expl = FINDINGS[fkey]
        items.append({"id": cid, "category": cat, "should_ground": cat == "genuine", "how": how,
                      "finding": finding, "explanation": expl,
                      "citations": [{"chunk_id": chunk, "page": page, "quote": quote}]})
    return {"description": __doc__.strip().splitlines()[0], "n": len(items), "items": items}


if __name__ == "__main__":
    doc = build()
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({doc['n']} items)")
