"""Fault switches of a run that goes on (decision of the lead of 2026-11-24: on or off, nothing to type;
bms_core/pyengine/loop.py, bms_core/scenarios.py:with_changes, docs/live_run.md "Fault switches").

Pass criteria, set before the first run:

* no switch used, nothing changes: a job with at most one fault per input runs through the same injector as before,
  and a run in pieces without a request is the run it was (tests/python/test_pyengine_source_changes.py);
* a run with NO DATA switched on, off and on again writes logs that are, byte for byte, those of the one-piece run of
  its recorded scenario; so does a run with the three command switches, a change of the source and a fault of the
  scenario's own on an input;
* priority: while a switch is on it has the last word. A scenario whose schedule sets the heartbeat to 1 at a time at
  which HOST LOST is on gives 0, and from the tick the switch goes off the schedule holds again; NO DATA gives NaN on
  an input the scenario has its own fault on, and that fault shows again when NO DATA goes off;
* a switch holds from the tick after the piece at whose end it was asked for, before the firmware runs in that tick;
* refused with a sentence and nothing changed: a switch that is on already or is not on, a name that is no switch, a
  command switch for a firmware without the command entry, a request with a source and a switch;
* the Python engine composes several faults of one input in the order of the list; the MATLAB engine is not given a
  job with more than one fault for an input.

The scenario and contract tests need no compiler; the engine tests build shipped examples with MSVC x64 and are
skipped without it.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import jsonschema
import pytest

from bms_core import dut_build as db
from bms_core.adapters.live import read_change_answers
from bms_core.pyengine.faults import Chain, injectors, inputs_with_several_faults
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import (SWITCHES, Fault, load_scenario, switch_change, switch_words, with_changes,
                                with_source_changes)
from bms_core.tier_b import SEVERAL_FAULTS_ENGINE, engine_refusal, run_tier_b, scenario_to_job
from test_pyengine_source_changes import (LIVE, NATIVE, PARAMS, RESULT_SCHEMA, SMBUS, _json, _rows, _run, _same_logs,
                                          _write_job, at_the_end_of_a_piece, engine_in_this_process,  # noqa: F401
                                          smbus_entries)  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
TS = 0.1
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _on(name: str) -> dict:
    return {"switch": {"name": name, "on": True}}


def _off(name: str) -> dict:
    return {"switch": {"name": name, "on": False}}


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _load(stop_time_s: float = 30.0, **kw):
    return load_scenario("SCN-FAULT-SWITCH-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [-5.0]}, stop_time_s=stop_time_s, title="a load", **kw)


# ----------------------------------------------------------------------------- a switch, and the scenario it gives
def test_the_four_switches_and_what_they_force():
    assert {name: (label, command, value) for name, (label, command, value) in SWITCHES.items()} == {
        "no_data": ("NO DATA", None, None), "host_lost": ("HOST LOST", "heartbeat", 0.0), "button": ("BUTTON", "button", 1.0),
        "shutdown_request": ("SHUTDOWN REQ", "shutdown_request", 1.0)}
    assert switch_change({"name": "no_data", "on": True}) == {"name": "no_data", "on": True}
    assert switch_words({"name": "host_lost", "on": False}) == "HOST LOST off"
    for raw, why in ((None, "a switch is a map with a name"), ({"name": "offset", "on": True}, "a switch is a map with a name"),
                     ({"name": "no_data"}, "on must be true or false"), ({"name": "no_data", "on": 1}, "on must be true or false"),
                     ({"name": "no_data", "on": True, "value": 3}, "does not take value")):
        with pytest.raises(ValueError, match=why):
            switch_change(raw)


def test_no_data_becomes_a_fault_on_every_input_for_each_time_it_was_on():
    spec = _load()
    spec.faults = [Fault("offset", "max_group_voltage_v", 20, 250, value=0.05)]
    ran = with_changes(spec, [{"tick": 41, **_on("no_data")}, {"tick": 81, **_off("no_data")}, {"tick": 121, **_on("no_data")}], TS)
    own, *switched = ran.faults
    assert own == spec.faults[0]                                    # the scenario's own fault stays, in front
    inputs = ["max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c"]
    assert [(f.type, f.signal, f.t0_tick, f.t1_tick) for f in switched] == \
        [("dropout_nan", s, 41, 81) for s in inputs] + [("dropout_nan", s, 121, 301) for s in inputs]      # still on at the end: to the tick after the last one
    assert ran.stimulus == spec.stimulus and ran.title == "a load, faults switched by hand"
    assert ran.notes.endswith("The run was changed by hand while it went on: 4.1 s: NO DATA on; 8.1 s: NO DATA off; 12.1 s: NO DATA on.")
    assert len(spec.faults) == 1 and with_changes(spec, [], TS).to_dict() == spec.to_dict()
    job = scenario_to_job(ran, _json(NATIVE), _json(PARAMS), ts_s=TS, coverage=False)
    assert [(f["signal"], f["type"], f["t0_s"], f["t1_s"]) for f in job["faults"]][1:3] == [
        ("vmax", "nan_dropout", 41 * TS, 81 * TS), ("vmin", "nan_dropout", 41 * TS, 81 * TS)]
    assert inputs_with_several_faults(job["faults"]) == ["vmax", "vmin", "i", "temp"]


def test_a_command_switch_forces_its_command_and_gives_the_schedule_back():
    # the schedule of the scenario: the heartbeat stops at 5 s and comes back at 10 s; a shutdown is asked for at 20 s
    spec = _load(commands={"t": [0.0, 5.0, 10.0, 20.0], "values": {"heartbeat": [1.0, 0.0, 1.0, 1.0],
                                                                    "shutdown_request": [0.0, 0.0, 0.0, 1.0]}})
    ran = with_changes(spec, [{"tick": 61, **_on("host_lost")}, {"tick": 141, **_off("host_lost")},
                              {"tick": 161, **_on("button")}, {"tick": 181, **_on("host_lost")}], TS)
    commands = ran.stimulus["commands"]
    assert commands["t"] == [0.0, 5.0, 6.05, 10.0, 14.05, 16.05, 18.05, 20.0]     # 10 s and 20 s: the other command keeps its times
    # the heartbeat of the schedule comes back at 10 s, inside the time the switch was on: that does not show, and at
    # 14.05 s the command has what the schedule has there; the second time the switch stays on to the end
    assert commands["values"]["heartbeat"] == [1.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0]
    assert commands["values"]["button"] == [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
    assert commands["values"]["shutdown_request"] == [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0]   # not touched by a switch
    assert ran.faults == [] and ran.stimulus["request"] == spec.stimulus["request"]
    # a scenario without a schedule gets one from a switch, with the default before it
    plain = with_changes(_load(), [{"tick": 31, **_on("shutdown_request")}, {"tick": 51, **_off("shutdown_request")}], TS)
    assert plain.stimulus["commands"] == {"t": [0.0, 3.05, 5.05], "values": {"shutdown_request": [0.0, 1.0, 0.0]}}
    assert with_changes(_load(), [{"tick": 31, **_on("host_lost")}], TS).stimulus["commands"] == {
        "t": [0.0, 3.05], "values": {"heartbeat": [1.0, 0.0]}}


def test_switches_and_a_change_of_the_source_in_one_run():
    changes = [{"tick": 41, **_on("no_data")}, {"tick": 61, "source": {"kind": "none"}}, {"tick": 81, **_on("button")}]
    ran = with_changes(_load(), changes, TS)
    assert ran.title == "a load, source changed and faults switched by hand"
    assert ran.stimulus["request"] == {"t": [0.0, 6.05], "i_a": [-5.0, 0.0]} and len(ran.faults) == 4
    assert ran.stimulus["commands"] == {"t": [0.0, 8.05], "values": {"button": [0.0, 1.0]}}
    assert ran.notes.endswith("4.1 s: NO DATA on; 6.1 s: nothing connected; 8.1 s: BUTTON on.")
    assert with_source_changes(_load(), changes, TS).to_dict() == ran.to_dict()             # the name it had
    # a switch can be used where no current is asked for; a source cannot be changed there
    synthetic = _load()
    synthetic.stimulus = {"mode": "synthetic", "stop_time_s": 10.0,
                          "synthetic": {"t": [0.0], "vmax": [3.7], "vmin": [3.7], "i": [0.0], "temp": [25.0]}}
    assert len(with_changes(synthetic, [{"tick": 21, **_on("no_data")}], TS).faults) == 4
    with pytest.raises(ValueError, match="only where the scenario asks the pack for a current"):
        with_changes(synthetic, changes, TS)


@pytest.mark.parametrize("changes, why", [
    ([{"tick": 41, **_off("no_data")}], "NO DATA is not on at tick 41"),
    ([{"tick": 41, **_on("button")}, {"tick": 61, **_on("button")}], "BUTTON is on already at tick 61"),
    ([{"tick": 41, "switch": {"name": "noise", "on": True}}], "a switch is a map with a name"),
    ([{"tick": 41, **_on("no_data")}, {"tick": 41, **_off("no_data")}], "a whole number above"),
])
def test_switches_that_are_no_run_are_refused(changes, why):
    with pytest.raises(ValueError, match=why):
        with_changes(_load(), changes, TS)


# ----------------------------------------------------------------------------- several faults for one input
def test_the_faults_of_one_input_are_composed_in_the_order_of_the_list():
    faults = [{"signal": "vmax", "type": "offset", "t0_s": 1.0, "t1_s": 5.0, "value": 0.5},
              {"signal": "vmax", "type": "nan_dropout", "t0_s": 2.0, "t1_s": 3.0, "value": 0.0},
              {"signal": "vmax", "type": "nan_dropout", "t0_s": 4.0, "t1_s": 6.0, "value": 0.0},
              {"signal": "i", "type": "offset", "t0_s": 0.0, "t1_s": 9.0, "value": -1.0}]
    inj, notes = injectors(faults, 100)
    assert notes == [] and all(isinstance(c, Chain) for c in inj.values()) and [len(inj[s].parts) for s in ("vmax", "vmin", "i", "temp")] == [3, 0, 1, 0]
    seen = [inj["vmax"](4.0, k * 0.5, k) for k in range(14)]             # 0.0 s .. 6.5 s
    assert seen[:2] == [4.0, 4.0] and seen[2:4] == [4.5, 4.5]              # before the offset; the offset alone
    assert all(math.isnan(v) for v in seen[4:6]) and seen[6:8] == [4.5, 4.5]   # NaN has the last word; the offset shows again
    assert all(math.isnan(v) for v in seen[8:12]) and seen[12:] == [4.0, 4.0]  # NaN, also after the offset has ended
    assert inj["i"](2.0, 1.0, 10) == 1.0 and inj["vmin"](3.9, 1.0, 10) == 3.9 and inj["temp"](25.0, 1.0, 10) == 25.0
    assert inputs_with_several_faults(faults) == ["vmax"] and inputs_with_several_faults(faults[:1] + faults[3:]) == []
    assert inputs_with_several_faults(None) == [] and inputs_with_several_faults([]) == []
    # one fault for an input is the injector it was: the same numbers for an offset, a frozen value and a quantiser
    for one in ({"type": "offset", "value": 0.25}, {"type": "frozen", "value": 0.0}, {"type": "quantize", "step": 0.5}):
        alone, _ = injectors([{"signal": "vmin", "t0_s": 1.0, "t1_s": 2.0, **one}], 100)
        (part,) = alone["vmin"].parts
        from bms_core.pyengine.faults import TYPES, Injector
        same = Injector(TYPES[one["type"]], 1.0, 2.0, float(one.get("value") or 0.0), float(one.get("step") or 1.0))
        values = [3.61 + 0.07 * k for k in range(30)]
        assert [alone["vmin"](v, k * 0.1, k) for k, v in enumerate(values)] == [same(v, k * 0.1, k) for k, v in enumerate(values)]
        assert part.ftype == same.ftype


def test_the_matlab_engine_is_not_given_a_job_with_several_faults_for_one_input():
    job = _json(RECORDED / "job.json")
    one = {"signal": "vmax", "type": "nan_dropout", "t0_s": 2.0, "t1_s": 3.0, "value": 0.0}
    each_input_once = {**job, "faults": [{**one, "signal": s} for s in ("vmax", "vmin", "i", "temp")]}
    twice = {**job, "faults": [one, {**one, "t0_s": 5.0, "t1_s": 6.0}, {**one, "signal": "i"}, {**one, "signal": "i", "t0_s": 7.0, "t1_s": 8.0}]}
    schema = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))
    for candidate in (each_input_once, twice):
        jsonschema.validate(candidate, schema)
    for adapter in ("auto", "batch", "engine", "matlab", "python"):
        assert engine_refusal(each_input_once, adapter) is None and engine_refusal(job, adapter) is None
    assert engine_refusal(twice, "python") is None
    for adapter in ("auto", "batch", "engine", "matlab"):
        refused = engine_refusal(twice, adapter)
        assert refused["error_identifier"] == "bms_core:severalFaultsNeedPythonEngine" and refused["engine_status"] == "error"
        assert refused["error"] == SEVERAL_FAULTS_ENGINE.format(inputs="vmax, i") and "--adapter python" in refused["error"]


def test_a_run_with_several_faults_for_one_input_does_not_start_the_matlab_engine(tmp_path, rs, monkeypatch):
    import bms_core.adapters as adapters

    def never(*a, **kw):
        raise AssertionError("no adapter may be chosen and no engine started for a job the engine does not compose")

    for name in ("choose_adapter", "run_job_batch", "run_job_engine"):
        monkeypatch.setattr(adapters, name, never)
    spec = with_changes(_load(), [{"tick": 41, **_on("no_data")}, {"tick": 81, **_off("no_data")}, {"tick": 121, **_on("no_data")}], TS)
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False, host_check=False, adapter="auto")
    (check,) = rec["results"]["checks"]
    assert (check["check_id"], check["verdict"], check["reason_code"]) == ("CHK-ENGINE", "INCONCLUSIVE", "SIMULATION_ERROR")
    assert "more than one sensor fault for a DUT input (vmax, vmin, i, temp)" in check["reason"] and "--adapter python" in check["reason"]


def test_a_switch_in_the_changes_of_a_result_follows_the_contract():
    result = _json(RECORDED / "result.json")
    live = {"chunk_s": 1.0, "pace": 0.0, "pieces": 30, "stop_time_requested_s": 30.0, "stopped_on_request": False}
    changes = [{"seq": 1, "tick": 41, "t_s": 4.1, "switch": {"name": "no_data", "on": True}},
               {"seq": 2, "tick": 61, "t_s": 6.1, "source": {"kind": "none"}},
               {"seq": 3, "tick": 81, "t_s": 8.1, "switch": {"name": "host_lost", "on": False}}]
    jsonschema.validate({**result, "live": {**live, "changes": changes}}, RESULT_SCHEMA)
    for bad in ({**changes[0], "source": {"kind": "none"}}, {"seq": 1, "tick": 41, "t_s": 4.1},
                {**changes[0], "switch": {"name": "offset", "on": True}}, {**changes[0], "switch": {"name": "no_data"}}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**result, "live": {**live, "changes": [bad]}}, RESULT_SCHEMA)


# ----------------------------------------------------------------------------- the engine
@needs_msvc
def test_no_data_on_off_and_on_again_gives_the_logs_of_its_recorded_scenario(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):  # noqa: F811
    spec = _load()
    pieces, whole = tmp_path / "pieces", tmp_path / "whole"
    at_the_end_of_a_piece.update({4.0: _on("no_data"), 8.0: _off("no_data"), 12.0: _on("no_data")})
    res = _run(_write_job(spec, pieces, rs, entries=smbus_entries), pieces, live=LIVE)
    assert [(c["tick"], c["switch"]) for c in res["live"]["changes"]] == [
        (41, {"name": "no_data", "on": True}), (81, {"name": "no_data", "on": False}), (121, {"name": "no_data", "on": True})]
    assert [(a["seq"], a["accepted"], a["tick"]) for a in read_change_answers(pieces)] == [(1, True, 41), (2, True, 81), (3, True, 121)]
    rows = _rows(pieces)
    not_valid = [k for k, r in enumerate(rows) if r["max_group_voltage_v"] == "NaN"]
    assert not_valid == list(range(41, 81)) + list(range(121, 301))       # from the tick after the piece, to the tick before
    for k in not_valid:                                                  # every input, and the firmware answers with its fail-safe
        r = rows[k]
        assert (r["min_group_voltage_v"], r["pack_current_a"], r["temperature_c"]) == ("NaN", "NaN", "NaN")
        assert int(r["status"]) < 0 and (r["charge_enable"], r["discharge_enable"]) == ("0", "0")
    assert int(rows[40]["status"]) == 0 and rows[40]["discharge_enable"] == "1" and int(rows[81]["status"]) == 0
    ran = with_changes(spec, res["live"]["changes"], rs.ts_s)
    again = _run(_write_job(ran, whole, rs, entries=smbus_entries), whole)
    assert _same_logs(pieces, whole) == [] and again["ticks"] == res["ticks"] == 301
    assert inputs_with_several_faults(_json(whole / "job.json")["faults"]) == ["vmax", "vmin", "i", "temp"]


@needs_msvc
def test_a_switch_has_the_last_word_over_the_schedule_and_the_fault_of_the_scenario(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):  # noqa: F811
    """The schedule of the scenario stops the heartbeat at 5 s and brings it back at 10 s, and the scenario has an
    offset of 50 mV on the largest group voltage from tick 20 to tick 249. By hand: NO DATA from 4 s to 8 s and again
    from 12 s, HOST LOST from 6 s to 14 s, the source at 16 s, BUTTON from 18 s, and one switch that is refused."""
    spec = _load(commands={"t": [0.0, 5.0, 10.0], "values": {"heartbeat": [1.0, 0.0, 1.0]}})
    spec.faults = [Fault("offset", "max_group_voltage_v", 20, 250, value=0.05)]
    pieces, whole, plain = tmp_path / "pieces", tmp_path / "whole", tmp_path / "plain"
    _run(_write_job(spec, plain, rs, entries=smbus_entries), plain, live=LIVE)        # the same run without a switch
    at_the_end_of_a_piece.update({4.0: _on("no_data"), 6.0: _on("host_lost"), 8.0: _off("no_data"), 9.0: _off("no_data"),
                                  12.0: _on("no_data"), 14.0: _off("host_lost"), 16.0: {"source": {"kind": "none"}},
                                  18.0: _on("button")})
    res = _run(_write_job(spec, pieces, rs, entries=smbus_entries), pieces, live=LIVE)
    answers = read_change_answers(pieces)
    assert [a["accepted"] for a in answers] == [True, True, True, False, True, True, True, True]
    assert answers[3]["reason"] == "NO DATA is not on" and answers[3]["tick"] == 91
    commands = _rows(pieces, "commands.csv")
    heartbeat = [float(r["cmd_heartbeat"]) for r in commands]
    scheduled = [float(r["cmd_heartbeat"]) for r in _rows(plain, "commands.csv")]
    assert scheduled[49:51] == [1.0, 0.0] and scheduled[99:101] == [0.0, 1.0]         # the schedule alone
    # the schedule sets the heartbeat to 1 at tick 100, while HOST LOST is on (ticks 61..140): it stays 0
    assert heartbeat[:61] == scheduled[:61] and all(v == 0.0 for v in heartbeat[61:141]) and scheduled[100] == 1.0
    assert heartbeat[141:] == scheduled[141:] and heartbeat[141] == 1.0               # switched off: the schedule again
    assert [float(r["cmd_button"]) for r in commands][179:183] == [0.0, 0.0, 1.0, 1.0]
    # NO DATA over the fault of the scenario: NaN while it is on, the offset again in between (the pack rests there: the
    # firmware gave both FETs off, so the run without a switch is no number to compare with; the offset is 50 mV)
    rows = _rows(pieces)
    assert rows[41]["max_group_voltage_v"] == "NaN" and rows[80]["max_group_voltage_v"] == "NaN"
    between = [float(r["max_group_voltage_v"]) - max(float(p[f"v_group_{g}"]) for g in (1, 2, 3))
               for r, p in zip(rows[81:121], _rows(pieces, "plant.csv")[162:242:2])]
    assert all(0.045 < d < 0.055 for d in between)
    # the scenario of the run as it ran, in one piece: the same bytes in every log
    ran = with_changes(spec, res["live"]["changes"], rs.ts_s)
    assert ran.title == "a load, source changed and faults switched by hand"
    assert ran.stimulus["commands"] == {"t": [0.0, 5.0, 6.05, 14.05, 18.05],
                                        "values": {"button": [0.0, 0.0, 0.0, 0.0, 1.0], "heartbeat": [1.0, 0.0, 0.0, 1.0, 1.0]}}
    _run(_write_job(ran, whole, rs, entries=smbus_entries), whole)
    assert _same_logs(pieces, whole) == []


@needs_msvc
def test_what_a_run_cannot_take_is_refused_with_a_sentence(tmp_path, rs, at_the_end_of_a_piece):  # noqa: F811
    """The native example has no command entry: a command switch cannot reach it. NO DATA can."""
    spec = _load(10.0)
    plain, asked = tmp_path / "plain", tmp_path / "asked"
    before = _run(_write_job(spec, plain, rs, desc=NATIVE), plain, live=LIVE)
    at_the_end_of_a_piece.update({2.0: _on("host_lost"), 3.0: {"switch": {"name": "offset", "on": True}},
                                  4.0: {"source": {"kind": "none"}, "switch": {"name": "no_data", "on": True}},
                                  5.0: _off("no_data")})
    res = _run(_write_job(spec, asked, rs, desc=NATIVE), asked, live=LIVE)
    reasons = [a["reason"] for a in read_change_answers(asked)]
    assert all(not a["accepted"] for a in read_change_answers(asked)) and len(reasons) == 4
    assert reasons[0] == "the firmware of this run has no command entry, so HOST LOST (the command heartbeat) cannot reach it"
    assert "a switch is a map with a name" in reasons[1] and reasons[2] == "the request holds more than one of source, switch and board_current_a; a request is one change"
    assert reasons[3] == "NO DATA is not on"
    assert _same_logs(plain, asked) == [] and res["live"] == before["live"]           # nothing changed, down to the bytes
    at_the_end_of_a_piece.clear()
    at_the_end_of_a_piece[2.0] = _on("no_data")
    folder = tmp_path / "no_data"
    res = _run(_write_job(spec, folder, rs, desc=NATIVE), folder, live=LIVE)
    assert [c["switch"] for c in res["live"]["changes"]] == [{"name": "no_data", "on": True}]
    assert [r["max_group_voltage_v"] for r in _rows(folder)][20:23] != ["NaN"] * 3 and _rows(folder)[21]["max_group_voltage_v"] == "NaN"


@needs_msvc
def test_run_tier_b_records_a_switched_run_as_the_scenario_of_the_run_as_it_ran(tmp_path, rs, at_the_end_of_a_piece,  # noqa: F811
                                                                              engine_in_this_process):  # noqa: F811
    spec = _load(20.0)
    at_the_end_of_a_piece.update({4.0: _on("no_data"), 8.0: _off("no_data"), 10.0: _on("shutdown_request"), 12.0: _on("no_data")})
    out = tmp_path / "RUN-SWITCHED"
    rec = run_tier_b(spec, rs, _json(SMBUS), _json(PARAMS), out_dir=out, coverage=False, adapter="python", live=LIVE)
    assert rec["engine"]["engine_status"] == "ok", rec["engine"].get("error")
    assert [(c["tick"], c["switch"]["name"], c["switch"]["on"]) for c in rec["engine"]["live"]["changes"]] == [
        (41, "no_data", True), (81, "no_data", False), (101, "shutdown_request", True), (121, "no_data", True)]
    assert rec["scenario"]["title"] == "a load, faults switched by hand"
    job = _json(out / "job.json")
    assert rec["scenario"]["faults"] == job["faults"] and len(job["faults"]) == 8
    assert job["stimulus"]["commands"] == {"t": [0.0, 10.05], "values": {"shutdown_request": [0.0, 1.0]}}
    assert "CHK-SCENARIO" not in {c["check_id"] for c in rec["results"]["checks"]}
    again = tmp_path / "again"
    again.mkdir()
    (again / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    _run(again / "job.json", again)
    assert _same_logs(out, again) == []
