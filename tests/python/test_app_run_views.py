"""The look of the app and page ⑤ in two views, headless with Streamlit AppTest.

Asked for by the lead on 2026-12-03, from the samples of that day: the look of IBM's Carbon Design System on every page,
a switch "Large text" for a room, and page ⑤ in two views, its settings and the live view of a run in pieces (the two
were one long page to scroll). Expectations:

* every page carries the look of the app (a piece of HTML that holds only a style); the switch "Large text" under the
  menu of the left panel adds a larger root font on every page, writes itself into the address (?text=large) and
  starts from it in a new session;
* Start of runs in pieces opens the live view: the picture, the switches, the panels and the curves, without the
  settings; "← Run settings" brings the settings back, which name the run that goes on and have the button to its live
  view; after Stop the live view says how the run ended and that its results are on page ⑥, and its button leads
  back to the settings;
* Start of a run in one piece (the choice "Live" off) stays on the settings;
* a new session opens page ⑤ with its settings while a run in pieces goes on, with the line and the button to its live
  view (the jobs are the app's, the view is the session's).
"""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core.adapters.live import LIVE_CSV  # noqa: E402
from test_app_live import (  # noqa: E402,F401
    APP, QUEUE, _add_load, _button, _page, _start, _svg_pictures, _texts, _wait, recorder, ui_dir,
)

PAGES = ["① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results", "⑦ Report"]
LOOK = "--bms-blue: #0f62fe"                        # a line of the style of every page (APP_STYLE)
LARGE = "html { font-size: 22px !important; }"      # the style of the switch "Large text" (LARGE_STYLE)
BACK = "← Run settings"


def _styles(at) -> str:
    return "\n".join(str(h.value) for h in at.html)


def _headers(at) -> list[str]:
    return [str(h.value) for h in at.header]


def _labels(at) -> list[str]:
    return [str(b.label) for b in at.button]


def test_every_page_has_the_look_and_the_switch_large_text_scales_every_page(ui_dir):
    at = AppTest.from_file(str(APP), default_timeout=180).run()
    assert not at.exception, at.exception
    for page in PAGES:
        _page(at, page)
        assert LOOK in _styles(at) and LARGE not in _styles(at), page
    switch = at.toggle(key="ui_large_text")
    assert switch.label == "Large text" and switch.value is False and "text" not in at.query_params
    switch.set_value(True).run()
    assert not at.exception, at.exception
    assert LARGE in _styles(at) and at.query_params.get("text") == "large"
    for page in PAGES:                              # the switch is in the left panel: it holds on every page
        _page(at, page)
        assert LOOK in _styles(at) and LARGE in _styles(at), page
    at.toggle(key="ui_large_text").set_value(False).run()
    assert LARGE not in _styles(at) and "text" not in at.query_params

    # a page loaded again with ?text=large in its address: a new session that starts with the switch on
    again = AppTest.from_file(str(APP), default_timeout=180)
    again.query_params["text"] = "large"
    again.run()
    assert not again.exception, again.exception
    assert again.toggle(key="ui_large_text").value is True and LARGE in _styles(again)


def test_start_opens_the_live_view_and_its_button_leads_back_to_the_settings(ui_dir, recorder):
    at = _add_load(_start(), "SCN-LOAD-VIEW-01")
    _page(at, "⑤ Run")
    assert "⑤ Run" in _headers(at) and QUEUE in _labels(at) and BACK not in _labels(at)
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1)
    call = recorder[0]
    _wait(lambda: (call["out_dir"] / LIVE_CSV).exists())
    at.run()
    assert not at.exception, at.exception
    # the live view: the run, its picture and its curves, and none of the settings
    assert "Live: SCN-LOAD-VIEW-01" in _texts(at.subheader) and len(_svg_pictures(at)) == 1
    assert len(at.get("vega_lite_chart")) == 3 and "0.1 s of at most 3600 s simulated" in _texts(at.caption)
    assert "⑤ Run" not in _headers(at) and QUEUE not in _labels(at)
    assert not [w for w in at.radio if w.key == "run_engine"] and not [w for w in at.checkbox if w.key == "run_live"]
    assert BACK in _labels(at) and "Stop" in _labels(at)
    assert "How this view works" in [e.label for e in at.expander]

    # the settings, which name the run that goes on, and the way back to its live view
    _button(at, BACK).click().run()
    assert not at.exception, at.exception
    assert "⑤ Run" in _headers(at) and QUEUE in _labels(at)
    assert "SCN-LOAD-VIEW-01 runs: its live view shows it." in _texts(at.info)
    assert "Live: SCN-LOAD-VIEW-01" not in _texts(at.subheader) and _svg_pictures(at) == []
    _button(at, "Live view →").click().run()
    assert not at.exception, at.exception
    assert "Live: SCN-LOAD-VIEW-01" in _texts(at.subheader)

    # Stop: the view says how the run ended and where its results are, and leads back to the settings
    _button(at, "Stop").click().run()
    _wait(lambda: call.get("returned") is True)
    _wait(lambda: "The live run has ended" in _texts(at.run().subheader), 30)
    assert "PASS · SCN-LOAD-VIEW-01" in _texts(at.markdown) and "Live: SCN-LOAD-VIEW-01" not in _texts(at.subheader)
    assert "its picture, its checks and its record are on page ⑥ Results" in _texts(at.caption)
    assert "Stop" not in _labels(at) and QUEUE not in _labels(at)
    _button(at, BACK).click().run()
    assert not at.exception, at.exception
    assert "⑤ Run" in _headers(at) and QUEUE in _labels(at)


def test_a_run_in_one_piece_stays_on_the_settings(ui_dir, recorder):
    at = _add_load(_start(), "SCN-FAST-VIEW-01")    # not a SCN-LOAD id: the stand-in ends the run at once
    _page(at, "⑤ Run")
    at.checkbox(key="run_live").uncheck().run()
    _button(at, QUEUE).click().run()
    assert not at.exception, at.exception
    _wait(lambda: len(recorder) == 1)
    assert recorder[0]["kw"] == {}
    assert "⑤ Run" in _headers(at) and "1 job(s) queued" in _texts(at.success) and BACK not in _labels(at)


def test_a_new_session_opens_the_settings_with_the_way_to_the_live_view_of_a_run_that_goes_on(ui_dir, recorder):
    at = _add_load(_start(), "SCN-LOAD-VIEW-02")
    _page(at, "⑤ Run")
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1)
    call = recorder[0]
    _wait(lambda: (call["out_dir"] / LIVE_CSV).exists())

    other = AppTest.from_file(str(APP), default_timeout=180).run()     # the page loaded again: a new session
    _page(other, "⑤ Run")
    assert "⑤ Run" in _headers(other) and "SCN-LOAD-VIEW-02 runs: its live view shows it." in _texts(other.info)
    assert "Live: SCN-LOAD-VIEW-02" not in _texts(other.subheader)
    _button(other, "Live view →").click().run()
    assert not other.exception, other.exception
    assert "Live: SCN-LOAD-VIEW-02" in _texts(other.subheader) and len(_svg_pictures(other)) == 1
    _button(other, "Stop").click().run()             # either session may stop it
    _wait(lambda: call.get("returned") is True)
