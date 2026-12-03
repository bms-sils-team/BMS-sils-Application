"""Load settings on page ④, the live run with Stop on page ⑤ and the picture of the closed loop on pages ⑤ and ⑥,
headless with Streamlit AppTest.

Decisions of the team lead of 2026-11-16: a closed-loop run can be made from the settings of a load on the scenario
page, it goes on until Stop, and the closed loop is shown as a circuit with its values. MATLAB is replaced by a
recorder. Expectations:

* the load tab makes a closed-loop scenario from its settings and adds it to the selection; settings that give no
  profile say why and add nothing; it verifies only requirements that apply to the run and names the others;
* a queued closed-loop run gets the options of a run in pieces by default (the run can be watched and stopped), and
  none when the choice is switched off; the older tabs and the examples keep working with a load scenario selected;
* Stop reaches the running job as its stop event and never as a cancel; a job that does not run in pieces is left
  alone by Stop;
* while a job in pieces runs, page ⑤ draws the last row of its live.csv as a picture and offers Stop;
* page ⑥ draws a finished closed-loop run at the moment of its first change and at the moment the reader chooses.
"""

from __future__ import annotations

import base64
import json
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core.adapters.live import LIVE_CSV  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
ADD = "Add this run to the selection"
QUEUE = "Start"


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


DETAILS = "Checks, picture and record"      # page ⑥ folds what stands under the verdict summary of a run (2026-12-03)


def _details(at):
    """Page ⑥: unfold what stands under the verdict summary of a closed-loop run (its switch starts folded)."""
    fold = [t for t in at.toggle if t.label == DETAILS]
    if fold and not fold[0].value:
        fold[0].set_value(True).run()
        assert not at.exception, at.exception
    return at


def _svg_pictures(at) -> list[str]:
    """The SVG pictures of the page as text (st.image hands an SVG to the browser as a data URL)."""
    out = []
    for element in at.get("image"):
        for url in element.value:
            if url.startswith("data:image/svg+xml;base64,"):
                out.append(base64.b64decode(url.split(",", 1)[1]).decode("utf-8"))
    return out


def _button(at, label: str):
    return next(b for b in at.button if b.label == label)


def _settings_again(at) -> None:
    """Start of runs in pieces opens the live view of page ⑤ (2026-12-03); its button brings the settings back."""
    back = [b for b in at.button if b.label == "← Run settings"]
    if back:
        back[0].click().run()
        assert not at.exception, at.exception


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


@pytest.fixture
def recorder(tmp_path, monkeypatch):
    """Closed-loop runs end in a list instead of MATLAB: [{"spec", "kw", "out_dir"}]. A run in pieces writes two rows of
    live.csv and then waits for its stop event (at most 30 s), as the engine would go on until it is asked to end."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list[dict] = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append({"spec": spec, "kw": kw, "out_dir": Path(out_dir), "cancel": cancel})
        stopped = False
        if kw.get("live") and kw.get("hold", True) and getattr(spec, "id", "").startswith("SCN-LOAD"):
            out = Path(out_dir)
            out.mkdir(parents=True, exist_ok=True)
            if getattr(spec, "id", "").startswith("SCN-LOAD-HEAT"):     # a pack with a heat model also logs its cells
                (out / LIVE_CSV).write_text(
                    "t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,charge_enable,discharge_enable,"
                    "fault_mask,v_group_1,v_group_2,v_group_3,i_pack_a,i_cmd_a,temp_cell_max_c,temp_cell_min_c\n"
                    "0,3.9,3.8,-25,25,1,1,0,3.8,3.85,3.9,-25,-25,25,25\n"
                    "0.1,3.899,3.799,-25,25.01,1,1,0,3.799,3.849,3.899,-25,-25,25.02,25.0\n", encoding="utf-8")
            else:
                (out / LIVE_CSV).write_text(
                    "t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,charge_enable,discharge_enable,"
                    "fault_mask,v_group_1,v_group_2,v_group_3,i_pack_a,i_cmd_a\n"
                    "0,3.9,3.8,-25,25,1,1,0,3.8,3.85,3.9,-25,-25\n0.1,3.899,3.799,-25,25,1,1,0,3.799,3.849,3.899,-25,-25\n",
                    encoding="utf-8")
            stopped = kw["stop"].wait(30)
        calls[-1]["returned"] = True
        return {"engine": {"engine_status": "ok", "live": {"stopped_on_request": stopped}}, "results": {"verdict": "PASS", "checks": []}}

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", lambda root: Path(str(tmp_path / "runs" / f"RUN-{len(calls)}")))
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    return calls


def _start() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    return _page(at, "④ Scenarios")


def _wait(condition, seconds: float = 60.0) -> None:
    deadline = time.time() + seconds
    while not condition() and time.time() < deadline:
        time.sleep(0.05)
    assert condition()


# ----------------------------------------------------------------------------------------------- page 4: the load tab
def test_the_load_tab_adds_a_closed_loop_scenario_of_its_settings(ui_dir, recorder):
    at = _start()
    assert not at.tabs                  # since 2026-11-29 the form of a load is the page (it was its third tab)
    assert at.selectbox(key="load_shape").value == "constant" and at.number_input(key="load_level").value == 25.0
    assert at.checkbox(key="load_until_stop").value is True and at.number_input(key="load_cap_min").value == 60.0
    assert at.text_input(key="load_id").value == "SCN-LOAD-CONSTANT-01"
    _button(at, ADD).click().run()
    assert not at.exception
    (spec,) = [s for s in at.session_state["selected_specs"] if s.id == "SCN-LOAD-CONSTANT-01"]
    assert (spec.tier, spec.expect, spec.generator["family"], spec.generator["variant"]) == ("B", "no_trip", "LOAD", "constant")
    assert spec.stimulus == {"mode": "plant", "stop_time_s": 3600.0, "request": {"t": [0.0], "i_a": [-25.0]}}
    # a 25 A discharge at 25 degC: the charge channels and the other temperature regions do not apply and are named
    assert spec.verifies == ["REQ-CUV-TRIP-01", "REQ-OCD-TRIP-01", "REQ-OT-TRIP-01", "REQ-UT-TRIP-01"]
    captions = _texts(at.caption)
    assert "Verifies 4 requirement(s): REQ-CUV-TRIP-01, REQ-OCD-TRIP-01, REQ-OT-TRIP-01, REQ-UT-TRIP-01; expectation no_trip" in captions
    assert "REQ-COV-TRIP-01 (requested current -25 A outside [0, 13.58])." in captions
    assert "SCN-LOAD-CONSTANT-01 is selected: page ⑤ runs it until Stop." in _texts(at.success)
    assert "Runs to make (1)" in _texts(at.subheader)       # the list of the page; "Selected: ... closed loop 1" before


def test_a_square_charge_load_with_an_expected_channel(ui_dir, recorder):
    at = _start()
    at.selectbox(key="load_shape").set_value("square").run()
    at.radio(key="load_direction").set_value("charge").run()
    at.number_input(key="load_level").set_value(8.0).run()
    at.number_input(key="load_frequency").set_value(0.5).run()
    at.checkbox(key="load_until_stop").uncheck().run()
    at.number_input(key="load_duration").set_value(20.0).run()
    at.selectbox(key="load_expect").set_value("COV").run()
    at.text_input(key="load_id").set_value("scn-load-pulse-7").run()
    assert not at.exception
    _button(at, ADD).click().run()
    (spec,) = [s for s in at.session_state["selected_specs"] if s.id == "SCN-LOAD-PULSE-7"]
    assert spec.expect == "trip_latched" and spec.verifies == ["REQ-COV-TRIP-01"]
    assert spec.stimulus["stop_time_s"] == 20.0 and spec.stimulus["request"]["t"][:4] == [0.0, 1.0, 2.0, 3.0]
    assert spec.stimulus["request"]["i_a"][:4] == [8.0, 0.0, 8.0, 0.0]
    assert "SCN-LOAD-PULSE-7 is selected: page ⑤ runs it for 20 s." in _texts(at.success)
    # adding again replaces the scenario of that id; the examples tab and the generated families leave it selected
    _button(at, ADD).click().run()
    assert [s.id for s in at.session_state["selected_specs"]].count("SCN-LOAD-PULSE-7") == 1
    _page(at, "① Pack & cell")
    _page(at, "④ Scenarios")
    assert "SCN-LOAD-PULSE-7" in [s.id for s in at.session_state["selected_specs"]]


def test_settings_that_give_no_run_say_why_and_add_nothing(ui_dir, recorder):
    at = _start()
    at.selectbox(key="load_shape").set_value("sine").run()
    at.number_input(key="load_frequency").set_value(2.5).run()         # a period of 4 ticks is the fastest sine
    assert not at.exception and "No scenario from these settings" not in _texts(at.error)
    at.text_input(key="load_id").set_value("my run").run()
    assert "No scenario from these settings: the scenario id 'MY RUN' must be SCN-" in _texts(at.error)
    assert ADD not in [b.label for b in at.button] and at.session_state["selected_specs"] == []
    at.text_input(key="load_id").set_value("SCN-LOAD-SINE-01").run()
    at.selectbox(key="load_expect").set_value("OCC").run()             # a sine around 0 A starts at 0 A, inside the range
    assert not at.exception
    at.selectbox(key="load_shape").set_value("constant").run()
    at.selectbox(key="load_expect").set_value("COV").run()             # a discharge: the charge channel does not apply
    assert "No trip requirement of this choice applies to this run" in _texts(at.error)
    assert "REQ-COV-TRIP-01 (requested current -25 A outside [0, 13.58])." in _texts(at.error)
    assert ADD not in [b.label for b in at.button]


def test_the_load_tab_schedules_commands_from_outside_the_pack(ui_dir, recorder):
    """A pack that listens to its system waits for a charger or a request before it lets current flow. The load tab takes
    changes of commands; the scenario carries them as a schedule on ticks, and without a change it is the scenario it was."""
    at = _start()
    assert at.number_input(key="load_cmd_count").value == 0
    assert "A run with a command that leaves its default is judged on the part before that command" in _texts(at.caption)
    at.radio(key="load_direction").set_value("charge").run()
    at.number_input(key="load_level").set_value(5.0).run()
    at.checkbox(key="load_until_stop").uncheck().run()
    at.number_input(key="load_duration").set_value(40.0).run()
    at.number_input(key="load_cmd_count").set_value(3).run()
    assert not at.exception, at.exception
    assert list(at.selectbox(key="load_cmd_name_0").options)[3] == "charger present (1: a charger is connected)"
    at.selectbox(key="load_cmd_name_0").set_value("charger_present").run()          # from 0 s: 1 (the first value offered)
    at.selectbox(key="load_cmd_name_1").set_value("charger_present").run()
    at.number_input(key="load_cmd_t_1").set_value(35.0).run()
    at.selectbox(key="load_cmd_value_1").set_value(0).run()
    at.selectbox(key="load_cmd_name_2").set_value("shutdown_request").run()
    at.number_input(key="load_cmd_t_2").set_value(38.0).run()
    assert not at.exception, at.exception
    assert "Commands from outside the pack: shutdown_request: 0 from 0 s, 1 from 38 s; charger_present: 1 from 0 s, 0 from 35 s." \
        in _texts(at.caption)
    at.text_input(key="load_id").set_value("SCN-LOAD-CHARGER-01").run()
    _button(at, ADD).click().run()
    assert not at.exception, at.exception
    (spec,) = [s for s in at.session_state["selected_specs"] if s.id == "SCN-LOAD-CHARGER-01"]
    assert spec.stimulus["commands"] == {"t": [0.0, 35.0, 38.0],
                                         "values": {"shutdown_request": [0.0, 0.0, 1.0], "charger_present": [1.0, 0.0, 0.0]}}
    assert spec.stimulus["request"] == {"t": [0.0], "i_a": [5.0]} and spec.stimulus["stop_time_s"] == 40.0
    # a change after the end of the run, or two changes of one command in the same tick: no scenario, and the reason
    at.number_input(key="load_cmd_t_2").set_value(40.0).run()
    assert "No scenario from these settings: change 3 (shutdown_request) comes at 40 s, when the run of 40 s is over." in _texts(at.error)
    assert ADD not in [b.label for b in at.button]
    at.number_input(key="load_cmd_t_2").set_value(38.0).run()
    at.number_input(key="load_cmd_t_1").set_value(0.0).run()
    assert "No scenario from these settings: charger_present is changed twice at 0 s." in _texts(at.error)
    # without a change the scenario has no schedule
    at.number_input(key="load_cmd_count").set_value(0).run()
    at.text_input(key="load_id").set_value("SCN-LOAD-PLAIN-01").run()
    _button(at, ADD).click().run()
    (plain,) = [s for s in at.session_state["selected_specs"] if s.id == "SCN-LOAD-PLAIN-01"]
    assert "commands" not in plain.stimulus


# ----------------------------------------------------------------------------------------------- page 5: live and Stop
def _add_load(at, scenario_id: str):
    at.text_input(key="load_id").set_value(scenario_id).run()
    _button(at, ADD).click().run()
    assert not at.exception
    return at


def test_a_queued_run_is_a_run_in_pieces_by_default_and_stop_ends_it(ui_dir, recorder):
    at = _add_load(_start(), "SCN-LOAD-STOP-01")
    _page(at, "⑤ Run")
    assert at.checkbox(key="run_live").value is True and at.selectbox(key="run_speed").value == "as fast as this PC simulates"
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1)
    call = recorder[0]
    assert call["spec"].id == "SCN-LOAD-STOP-01" and call["kw"]["live"] == {"chunk_s": 2.0, "pace": 0.0}
    assert isinstance(call["kw"]["stop"], threading.Event) and not call["kw"]["stop"].is_set()
    assert call["kw"]["timeout_s"] == int(3600 * 1.2 + 900)                      # an hour of simulated time at real time, at worst
    assert call["spec"].pack["ns"] == 3 and call["spec"].pack["np"] == 4         # the pack of page ①
    _wait(lambda: (call["out_dir"] / LIVE_CSV).exists())
    at.run()                                                                     # the page as a browser sees it a second later
    assert "Live: SCN-LOAD-STOP-01" in _texts(at.subheader)
    assert "0.1 s of at most 3600 s simulated" in _texts(at.caption)
    svg = _svg_pictures(at)
    assert len(svg) == 1, "the picture of the closed loop must be drawn while the run goes on"
    assert "SCN-LOAD-STOP-01 · 3S4P" in svg[0] and "running   t = 0.1 s" in svg[0] and "3.899 V" in svg[0]
    assert "Load" in svg[0] and "no protection channel tripped" in svg[0]
    assert len(at.get("vega_lite_chart")) == 3, "voltages, current and the state of charge of each group (2026-11-21)"
    stop = next(b for b in at.button if b.label == "Stop")
    assert not stop.disabled
    stop.click().run()
    assert call["kw"]["stop"].is_set() and not call["cancel"].is_set(), "Stop is an end of the run, never a cancel"
    _wait(lambda: call.get("returned") is True)                                  # the run ended because Stop was asked for
    _wait(lambda: "Live: SCN-LOAD-STOP-01" not in _texts(at.run().subheader), 30)  # and the live picture goes with it


def test_the_live_panel_draws_the_cell_temperatures_of_a_heat_model(ui_dir, recorder):
    """Requested on 2026-11-21 for the presentation: the live curves show the state of charge of each group and, when
    the pack has a heat model (live.csv logs its cells), the hottest and the coldest cell and what the firmware gets."""
    at = _add_load(_start(), "SCN-LOAD-HEAT-01")
    _page(at, "⑤ Run")
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1)
    _wait(lambda: (recorder[0]["out_dir"] / LIVE_CSV).exists())
    at.run()
    assert "Live: SCN-LOAD-HEAT-01" in _texts(at.subheader)
    assert len(at.get("vega_lite_chart")) == 4, "voltages, current, state of charge and temperatures"
    assert "the hottest and the coldest cell" in _texts(at.caption)
    next(b for b in at.button if b.label == "Stop").click().run()
    _wait(lambda: recorder[0].get("returned") is True)


def test_the_speed_reaches_the_run_and_without_live_the_run_is_one_call(ui_dir, recorder):
    at = _add_load(_start(), "SCN-FAST-01")                  # not a SCN-LOAD id: the recorder does not hold this run
    _page(at, "⑤ Run")
    at.selectbox(key="run_speed").set_value("real time (1 s per second)").run()
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1)
    assert recorder[0]["kw"]["live"] == {"chunk_s": 0.5, "pace": 1.0} and recorder[0]["kw"]["timeout_s"] == int(3600 * 1.2 + 900)
    _settings_again(at)
    at.selectbox(key="run_speed").set_value("10 times real time").run()
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 2)
    assert recorder[1]["kw"]["live"] == {"chunk_s": 2.0, "pace": 10.0} and recorder[1]["kw"]["timeout_s"] == 1332
    _settings_again(at)
    at.checkbox(key="run_live").uncheck().run()
    assert at.selectbox(key="run_speed").disabled
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 3)
    assert recorder[2]["kw"] == {}, "without the choice the run is started exactly as before"


# ----------------------------------------------------------------------------------------------- page 6: the picture
def test_the_results_page_draws_a_finished_closed_loop_run_at_a_moment(ui_dir, recorder, tmp_path):
    run = tmp_path / "RUN-20261110-0001"
    shutil.copytree(RECORDED, run)
    record = {"run_id": run.name, "tier": "B", "created_utc": "2026-11-10T00:00:00+00:00",
              "scenario": {"id": "SCN-COV-CL-301", "verifies": ["REQ-COV-TRIP-01"], "expect": "trip", "pack": {}, "faults": []},
              "engine": json.loads((run / "result.json").read_text(encoding="utf-8")),
              "harness": {"ts_s": 0.1}, "results": {"verdict": "PASS", "basis": ["assumed"], "checks": []}}
    (run / "run_record.json").write_text(json.dumps(record), encoding="utf-8")
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "⑥ Results")
    at.text_input(key="results_path").set_value(str(run)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    assert "The closed loop at one moment" in _texts(at.subheader)
    slider = at.slider(key=f"circuit_t_{run.name}")
    from bms_core.report.circuit import first_change, load_run_view
    view = load_run_view(run)
    assert slider.value == pytest.approx(float(view["t"][first_change(view)])) and slider.max == pytest.approx(float(view["t"][-1]))
    assert "A picture is not a check: the verdict is the table below." in _texts(at.caption)
    (svg,) = _svg_pictures(at)
    assert f"SCN-COV-CL-301 · {run.name}" in svg and "tripped: COV" in svg
    slider.set_value(0.0).run()
    assert not at.exception
    (svg,) = _svg_pictures(at)
    assert "t = 0.0 s" in svg and "no protection channel tripped" in svg
    # a run that Stop ended says so
    record["engine"]["live"] = {"chunk_s": 2, "pace": 0, "pieces": 6, "stop_time_requested_s": 3600, "stopped_on_request": True}
    (run / "run_record.json").write_text(json.dumps(record), encoding="utf-8")
    at.run()
    assert "This run was ended with Stop at 12 s; it could have gone on to 3600 s." in _texts(at.caption)


def test_the_live_charts_span_the_values_of_their_curves(ui_dir, recorder):
    """2026-11-22, for the presentation: the y axis of a live chart spans the values of its curves with a margin and
    never less than a set width, instead of starting at 0, where group voltages near 4 V and cells near 50 degC looked
    flat. A constant curve sits in the middle of its chart."""
    at = _add_load(_start(), "SCN-LOAD-HEAT-AXES-01")
    _page(at, "⑤ Run")
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1)
    _wait(lambda: (recorder[0]["out_dir"] / LIVE_CSV).exists())
    at.run()
    specs = [json.loads(c.proto.spec) for c in at.get("vega_lite_chart")]
    assert len(specs) == 4, "voltages, current, state of charge and temperatures"
    scales = [s["encoding"]["y"]["scale"] for s in specs]
    assert all(sc["zero"] is False for sc in scales)
    lo, hi = scales[0]["domain"]                      # group voltages 3.799 to 3.9 V in the fake engine's live.csv
    assert 3.7 < lo < 3.799 and 3.9 < hi < 4.0
    lo, hi = scales[1]["domain"]                      # a constant -25 A: the narrowest range of a current, around it
    assert lo < -25.0 < hi and abs((lo + hi) / 2 + 25.0) < 1e-9 and hi - lo >= 2.0
    next(b for b in at.button if b.label == "Stop").click().run()
    _wait(lambda: recorder[0].get("returned") is True)


def test_the_typed_circuit_values_of_the_results_page_show_in_the_picture_and_change_nothing_else(ui_dir, recorder, tmp_path):
    """Page ⑥ offers three typed values of the picture: the wire resistance and the resistors of the precharge and the
    predischarge path. A zero shows nothing; a typed value is written into the picture, and a wire resistance changes
    the voltage the picture names at the terminals. The files of the run are not touched."""
    run = tmp_path / "RUN-20261110-0001"
    shutil.copytree(RECORDED, run)
    record = {"run_id": run.name, "tier": "B", "created_utc": "2026-11-10T00:00:00+00:00",
              "scenario": {"id": "SCN-COV-CL-301", "verifies": ["REQ-COV-TRIP-01"], "expect": "trip", "pack": {}, "faults": []},
              "engine": json.loads((run / "result.json").read_text(encoding="utf-8")),
              "harness": {"ts_s": 0.1}, "results": {"verdict": "PASS", "basis": ["assumed"], "checks": []}}
    (run / "run_record.json").write_text(json.dumps(record), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in run.iterdir()}
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "⑥ Results")
    at.text_input(key="results_path").set_value(str(run)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    assert "Circuit values of the picture (typed, not simulated)" in [e.label for e in at.expander]
    keys = ("picture_result_wire_mohm", "picture_result_pchg_ohm", "picture_result_pdsg_ohm")
    assert [at.number_input(key=k).value for k in keys] == [0.0, 0.0, 0.0]
    at.slider(key=f"circuit_t_{run.name}").set_value(2.0).run()               # the pack is charged: a current flows
    (svg,) = _svg_pictures(at)
    assert ">R wire<" not in svg and "in the wire" not in svg and ">PCHG<" in svg and ">PDSG<" in svg   # the names alone
    at.number_input(key="picture_result_wire_mohm").set_value(10.0).run()
    at.number_input(key="picture_result_pchg_ohm").set_value(100.0).run()
    at.number_input(key="picture_result_pdsg_ohm").set_value(10.0).run()
    assert not at.exception, at.exception
    (svg,) = _svg_pictures(at)
    assert ">R wire<" in svg and "10 mΩ" in svg and "V in the wire" in svg and "PCHG  100 Ω" in svg and "PDSG  10 Ω" in svg
    assert at.session_state["picture_values"] == {"wire_mohm": 10.0, "pchg_ohm": 100.0, "pdsg_ohm": 10.0}
    assert {p.name: p.read_bytes() for p in run.iterdir()} == before             # a picture value changes no file of the run
