"""The documented schema of the Adult table: what each column is supposed to be.

This is the machine-readable side of the data dictionary (the PDF the RAG
layer reads is generated from the same facts). Documented bounds are the
limits a data owner would publish; they are what "range violation" means.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    kind: str                       # "numeric", "categorical" or "key"
    dtype: str                      # "int" or "str"
    low: float | None = None        # documented lower bound (numeric)
    high: float | None = None       # documented upper bound (numeric)
    levels: tuple[str, ...] = field(default_factory=tuple)
    nullable: bool = False
    unit: str = ""
    description: str = ""


SPECS: list[ColumnSpec] = [
    ColumnSpec("row_id", "key", "int", 0, None, description="Row position in the combined source file; unique per row."),
    ColumnSpec("age", "numeric", "int", 17, 90, unit="years", description="Age of the person at the time of the survey."),
    ColumnSpec("workclass", "categorical", "str", levels=("Private", "Self-emp-not-inc", "Self-emp-inc", "Federal-gov",
               "Local-gov", "State-gov", "Without-pay", "Never-worked"), nullable=True,
               description="Kind of employer."),
    ColumnSpec("fnlwgt", "numeric", "int", 10_000, 1_500_000, unit="people",
               description="Census sampling weight: how many people the row stands for."),
    ColumnSpec("education", "categorical", "str", levels=("Bachelors", "Some-college", "11th", "HS-grad", "Prof-school",
               "Assoc-acdm", "Assoc-voc", "9th", "7th-8th", "12th", "Masters", "1st-4th", "10th", "Doctorate",
               "5th-6th", "Preschool"), description="Highest level of schooling completed."),
    ColumnSpec("education-num", "numeric", "int", 1, 16, unit="level",
               description="Education level as an ordered number from 1 (Preschool) to 16 (Doctorate)."),
    ColumnSpec("marital-status", "categorical", "str", levels=("Married-civ-spouse", "Divorced", "Never-married",
               "Separated", "Widowed", "Married-spouse-absent", "Married-AF-spouse"), description="Marital status."),
    ColumnSpec("occupation", "categorical", "str", levels=("Tech-support", "Craft-repair", "Other-service", "Sales",
               "Exec-managerial", "Prof-specialty", "Handlers-cleaners", "Machine-op-inspct", "Adm-clerical",
               "Farming-fishing", "Transport-moving", "Priv-house-serv", "Protective-serv", "Armed-Forces"),
               nullable=True, description="Kind of job."),
    ColumnSpec("relationship", "categorical", "str", levels=("Wife", "Own-child", "Husband", "Not-in-family",
               "Other-relative", "Unmarried"), description="Role of the person in the household."),
    ColumnSpec("race", "categorical", "str", levels=("White", "Asian-Pac-Islander", "Amer-Indian-Eskimo", "Other",
               "Black"), description="Race as recorded by the census."),
    ColumnSpec("sex", "categorical", "str", levels=("Female", "Male"), description="Sex as recorded by the census."),
    ColumnSpec("capital-gain", "numeric", "int", 0, 99_999, unit="US dollars",
               description="Capital gains in the survey year, in whole dollars."),
    ColumnSpec("capital-loss", "numeric", "int", 0, 4_356, unit="US dollars",
               description="Capital losses in the survey year, in whole dollars."),
    ColumnSpec("hours-per-week", "numeric", "int", 1, 99, unit="hours", description="Usual hours worked per week."),
    ColumnSpec("native-country", "categorical", "str", nullable=True, description="Country of origin.",
               levels=("United-States", "Cambodia", "England", "Puerto-Rico", "Canada", "Germany",
                       "Outlying-US(Guam-USVI-etc)", "India", "Japan", "Greece", "South", "China", "Cuba", "Iran",
                       "Honduras", "Philippines", "Italy", "Poland", "Jamaica", "Vietnam", "Mexico", "Portugal",
                       "Ireland", "France", "Dominican-Republic", "Laos", "Ecuador", "Taiwan", "Haiti", "Columbia",
                       "Hungary", "Guatemala", "Nicaragua", "Scotland", "Thailand", "Yugoslavia", "El-Salvador",
                       "Trinadad&Tobago", "Peru", "Hong", "Holand-Netherlands")),
    ColumnSpec("income", "categorical", "str", levels=("<=50K", ">50K"), description="Income band (the original label)."),
]

BY_NAME = {s.name: s for s in SPECS}
NUMERIC = [s.name for s in SPECS if s.kind == "numeric"]
CATEGORICAL = [s.name for s in SPECS if s.kind == "categorical"]
KEY = "row_id"
ORDER = [s.name for s in SPECS]
