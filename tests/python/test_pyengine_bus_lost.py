"""COM BUS LOST: the host MCU does not reach its IC (asked for by the lead on 2026-11-24; bms_core/pyengine/loop.py,
bms_core/scenarios.py, dut/interface/bms_dut_v2_bus.h, docs/live_run.md "Fault switches").

Pass criteria, set before the first run:

* the switch stands after NaN in the strip, and the four switches that put a value on an input of the firmware are as
  they were;
* a scenario keeps the times without the bus as ``stimulus.bus_lost``; the times a person switched are written next
  to the scenario's own, half a tick before their tick; a job carries them in one form; a declaration that cannot be
  used is refused with a sentence; the MATLAB engine is not given such a job;
* a run in pieces with the bus switched off, on and off again writes logs that are, byte for byte, those of the
  one-piece run of its recorded scenario;
* what the example's firmware does follows from its own rules (firmware/host_app.h): every poll fails, so it reports
  no valid data in every tick of the lost bus, and after 3 s without a valid poll it lets go of its supply. Its FET
  command does not arrive: the FETs stay as the gauge holds them. The inputs of the DUT stay valid numbers;
* the gauge still protects: an over-current in discharge opens the discharge FET in the same tick with the bus lost
  as with the bus there;
* refused with a sentence and nothing changed: the switch for a DUT without the bus fault entry, on when it is on,
  off when it is not on; a job with a time without the bus for such a DUT ends with an engine error that says so.

The scenario and contract tests need no compiler; the engine tests build shipped examples with MSVC x64 and are
skipped without it.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from bms_core import dut_build as db
from bms_core.adapters.live import read_change_answers
from bms_core.pyengine import loop
from bms_core.pyengine.adapter import dut_dll_for_job
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import (BUS_SWITCH, STRIP_SWITCHES, SWITCHES, bus_lost_form, bus_lost_windows, load_scenario,
                                stopped_at, switch_change, switch_words, with_changes)
from bms_core.tier_b import BUS_ENGINE, engine_refusal, run_tier_b, scenario_to_job
from test_pyengine_source_changes import (JOB_SCHEMA, LIVE, NATIVE, PARAMS, RESULT_SCHEMA, SMBUS, _json, _rows, _run, _same_logs,
                                          _write_job, at_the_end_of_a_piece, engine_in_this_process,  # noqa: F401
                                          smbus_entries)  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
TS = 0.1
ENTRY = "bms_dut_bus_lost_v2"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
ON, OFF = {"switch": {"name": "bus_lost", "on": True}}, {"switch": {"name": "bus_lost", "on": False}}
# firmware/host_app.h of the example: the flags of its status and the time after which the gauge counts as lost
HOST_FLAG_NO_GAUGE_DATA, HOST_FLAG_GAUGE_LOST, HOST_GAUGE_LOST_TICKS = 1 << 0, 1 << 4, 30


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _load(stop_time_s: float = 30.0, amps: float = -5.0, **kw):
    return load_scenario("SCN-BUS-LOST-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [amps]}, stop_time_s=stop_time_s, title="a load", **kw)


def _with_bus_lost(spec, windows):
    out = type(spec).from_dict(spec.to_dict())
    out.stimulus = {**out.stimulus, "bus_lost": windows}
    return out


# ----------------------------------------------------------------------------- the switch and the scenario
def test_the_bus_switch_stands_after_nan_and_the_four_switches_are_as_they_were():
    assert list(STRIP_SWITCHES.items()) == [("no_data", "NaN"), ("bus_lost", "COM BUS LOST"), ("host_lost", "HOST LOST"),
                                            ("button", "BUTTON"), ("shutdown_request", "SHUTDOWN REQ")]
    assert BUS_SWITCH == "bus_lost" and BUS_SWITCH not in SWITCHES and len(SWITCHES) == 4      # it forces no input of the firmware
    assert switch_change({"name": "bus_lost", "on": True}) == {"name": "bus_lost", "on": True}
    assert switch_words({"name": "bus_lost", "on": True}) == "COM BUS LOST on"
    assert switch_words({"name": "bus_lost", "on": False}) == "COM BUS LOST off"


def test_the_times_without_the_bus_of_a_scenario():
    assert bus_lost_windows(None) == [] and bus_lost_windows([]) == []
    declared = [{"from_s": 8, "until_s": 12.0}, {"from_s": 20.0}, {"from_s": 2.5, "until_s": 9.0}]   # any order, may overlap
    assert bus_lost_windows(declared) == [(8.0, 12.0), (20.0, None), (2.5, 9.0)]
    assert bus_lost_form(bus_lost_windows(declared)) == [{"from_s": 8.0, "until_s": 12.0}, {"from_s": 20.0}, {"from_s": 2.5, "until_s": 9.0}]
    assert bus_lost_windows([{"from_s": 0.0, "until_s": None}]) == [(0.0, None)]
    for bad, why in (({"from_s": 1.0}, "bus_lost must be a list"), ([4.0], "bus_lost[0] must be an object with from_s"),
                     ([{"until_s": 3.0}], "bus_lost[0] must be an object with from_s"),
                     ([{"from_s": 1.0}, {"from_s": 2.0, "to_s": 3.0}], "bus_lost[1] does not take to_s"),
                     ([{"from_s": "1"}], "bus_lost[0].from_s must be a finite number"),
                     ([{"from_s": True}], "bus_lost[0].from_s must be a finite number"),
                     ([{"from_s": 1.0, "until_s": float("nan")}], "bus_lost[0].until_s must be a finite number"),
                     ([{"from_s": -0.1}], "bus_lost[0] needs from_s at or above 0 and until_s above from_s"),
                     ([{"from_s": 3.0, "until_s": 3.0}], "bus_lost[0] needs from_s at or above 0 and until_s above from_s")):
        with pytest.raises(ValueError, match="^" + why.replace("[", r"\[").replace("]", r"\]")):
            bus_lost_windows(bad)


def test_a_switched_bus_becomes_times_of_the_scenario_next_to_its_own():
    spec = _load()
    changes = [{"tick": 41, **ON}, {"tick": 81, **OFF}, {"tick": 121, **ON}]
    ran = with_changes(spec, changes, TS)
    assert ran.stimulus["bus_lost"] == [{"from_s": 4.05, "until_s": 8.05}, {"from_s": 12.05}]     # half a tick before the tick
    assert ran.title == "a load, faults switched by hand"
    assert ran.notes.endswith("4.1 s: COM BUS LOST on; 8.1 s: COM BUS LOST off; 12.1 s: COM BUS LOST on.")
    assert ran.faults == spec.faults and "commands" not in ran.stimulus and ran.stimulus["request"] == spec.stimulus["request"]
    assert "bus_lost" not in spec.stimulus                                                    # the scenario handed in is not touched

    own = _with_bus_lost(spec, [{"from_s": 20.0, "until_s": 22.0}])
    both = with_changes(own, changes[:2], TS)
    assert both.stimulus["bus_lost"] == [{"from_s": 20.0, "until_s": 22.0}, {"from_s": 4.05, "until_s": 8.05}]

    # a run that was stopped: the times that begin up to the stop, without an end that lies after it
    assert stopped_at(ran, 10.0).stimulus["bus_lost"] == [{"from_s": 4.05, "until_s": 8.05}]
    assert stopped_at(ran, 6.0).stimulus["bus_lost"] == [{"from_s": 4.05}]
    assert stopped_at(ran, 20.0).stimulus["bus_lost"] == [{"from_s": 4.05, "until_s": 8.05}, {"from_s": 12.05}]
    assert "bus_lost" not in stopped_at(ran, 2.0).stimulus and "bus_lost" not in stopped_at(spec, 2.0).stimulus

    for bad, why in (([{"tick": 41, **ON}, {"tick": 81, **ON}], "COM BUS LOST is on already at tick 81"),
                     ([{"tick": 41, **OFF}], "COM BUS LOST is not on at tick 41")):
        with pytest.raises(ValueError, match=why):
            with_changes(spec, bad, TS)
    # with the other switches and a change of the source in one run
    mixed = with_changes(spec, [{"tick": 21, **ON}, {"tick": 41, "switch": {"name": "no_data", "on": True}},
                                {"tick": 61, "source": {"kind": "none"}}, {"tick": 81, **OFF}], TS)
    assert mixed.stimulus["bus_lost"] == [{"from_s": 2.05, "until_s": 8.05}] and len(mixed.faults) == 4
    assert mixed.title == "a load, source changed and faults switched by hand"


def test_a_job_carries_the_times_and_the_matlab_engine_is_not_given_it(rs):
    spec = _load()
    plain = scenario_to_job(spec, _json(SMBUS), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    assert "bus_lost" not in plain["stimulus"]                           # a scenario without it gives the job it gave before
    job = scenario_to_job(_with_bus_lost(spec, [{"from_s": 8, "until_s": 12}, {"from_s": 20}]), _json(SMBUS), _json(PARAMS),
                          ts_s=rs.ts_s, coverage=False)
    assert job["stimulus"]["bus_lost"] == [{"from_s": 8.0, "until_s": 12.0}, {"from_s": 20.0}]
    assert {**job, "stimulus": {k: v for k, v in job["stimulus"].items() if k != "bus_lost"}} == plain    # nothing else differs
    assert list(job["dut"]) == list(plain["dut"])                        # the job names no entry for it
    validator = jsonschema.Draft202012Validator(JOB_SCHEMA)
    assert [e.message for e in validator.iter_errors(job)] == []
    for bad in ([], [{"until_s": 3.0}], [{"from_s": -1.0}], [{"from_s": 1.0, "to_s": 2.0}], {"from_s": 1.0}):
        assert [e.message for e in validator.iter_errors({**job, "stimulus": {**job["stimulus"], "bus_lost": bad}})], bad
    assert "bus_lost" not in scenario_to_job(_with_bus_lost(spec, []), _json(SMBUS), _json(PARAMS), ts_s=rs.ts_s,
                                             coverage=False)["stimulus"]
    for bad, why in (({"from_s": 1.0}, "SCN-BUS-LOST-01: stimulus.bus_lost must be a list"),
                     ([{"from_s": 5.0, "until_s": 4.0}], "SCN-BUS-LOST-01: stimulus.bus_lost\\[0\\] needs from_s at or above 0")):
        with pytest.raises(ValueError, match=why):
            scenario_to_job(_with_bus_lost(spec, bad), _json(SMBUS), _json(PARAMS), ts_s=rs.ts_s, coverage=False)

    assert engine_refusal(job, "python") is None
    for adapter in ("auto", "batch", "engine", "matlab"):
        assert engine_refusal(plain, adapter) is None
        refused = engine_refusal(job, adapter)
        assert refused["error_identifier"] == "bms_core:busLostNeedsPythonEngine" and refused["engine_status"] == "error"
        assert refused["error"] == refused["error_reason"] == BUS_ENGINE and refused["error_class"] == "engine_error"
    assert "stimulus.bus_lost" in BUS_ENGINE and "--adapter python" in BUS_ENGINE and "was not started" in BUS_ENGINE


def test_a_run_with_a_lost_bus_does_not_start_the_matlab_engine(tmp_path, rs, monkeypatch):
    import bms_core.adapters as adapters

    def never(*a, **kw):
        raise AssertionError("no adapter may be chosen and no engine started for a job the engine does not run as it is")

    for name in ("choose_adapter", "run_job_batch", "run_job_engine"):
        monkeypatch.setattr(adapters, name, never)
    spec = with_changes(_load(), [{"tick": 41, **ON}], TS)
    rec = run_tier_b(spec, rs, _json(SMBUS), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False, host_check=False, adapter="auto")
    (check,) = rec["results"]["checks"]
    assert (check["check_id"], check["verdict"], check["reason_code"]) == ("CHK-ENGINE", "INCONCLUSIVE", "SIMULATION_ERROR")
    assert "takes the bus between the host MCU and its IC away (stimulus.bus_lost)" in check["reason"] and "--adapter python" in check["reason"]


def test_the_switch_and_the_engine_fact_follow_the_result_contract():
    result = _json(RECORDED / "result.json")
    live = {"chunk_s": 1.0, "pace": 0.0, "pieces": 30, "stop_time_requested_s": 30.0, "stopped_on_request": False}
    changes = [{"seq": 1, "tick": 41, "t_s": 4.1, "switch": {"name": "bus_lost", "on": True}},
               {"seq": 2, "tick": 81, "t_s": 8.1, "switch": {"name": "bus_lost", "on": False}}]
    kernel = {"name": "bms_pyengine", "version": "0.1.0", "sources_sha256": "0" * 64, "noise": [], "heat_losses": None,
              "dut_dll": {"path": "build/pyengine/0123456789abcdef/bms_dut_v2.dll", "sha256": "1" * 64, "toolchain": "msvc"}}
    good = {**result, "live": {**live, "changes": changes}, "kernel": {**kernel, "bus_lost": {"entry": ENTRY, "ticks": 40}}}
    jsonschema.validate(good, RESULT_SCHEMA)
    for bad in ({"entry": ENTRY}, {"entry": ENTRY, "ticks": 0}, {"entry": ENTRY, "ticks": 40, "until_s": 8.0}, {"ticks": 40}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**good, "kernel": {**kernel, "bus_lost": bad}}, RESULT_SCHEMA)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**good, "live": {**live, "changes": [{**changes[0], "switch": {"name": "bus", "on": True}}]}}, RESULT_SCHEMA)


def test_the_mask_of_the_ticks_follows_the_breakpoint_rule_of_a_profile():
    import numpy as np

    tgrid = np.arange(11) * 0.5                                           # ticks at 0, 0.5 ... 5.0
    assert loop.bus_lost_mask([], tgrid).tolist() == [False] * 11
    # from the first tick at or after from_s to the last tick before until_s
    assert np.flatnonzero(loop.bus_lost_mask([(1.0, 2.0)], tgrid)).tolist() == [2, 3]
    assert np.flatnonzero(loop.bus_lost_mask([(0.75, 1.75)], tgrid)).tolist() == [2, 3]       # half a tick before: the same ticks
    assert np.flatnonzero(loop.bus_lost_mask([(4.0, None)], tgrid)).tolist() == [8, 9, 10]
    assert np.flatnonzero(loop.bus_lost_mask([(4.0, None), (1.0, 2.0), (1.5, 3.0)], tgrid)).tolist() == [2, 3, 4, 5, 8, 9, 10]
    assert np.flatnonzero(loop.bus_lost_mask([(9.0, None)], tgrid)).tolist() == []            # after the run


# ----------------------------------------------------------------------------- the engine
@needs_msvc
def test_the_bus_lost_off_and_lost_again_gives_the_logs_of_its_recorded_scenario(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):  # noqa: F811
    spec = _load()
    pieces, whole, plain = tmp_path / "pieces", tmp_path / "whole", tmp_path / "plain"
    at_the_end_of_a_piece.update({4.0: ON, 8.0: OFF, 12.0: ON})
    res = _run(_write_job(spec, pieces, rs, entries=smbus_entries), pieces, live=LIVE)
    assert [(c["tick"], c["switch"]) for c in res["live"]["changes"]] == [
        (41, {"name": "bus_lost", "on": True}), (81, {"name": "bus_lost", "on": False}), (121, {"name": "bus_lost", "on": True})]
    assert [(a["seq"], a["accepted"], a["tick"]) for a in read_change_answers(pieces)] == [(1, True, 41), (2, True, 81), (3, True, 121)]
    assert res["kernel"]["bus_lost"] == {"entry": ENTRY, "ticks": 40 + 180}                   # ticks 41..80 and 121..300

    rows, told = _rows(pieces), _rows(pieces, "telemetry.csv")
    lost_at, let_go = 41, 40 + HOST_GAUGE_LOST_TICKS                      # the last valid poll was that of tick 40
    for k, (r, t) in enumerate(zip(rows, told)):
        # the measurement stays valid and the FETs stay as the gauge holds them: the firmware's command does not arrive
        assert "NaN" not in (r["max_group_voltage_v"], r["min_group_voltage_v"], r["pack_current_a"], r["temperature_c"]), k
        assert (r["charge_enable"], r["discharge_enable"]) == ("1", "1"), k
        flags = int(float(t["fw_status"]))
        if lost_at <= k <= let_go:                                        # every poll fails: the firmware reports no valid data
            assert int(r["status"]) < 0 and flags & HOST_FLAG_NO_GAUGE_DATA, k
        else:
            assert int(r["status"]) == 0, k
        assert bool(flags & HOST_FLAG_GAUGE_LOST) == (k >= let_go), k     # after 3 s without a valid poll, latched
        assert float(t["fw_supply_hold"]) == (0.0 if k >= let_go else 1.0), k    # and it lets go of its supply

    ran = with_changes(spec, res["live"]["changes"], rs.ts_s)
    again = _run(_write_job(ran, whole, rs, entries=smbus_entries), whole)
    assert _same_logs(pieces, whole) == [] and again["ticks"] == res["ticks"] == 301
    assert again["kernel"]["bus_lost"] == res["kernel"]["bus_lost"] and "live" not in again
    assert _json(whole / "job.json")["stimulus"]["bus_lost"] == [{"from_s": 4.05, "until_s": 8.05}, {"from_s": 12.05}]

    # the same run without the switch: other logs, and no such fact in its result
    at_the_end_of_a_piece.clear()
    before = _run(_write_job(spec, plain, rs, entries=smbus_entries), plain, live=LIVE)
    assert "bus_lost" not in before["kernel"] and "signals.csv" in _same_logs(pieces, plain)


@needs_msvc
def test_the_gauge_still_protects_while_the_firmware_is_blind(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):  # noqa: F811
    """An over-current in discharge (40 A against the -26.19 A of the requirement set, delay 2 s) with the bus lost and
    with the bus there: the gauge opens the discharge FET in the same tick, because that decision is its own."""
    spec = _load(12.0)
    load_40a = {"source": {"kind": "load", "current_a": 40}}
    blind, seeing = tmp_path / "blind", tmp_path / "seeing"
    at_the_end_of_a_piece.update({2.0: ON, 3.0: load_40a})
    res = _run(_write_job(spec, blind, rs, entries=smbus_entries), blind, live=LIVE)
    assert [c["tick"] for c in res["live"]["changes"]] == [21, 31]
    at_the_end_of_a_piece.clear()
    at_the_end_of_a_piece[3.0] = load_40a
    _run(_write_job(spec, seeing, rs, entries=smbus_entries), seeing, live=LIVE)

    a, b = _rows(blind), _rows(seeing)
    opened = [k for k, r in enumerate(a) if r["discharge_enable"] == "0"]
    assert opened and opened[0] == 31 + 20 - 1                            # the 20th tick in a row at or below the threshold
    assert [r["discharge_enable"] for r in a] == [r["discharge_enable"] for r in b]           # tick for tick as with the bus
    assert [r["trip_ocd"] for r in a] == [r["trip_ocd"] for r in b] and a[opened[0]]["trip_ocd"] == "1"
    assert all(r["charge_enable"] == "1" for r in a[:opened[0] + 1])
    assert int(a[opened[0]]["status"]) < 0 and int(b[opened[0]]["status"]) == 0               # blind: the firmware reports no valid data
    again = tmp_path / "again"
    _run(_write_job(with_changes(spec, res["live"]["changes"], rs.ts_s), again, rs, entries=smbus_entries), again)
    assert _same_logs(blind, again) == []


@needs_msvc
def test_what_a_run_cannot_take_is_refused_with_a_sentence(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):  # noqa: F811
    """The native example has no bus between a host MCU and an IC: the switch cannot reach it."""
    spec = _load(10.0)
    plain, asked = tmp_path / "plain", tmp_path / "asked"
    before = _run(_write_job(spec, plain, rs, desc=NATIVE), plain, live=LIVE)
    at_the_end_of_a_piece.update({2.0: ON, 4.0: OFF})
    res = _run(_write_job(spec, asked, rs, desc=NATIVE), asked, live=LIVE)
    answers = read_change_answers(asked)
    assert [a["accepted"] for a in answers] == [False, False]
    assert answers[0]["reason"] == (f"the DUT of this run has no bus between a host MCU and its IC that the platform can take away "
                                    f"(its DLL does not export {ENTRY}), so COM BUS LOST cannot be switched")
    assert answers[1]["reason"] == "COM BUS LOST is not on"
    assert _same_logs(plain, asked) == [] and res["live"] == before["live"] and "bus_lost" not in res["kernel"]

    # the gauge example: on when it is on, off when it is not on
    at_the_end_of_a_piece.clear()
    at_the_end_of_a_piece.update({1.0: OFF, 2.0: ON, 3.0: ON})
    folder = tmp_path / "twice"
    res = _run(_write_job(spec, folder, rs, entries=smbus_entries), folder, live=LIVE)
    assert [(a["accepted"], a.get("reason")) for a in read_change_answers(folder)] == [
        (False, "COM BUS LOST is not on"), (True, None), (False, "COM BUS LOST is on already")]
    assert [c["tick"] for c in res["live"]["changes"]] == [21] and res["kernel"]["bus_lost"]["ticks"] == 80

    # a job that declares a time without the bus for a DUT without the entry: the engine says so and runs nothing
    job_file = _write_job(_with_bus_lost(spec, [{"from_s": 2.0}]), tmp_path / "declared", rs, desc=NATIVE)
    dll, problem = dut_dll_for_job(_json(job_file))
    assert problem is None, problem
    refused = loop.run_job_file(job_file, tmp_path / "declared", dll)
    assert refused["engine_status"] == "error" and refused["error_identifier"] == "bms_pyengine:busLost"
    assert refused["error_class"] == "dut_interface" and f"does not export {ENTRY}" in refused["error"]
    assert not (tmp_path / "declared" / "signals.csv").exists()
    # a time that lies after the run asks nothing of the DUT
    job_file = _write_job(_with_bus_lost(spec, [{"from_s": 50.0}]), tmp_path / "later", rs, desc=NATIVE)
    assert _run(job_file, tmp_path / "later")["ticks"] == 101


@needs_msvc
def test_a_time_of_the_scenario_and_a_switch_in_one_run(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):  # noqa: F811
    """The scenario itself takes the bus away in the ticks 10 to 19 and 70 to 74 (its times lie half a tick before
    a tick, so that they fall on it in a run of any length); a person switches the bus off from tick 11 and on again
    from tick 51. Switched on again, the scenario's own times hold again, and the run in one piece gives the same
    logs."""
    spec = _with_bus_lost(_load(10.0), [{"from_s": 0.95, "until_s": 1.95}, {"from_s": 6.95, "until_s": 7.45}])
    pieces, whole = tmp_path / "pieces", tmp_path / "whole"
    at_the_end_of_a_piece.update({1.0: ON, 5.0: OFF})
    res = _run(_write_job(spec, pieces, rs, entries=smbus_entries), pieces, live=LIVE)
    assert [c["tick"] for c in res["live"]["changes"]] == [11, 51]
    # lost in ticks 10..50 (the scenario from tick 10, the switch to tick 50) and 70..74 (the scenario again)
    assert res["kernel"]["bus_lost"]["ticks"] == 41 + 5
    ran = with_changes(spec, res["live"]["changes"], rs.ts_s)
    assert ran.stimulus["bus_lost"] == [{"from_s": 0.95, "until_s": 1.95}, {"from_s": 6.95, "until_s": 7.45}, {"from_s": 1.05, "until_s": 5.05}]
    again = _run(_write_job(ran, whole, rs, entries=smbus_entries), whole)
    assert _same_logs(pieces, whole) == [] and again["kernel"]["bus_lost"] == res["kernel"]["bus_lost"]


@needs_msvc
def test_run_tier_b_records_a_run_with_a_switched_bus_as_the_scenario_of_the_run_as_it_ran(tmp_path, rs, at_the_end_of_a_piece,  # noqa: F811
                                                                                         engine_in_this_process):  # noqa: F811
    spec = _load(20.0)
    at_the_end_of_a_piece.update({4.0: ON, 12.0: OFF})
    out = tmp_path / "RUN-BUS"
    rec = run_tier_b(spec, rs, _json(SMBUS), _json(PARAMS), out_dir=out, coverage=False, adapter="python", live=LIVE)
    assert rec["engine"]["engine_status"] == "ok", rec["engine"].get("error")
    assert [(c["tick"], c["switch"]["name"], c["switch"]["on"]) for c in rec["engine"]["live"]["changes"]] == [
        (41, "bus_lost", True), (121, "bus_lost", False)]
    assert rec["scenario"]["title"] == "a load, faults switched by hand"
    job = _json(out / "job.json")
    assert job["stimulus"]["bus_lost"] == [{"from_s": 4.05, "until_s": 12.05}] and job["faults"] == []
    assert rec["scenario"]["stimulus"]["bus_lost"] == job["stimulus"]["bus_lost"]
    assert "CHK-SCENARIO" not in {c["check_id"] for c in rec["results"]["checks"]}
    again = tmp_path / "again"
    again.mkdir()
    (again / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    _run(again / "job.json", again)
    assert _same_logs(out, again) == []
