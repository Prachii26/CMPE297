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


def test_only_train_py_requests_final_evaluation():
    """Every source line that names the test split must state final_evaluation, and only train.py may."""
    hits = []
    for path in PKG.glob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"dataset\.load_split\(\s*[\"']test[\"']", line):
                hits.append((path.name, line))
    assert hits, "expected train.py to read the test split once"
    for name, line in hits:
        assert name == "train.py", f"{name} reads the test split"
        assert "final_evaluation" in line


def test_test_read_happens_after_thresholds_are_frozen():
    src = (PKG / "train.py").read_text(encoding="utf-8")
    read = src.index('dataset.load_split("test"')
    assert src.index("thresholds[a] =") < read
    assert src.index("joblib.dump(est") < read
