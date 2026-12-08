"""The demo app: every page renders, and the Break-it control catches an obvious defect."""
import os
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")


@pytest.fixture(scope="module")
def at():
    os.environ["DATAPACT_OFFLINE"] = "1"
    return st_testing.AppTest.from_file(APP, default_timeout=240).run()


def test_every_page_renders(at):
    for page in ["Data", "Profile & drift", "Predictions", "Contract", "Test results", "Metrics", "Break it"]:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, (page, [e.message for e in at.exception])


def test_break_it_catches_an_obvious_unit_change(at):
    at.sidebar.radio[0].set_value("Break it").run()
    at.selectbox[0].set_value("age")
    at.selectbox[1].set_value("unit_change")
    at.select_slider[0].set_value("obvious")
    at.button[0].click().run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Model verdict"] == "flagged"
    assert int(metrics["Contract rules failed"]) >= 1
    assert any("Caught by" in s.value for s in at.success)


def test_app_import_chain_needs_no_torch():
    """Streamlit Cloud installs app/requirements.txt, which leaves torch out. The app's imports must not need it."""
    import subprocess
    import sys
    code = (
        "import importlib.abc, sys\n"
        "class NoTorch(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path, target=None):\n"
        "        if name == 'torch' or name.startswith('torch.'):\n"
        "            raise ModuleNotFoundError(name)\n"
        "sys.meta_path.insert(0, NoTorch())\n"
        "from datapact.agents import pipeline, profiler\n"
        "profiler.trained()\n"
        "assert 'torch' not in sys.modules\n"
    )
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]


def test_app_requirements_leave_torch_out_and_match_sklearn():
    root = Path(__file__).resolve().parent.parent
    pins = {line.split("==")[0].lower(): line.split("==")[1].strip()
            for line in (root / "app" / "requirements.txt").read_text().splitlines() if "==" in line}
    main = {line.split("==")[0].lower(): line.split("==")[1].strip()
            for line in (root / "requirements.txt").read_text().splitlines() if "==" in line}
    assert "torch" not in pins
    assert pins["scikit-learn"] == main["scikit-learn"]
