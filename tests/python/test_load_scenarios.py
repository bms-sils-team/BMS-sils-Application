"""Closed-loop scenarios from load settings (bms_core/scenarios.py: load_request, load_scenario, stopped_at).

Page ④ of the app builds a scenario from the current a load or a charger asks of the pack. The request must be what
the engine holds from breakpoint to breakpoint, with every time a whole number of ticks, and a scenario that a stop
request ended must be the same scenario with its stop time there, nothing else changed."""

from __future__ import annotations

import json
import math
from pathlib import Path

import jsonschema
import pytest

from bms_core.requirements import load_requirement_set
from bms_core.scenarios import (LOAD_COMMANDS, LOAD_FAMILY, LOAD_SHAPES, LOAD_STEPS_PER_PERIOD, ScenarioSpec, load_commands,
                                load_request, load_scenario, stopped_at)
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
TS = 0.1


def _held(request: dict, t: float) -> float:
    """The requested current at time t: the value of the last breakpoint at or before it."""
    value = request["i_a"][0]
    for tk, ik in zip(request["t"], request["i_a"]):
        if tk <= t + 1e-9:
            value = ik
    return value


def _on_ticks(request: dict, stop: float) -> None:
    assert request["t"][0] == 0.0 and len(request["t"]) == len(request["i_a"]) >= 1
    assert request["t"] == sorted(set(request["t"])), "times must rise"
    for tk in request["t"]:
        assert abs(tk / TS - round(tk / TS)) < 1e-6 and 0.0 <= tk <= stop + 1e-9, tk


def test_a_constant_load_is_one_breakpoint():
    assert load_request("constant", level_a=-25.0, stop_time_s=900.0, ts_s=TS) == {"t": [0.0], "i_a": [-25.0]}


def test_a_step_starts_on_a_tick_and_a_step_at_zero_is_constant():
    r = load_request("step", level_a=-25.0, base_a=-1.0, start_s=2.04, stop_time_s=10.0, ts_s=TS)
    assert r == {"t": [0.0, 2.0], "i_a": [-1.0, -25.0]}
    assert load_request("step", level_a=8.0, start_s=0.0, stop_time_s=10.0, ts_s=TS) == {"t": [0.0], "i_a": [8.0]}
    assert load_request("step", level_a=8.0, start_s=0.04, stop_time_s=10.0, ts_s=TS) == {"t": [0.0], "i_a": [8.0]}


def test_a_square_wave_has_the_period_of_a_whole_number_of_ticks_and_the_duty():
    r = load_request("square", level_a=-20.0, base_a=0.0, frequency_hz=0.5, duty=0.25, stop_time_s=5.0, ts_s=TS)
    assert r == {"t": [0.0, 0.5, 2.0, 2.5, 4.0, 4.5], "i_a": [-20.0, 0.0, -20.0, 0.0, -20.0, 0.0]}
    _on_ticks(r, 5.0)
    # 0.3 Hz is 33.3 ticks: the period becomes 33 ticks, half of it (17 by rounding) at the current
    r = load_request("square", level_a=10.0, base_a=2.0, frequency_hz=0.3, stop_time_s=10.0, ts_s=TS)
    assert r["t"][:4] == [0.0, 1.7, 3.3, 5.0] and r["i_a"][:4] == [10.0, 2.0, 10.0, 2.0]
    # equal levels are one held value
    assert load_request("square", level_a=3.0, base_a=3.0, frequency_hz=0.5, stop_time_s=5.0, ts_s=TS) == {"t": [0.0], "i_a": [3.0]}


def test_a_sine_is_sampled_on_ticks_with_the_exact_frequency():
    f, amp, mean, stop = 0.1, 20.0, -5.0, 60.0
    r = load_request("sine", level_a=amp, base_a=mean, frequency_hz=f, stop_time_s=stop, ts_s=TS)
    _on_ticks(r, stop)
    for tk, ik in zip(r["t"], r["i_a"]):
        assert ik == pytest.approx(mean + amp * math.sin(2 * math.pi * f * tk), abs=1e-6)
    spacing = {round(b - a, 9) for a, b in zip(r["t"], r["t"][1:])}
    # a period of 100 ticks is sampled every 3 ticks: every 2 would be 50 samples, more than the limit. Two equal
    # samples next to each other are one held value, so a gap can be a multiple of 0.3 s
    assert min(spacing) == 0.3 and all(abs(s / 0.3 - round(s / 0.3)) < 1e-6 for s in spacing), spacing
    assert (1.0 / f) / 0.3 <= LOAD_STEPS_PER_PERIOD < (1.0 / f) / 0.2
    assert max(r["i_a"]) == pytest.approx(mean + amp, abs=0.3) and min(r["i_a"]) == pytest.approx(mean - amp, abs=0.3)
    # a period that is no whole number of ticks keeps its frequency: the samples are those of the true curve
    r = load_request("sine", level_a=1.0, frequency_hz=0.3, stop_time_s=20.0, ts_s=TS)
    assert r["i_a"][5] == pytest.approx(math.sin(2 * math.pi * 0.3 * r["t"][5]), abs=1e-6)
    # a fast sine is sampled at every tick
    r = load_request("sine", level_a=1.0, frequency_hz=1.0, stop_time_s=2.0, ts_s=TS)
    assert r["t"][:3] == [0.0, 0.1, 0.2]


@pytest.mark.parametrize("shape", LOAD_SHAPES)
def test_every_shape_stays_inside_the_run(shape):
    r = load_request(shape, level_a=-12.0, base_a=0.0, frequency_hz=0.07, start_s=3.0, duty=0.3, stop_time_s=37.3, ts_s=TS)
    _on_ticks(r, 37.3)
    assert all(math.isfinite(v) and v == round(v, 6) for v in r["i_a"])
    assert json.loads(json.dumps(r)) == r


@pytest.mark.parametrize("settings, why", [
    (dict(shape="saw", level_a=1.0), "unknown load shape"),
    (dict(shape="constant", level_a=float("nan")), "level_a must be a finite number"),
    (dict(shape="constant", level_a=True), "level_a must be a finite number"),
    (dict(shape="constant", level_a=1.0, stop_time_s=0.04), "at least one tick"),
    (dict(shape="step", level_a=1.0, start_s=20.0), "when the run of 10 s is over"),
    (dict(shape="square", level_a=1.0, frequency_hz=0.0), "frequency_hz must be positive"),
    (dict(shape="square", level_a=1.0, frequency_hz=9.0), "at least 2 ticks"),
    (dict(shape="square", level_a=1.0, frequency_hz=0.5, duty=1.0), "duty must be between 0 and 1"),
    (dict(shape="sine", level_a=1.0, frequency_hz=5.0), "at least 4 ticks"),
    (dict(shape="sine", level_a=1.0, frequency_hz=0.5, stop_time_s=1.0e6), "breakpoints"),
])
def test_settings_that_give_no_profile_are_refused(settings, why):
    kw = {"stop_time_s": 10.0, "ts_s": TS, **settings}
    with pytest.raises(ValueError, match=why):
        load_request(kw.pop("shape"), **kw)


def test_a_load_scenario_is_a_closed_loop_scenario_the_engine_job_can_be_built_from():
    request = load_request("square", level_a=-20.0, frequency_hz=0.05, stop_time_s=120.0, ts_s=TS)
    spec = load_scenario("SCN-LOAD-SQUARE-01", verifies=["REQ-OCD-TRIP-01"], expect="trip_latched", request=request,
                         stop_time_s=120.0, shape="square", title="pulses")
    assert (spec.tier, spec.expect, spec.verifies, spec.title) == ("B", "trip_latched", ["REQ-OCD-TRIP-01"], "pulses")
    assert spec.generator == {"family": LOAD_FAMILY, "variant": "square", "seed": 0} and spec.generator["family"] != "CL"
    assert spec.stimulus == {"mode": "plant", "stop_time_s": 120.0, "request": request} and spec.pack == {}
    again = ScenarioSpec.from_dict(json.loads(json.dumps(spec.to_dict())))
    assert again.sha256() == spec.sha256()
    schema = json.loads((ROOT / "contracts" / "scenario" / "1" / "scenario.schema.json").read_text(encoding="utf-8"))
    assert [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(spec.to_dict())] == []
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    job = scenario_to_job(spec, desc, params, ts_s=rs.ts_s)
    assert job["stimulus"]["request"] == request and job["stimulus"]["stop_time_s"] == 120.0
    job_schema = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))
    assert [e.message for e in jsonschema.Draft202012Validator(job_schema).iter_errors(job)] == []


@pytest.mark.parametrize("kw, why", [
    (dict(scenario_id="load-1"), "must be SCN-"),
    (dict(verifies=[]), "at least one requirement"),
    (dict(verifies=["OCD"]), "at least one requirement"),
    (dict(expect="cycles"), "expect must be one of"),
    (dict(request={"t": [0.0, 1.0], "i_a": [1.0]}), "as many times as currents"),
    (dict(stop_time_s=0.0), "stop_time_s must be positive"),
])
def test_a_load_scenario_that_cannot_be_judged_or_run_is_refused(kw, why):
    args = {"scenario_id": "SCN-LOAD-01", "verifies": ["REQ-OCD-TRIP-01"], "expect": "no_trip", "request": {"t": [0.0], "i_a": [-1.0]},
            "stop_time_s": 10.0, "shape": "constant", **kw}
    with pytest.raises(ValueError, match=why):
        load_scenario(args.pop("scenario_id"), **args)


# ----------------------------------------------------------------------------- commands from outside the pack
def test_the_commands_a_load_scenario_can_schedule_are_those_of_the_command_entry_with_their_defaults():
    from bms_core.dut_build import COMMAND_DEFAULTS, COMMAND_NAMES

    assert list(LOAD_COMMANDS) == list(COMMAND_NAMES[:len(LOAD_COMMANDS)])
    assert [LOAD_COMMANDS[name] for name in LOAD_COMMANDS] == [COMMAND_DEFAULTS[COMMAND_NAMES.index(name)] for name in LOAD_COMMANDS]


def test_changes_of_commands_become_a_schedule_on_ticks_that_starts_with_the_defaults():
    # a charger that comes at 4 s and leaves at 40 s, and a shutdown request at 55.04 s (the tick of 55.0 s)
    changes = [{"t_s": 55.04, "command": "shutdown_request", "value": 1}, {"t_s": 4.0, "command": "charger_present", "value": 1},
               {"t_s": 40.0, "command": "charger_present", "value": 0}]
    schedule = load_commands(changes, stop_time_s=60.0, ts_s=TS)
    assert schedule == {"t": [0.0, 4.0, 40.0, 55.0],
                        "values": {"shutdown_request": [0.0, 0.0, 0.0, 1.0], "charger_present": [0.0, 1.0, 0.0, 0.0]}}
    assert list(schedule["values"]) == ["shutdown_request", "charger_present"]      # the order of the command entry
    # a change at 0 replaces the default from the start; a command that is on by default starts with 1
    assert load_commands([{"t_s": 0.0, "command": "charge_request", "value": 0}], stop_time_s=10.0, ts_s=TS) == {
        "t": [0.0], "values": {"charge_request": [0.0]}}
    assert load_commands([{"t_s": 3.0, "command": "heartbeat", "value": 0}], stop_time_s=10.0, ts_s=TS) == {
        "t": [0.0, 3.0], "values": {"heartbeat": [1.0, 0.0]}}
    assert load_commands([], stop_time_s=10.0, ts_s=TS) == {}
    assert json.loads(json.dumps(schedule)) == schedule


@pytest.mark.parametrize("changes, why", [
    ("charger", "must be a list"),
    ([7], "must name a time, a command and a value"),
    ([{"t_s": 1.0, "command": "heater_request", "value": 1}], "no command a load scenario can schedule"),
    ([{"t_s": 1.0, "command": "charger_present", "value": 2}], "the value must be 0 or 1"),
    ([{"t_s": 1.0, "command": "charger_present", "value": True}], "the value must be 0 or 1"),
    ([{"t_s": -1.0, "command": "charger_present", "value": 1}], "not negative"),
    ([{"t_s": float("nan"), "command": "charger_present", "value": 1}], "finite number"),
    ([{"t_s": 10.0, "command": "charger_present", "value": 1}], "when the run of 10 s is over"),
    ([{"t_s": 2.0, "command": "button", "value": 1}, {"t_s": 2.04, "command": "button", "value": 0}], "button is changed twice at 2 s"),
])
def test_changes_that_give_no_schedule_are_refused(changes, why):
    with pytest.raises(ValueError, match=why):
        load_commands(changes, stop_time_s=10.0, ts_s=TS)


def test_a_load_scenario_with_commands_is_a_scenario_the_engine_job_can_be_built_from():
    request = load_request("constant", level_a=5.0, stop_time_s=40.0, ts_s=TS)
    schedule = load_commands([{"t_s": 0.0, "command": "charger_present", "value": 1},
                              {"t_s": 35.0, "command": "charger_present", "value": 0}], stop_time_s=40.0, ts_s=TS)
    spec = load_scenario("SCN-LOAD-CHARGER-01", verifies=["REQ-OCC-TRIP-01"], expect="no_trip", request=request,
                         stop_time_s=40.0, shape="constant", commands=schedule)
    assert spec.stimulus == {"mode": "plant", "stop_time_s": 40.0, "request": request,
                             "commands": {"t": [0.0, 35.0], "values": {"charger_present": [1.0, 0.0]}}}
    schema = json.loads((ROOT / "contracts" / "scenario" / "1" / "scenario.schema.json").read_text(encoding="utf-8"))
    assert [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(spec.to_dict())] == []
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    job = scenario_to_job(spec, desc, params, ts_s=rs.ts_s)
    assert job["stimulus"]["commands"] == {"t": [0.0, 35.0], "values": {"charger_present": [1.0, 0.0]}}
    job_schema = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))
    assert [e.message for e in jsonschema.Draft202012Validator(job_schema).iter_errors(job)] == []
    # no schedule: the scenario is the one it was without the option
    plain = load_scenario("SCN-LOAD-CHARGER-01", verifies=["REQ-OCC-TRIP-01"], expect="no_trip", request=request,
                          stop_time_s=40.0, shape="constant")
    for nothing in (None, {}):
        again = load_scenario("SCN-LOAD-CHARGER-01", verifies=["REQ-OCC-TRIP-01"], expect="no_trip", request=request,
                              stop_time_s=40.0, shape="constant", commands=nothing)
        assert again.sha256() == plain.sha256() and "commands" not in again.stimulus
    with pytest.raises(ValueError, match="needs a list 't' and a map 'values'"):
        load_scenario("SCN-LOAD-CHARGER-01", verifies=["REQ-OCC-TRIP-01"], expect="no_trip", request=request,
                      stop_time_s=40.0, shape="constant", commands={"t": [0.0]})
    # a run that is ended on request keeps the schedule up to its end
    assert stopped_at(spec, 20.0).stimulus["commands"] == {"t": [0.0], "values": {"charger_present": [1.0]}}


def test_a_scenario_ended_on_request_is_the_same_scenario_with_its_stop_time_there():
    request = load_request("square", level_a=-20.0, frequency_hz=0.5, stop_time_s=3600.0, ts_s=TS)
    spec = load_scenario("SCN-LOAD-SQUARE-02", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", request=request,
                         stop_time_s=3600.0, shape="square")
    spec.stimulus["temperature"] = {"t": [0.0, 5.0, 50.0], "c": [25.0, 30.0, 60.0]}
    spec.stimulus["commands"] = {"t": [0.0, 4.0, 40.0], "values": {"charger_present": [0, 1, 0]}}
    before = json.dumps(spec.to_dict(), sort_keys=True)
    cut = stopped_at(spec, 7.0)
    assert json.dumps(spec.to_dict(), sort_keys=True) == before, "the scenario it was made from must stay as it was"
    assert cut.stimulus["stop_time_s"] == 7.0 and cut.id == spec.id and cut.verifies == spec.verifies and cut.expect == spec.expect
    assert cut.stimulus["request"]["t"] == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
    assert cut.stimulus["request"]["i_a"] == [-20.0, 0.0, -20.0, 0.0, -20.0, 0.0, -20.0, 0.0]
    for t in (0.0, 0.5, 3.3, 6.9, 7.0):
        assert _held(cut.stimulus["request"], t) == _held(request, t)
    assert cut.stimulus["temperature"] == {"t": [0.0, 5.0], "c": [25.0, 30.0]}
    assert cut.stimulus["commands"] == {"t": [0.0, 4.0], "values": {"charger_present": [0, 1]}}
    assert cut.sha256() != spec.sha256() and cut.generator == spec.generator
    # a stop before the second breakpoint keeps the first value, which is held from the start
    first = stopped_at(spec, 0.5)
    assert first.stimulus["request"] == {"t": [0.0], "i_a": [-20.0]}
    assert first.stimulus["temperature"] == {"t": [0.0], "c": [25.0]}


# ----------------------------------------------------------------------------- the whole run for a picture (2026-11-29)
def test_the_overview_of_a_short_request_is_the_held_curve_itself():
    from bms_core.scenarios import request_overview

    assert request_overview({"t": [0.0], "i_a": [-25.0]}, 3600.0) == {"t": [0.0, 3600.0], "i_a": [-25.0, -25.0]}
    step = request_overview({"t": [0.0, 2.0], "i_a": [0.0, -25.0]}, 60.0)
    assert step == {"t": [0.0, 2.0, 2.0, 60.0], "i_a": [0.0, 0.0, -25.0, -25.0]}
    # a breakpoint at or after the end of the run is no part of it
    assert request_overview({"t": [0.0, 2.0, 80.0], "i_a": [0.0, -25.0, 5.0]}, 60.0) == step


def test_the_overview_of_a_long_request_keeps_the_band_it_fills():
    """A sine of four hours has tens of thousands of breakpoints. The picture of the whole run is cut into 400 parts,
    each with its lowest and its highest value, so the band stays the band and nothing is drawn beyond it."""
    from bms_core.scenarios import load_request, request_overview

    stop = 4 * 3600.0
    sine = load_request("sine", level_a=10.0, base_a=-5.0, frequency_hz=0.05, stop_time_s=stop, ts_s=0.1)
    assert len(sine["t"]) > 20000 and (min(sine["i_a"]), max(sine["i_a"])) == (-15.0, 5.0)
    over = request_overview(sine, stop)
    assert len(over["t"]) == len(over["i_a"]) <= 3 * 400 + 1 and over["t"][0] == 0.0 and over["t"][-1] == stop
    assert all(b >= a for a, b in zip(over["t"], over["t"][1:]))
    assert (min(over["i_a"]), max(over["i_a"])) == (-15.0, 5.0)
    # a part is 36 s, almost two periods of 20 s: every part holds a crest and a trough
    assert over["i_a"].count(5.0) >= 400 and over["i_a"].count(-15.0) >= 400
    square = load_request("square", level_a=-10.0, base_a=0.0, frequency_hz=1.0, duty=0.3, stop_time_s=3600.0, ts_s=0.1)
    assert len(square["t"]) > 400 and set(request_overview(square, 3600.0)["i_a"]) == {-10.0, 0.0}


@pytest.mark.parametrize("held, stop", [({"t": [], "i_a": []}, 60.0), ({"t": [0.0, 1.0], "i_a": [1.0]}, 60.0),
                                        ({"t": [0.0], "i_a": [1.0]}, 0.0), ({"t": [1.0, 0.0], "i_a": [1.0, 2.0]}, 60.0),
                                        ({"i_a": [1.0]}, 60.0)])
def test_an_overview_needs_a_held_curve_and_a_length(held, stop):
    from bms_core.scenarios import request_overview

    with pytest.raises(ValueError):
        request_overview(held, stop)
