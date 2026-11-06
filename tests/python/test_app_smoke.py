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


def _selectbox(at, label: str):
    return next(s for s in at.selectbox if s.label == label)


def test_pack_page_shows_and_sets_the_initial_hysteresis_state_on_s6():
    """Reviewer finding (2026-11-03): S6 could be picked, but every closed-loop job then started all cells at the plant
    file's h0 = +1 without the page saying so. The pack page now states the state and lets it be chosen; a stage without
    hysteresis offers no such choice and writes no such field."""
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.run()
    assert not at.exception
    _selectbox(at, "Cell parameter stage").set_value("S6").run()
    assert not at.exception
    caps = " ".join(c.value for c in at.caption)
    assert "Stage S6 has the one-state OCV hysteresis (oneStateModel" in caps and "start every cell at h0 = +1" in caps
    hyst = _selectbox(at, "Initial hysteresis state of every cell")
    hyst.set_value("-1: discharge branch").run()
    assert not at.exception
    assert at.session_state["pack"]["initial_hysteresis_state"] == -1.0
    assert "start every cell at h0 = -1" in " ".join(c.value for c in at.caption)
    _selectbox(at, "Cell parameter stage").set_value("S5").run()
    assert not at.exception
    assert not [s for s in at.selectbox if s.label == "Initial hysteresis state of every cell"]
    assert at.session_state["pack"]["initial_hysteresis_state"] is None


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
