"""The source of a closed-loop run that is changed while the run goes on: the declaration, the scenario of the run as it
ran, and the files of the request (decision of the lead of 2026-11-24). No compiler is needed here; the engine is in
tests/python/test_pyengine_source_changes.py and the page in tests/python/test_app_source_panel.py.

Expectations, fixed before the first run:

* ``stimulus.charger`` (job/1, fourth addition of 2026-11-24) is one object, as before, or names ``from_s`` and
  ``until_s``, or is a list of such objects. Every job that was valid stays valid and keeps its bytes: a charger of the
  whole run is written as the one object without a time, whatever way the scenario wrote it;
* the readers (the writer of the job, the scenario builders, the engine) refuse the same declarations: a time below 0,
  an end that is not after its start, chargers that overlap or are not in the order of time, an empty list;
* a charger is there in the ticks whose time on the grid is at or after ``from_s`` and before ``until_s``, as a
  breakpoint of a profile is held, and in a tick without one there is none;
* a source is a load, a charger or nothing, and anything else is refused with a sentence;
* ``with_source_changes`` gives the scenario of the run as it ran: from the tick of a change on the request is that of
  the new source, a charger ends and a new one begins, and the command ``charger_present`` follows the source. Its
  breakpoints lie half a tick before their tick, which falls on that tick on the grid of a run of any length;
* ``stopped_at`` cuts the chargers of such a scenario at the stop time;
* the conditions of a run record the chargers, and an engine that does not model a charger refuses every form of it;
* the request file is put in place in one step and the answers are read line by line.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from bms_core.adapters.live import (CHANGE_APPLIED, CHANGE_REQUEST, clear_live_files, read_change_answers,
                                    request_change)
from bms_core.oracle.applicability import charger_of, tier_b_conditions
from bms_core.oracle.charger import charger_setting
from bms_core.pyengine.charger import ChargerError, ChargerSchedule
from bms_core.pyengine.grid import colon, hold_profile
from bms_core.scenarios import (SOURCE_KINDS, charge_scenario, charger_windows, load_request, load_scenario,
                                source_breakpoint_s, source_change, source_command, source_request_a, stopped_at,
                                with_source_changes)
from bms_core.tier_b import CHARGER_ENGINE, changed_by_hand, engine_refusal, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
JOB_SCHEMA = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))
RESULT_SCHEMA = json.loads((ROOT / "contracts" / "result_json" / "1" / "result.schema.json").read_text(encoding="utf-8"))
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
TS = 0.1


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _load(request: dict, stop_time_s: float = 60.0, **kw):
    return load_scenario("SCN-SOURCE-CHANGE-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", shape="constant",
                         request=request, stop_time_s=stop_time_s, title="a load", **kw)


def _job(spec) -> dict:
    return scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=TS, coverage=False)


def _job_errors(job: dict) -> list:
    return [e.message for e in jsonschema.Draft202012Validator(JOB_SCHEMA).iter_errors(job)]


# ----------------------------------------------------------------------------- the declaration and its one form
def test_a_charger_of_the_whole_run_keeps_its_form_however_it_was_written():
    plain = {"group_voltage_v": 4.2, "cutoff_a": 0.5}
    for written in (plain, {**plain, "from_s": 0}, {**plain, "from_s": None, "until_s": None}, [plain], [{**plain, "from_s": 0.0}]):
        assert charger_setting(written) == plain
    spec = _load({"t": [0.0], "i_a": [4.0]}, charger=dict(plain))
    job = _job(spec)
    assert job["stimulus"]["charger"] == plain and _job_errors(job) == []
    listed = _load({"t": [0.0], "i_a": [4.0]})
    listed.stimulus["charger"] = [{**plain, "from_s": 0}]
    assert json.dumps(_job(listed), sort_keys=True) == json.dumps(job, sort_keys=True)       # the bytes it had


def test_chargers_for_a_part_of_the_run_are_written_as_a_list_with_their_times():
    one = charger_setting({"group_voltage_v": 4.2, "from_s": 5})
    assert one == [{"group_voltage_v": 4.2, "from_s": 5.0}]
    assert charger_setting({"group_voltage_v": 4.2, "until_s": 9}) == [{"group_voltage_v": 4.2, "from_s": 0.0, "until_s": 9.0}]
    two = [{"group_voltage_v": 4.2, "until_s": 9}, {"group_voltage_v": 4.1, "cutoff_a": 0.5, "from_s": 9, "until_s": 12.5}]
    assert charger_setting(two) == [{"group_voltage_v": 4.2, "from_s": 0.0, "until_s": 9.0},
                                    {"group_voltage_v": 4.1, "cutoff_a": 0.5, "from_s": 9.0, "until_s": 12.5}]
    spec = _load({"t": [0.0], "i_a": [4.0]})
    spec.stimulus["charger"] = two
    job = _job(spec)
    assert job["stimulus"]["charger"] == charger_setting(two) and _job_errors(job) == []
    assert all(isinstance(v, float) for c in job["stimulus"]["charger"] for v in c.values())
    # the scenario builders read the same chargers
    assert charger_windows(two) == [(0.0, 9.0, {"group_voltage_v": 4.2}), (9.0, 12.5, {"group_voltage_v": 4.1, "cutoff_a": 0.5})]
    assert charger_windows(None) == [] and charger_windows({"group_voltage_v": 4.2}) == [(0.0, None, {"group_voltage_v": 4.2})]


@pytest.mark.parametrize("declared, why", [
    ([], "empty list"),
    ([4.2], "charger\\[0\\]"),
    ({"group_voltage_v": 4.2, "from_s": -1}, "from_s"),
    ({"group_voltage_v": 4.2, "from_s": 5, "until_s": 5}, "after its start"),
    ({"group_voltage_v": 4.2, "until_s": "9"}, "until_s"),
    ([{"group_voltage_v": 4.2}, {"group_voltage_v": 4.1, "from_s": 3}], "before the charger in front of it has ended"),
    ([{"group_voltage_v": 4.2, "until_s": 9}, {"group_voltage_v": 4.1, "from_s": 3}], "before the charger in front of it has ended"),
    ([{"group_voltage_v": 4.2, "until_s": 9}, {"group_voltage_v": 16.8, "from_s": 9}], "charger\\[1\\]"),
    ({"group_voltage_v": 4.2, "from": 3}, "charger"),
])
def test_every_reader_refuses_a_declaration_that_is_no_run_of_chargers(declared, why):
    for reader in (charger_setting, charger_windows):
        with pytest.raises(ValueError, match=why) as e:
            reader(declared)
        assert str(e.value).startswith("charger")
    with pytest.raises(ChargerError):
        ChargerSchedule(declared, 3, TS, colon(0.0, TS, 20.0))
    spec = _load({"t": [0.0], "i_a": [4.0]})
    spec.stimulus["charger"] = declared
    with pytest.raises(ValueError, match="^SCN-SOURCE-CHANGE-01: stimulus.charger"):
        _job(spec)


def test_the_schema_takes_both_forms_and_refuses_a_key_it_does_not_know():
    job = _json(RECORDED / "job.json")

    def with_charger(value):
        return {**job, "stimulus": {**job["stimulus"], "charger": value}}

    assert _job_errors(job) == []
    for good in ({"group_voltage_v": 4.2}, {"group_voltage_v": 4.2, "cutoff_a": 0.0, "from_s": 2.0, "until_s": 9.5},
                 [{"group_voltage_v": 4.2, "from_s": 0.0, "until_s": 3.0}, {"group_voltage_v": 4.1, "from_s": 3.0}]):
        assert _job_errors(with_charger(good)) == [], good
    for bad in ([], {"group_voltage_v": 4.2, "from_s": -1}, {"group_voltage_v": 4.2, "until_s": 0}, [{"cutoff_a": 1}],
                {"group_voltage_v": 4.2, "start_s": 2}, [{"group_voltage_v": 4.2}, 4.2]):
        assert _job_errors(with_charger(bad)), bad
    # the two rules of the third addition hold for a list too: plant mode only, and never with pack.regeneration
    listed = with_charger([{"group_voltage_v": 4.2, "from_s": 1.0}])
    assert _job_errors({**listed, "pack": {**listed["pack"], "regeneration": {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}}})
    assert engine_refusal(listed, "python") is None
    for adapter in ("auto", "batch", "engine", "matlab"):
        assert engine_refusal(listed, adapter)["error"] == CHARGER_ENGINE


# ----------------------------------------------------------------------------- the chargers on the tick grid
@pytest.mark.parametrize("stop_time_s", [20.0, 37.3, 412.6])
def test_a_charger_is_there_in_the_ticks_a_profile_with_its_times_would_hold(stop_time_s):
    grid = colon(0.0, TS, stop_time_s)
    declared = [{"group_voltage_v": 4.2, "from_s": 2.0, "until_s": 7.5}, {"group_voltage_v": 4.1, "from_s": 7.5, "until_s": 11.3},
                {"group_voltage_v": 4.0, "from_s": 15.05}]
    schedule = ChargerSchedule(declared, 3, TS, grid)
    # the same times as the breakpoints of a profile: 0 nothing, 1, 2, 0 nothing, 3
    held = hold_profile([0.0, 2.0, 7.5, 11.3, 15.05], [0.0, 1.0, 2.0, 0.0, 3.0], grid)
    volts = [0.0 if c is None else c.group_voltage_v for c in schedule.by_tick]
    assert volts == [{0.0: 0.0, 1.0: 4.2, 2.0: 4.1, 3.0: 4.0}[v] for v in held]
    assert [w[:2] for w in schedule.windows][2][0] == 151 and not schedule.whole_run     # 15.05 s: from tick 151 on
    # a charger of the whole run is one from the first to the last tick, and only that one keeps the facts it had
    whole = ChargerSchedule({"group_voltage_v": 4.2}, 3, TS, grid)
    assert whole.whole_run and all(c is whole.windows[0][2] for c in whole.by_tick) and "chargers" not in whole.facts()
    assert ChargerSchedule([{"group_voltage_v": 4.2, "from_s": 0.0}], 3, TS, grid).whole_run
    assert schedule.facts()["chargers"][0]["from_s"] == 2.0 and schedule.facts()["chargers"][0]["until_s"] == 7.5
    assert schedule.facts()["chargers"][2]["until_s"] is None
    # a charger whose time lies after the run is there in no tick
    late = ChargerSchedule({"group_voltage_v": 4.2, "from_s": stop_time_s + 5.0}, 3, TS, grid)
    assert late.windows == [] and not any(late.by_tick)


def test_a_change_ends_the_charger_that_was_there_and_begins_the_new_one():
    grid = colon(0.0, TS, 20.0)
    schedule = ChargerSchedule({"group_voltage_v": 4.2}, 3, TS, grid)
    first = schedule.by_tick[0]
    schedule.change(61, None)                                      # a load from tick 61 on
    assert schedule.by_tick[60] is first and schedule.by_tick[61] is None and not schedule.whole_run
    schedule.change(121, {"group_voltage_v": 4.1, "cutoff_a": 0.5})
    second = schedule.by_tick[121]
    assert second is not first and second.cutoff_a == 0.5 and schedule.by_tick[200] is second and schedule.by_tick[120] is None
    assert [(a, b) for a, b, _ in schedule.windows] == [(0, 61), (121, 201)]
    assert [(c["from_s"], c["until_s"]) for c in schedule.facts()["chargers"]] == [(0.0, 6.1), (12.1, None)]
    with pytest.raises(ChargerError, match="one series group"):
        schedule.change(150, {"group_voltage_v": 16.8})            # refused, and nothing was changed
    assert schedule.by_tick[150] is second and len(schedule.windows) == 2


# ----------------------------------------------------------------------------- a source
def test_a_source_is_a_load_a_charger_or_nothing():
    assert SOURCE_KINDS == ("load", "charger", "none")
    load = source_change({"kind": "load", "current_a": 5})
    assert load == {"kind": "load", "current_a": 5.0} and source_request_a(load) == -5.0 and source_command(load) == 0.0
    charger = source_change({"kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2})
    assert charger == {"kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2, "tell_firmware": False}
    assert source_request_a(charger) == 9.8 and source_command(charger) == 0.0
    told = source_change({"kind": "charger", "current_a": 2, "group_voltage_v": 4.1, "cutoff_a": 0.2, "tell_firmware": True})
    assert told == {"kind": "charger", "current_a": 2.0, "group_voltage_v": 4.1, "cutoff_a": 0.2, "tell_firmware": True}
    assert source_command(told) == 1.0
    nothing = source_change({"kind": "none"})
    assert nothing == {"kind": "none"} and source_request_a(nothing) == 0.0 and source_command(nothing) == 0.0


@pytest.mark.parametrize("raw, why", [
    (None, "a source is a map with a kind"),
    ({"kind": "motor"}, "a source is a map with a kind"),
    ({"kind": "load"}, "current_a must be a finite number"),
    ({"kind": "load", "current_a": 0}, "current_a must be above 0"),
    ({"kind": "load", "current_a": -5}, "current_a must be above 0"),
    ({"kind": "load", "current_a": 5, "group_voltage_v": 4.2}, "does not take group_voltage_v"),
    ({"kind": "none", "current_a": 1}, "does not take current_a"),
    ({"kind": "charger", "current_a": 5}, "group_voltage_v must be a finite number"),
    ({"kind": "charger", "current_a": 5, "group_voltage_v": 16.8}, "voltage of one series group"),
    ({"kind": "charger", "current_a": 5, "group_voltage_v": 4.2, "cutoff_a": -1}, "cutoff_a must not be negative"),
    ({"kind": "charger", "current_a": 5, "group_voltage_v": 4.2, "tell_firmware": 1}, "tell_firmware must be true or false"),
    ({"kind": "charger", "current_a": float("inf"), "group_voltage_v": 4.2}, "current_a must be a finite number"),
])
def test_anything_else_is_refused_with_a_sentence(raw, why):
    with pytest.raises(ValueError, match=why):
        source_change(raw)


# ----------------------------------------------------------------------------- the scenario of the run as it ran
def test_a_breakpoint_half_a_tick_before_its_tick_falls_on_that_tick_on_every_grid():
    """The reason for the half tick: the time of a tick written as a decimal number falls on the next tick on some
    grids (measured here), and half a tick in front it never does."""
    late = 0
    for stop in (60.0, 184.6, 412.6, 3600.0):
        grid = colon(0.0, TS, stop)
        ticks = np.arange(1, grid.size)
        at_the_tick = np.searchsorted(grid, np.round(ticks * TS, 9), side="left")
        late += int(np.count_nonzero(at_the_tick != ticks))
        half_before = np.searchsorted(grid, [source_breakpoint_s(int(k), TS) for k in ticks], side="left")
        assert np.array_equal(half_before, ticks), stop
    assert late > 0
    assert source_breakpoint_s(1846, TS) == 184.55 and source_breakpoint_s(1, TS) == 0.05


def test_the_scenario_of_a_run_with_three_changes():
    spec = _load(load_request("square", level_a=-20.0, base_a=6.0, frequency_hz=0.05, stop_time_s=600.0, ts_s=TS), 600.0,
                 commands={"t": [0.0, 300.0], "values": {"shutdown_request": [0.0, 1.0]}})
    changes = [{"tick": 1846, "source": {"kind": "none"}},
               {"tick": 2302, "source": {"kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2, "tell_firmware": True}},
               {"tick": 4000, "source": {"kind": "load", "current_a": 5}}]
    ran = with_source_changes(spec, changes, TS)
    stim = ran.stimulus
    assert stim["request"]["t"][-4:] == [180.0, 184.55, 230.15, 399.95] and stim["request"]["i_a"][-4:] == [-20.0, 0.0, 9.8, -5.0]
    assert stim["request"]["t"][:-3] == spec.stimulus["request"]["t"][:19]            # what the scenario asked before stays
    assert stim["charger"] == [{"group_voltage_v": 4.2, "from_s": 230.15, "until_s": 399.95}]
    # the command of the source joins the schedule the scenario had; the other command keeps its breakpoints
    assert stim["commands"] == {"t": [0.0, 230.15, 300.0, 399.95],
                                "values": {"shutdown_request": [0.0, 0.0, 1.0, 1.0], "charger_present": [0.0, 1.0, 1.0, 0.0]}}
    assert ran.title == "a load, source changed by hand" and ran.id == spec.id and ran.verifies == spec.verifies
    assert ran.notes.endswith("The source was changed by hand while the run went on: 184.6 s: nothing connected; 230.2 s: a "
                              "charger of 9.8 A at 4.2 V per group, charger_present 1; 400 s: a load of 5 A.")
    assert ran.sha256() != spec.sha256() and _job_errors(_job(ran)) == []
    # the scenario itself is not touched, and no change gives it back as it is
    assert "charger" not in spec.stimulus and with_source_changes(spec, [], TS).to_dict() == spec.to_dict()
    # on the grid of the run every profile changes at the tick of its change
    grid = colon(0.0, TS, 600.0)
    request = hold_profile(stim["request"]["t"], stim["request"]["i_a"], grid)
    present = hold_profile(stim["commands"]["t"], stim["commands"]["values"]["charger_present"], grid)
    for tick, before, after in ((1846, -20.0, 0.0), (2302, 0.0, 9.8), (4000, 9.8, -5.0)):
        assert (request[tick - 1], request[tick]) == (before, after)
    assert (present[2301], present[2302], present[3999], present[4000]) == (0.0, 1.0, 1.0, 0.0)
    schedule = ChargerSchedule(stim["charger"], 3, TS, grid)
    assert [(a, b) for a, b, _ in schedule.windows] == [(2302, 4000)]


def test_a_change_ends_the_charger_of_the_scenario_and_takes_back_its_command():
    spec = charge_scenario("SCN-CHARGE-THEN-LOAD-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=8.0,
                           stop_time_s=100.0, ts_s=TS, group_voltage_v=4.2, cutoff_a=0.5,
                           commands={"t": [0.0], "values": {"charger_present": [1.0]}})
    ran = with_source_changes(spec, [{"tick": 300, "source": {"kind": "load", "current_a": 3}}], TS)
    assert ran.stimulus["request"] == {"t": [0.0, 29.95], "i_a": [8.0, -3.0]}
    assert ran.stimulus["charger"] == [{"group_voltage_v": 4.2, "cutoff_a": 0.5, "from_s": 0.0, "until_s": 29.95}]
    assert ran.stimulus["commands"] == {"t": [0.0, 29.95], "values": {"charger_present": [1.0, 0.0]}}
    # a charger that does not tell the firmware takes the command of the charger before it back too
    quiet = with_source_changes(spec, [{"tick": 300, "source": {"kind": "charger", "current_a": 4, "group_voltage_v": 4.1}}], TS)
    assert quiet.stimulus["charger"] == [{"group_voltage_v": 4.2, "cutoff_a": 0.5, "from_s": 0.0, "until_s": 29.95},
                                         {"group_voltage_v": 4.1, "from_s": 29.95}]
    assert quiet.stimulus["commands"]["values"]["charger_present"] == [1.0, 0.0]
    # a scenario without a command gets none from a source that sets none
    plain = _load({"t": [0.0], "i_a": [-5.0]})
    assert "commands" not in with_source_changes(plain, [{"tick": 21, "source": {"kind": "none"}}], TS).stimulus
    assert with_source_changes(plain, [{"tick": 21, "source": {"kind": "none"}}], TS).stimulus["request"] == {"t": [0.0, 2.05],
                                                                                                         "i_a": [-5.0, 0.0]}


@pytest.mark.parametrize("changes, why", [
    ([{"tick": 0, "source": {"kind": "none"}}], "a whole number above"),
    ([{"tick": 2.5, "source": {"kind": "none"}}], "a whole number above"),
    ([{"tick": 30, "source": {"kind": "none"}}, {"tick": 30, "source": {"kind": "load", "current_a": 1}}], "a whole number above"),
    ([{"tick": 30, "source": {"kind": "load", "current_a": 0}}], "current_a must be above 0"),
    (["a change"], "a whole number above"),
])
def test_changes_that_are_no_run_are_refused(changes, why):
    with pytest.raises(ValueError, match=why):
        with_source_changes(_load({"t": [0.0], "i_a": [-5.0]}), changes, TS)


def test_a_run_without_a_requested_current_has_no_source_to_change():
    spec = _load({"t": [0.0], "i_a": [-5.0]})
    spec.stimulus = {"mode": "synthetic", "stop_time_s": 10.0,
                     "synthetic": {"t": [0.0], "vmax": [3.7], "vmin": [3.7], "i": [0.0], "temp": [25.0]}}
    with pytest.raises(ValueError, match="only where the scenario asks the pack for a current"):
        with_source_changes(spec, [{"tick": 30, "source": {"kind": "none"}}], TS)


def test_a_stop_after_the_changes_cuts_the_scenario_and_its_chargers_there():
    spec = _load({"t": [0.0], "i_a": [-5.0]}, 600.0)
    ran = with_source_changes(spec, [{"tick": 61, "source": {"kind": "charger", "current_a": 4, "group_voltage_v": 4.2}},
                                     {"tick": 121, "source": {"kind": "none"}},
                                     {"tick": 181, "source": {"kind": "charger", "current_a": 2, "group_voltage_v": 4.1}}], TS)
    assert ran.stimulus["charger"] == [{"group_voltage_v": 4.2, "from_s": 6.05, "until_s": 12.05}, {"group_voltage_v": 4.1, "from_s": 18.05}]
    at_15 = stopped_at(ran, 15.0).stimulus
    assert at_15["stop_time_s"] == 15.0 and at_15["charger"] == [{"group_voltage_v": 4.2, "from_s": 6.05, "until_s": 12.05}]
    assert at_15["request"] == {"t": [0.0, 6.05, 12.05], "i_a": [-5.0, 4.0, 0.0]}
    at_10 = stopped_at(ran, 10.0).stimulus                          # the first charger is still there at the stop
    assert at_10["charger"] == [{"group_voltage_v": 4.2, "from_s": 6.05}] and at_10["request"]["t"] == [0.0, 6.05]
    assert "charger" not in stopped_at(ran, 5.0).stimulus           # no charger had come yet
    assert stopped_at(ran, 30.0).stimulus["charger"] == ran.stimulus["charger"]
    # a charger of the whole run is not touched by a stop: its scenario keeps the bytes it had
    whole = charge_scenario("SCN-CHARGE-WHOLE-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=8.0,
                            stop_time_s=100.0, ts_s=TS, group_voltage_v=4.2)
    assert stopped_at(whole, 40.0).stimulus["charger"] == {"group_voltage_v": 4.2}


# ----------------------------------------------------------------------------- the conditions of the run and its record
def test_the_conditions_record_the_chargers_of_the_run_as_it_ran():
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5}
    stim = {"mode": "plant", "ts_s": TS, "stop_time_s": 30.0, "request": {"t": [0.0, 6.05], "i_a": [-5.0, 4.0]}}
    listed = [{"group_voltage_v": 4.2, "from_s": 6.05}]
    cond = tier_b_conditions(pack, {**stim, "charger": listed})
    assert cond.charger == charger_of(cond) == listed and cond.to_dict()["charger"] == listed
    assert charger_of(cond) is not cond.charger and charger_of(cond)[0] is not cond.charger[0]     # a copy
    assert tier_b_conditions(pack, stim).charger is None
    odd = tier_b_conditions(pack, {**stim, "charger": [{"group_voltage_v": 4.2}, {"group_voltage_v": 4.1}]})
    assert odd.charger is None and odd.not_declared["charger"].startswith("not read: charger[1] starts at 0 s")


def test_the_changes_of_a_result_are_read_and_follow_the_contract():
    result = _json(RECORDED / "result.json")
    assert changed_by_hand(result) == [] and changed_by_hand(None) == [] and changed_by_hand({"live": {"changes": "x"}}) == []
    live = {"chunk_s": 1.0, "pace": 0.0, "pieces": 30, "stop_time_requested_s": 30.0, "stopped_on_request": False}
    changes = [{"seq": 1, "tick": 61, "t_s": 6.1, "source": {"kind": "none"}},
               {"seq": 2, "tick": 121, "t_s": 12.1, "source": {"kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2,
                                                               "tell_firmware": True}},
               {"seq": 4, "tick": 201, "t_s": 20.1, "source": {"kind": "load", "current_a": 5.0}}]
    with_changes = {**result, "live": {**live, "changes": changes}}
    jsonschema.validate(with_changes, RESULT_SCHEMA)
    assert changed_by_hand(with_changes) == changes
    jsonschema.validate({**result, "live": live}, RESULT_SCHEMA)                 # a run in pieces without a change
    for bad in ([], [{"seq": 1, "tick": 61, "t_s": 6.1}], [{**changes[0], "source": {"kind": "motor"}}],
                [{**changes[0], "accepted": True}]):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**result, "live": {**live, "changes": bad}}, RESULT_SCHEMA)


def test_the_facts_of_chargers_that_come_and_go_follow_the_contract():
    schema = {**RESULT_SCHEMA["properties"]["kernel"]["properties"]["charger"], "$defs": RESULT_SCHEMA["$defs"]}
    grid = colon(0.0, TS, 20.0)
    whole = ChargerSchedule({"group_voltage_v": 4.2, "cutoff_a": 0.5}, 3, TS, grid).facts()
    jsonschema.validate(whole, schema)
    assert set(whole) == {"model", "group_voltage_v", "voltage_v", "cutoff_a", "ticks", "first_voltage_limited_s", "stopped_at_s"}
    parts = ChargerSchedule([{"group_voltage_v": 4.2, "until_s": 5.0}, {"group_voltage_v": 4.1, "from_s": 9.0}], 3, TS, grid).facts()
    jsonschema.validate(parts, schema)
    assert set(parts) == {"model", "chargers"} and [set(c) for c in parts["chargers"]] == [
        {"from_s", "until_s", "group_voltage_v", "voltage_v", "cutoff_a", "ticks", "first_voltage_limited_s", "stopped_at_s"}] * 2
    for bad in ({"model": "cc_cv_per_tick", "chargers": []}, {**whole, "chargers": parts["chargers"]},
                {"model": "cc_cv_per_tick", "chargers": [{**parts["chargers"][0], "model": "cc_cv_per_tick"}]}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, schema)


# ----------------------------------------------------------------------------- the files of a request
def test_a_request_is_put_in_place_in_one_step_and_the_answers_are_read_by_line(tmp_path):
    assert read_change_answers(tmp_path) == []
    source = {"kind": "load", "current_a": 5.0}
    p = request_change(tmp_path, 1, {"source": source})
    assert p == tmp_path / CHANGE_REQUEST and _json(p) == {"seq": 1, "source": source}
    request_change(tmp_path, 2, {"source": {"kind": "none"}})                     # a later request replaces it
    assert _json(p) == {"seq": 2, "source": {"kind": "none"}} and sorted(f.name for f in tmp_path.iterdir()) == [CHANGE_REQUEST]
    applied = tmp_path / CHANGE_APPLIED
    first = {"seq": 1, "accepted": True, "tick": 61, "t_s": 6.1, "source": source}
    refused = {"seq": 2, "accepted": False, "tick": 81, "t_s": 8.1, "reason": "current_a must be above 0"}
    applied.write_bytes((json.dumps(first) + "\n" + json.dumps(refused) + "\n" + '{"seq": 3, "acc').encode("utf-8"))
    assert read_change_answers(tmp_path) == [first, refused]                      # the line the engine still writes is left out
    # a new run in pieces of the folder starts without the request and the answers of the run before it
    (tmp_path / "stop.request").write_text("", encoding="ascii")
    clear_live_files(tmp_path)
    assert list(tmp_path.iterdir()) == []
