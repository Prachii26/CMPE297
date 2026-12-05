"""The source dataset: UCI Adult (Census Income), loaded offline from a pinned copy.

The archive is the one UCI publishes at
https://archive.ics.uci.edu/static/public/2/adult.zip . A copy is committed at
data/raw/adult.zip and its SHA-256 is pinned below, so after the first
download (or straight from a clean checkout) nothing touches the network.
If the file is missing it is downloaded once and checked against the hash.

adult.data and adult.test are concatenated (48,842 rows). Two cleanups only:
whitespace is stripped, the "?" placeholder becomes a real missing value, and
the trailing "." on income labels in adult.test is removed. A `row_id`
column (the row's position in the combined file) is added as the table's
key, which is what duplicate-row checks run against.
"""
from __future__ import annotations

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "adult.zip"
URL = "https://archive.ics.uci.edu/static/public/2/adult.zip"

COLUMNS = ["age", "workclass", "fnlwgt", "education", "education-num", "marital-status", "occupation",
           "relationship", "race", "sex", "capital-gain", "capital-loss", "hours-per-week",
           "native-country", "income"]


def _expected_digest() -> str:
    return (RAW.parent / "SHA256").read_text(encoding="utf-8").split()[0]


def ensure_raw() -> Path:
    """Return the pinned archive, downloading it once if it is missing."""
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(URL, headers={"User-Agent": "cmpe297-datapact"})
        RAW.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    digest = hashlib.sha256(RAW.read_bytes()).hexdigest()
    if digest != _expected_digest():
        raise RuntimeError(f"data/raw/adult.zip does not match the pinned SHA-256 ({digest[:12]}...)")
    return RAW


def load_adult() -> pd.DataFrame:
    z = zipfile.ZipFile(ensure_raw())
    frames = []
    for name in ("adult.data", "adult.test"):
        text = z.read(name).decode("utf-8")
        lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("|")]
        frames.append(pd.read_csv(io.StringIO("\n".join(lines)), header=None, names=COLUMNS,
                                  skipinitialspace=True, na_values=["?"]))
    df = pd.concat(frames, ignore_index=True)
    df["income"] = df["income"].str.rstrip(".")
    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].str.strip()
    df.insert(0, "row_id", np.arange(len(df), dtype=np.int64))
    return df
