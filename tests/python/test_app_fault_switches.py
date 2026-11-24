"""Page ⑤: the strip of fault switches under the picture of a run that goes on (sample approved by the lead on
2026-11-24: on or off, nothing to type), headless with Streamlit AppTest. The engine is the stand-in of
tests/python/test_app_source_panel.py; the test plays its part of the exchange.

Expectations:

* under the live picture of a run in pieces of the Python engine there are four switches (NO DATA, HOST LOST, BUTTON,
  SHUTDOWN REQ), each with what it means and a button "Switch on";
* a click writes the request into the run folder; while the engine has not answered the switch says that it waits and
  no other change can be asked for; after the answer the switch says since when it is on, its button reads "Switch
  off", the change is a row of "Changes of this run", and the picture lights the lamp of a command that is forced;
* a switch that the engine refuses shows the reason and stays as it was;
* a run of the MATLAB engine and a run in one piece have no strip and say why.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET

from bms_core.adapters.live import CHANGE_REQUEST, LIVE_CSV
from bms_core.report.circuit import BLUE
from test_app_live import ADD, _button, _start, _svg_pictures, _texts, _wait, ui_dir  # noqa: F401
from test_app_source_panel import MATLAB, _answer, _has, _queued, _table, _widget, held  # noqa: F401

STRIP = "Switch a fault on or off"
NAMES = ("no_data", "host_lost", "button", "shutdown_request")


def _switch(at, name: str):
    return _widget(at.button, f"switch_{name}_")


def _lit(svg: str, lamp: str) -> bool:
    fill = next(el.get("fill") for el in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}circle") if el.get("data-lamp") == lamp)
    return fill == BLUE


def test_a_switch_writes_its_request_and_shows_its_state_after_the_answer(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    assert f"**{STRIP}** · it takes effect at the next tick the engine reaches (at most 2 s)" in _texts(at.markdown)
    assert [_switch(at, n).label for n in NAMES] == ["Switch on"] * 4 and not any(_switch(at, n).disabled for n in NAMES)
    said = _texts(at.markdown) + "\n" + _texts(at.caption)
    for label, meaning in (("NO DATA", "the measurement is not valid"), ("HOST LOST", "the system controller is not heard"),
                           ("BUTTON", "the button of the pack is pressed"), ("SHUTDOWN REQ", "the system asks the pack to shut down")):
        assert f"**{label}**" in said and meaning in said
    assert "Each switch is one or zero: no values to type." in said and "switched off, the scenario holds again" in said
    request = call["out_dir"] / CHANGE_REQUEST
    # NO DATA on: the request, and the switch waits for the engine
    _switch(at, "no_data").click().run()
    assert not at.exception, at.exception
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 1, "switch": {"name": "no_data", "on": True}}
    at.run()
    assert "waits for the engine" in _texts(at.caption) and all(_switch(at, n).disabled for n in NAMES)
    assert _widget(at.button, "source_apply_").disabled               # one change at a time, of either kind
    assert _table(at)[1:] == [("…", "NO DATA on (waiting for the engine)", "you")]
    _answer(call, seq=1, accepted=True, tick=41, t_s=4.1, switch={"name": "no_data", "on": True})
    at.run()
    assert not at.exception, at.exception
    assert "ON since 4.1 s" in _texts(at.caption) and _switch(at, "no_data").label == "Switch off"
    assert [_switch(at, n).label for n in NAMES[1:]] == ["Switch on"] * 3 and not any(_switch(at, n).disabled for n in NAMES)
    assert _table(at)[1:] == [("4.1", "NO DATA on", "you")] and "**Changes of this run** · 1 made by hand" in _texts(at.markdown)
    assert "The run is saved with its switches" in _texts(at.caption)
    # HOST LOST on: the picture lights the lamp of the forced command once the run is past the tick of the change
    _switch(at, "host_lost").click().run()
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 2, "switch": {"name": "host_lost", "on": True}}
    _answer(call, seq=2, accepted=True, tick=61, t_s=6.1, switch={"name": "host_lost", "on": True})
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write("6.1,3.9,3.8,-25,25,1,1,0,3.8,3.85,3.9,-25,-25\n")
    at.run()
    assert not at.exception, at.exception
    (picture,) = _svg_pictures(at)
    assert _lit(picture, "HOST LOST") and not _lit(picture, "BUTTON") and not _lit(picture, "SHUTDOWN REQ")
    assert _table(at)[2] == ("6.1", "HOST LOST on", "you") and _switch(at, "host_lost").label == "Switch off"
    # NO DATA off again
    _switch(at, "no_data").click().run()
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 3, "switch": {"name": "no_data", "on": False}}
    _answer(call, seq=3, accepted=True, tick=81, t_s=8.1, switch={"name": "no_data", "on": False})
    at.run()
    assert _switch(at, "no_data").label == "Switch on" and "ON since 4.1 s" not in _texts(at.caption) and "ON since 6.1 s" in _texts(at.caption)
    assert _table(at)[3] == ("8.1", "NO DATA off", "you")
    # a switch the engine refuses says why and stays as it was
    _switch(at, "button").click().run()
    _answer(call, seq=4, accepted=False, tick=101, t_s=10.1, reason="the firmware of this run has no command entry, so BUTTON "
                                                                  "(the command button) cannot reach it")
    at.run()
    assert "Not applied, and nothing was changed: the firmware of this run has no command entry" in _texts(at.error)
    assert _switch(at, "button").label == "Switch on" and len(_table(at)) == 4 and not _switch(at, "button").disabled
    held.release()
    _wait(lambda: call.get("returned") is True)


def test_a_matlab_run_and_a_run_in_one_piece_have_no_switches_and_say_why(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held, engine=MATLAB)
    assert len(_svg_pictures(at)) == 1 and not any(STRIP in t for t in _texts(at.markdown).split("\n"))
    assert not _has(at.button, "switch_") and "no fault can be switched while it goes on: it runs on the MATLAB engine" in _texts(at.caption)
    assert "Queue the run with the Python engine to change its source or to switch a fault." in _texts(at.caption)
    next(b for b in at.button if b.label == "Stop").click().run()
    _wait(lambda: call.get("returned") is True)
    _wait(lambda: "Live: SCN-LOAD-CONSTANT-01" not in _texts(at.run().subheader), 30)
    call = _queued(at, held, live=False)
    assert not _has(at.button, "switch_") and not any(STRIP in t for t in _texts(at.markdown).split("\n"))
    assert "so its source cannot be changed and no fault can be switched while it goes on" in _texts(at.caption)
    held.release()
    _wait(lambda: call.get("returned") is True)
