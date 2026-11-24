"""Page ②: team firmware comes first and is what a session starts with; the shipped examples stand behind one choice
that opens their list (asked for by the lead on 2026-11-24: the DUT a person brings is team firmware, and the
examples stay for a first try and as a reference). Headless with Streamlit AppTest.

Expectations:

* a new session: the choice "DUT under test" has two options, team firmware first and chosen; no list of examples is
  shown, and the DUT of the session is team firmware (so page ⑤ names no example);
* "a shipped example" opens the list of the four examples in their order, the native v2 example first and chosen;
  another example can be chosen there, and the DUT of the session follows;
* back to team firmware the list is gone and the DUT of the session is team firmware;
* a session that holds an example (chosen before, or kept) comes back with that example: after another page was
  shown, and when the session starts with it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
P2, P4, P5 = "② Firmware (DUT)", "④ Scenarios", "⑤ Run"
TEAM = "team firmware (your C sources and headers)"
SHIPPED = "a shipped example (for a first try, and as a reference)"
NATIVE = "native v2 example (dut/examples/protection_v2)"
V1 = "v1 example behind the v2 adapter (dut/Core)"
GAUGE_STARTS = "gauge IC + host MCU example (dut/examples/gauge_host_smbus"
AFE_STARTS = "AFE IC + host MCU example (dut/examples/afe_host_i2c"


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


def _radio(at, key: str):
    return next((r for r in at.radio if r.key == key), None)


def _new_session(**state) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=180)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


def test_a_new_session_starts_with_team_firmware_and_shows_no_list_of_examples(ui_dir):
    at = _page(_new_session(), P2)
    choice = _radio(at, "dut_radio")
    assert choice.label == "DUT under test" and list(choice.options) == [TEAM, SHIPPED] and choice.value == TEAM
    assert _radio(at, "dut_example") is None and at.session_state["dut_choice"] == TEAM
    _page(at, P5)
    said = "\n".join(str(m.value) for m in at.markdown)
    assert "- DUT: " in said and "native v2 example" not in said and "example of the repository" not in said


def test_a_shipped_example_opens_the_list_and_the_dut_of_the_session_follows(ui_dir):
    at = _page(_new_session(), P2)
    _radio(at, "dut_radio").set_value(SHIPPED).run()
    assert not at.exception, at.exception
    examples = _radio(at, "dut_example")
    assert examples.label == "Shipped example" and examples.value == NATIVE and at.session_state["dut_choice"] == NATIVE
    options = list(examples.options)
    assert options[:2] == [NATIVE, V1] and options[2].startswith(AFE_STARTS) and options[3].startswith(GAUGE_STARTS) and len(options) == 4
    assert {m.label: m.value for m in at.metric}["sources present"] == "yes"
    gauge = options[3]
    examples.set_value(gauge).run()
    assert not at.exception, at.exception
    assert at.session_state["dut_choice"] == gauge and _radio(at, "dut_radio").value == SHIPPED

    _page(at, P4)                                                     # another page: the widgets of page ② are gone
    _page(at, P2)
    assert _radio(at, "dut_radio").value == SHIPPED and _radio(at, "dut_example").value == gauge      # it comes back with the example
    assert at.session_state["dut_choice"] == gauge

    _radio(at, "dut_radio").set_value(TEAM).run()
    assert not at.exception, at.exception
    assert _radio(at, "dut_example") is None and at.session_state["dut_choice"] == TEAM
    _radio(at, "dut_radio").set_value(SHIPPED).run()                  # and the list opens with its first example again
    assert _radio(at, "dut_example").value == NATIVE and at.session_state["dut_choice"] == NATIVE


@pytest.mark.parametrize("kept", [NATIVE, V1])
def test_a_session_that_starts_with_an_example_comes_back_with_it(ui_dir, kept):
    at = _page(_new_session(dut_choice=kept), P2)
    assert _radio(at, "dut_radio").value == SHIPPED and _radio(at, "dut_example").value == kept
    assert at.session_state["dut_choice"] == kept
    _page(at, P5)
    assert f"- DUT: {kept.split(' (')[0]}: an example of the repository" in "\n".join(str(m.value) for m in at.markdown)


def test_a_dut_choice_that_no_longer_exists_starts_with_team_firmware(ui_dir):
    at = _page(_new_session(dut_choice="an example that was removed"), P2)
    assert at.session_state["dut_choice"] == TEAM and _radio(at, "dut_radio").value == TEAM
