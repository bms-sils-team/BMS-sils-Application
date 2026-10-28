"""Streamlit UI smoke test (no MATLAB, no DLL build): every page renders without exceptions
and the requirements page offers the recommended DUT configuration."""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

APP = Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py"
PAGES = ["① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results", "⑦ Report"]


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(page):
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"


def test_requirements_page_shows_recommended_dut_config():
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.run()
    at.sidebar.radio[0].set_value("③ Requirements & thresholds").run()
    assert not at.exception
    assert at.session_state["dut_params"] is not None
    thr = at.session_state["dut_params"]["thresholds"]
    assert thr[:2] == [4.2, 4.1] and thr[8:] == [55.0, 50.0, -20.0, -15.0]


def test_scenarios_page_generates_selection():
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.run()
    at.sidebar.radio[0].set_value("④ Scenarios").run()
    assert not at.exception
    buttons = [b for b in at.button if "Generate" in b.label]
    assert buttons
    buttons[0].click().run()
    assert not at.exception
    assert len(at.session_state["selected_specs"]) > 0
