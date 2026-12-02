"""Page ⑤: the panel that changes the source of a run while it goes on (sample approved by the lead on 2026-11-24),
headless with Streamlit AppTest. The engine is a stand-in that holds a run until it is released; the test plays its
part of the exchange (the answers in ``change.applied``).

Expectations:

* next to the live picture of a run in pieces of the Python engine the panel offers a load, a charger or nothing, with
  the fields of the choice, and says how long a piece of this run is and how long a piece is at every speed;
* "Apply" writes the request into the run folder (``change.request``, numbered upwards); while the engine has not
  answered, the table says that the change waits and no second request can be written; after the answer the table
  shows the change with its time, as one a person made, and the live picture draws the source the run has now;
* a source that is none is not written and says why; a request the engine refuses shows its reason and adds no row;
* a run of the MATLAB engine and a run in one piece have no panel and say why.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from bms_core import dut_build as db
from bms_core.adapters.live import CHANGE_APPLIED, CHANGE_REQUEST, LIVE_CSV
from test_app_live import ADD, QUEUE, _button, _page, _start, _svg_pictures, _texts, _wait, ui_dir  # noqa: F401

PANEL = "Change the source while the run goes on"
APPLY = "Apply from the next tick the engine reaches"
CHARGER = "Charger (CC-CV)"
NOTHING = "Nothing connected"
MATLAB = "MATLAB (Simulink with Simscape Battery)"
PYTHON = "Python engine (no MATLAB)"
NOT_MATLAB = "it runs on the MATLAB engine, which keeps its fixed schedule until the same reader is built there"
NOT_ONE_PIECE = "runs in one piece (the choice \"Live\" was off when it was queued), so its source cannot be changed"
LIVE_HEAD = ("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,charge_enable,discharge_enable,"
             "fault_mask,v_group_1,v_group_2,v_group_3,i_pack_a,i_cmd_a\n")


@pytest.fixture
def held(tmp_path, monkeypatch):
    """Closed-loop runs end in a list and are held until ``release`` is set (at most 60 s): [{"spec", "kw", "out_dir"}].
    A run in pieces writes two rows of live.csv first, as an engine that has started."""
    import threading

    import bms_core.run_ids
    import bms_core.tier_b

    class Calls(list):
        """The calls of the stand-in engine; ``release()`` lets the held runs end, ``hold()`` holds the next ones."""

    calls = Calls()
    release = threading.Event()
    calls.release, calls.hold = release.set, release.clear

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        calls.append({"spec": spec, "kw": kw, "out_dir": out})
        if kw.get("live"):
            (out / LIVE_CSV).write_text(LIVE_HEAD + "0,3.9,3.8,-25,25,1,1,0,3.8,3.85,3.9,-25,-25\n"
                                        "0.1,3.899,3.799,-25,25,1,1,0,3.799,3.849,3.899,-25,-25\n", encoding="utf-8")
            stop = kw["stop"]
            deadline = time.time() + 60
            while not (release.is_set() or stop.is_set()) and time.time() < deadline:
                time.sleep(0.02)
        else:
            release.wait(60)
        calls[-1]["returned"] = True
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", lambda root: tmp_path / "runs" / f"RUN-{len(calls) + 1}")
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    monkeypatch.setattr(db, "find_vcvars", lambda: (Path("C:/stand-in/vcvars64.bat"), "a stand-in"))
    yield calls
    release.set()


def _settings_again(at) -> None:
    """Page ⑤ shows the live view after a Start of runs in pieces, also after they ended (since 2026-12-03, asked for
    by the lead); its button "← Run settings" brings the settings back."""
    back = [b for b in at.button if b.label == "← Run settings"]
    if back:
        back[0].click().run()
        assert not at.exception, at.exception


def _queued(at, held, *, engine: str = PYTHON, live: bool = True, speed: str | None = None) -> dict:
    """Page ⑤ with the selection queued; the call of the stand-in engine once it has started."""
    _page(at, "⑤ Run")
    _settings_again(at)
    held.hold()
    at.radio(key="run_engine").set_value(engine).run()
    if at.checkbox(key="run_live").value is not live:
        at.checkbox(key="run_live").set_value(live).run()
    if speed is not None:
        at.selectbox(key="run_speed").set_value(speed).run()
    before = len(held)
    _button(at, QUEUE).click().run()
    assert not at.exception, at.exception
    _wait(lambda: len(held) == before + 1)
    call = held[-1]
    if live:
        _wait(lambda: (call["out_dir"] / LIVE_CSV).exists())
    at.run()
    assert not at.exception, at.exception
    return call


def _widget(elements, prefix: str):
    return next(e for e in elements if str(e.key or "").startswith(prefix))


def _has(elements, prefix: str) -> bool:
    return any(str(e.key or "").startswith(prefix) for e in elements)


def _table(at) -> list:
    """The rows of the table of changes: [(t, source, set by)]."""
    frame = next(d.value for d in at.dataframe if list(d.value.columns) == ["t [s]", "source", "set by"])
    return [tuple(r) for r in frame.itertuples(index=False)]


def _answer(call: dict, **line) -> None:
    with (call["out_dir"] / CHANGE_APPLIED).open("ab") as fh:
        fh.write((json.dumps(line) + "\n").encode("utf-8"))


def test_the_panel_writes_the_request_and_the_table_shows_the_change_after_the_answer(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()                                   # SCN-LOAD-CONSTANT-01: 25 A until Stop
    call = _queued(at, held)
    assert call["kw"]["adapter"] == "python" and call["kw"]["live"] == {"chunk_s": 2.0, "pace": 0.0}
    assert f"**{PANEL}**" in _texts(at.markdown) and NOT_MATLAB not in _texts(at.caption)
    kind = _widget(at.radio, "source_kind_")
    assert list(kind.options) == ["Load", CHARGER, NOTHING] and kind.value == "Load"
    assert _widget(at.number_input, "source_load_a_").value == 25.0  # what the scenario draws
    hint = _texts(at.caption)
    assert "this run goes in pieces of 2 s of simulated time, so within 2 s" in hint
    assert "A piece is 2 s at full speed, 0.5 s at real time, 2 s at 10 times real time." in hint
    assert "The pack, the gauge and the firmware keep their state: nothing is started again." in hint
    assert "The run is saved with these changes as its scenario" in hint and "The MATLAB engine keeps its fixed schedule" in hint
    assert _table(at) == [("0.0", "Load · constant −25 A", "scenario")] and "**Changes of this run** · 0 made by hand" in _texts(at.markdown)
    request = call["out_dir"] / CHANGE_REQUEST
    assert not request.exists()
    # nothing connected: the request is written, and the table says that it waits for the engine
    kind.set_value(NOTHING).run()
    assert not _has(at.number_input, "source_load_a_") and "No current is asked for." in _texts(at.caption)
    _widget(at.button, "source_apply_").click().run()
    assert not at.exception, at.exception
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 1, "source": {"kind": "none"}}
    assert _table(at)[1:] == [("…", "Nothing connected (waiting for the engine)", "you")]
    at.run()                                                         # the next look at the run, a second later
    assert _widget(at.button, "source_apply_").disabled               # one request at a time
    assert _table(at)[1:] == [("…", "Nothing connected (waiting for the engine)", "you")]
    assert "Live: SCN-LOAD-CONSTANT-01" in _texts(at.subheader)
    # the engine answers: the change is in the table with its time, and the picture draws the source the run has now
    _answer(call, seq=1, accepted=True, tick=61, t_s=6.1, source={"kind": "none"})
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write("6.1,3.92,3.82,0,25,1,1,0,3.82,3.87,3.92,0,0\n")
    at.run()
    assert not at.exception, at.exception
    assert _table(at) == [("0.0", "Load · constant −25 A", "scenario"), ("6.1", "Nothing connected", "you")]
    assert "**Changes of this run** · 1 made by hand" in _texts(at.markdown) and not _widget(at.button, "source_apply_").disabled
    (picture,) = _svg_pictures(at)
    assert 'data-source="none"' in picture and ">No request<" in picture
    # a charger: its fields, and the request with what they hold
    _widget(at.radio, "source_kind_").set_value(CHARGER).run()
    assert _widget(at.number_input, "source_charge_a_").value == 9.7 and _widget(at.number_input, "source_group_v_").value == 4.2
    assert _widget(at.number_input, "source_cutoff_a_").value == 0.0 and _widget(at.checkbox, "source_tell_").value is True
    assert "12.60 V at the terminals of the 3S pack" in _texts(at.caption)
    _widget(at.number_input, "source_charge_a_").set_value(9.8).run()
    _widget(at.number_input, "source_cutoff_a_").set_value(0.5).run()
    _widget(at.button, "source_apply_").click().run()
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 2, "source": {
        "kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2, "cutoff_a": 0.5, "tell_firmware": True}}
    _answer(call, seq=2, accepted=True, tick=141, t_s=14.1, source={"kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2,
                                                                   "cutoff_a": 0.5, "tell_firmware": True})
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write("14.1,3.95,3.85,9.8,25,1,1,0,3.85,3.9,3.95,9.8,9.8\n")
    at.run()
    assert _table(at)[2] == ("14.1", "Charger · 9.8 A, 4.20 V per group · stops below 0.5 A · charger_present 1", "you")
    (picture,) = _svg_pictures(at)
    assert 'data-source="charger"' in picture and ">Charger<" in picture and ">limit 12.60 V<" in picture
    # a source that is none is not written: the page says why
    _widget(at.radio, "source_kind_").set_value("Load").run()
    _widget(at.number_input, "source_load_a_").set_value(0.0).run()
    _widget(at.button, "source_apply_").click().run()
    assert "Not asked for: current_a must be above 0" in _texts(at.error)
    assert json.loads(request.read_text(encoding="utf-8"))["seq"] == 2 and len(_table(at)) == 3
    # a request the engine refuses shows its reason and adds no row
    _widget(at.number_input, "source_load_a_").set_value(30.0).run()
    _widget(at.button, "source_apply_").click().run()
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 3, "source": {"kind": "load", "current_a": 30.0}}
    _answer(call, seq=3, accepted=False, tick=201, t_s=20.1, reason="the stand-in engine refuses this one")
    at.run()
    assert "Not applied, and nothing was changed: the stand-in engine refuses this one." in _texts(at.error)
    assert len(_table(at)) == 3 and not _widget(at.button, "source_apply_").disabled
    held.release()
    _wait(lambda: call.get("returned") is True)


def test_the_hint_names_the_piece_of_the_run_at_every_speed(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    speeds = {"as fast as this PC simulates": ("pieces of 2 s of simulated time, so within 2 s", 2.0),
              "real time (1 s per second)": ("pieces of 0.5 s of simulated time (0.5 s on the clock), so within 0.5 s", 0.5),
              "10 times real time": ("pieces of 2 s of simulated time (0.2 s on the clock), so within 2 s", 2.0)}
    for speed, (said, chunk_s) in speeds.items():
        call = _queued(at, held, speed=speed)
        assert call["kw"]["live"]["chunk_s"] == chunk_s               # the piece the run was queued with
        assert said in _texts(at.caption) and "A piece is 2 s at full speed, 0.5 s at real time, 2 s at 10 times real time." in _texts(at.caption)
        next(b for b in at.button if b.label == "Stop").click().run()
        _wait(lambda: call.get("returned") is True)
        _wait(lambda: f"**{PANEL}**" not in _texts(at.run().markdown), 30)


def test_a_matlab_run_and_a_run_in_one_piece_say_why_they_have_no_panel(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    # a live run of the MATLAB engine: the picture, and the sentence instead of the panel
    call = _queued(at, held, engine=MATLAB)
    assert "adapter" not in call["kw"] and call["kw"]["live"]
    assert "Live: SCN-LOAD-CONSTANT-01" in _texts(at.subheader) and len(_svg_pictures(at)) == 1
    assert NOT_MATLAB in _texts(at.caption)
    assert "Queue the run with the Python engine to change its source or to switch a fault." in _texts(at.caption)
    assert f"**{PANEL}**" not in _texts(at.markdown) and not _has(at.radio, "source_kind_") and not _has(at.button, "source_apply_")
    next(b for b in at.button if b.label == "Stop").click().run()
    _wait(lambda: call.get("returned") is True)
    _wait(lambda: "Live: SCN-LOAD-CONSTANT-01" not in _texts(at.run().subheader), 30)
    assert NOT_MATLAB not in _texts(at.caption) and NOT_ONE_PIECE not in _texts(at.caption)      # no run: nothing to say
    # a run in one piece, of either engine: no live picture, and the sentence that says why its source stays
    for engine in (MATLAB, PYTHON):
        call = _queued(at, held, engine=engine, live=False)
        assert "live" not in call["kw"]
        captions = _texts(at.caption)
        assert f"SCN-LOAD-CONSTANT-01 {NOT_ONE_PIECE}" in captions and "only between the pieces of a live run" in captions
        assert f"**{PANEL}**" not in _texts(at.markdown) and not _has(at.radio, "source_kind_") and _svg_pictures(at) == []
        held.release()
        _wait(lambda: call.get("returned") is True)
        _wait(lambda: NOT_ONE_PIECE not in _texts(at.run().caption), 30)


def test_the_connection_resistance_stands_next_to_the_live_picture_and_only_the_picture_takes_it(ui_dir, held):  # noqa: F811
    """The wire resistance of the typed values of the picture stood in the fold above the picture. Since 2026-11-29 a
    run in pieces of the Python engine has it in the open, at the right of the picture (the lead asked for a
    connection resistance that can be changed while the run goes on): the picture shows the drop and the voltage at
    the terminals, and nothing is asked of the engine. The fold keeps the two resistors; a run of the MATLAB engine,
    which has no panel at the right, keeps all three in the fold."""
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    field = at.number_input(key="picture_live_wire_mohm")
    assert field.label == "Connection resistance [mΩ]" and field.value == 0.0
    (svg,) = _svg_pictures(at)
    assert ">R wire<" not in svg and "in the wire" not in svg
    field.set_value(20.0).run()
    assert not at.exception, at.exception
    (svg,) = _svg_pictures(at)
    assert ">R wire<" in svg and "20 mΩ" in svg and "V in the wire" in svg          # 25 A through 20 mΩ: 0.5 V
    assert at.session_state["picture_values"]["wire_mohm"] == 20.0
    assert not (call["out_dir"] / CHANGE_REQUEST).exists()                           # the run is not asked for anything
    keys = {w.key for w in at.number_input}
    assert {"picture_live_pchg_ohm", "picture_live_pdsg_ohm"} <= keys
    assert [w.label for w in at.number_input if w.key == "picture_live_wire_mohm"] == ["Connection resistance [mΩ]"]
    held.release()
    _wait(lambda: call.get("returned") is True)

    # the MATLAB engine: the picture over the whole width, the three typed values in the fold as before
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held, engine=MATLAB)
    assert at.number_input(key="picture_live_wire_mohm").label == "Wire resistance [mΩ]"
    held.release()
    _wait(lambda: call.get("returned") is True)
