"""The held-out split must be unreachable from tuning code."""
import re
from pathlib import Path

import pytest

from datapact import dataset

PKG = Path(__file__).resolve().parent.parent / "datapact"


def test_test_split_refuses_default_purpose():
    with pytest.raises(dataset.HeldOutAccessError):
        dataset.load_split("test")


def test_test_split_refuses_tuning_purpose():
    with pytest.raises(dataset.HeldOutAccessError):
        dataset.load_split("test", purpose="threshold_tuning")


def test_only_final_evaluation_code_reads_the_test_split():
    """Every call that names the test split must state final_evaluation, and only train.py
    (model scores), evaluate.py (contract and explanation scores), live_eval.py and live_followup.py (the same
    scores for the live LLM path) may make one."""
    hits = []
    for path in PKG.rglob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"dataset\.(load_split|iter_frames)\(\s*[\"']test[\"']", line):
                hits.append((path.name, line))
    assert {n for n, _ in hits} == {"train.py", "evaluate.py", "live_eval.py", "live_followup.py"}
    for name, line in hits:
        assert "final_evaluation" in line, (name, line)


def test_test_read_happens_after_thresholds_are_frozen():
    src = (PKG / "train.py").read_text(encoding="utf-8")
    read = src.index('dataset.load_split("test"')
    assert src.index("thresholds[a] =") < read
    assert src.index("joblib.dump(est") < read


def test_iter_frames_guards_the_test_split():
    with pytest.raises(dataset.HeldOutAccessError):
        next(dataset.iter_frames("test"))
